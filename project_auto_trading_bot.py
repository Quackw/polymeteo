#!/usr/bin/env python3
"""Official Polymeteo automatic trading bot scaffold.

The bot has two execution modes:

* paper: record automatic paper entries and replay them later.
* live: blocked unless explicit live flags and a real executor adapter exist.

The module intentionally keeps the decision source, execution, and ledger
separate so live trading cannot be enabled accidentally.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from project_auto_paper_executor import (
    AUTO_PAPER_STATE_JSON,
    DAILY_SHORTLIST_JSON,
    build_auto_paper_entries,
    load_seen_keys,
    save_seen_keys,
    shortlist_rows,
    read_json,
    write_json,
)
from project_micro_live_entries import MICRO_LIVE_ENTRIES_JSONL, append_micro_entry
from project_paths import BASE_DIR, data_file


AUTO_BOT_LEDGER_JSONL = data_file("auto_bot_orders.jsonl")
AUTO_BOT_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_auto_bot.json"
LIVE_CONFIRM_PHRASE = "I_ACCEPT_REAL_MONEY_RISK"


class AutoBotLiveBlocked(RuntimeError):
    """Raised when live execution is requested without the required safeguards."""


@dataclass(frozen=True)
class AutoBotConfig:
    enabled: bool = True
    mode: str = "paper"
    max_stake_usd: float = 1.0
    max_orders_per_run: int = 3
    allowed_sides: tuple[str, ...] = ("NO",)
    live_trading_enabled: bool = False
    live_confirm: str = ""
    live_max_stake_usd: float = 1.0


LiveExecutor = Callable[[Mapping[str, Any], AutoBotConfig], Mapping[str, Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def bool_env(value: Any, *, default: bool = False) -> bool:
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default


def float_env(value: Any, *, default: float) -> float:
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def int_env(value: Any, *, default: int) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def sides_env(value: Any, *, default: Sequence[str] = ("NO",)) -> tuple[str, ...]:
    raw = str(value or "").strip()
    if not raw:
        return tuple(default)
    sides = []
    for item in raw.split(","):
        side = item.strip().upper()
        if side in {"YES", "NO"} and side not in sides:
            sides.append(side)
    return tuple(sides) or tuple(default)


def load_auto_bot_config(env: Optional[Mapping[str, str]] = None) -> AutoBotConfig:
    source = os.environ if env is None else env
    mode = str(source.get("POLYMETEO_AUTO_BOT_MODE") or "paper").strip().lower()
    if mode not in {"paper", "live"}:
        mode = "paper"
    return AutoBotConfig(
        enabled=bool_env(source.get("POLYMETEO_AUTO_BOT_ENABLED"), default=True),
        mode=mode,
        max_stake_usd=float_env(source.get("POLYMETEO_AUTO_BOT_MAX_STAKE_USD"), default=1.0),
        max_orders_per_run=int_env(source.get("POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN"), default=3),
        allowed_sides=sides_env(source.get("POLYMETEO_AUTO_BOT_ALLOWED_SIDES"), default=("NO",)),
        live_trading_enabled=bool_env(source.get("POLYMETEO_LIVE_TRADING_ENABLED"), default=False),
        live_confirm=str(source.get("POLYMETEO_LIVE_TRADING_CONFIRM") or ""),
        live_max_stake_usd=float_env(source.get("POLYMETEO_LIVE_MAX_STAKE_USD"), default=1.0),
    )


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def side_allowed(row: Mapping[str, Any], config: AutoBotConfig) -> bool:
    return str(row.get("side") or "").upper() in set(config.allowed_sides)


def cap_order(entry: Mapping[str, Any], config: AutoBotConfig) -> Dict[str, Any]:
    row = dict(entry)
    stake = min(float(row.get("stake_usd") or config.max_stake_usd), config.max_stake_usd)
    if config.mode == "live":
        stake = min(stake, config.live_max_stake_usd)
    row["stake_usd"] = round(stake, 4)
    row["auto_bot_mode"] = config.mode
    row["auto_bot_enabled"] = config.enabled
    row["auto_bot_allowed_sides"] = list(config.allowed_sides)
    return row


def execute_paper_order(order: Mapping[str, Any], *, entries_jsonl: Path) -> Dict[str, Any]:
    micro_row = dict(order)
    micro_row.update(
        {
            "mode": "auto_bot_paper",
            "source": "auto_trading_bot",
            "paper_execution": True,
            "execution_logged_only": True,
            "no_auto_execution": True,
            "real_polymarket_order_sent": False,
        }
    )
    saved = append_micro_entry(micro_row, path=entries_jsonl)
    return {
        "status": "paper_recorded",
        "execution_mode": "paper",
        "entry_key": saved.get("entry_key"),
        "real_polymarket_order_sent": False,
    }


def execute_live_order(
    order: Mapping[str, Any],
    *,
    config: AutoBotConfig,
    live_executor: Optional[LiveExecutor] = None,
) -> Dict[str, Any]:
    if not config.live_trading_enabled:
        raise AutoBotLiveBlocked("POLYMETEO_LIVE_TRADING_ENABLED is not true")
    if config.live_confirm != LIVE_CONFIRM_PHRASE:
        raise AutoBotLiveBlocked("POLYMETEO_LIVE_TRADING_CONFIRM is missing or invalid")
    if live_executor is None:
        try:
            from project_polymarket_live_executor import execute_polymarket_live_order
        except Exception as exc:  # pragma: no cover - defensive import guard.
            raise AutoBotLiveBlocked(f"No live Polymarket executor adapter configured: {exc}") from exc
        live_executor = execute_polymarket_live_order
    result = dict(live_executor(order, config))
    result.setdefault("execution_mode", "live")
    result.setdefault("real_polymarket_order_sent", True)
    return result


def run_auto_trading_bot(
    *,
    config: Optional[AutoBotConfig] = None,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    state_json: Path = AUTO_PAPER_STATE_JSON,
    ledger_jsonl: Path = AUTO_BOT_LEDGER_JSONL,
    entries_jsonl: Path = MICRO_LIVE_ENTRIES_JSONL,
    report_json: Path = AUTO_BOT_REPORT_JSON,
    live_executor: Optional[LiveExecutor] = None,
) -> Dict[str, Any]:
    cfg = config or load_auto_bot_config()
    generated_at = now_utc()
    shortlist_payload = read_json(shortlist_json, {})
    rows = shortlist_rows(shortlist_payload if isinstance(shortlist_payload, Mapping) else {})
    seen = load_seen_keys(state_json)

    if not cfg.enabled:
        report = {
            "generated_at_utc": generated_at,
            "mode": "auto_bot_disabled",
            "schema_version": 1,
            "summary": {"selected": 0, "executed": 0, "blocked": 0, "skipped": len(rows)},
            "orders": [],
            "skipped": [{"reason": "auto_bot_disabled"}],
        }
        write_json(report_json, report)
        return report

    candidates, skipped = build_auto_paper_entries(rows, seen_keys=seen, generated_at_utc=generated_at)
    candidates = [cap_order(row, cfg) for row in candidates if side_allowed(row, cfg)]
    limited = candidates[: max(0, int(cfg.max_orders_per_run))]
    overflow = candidates[len(limited) :]
    skipped.extend(
        {
            "icao": row.get("icao"),
            "local_date": row.get("local_date"),
            "bucket_c": row.get("bucket_c"),
            "side": row.get("side"),
            "reason": "max_orders_per_run",
        }
        for row in overflow
    )

    orders: List[Dict[str, Any]] = []
    executed = 0
    blocked = 0
    for order in limited:
        ledger_row = dict(order)
        ledger_row["ledger_timestamp_utc"] = generated_at
        ledger_row["auto_bot_schema_version"] = 1
        try:
            if cfg.mode == "paper":
                execution = execute_paper_order(order, entries_jsonl=entries_jsonl)
            else:
                execution = execute_live_order(order, config=cfg, live_executor=live_executor)
        except AutoBotLiveBlocked as exc:
            execution = {
                "status": "live_blocked",
                "execution_mode": "live",
                "block_reason": str(exc),
                "real_polymarket_order_sent": False,
            }
            blocked += 1
        except Exception as exc:
            execution = {
                "status": "live_error",
                "execution_mode": cfg.mode,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "real_polymarket_order_sent": False,
            }
            blocked += 1
        else:
            executed += 1
        ledger_row["execution"] = execution
        ledger_row["execution_status"] = execution.get("status")
        ledger_row["real_polymarket_order_sent"] = bool(execution.get("real_polymarket_order_sent"))
        append_jsonl(ledger_jsonl, ledger_row)
        orders.append(ledger_row)

    # Mark signals as seen after they have been ledgered or intentionally blocked.
    save_seen_keys(state_json, seen)
    report = {
        "generated_at_utc": generated_at,
        "mode": "auto_trading_bot",
        "schema_version": 1,
        "config": {
            "enabled": cfg.enabled,
            "mode": cfg.mode,
            "max_stake_usd": cfg.max_stake_usd,
            "max_orders_per_run": cfg.max_orders_per_run,
            "allowed_sides": list(cfg.allowed_sides),
            "live_trading_enabled": cfg.live_trading_enabled,
            "live_confirm_ok": cfg.live_confirm == LIVE_CONFIRM_PHRASE,
            "live_max_stake_usd": cfg.live_max_stake_usd,
        },
        "source_paths": {
            "daily_shortlist": str(shortlist_json),
            "state": str(state_json),
            "ledger": str(ledger_jsonl),
            "entries": str(entries_jsonl),
        },
        "summary": {
            "selected": len(limited),
            "executed": executed,
            "blocked": blocked,
            "skipped": len(skipped),
            "paper_orders": sum(1 for row in orders if row.get("execution_status") == "paper_recorded"),
            "live_orders": sum(1 for row in orders if row.get("real_polymarket_order_sent")),
        },
        "orders": orders,
        "skipped": skipped[:100],
    }
    write_json(report_json, report)
    return report
