#!/usr/bin/env python3
"""Official Polymeteo automatic trading bot scaffold.

The bot has two execution modes:

* paper: record automatic paper entries and replay them later.
* live: blocked unless explicit live flags and a real executor adapter exist.

The module intentionally keeps the decision source, execution, and ledger
separate so live trading cannot be enabled accidentally.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from core.time_oracle import TimeOracle
from trading.project_auto_paper_executor import (
    AUTO_PAPER_STATE_JSON,
    DAILY_SHORTLIST_JSON,
    build_auto_paper_entries,
    load_seen_keys,
    save_seen_keys,
    shortlist_rows,
    read_json,
    write_json,
)
from trading.project_micro_live_entries import MICRO_LIVE_ENTRIES_JSONL, append_micro_entry
from project_paths import BASE_DIR, data_file
from core.project_runtime import project_alerts_enabled
from core.project_thermal_core import thermal_core_live_blockers
from core.project_thermal_core import settlement_source_blockers as settlement_source_audit_blockers


AUTO_BOT_LEDGER_JSONL = data_file("auto_bot_orders.jsonl")
AUTO_BOT_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_auto_bot.json"
AUTO_BOT_FILL_ALERT_STATE_JSON = data_file("auto_bot_fill_alert_state.json")
AUTO_BOT_FILL_ALERT_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_fill_alerts.json"
AUTO_BOT_KILL_SWITCH_PATH = data_file("auto_bot_kill_switch")
AUTO_BOT_TELEGRAM_DEDUPE_JSON = data_file("auto_bot_telegram_dedupe.json")
MICRO_LIVE_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_micro_live_replay.json"
STRATEGY_SCOREBOARD_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_scoreboard.json"
CITY_MATURITY_JSON = BASE_DIR / "reports" / "analysis" / "city_maturity_report.json"
CITY_TRUST_RADAR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.json"
SOURCE_THERMAL_MOVEMENT_AUDIT_JSON = (
    BASE_DIR / "reports" / "analysis" / "source_thermal_movement_audit.json"
)
SETTLEMENT_SOURCE_AUDIT_JSON = (
    BASE_DIR / "reports" / "analysis" / "polymarket_settlement_source_audit.json"
)
UPPER_NO_MICRO_LIVE_CORRIDOR_JSON = (
    BASE_DIR / "reports" / "analysis" / "thermal_core_upper_no_micro_live_corridor.json"
)
LIVE_POOL_BUILDER_JSON = BASE_DIR / "reports" / "analysis" / "live_pool_builder.json"
LIVE_CONFIRM_PHRASE = "I_ACCEPT_REAL_MONEY_RISK"
UPPER_NO_LIVE_CONFIRM_PHRASE = "I_ACCEPT_UPPER_NO_REAL_MONEY_RISK"
NON_BLOCKING_PARTIAL_RUNTIME_SOURCES = {"forecast"}
GOOD_TRADE_FAILOVER_PREFIX = "good_trade_detector:"
LIVE_CANDIDATE_FAILOVER_REASONS = (
    "live_only_thermal_core_post_peak_upper_NO",
    "fresh_price_drift:",
    "limit price ",
    "min_order_size_requires_stake:",
    "missing valid limit price",
    "missing yes_token_id",
    "missing no_token_id",
    "missing city slug",
    "missing local_date or bucket_c",
    "computed size ",
    GOOD_TRADE_FAILOVER_PREFIX,
)
LIVE_FAILOVER_STOP_REASONS = (
    "POLYMETEO_LIVE_TRADING_ENABLED",
    "POLYMETEO_LIVE_TRADING_CONFIRM",
    "kill_switch_exists:",
    "consecutive_real_live_losses:",
    "runtime_",
    "live_readiness:",
    "daily_order_limit:",
    "daily_budget:",
    "total_budget:",
    "clob_create_order_rejected:",
    "clob_post_order_rejected:",
)
# Only classes that directly prove a tradable order may pass live.
# `avoid_bad_yes` is valuable, but it is a veto/filter: it says "do not buy
# this YES", not "buy NO".
GOOD_TRADE_LIVE_BRANCHES = {"no_tail_overpriced"}
GOOD_TRADE_MIN_BRANCH_CLOSED = 10
GOOD_TRADE_MIN_BRANCH_WIN_RATE = 0.68
GOOD_TRADE_MIN_CITY_CLOSED_FOR_BLOCK = 3
GOOD_TRADE_MIN_CITY_WIN_RATE = 0.55
GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_EDGE = 60.0
GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_PRICE = 0.01
GOOD_TRADE_CONTROLLED_ALL_CITY_MAX_PRICE = 0.12
THERMAL_CORE_POST_PEAK_ONLY_BLOCKER = "live_only_thermal_core_post_peak_upper_NO"
WATCH_ONLY_BEFORE_AUTO_BOT_PREFIX = "watch_only_before_auto_bot"
UPPER_NO_LIVE_LABELS = {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}
GOOD_TRADE_MAX_LIVE_MODEL_SPREAD_C = 2.5
GOOD_TRADE_WARN_MODEL_SPREAD_C = 1.8
LATE_REPRICING_OPPORTUNITY_CLASSES = {
    "confirmed_bucket_seen_late",
    "late_market_repricing_lesson",
}
LATE_REPRICING_NEXT_ACTIONS = {"record_late_market_repricing_lesson"}


class AutoBotLiveBlocked(RuntimeError):
    """Raised when live execution is requested without the required safeguards."""


@dataclass(frozen=True)
class AutoBotConfig:
    enabled: bool = True
    mode: str = "paper"
    max_stake_usd: float = 2.0
    max_orders_per_run: int = 3
    allowed_sides: tuple[str, ...] = ("NO",)
    live_trading_enabled: bool = False
    live_confirm: str = ""
    live_max_stake_usd: float = 2.0
    live_base_stake_usd: float = 1.0
    live_strong_stake_usd: float = 2.0
    live_min_order_size_shares: float = 5.0
    live_strong_edge_pct: float = 25.0
    live_strong_priority_score: float = 35.0
    live_daily_budget_usd: float = 10.0
    live_total_budget_usd: float = 20.0
    live_max_orders_per_day: int = 8
    live_max_signal_age_minutes: int = 30
    live_min_abs_edge_pct: float = 15.0
    live_require_high_priority: bool = True
    live_allow_strong_medium_priority: bool = True
    live_allow_low_trust: bool = False
    live_allow_memory_trust_override: bool = True
    live_allow_research_micro_probe: bool = False
    live_research_probe_min_edge_pct: float = 40.0
    live_research_probe_max_price: float = 0.55
    live_require_runtime_healthy: bool = True
    live_max_runtime_cycle_age_seconds: int = 180
    live_kill_switch_path: Path = AUTO_BOT_KILL_SWITCH_PATH
    live_loss_streak_stop_enabled: bool = True
    live_max_consecutive_real_losses: int = 5
    live_loss_streak_report_path: Path = MICRO_LIVE_REPLAY_JSON
    live_autopsy_no_go_enabled: bool = True
    live_autopsy_report_path: Path = MICRO_LIVE_REPLAY_JSON
    live_only_thermal_core_post_peak_no: bool = False
    live_upper_no_corridor_guard_enabled: bool = True
    live_upper_no_confirm: str = ""
    live_upper_no_corridor_report_path: Path = UPPER_NO_MICRO_LIVE_CORRIDOR_JSON
    live_pool_guard_enabled: bool = False
    live_pool_report_path: Path = LIVE_POOL_BUILDER_JSON
    source_thermal_movement_audit_path: Path = SOURCE_THERMAL_MOVEMENT_AUDIT_JSON
    settlement_source_audit_path: Path = SETTLEMENT_SOURCE_AUDIT_JSON
    notify_telegram_enabled: bool = True
    live_blocked_notification_ttl_minutes: int = 30


LiveExecutor = Callable[[Mapping[str, Any], AutoBotConfig], Mapping[str, Any]]
TelegramNotifier = Callable[[str], Mapping[str, Any]]
OrderStatusFetcher = Callable[[str], Mapping[str, Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_datetime_utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def current_market_local_date(icao: Any, *, now: Optional[datetime] = None) -> Optional[str]:
    code = str(icao or "").strip().upper()
    if not code:
        return None
    current = now or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(code, now_utc=current).date().isoformat()
    except Exception:
        return None


def market_date_blockers(order: Mapping[str, Any], *, now: Optional[datetime] = None) -> List[str]:
    """Fail closed when a candidate is not for the station's current local day."""
    icao = str(order.get("icao") or "").strip().upper()
    local_date = str(order.get("local_date") or "").strip()
    if not icao:
        return ["missing_icao"]
    if not local_date:
        return ["missing_local_date"]

    current_local_date = current_market_local_date(icao, now=now)
    if current_local_date is None:
        return [f"unknown_market_timezone:{icao}"]

    try:
        candidate_date = datetime.strptime(local_date, "%Y-%m-%d").date()
        current_date = datetime.strptime(current_local_date, "%Y-%m-%d").date()
    except ValueError:
        return [f"invalid_local_date:{local_date}"]

    if candidate_date < current_date:
        return [f"expired_market:{local_date}<{current_local_date}"]
    if candidate_date > current_date:
        return [f"future_market:{local_date}>{current_local_date}"]
    return []


def bool_env(value: Any, *, default: bool = False) -> bool:
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default


def float_env(value: Any, *, default: float, allow_zero: bool = False) -> float:
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if parsed > 0:
        return parsed
    if allow_zero and parsed == 0:
        return 0.0
    return default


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
        max_stake_usd=float_env(source.get("POLYMETEO_AUTO_BOT_MAX_STAKE_USD"), default=2.0),
        max_orders_per_run=int_env(source.get("POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN"), default=3),
        allowed_sides=sides_env(source.get("POLYMETEO_AUTO_BOT_ALLOWED_SIDES"), default=("NO",)),
        live_trading_enabled=bool_env(source.get("POLYMETEO_LIVE_TRADING_ENABLED"), default=False),
        live_confirm=str(source.get("POLYMETEO_LIVE_TRADING_CONFIRM") or ""),
        live_max_stake_usd=float_env(source.get("POLYMETEO_LIVE_MAX_STAKE_USD"), default=2.0),
        live_base_stake_usd=float_env(source.get("POLYMETEO_LIVE_BASE_STAKE_USD"), default=1.0),
        live_strong_stake_usd=float_env(source.get("POLYMETEO_LIVE_STRONG_STAKE_USD"), default=2.0),
        live_min_order_size_shares=max(
            5.0,
            float_env(
                source.get("POLYMETEO_LIVE_MIN_ORDER_SIZE_SHARES")
                or source.get("POLYMETEO_LIVE_MIN_SIZE"),
                default=5.0,
            ),
        ),
        live_strong_edge_pct=float_env(source.get("POLYMETEO_LIVE_STRONG_EDGE_PCT"), default=25.0),
        live_strong_priority_score=float_env(
            source.get("POLYMETEO_LIVE_STRONG_PRIORITY_SCORE"),
            default=35.0,
        ),
        live_daily_budget_usd=float_env(source.get("POLYMETEO_LIVE_DAILY_BUDGET_USD"), default=10.0),
        live_total_budget_usd=float_env(
            source.get("POLYMETEO_LIVE_TOTAL_BUDGET_USD"),
            default=0.0,
            allow_zero=True,
        ),
        live_max_orders_per_day=int_env(source.get("POLYMETEO_LIVE_MAX_ORDERS_PER_DAY"), default=8),
        live_max_signal_age_minutes=int_env(source.get("POLYMETEO_LIVE_MAX_SIGNAL_AGE_MINUTES"), default=30),
        live_min_abs_edge_pct=float_env(source.get("POLYMETEO_LIVE_MIN_ABS_EDGE_PCT"), default=15.0),
        live_require_high_priority=bool_env(source.get("POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY"), default=True),
        live_allow_strong_medium_priority=bool_env(
            source.get("POLYMETEO_LIVE_ALLOW_STRONG_MEDIUM_PRIORITY"),
            default=True,
        ),
        live_allow_low_trust=bool_env(source.get("POLYMETEO_LIVE_ALLOW_LOW_TRUST"), default=False),
        live_allow_memory_trust_override=bool_env(
            source.get("POLYMETEO_LIVE_ALLOW_MEMORY_TRUST_OVERRIDE"),
            default=True,
        ),
        live_allow_research_micro_probe=bool_env(
            source.get("POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE"),
            default=False,
        ),
        live_research_probe_min_edge_pct=float_env(
            source.get("POLYMETEO_LIVE_RESEARCH_PROBE_MIN_EDGE_PCT"),
            default=40.0,
        ),
        live_research_probe_max_price=float_env(
            source.get("POLYMETEO_LIVE_RESEARCH_PROBE_MAX_PRICE"),
            default=0.55,
        ),
        live_require_runtime_healthy=bool_env(source.get("POLYMETEO_LIVE_REQUIRE_RUNTIME_HEALTHY"), default=True),
        live_max_runtime_cycle_age_seconds=int_env(
            source.get("POLYMETEO_LIVE_MAX_RUNTIME_CYCLE_AGE_SECONDS"),
            default=180,
        ),
        live_kill_switch_path=Path(
            source.get("POLYMETEO_AUTO_BOT_KILL_SWITCH_PATH") or AUTO_BOT_KILL_SWITCH_PATH
        ),
        live_loss_streak_stop_enabled=bool_env(
            source.get("POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED"),
            default=True,
        ),
        live_max_consecutive_real_losses=int_env(
            source.get("POLYMETEO_LIVE_MAX_CONSECUTIVE_REAL_LOSSES"),
            default=5,
        ),
        live_loss_streak_report_path=Path(
            source.get("POLYMETEO_LIVE_LOSS_STREAK_REPORT_PATH") or MICRO_LIVE_REPLAY_JSON
        ),
        live_autopsy_no_go_enabled=bool_env(
            source.get("POLYMETEO_LIVE_AUTOPSY_NO_GO_ENABLED"),
            default=True,
        ),
        live_autopsy_report_path=Path(
            source.get("POLYMETEO_LIVE_AUTOPSY_REPORT_PATH")
            or source.get("POLYMETEO_LIVE_LOSS_STREAK_REPORT_PATH")
            or MICRO_LIVE_REPLAY_JSON
        ),
        live_only_thermal_core_post_peak_no=bool_env(
            source.get("POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO"),
            default=False,
        ),
        live_upper_no_corridor_guard_enabled=bool_env(
            source.get("POLYMETEO_LIVE_UPPER_NO_CORRIDOR_GUARD_ENABLED"),
            default=True,
        ),
        live_upper_no_confirm=str(source.get("POLYMETEO_LIVE_UPPER_NO_CONFIRM") or ""),
        live_upper_no_corridor_report_path=Path(
            source.get("POLYMETEO_LIVE_UPPER_NO_CORRIDOR_REPORT_PATH")
            or UPPER_NO_MICRO_LIVE_CORRIDOR_JSON
        ),
        live_pool_guard_enabled=bool_env(source.get("POLYMETEO_LIVE_POOL_GUARD_ENABLED"), default=True),
        live_pool_report_path=Path(source.get("POLYMETEO_LIVE_POOL_REPORT_PATH") or LIVE_POOL_BUILDER_JSON),
        source_thermal_movement_audit_path=Path(
            source.get("POLYMETEO_SOURCE_THERMAL_MOVEMENT_AUDIT_PATH")
            or SOURCE_THERMAL_MOVEMENT_AUDIT_JSON
        ),
        notify_telegram_enabled=(
            project_alerts_enabled()
            and bool_env(source.get("POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM"), default=True)
        ),
        live_blocked_notification_ttl_minutes=int_env(
            source.get("POLYMETEO_AUTO_BOT_BLOCKED_TG_TTL_MINUTES"),
            default=30,
        ),
    )


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def live_blocked_notification_state_path(ledger_jsonl: Path) -> Path:
    return ledger_jsonl.with_name(f"{ledger_jsonl.stem}_telegram_dedupe.json")


def load_live_blocked_notification_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"blocked_signatures": {}}
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {"blocked_signatures": {}}
    signatures = payload.get("blocked_signatures")
    if not isinstance(signatures, Mapping):
        signatures = {}
    return {"blocked_signatures": dict(signatures)}


def save_live_blocked_notification_state(path: Path, state: Mapping[str, Any]) -> None:
    write_json(path, dict(state))


def live_blocked_notification_signature(row: Mapping[str, Any]) -> str:
    execution = nested_mapping(row, "execution")
    block_reason = first_text(row.get("block_reason"), execution.get("block_reason"))
    normalized_blockers = [
        part.strip()
        for part in block_reason.replace("\n", ";").split(";")
        if part.strip()
    ][:8]
    payload = {
        "icao": str(row.get("icao") or "").upper(),
        "local_date": str(row.get("local_date") or ""),
        "side": str(row.get("side") or "").upper(),
        "bucket_c": str(row.get("bucket_c") or ""),
        "label": str(row.get("label") or row.get("strategy") or ""),
        "blockers": normalized_blockers,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    return f"live_blocked:{payload['icao']}:{payload['local_date']}:{payload['side']}:{payload['bucket_c']}:{digest}"


def should_send_blocked_live_notification(
    row: Mapping[str, Any],
    *,
    state: Mapping[str, Any],
    ttl_minutes: int,
    now: Optional[datetime] = None,
) -> tuple[bool, str, Optional[str]]:
    signature = live_blocked_notification_signature(row)
    ttl = timedelta(minutes=max(1, int(ttl_minutes or 1)))
    current = now or datetime.now(timezone.utc)
    signatures = state.get("blocked_signatures") if isinstance(state, Mapping) else {}
    previous_value = signatures.get(signature) if isinstance(signatures, Mapping) else None
    previous_dt = parse_datetime_utc(previous_value)
    if previous_dt is not None and current - previous_dt < ttl:
        return False, signature, previous_dt.isoformat()
    return True, signature, previous_dt.isoformat() if previous_dt else None


def mark_blocked_live_notification_sent(
    state: Dict[str, Any],
    signature: str,
    *,
    now: Optional[datetime] = None,
) -> None:
    current = now or datetime.now(timezone.utc)
    signatures = state.setdefault("blocked_signatures", {})
    if isinstance(signatures, dict):
        signatures[signature] = current.replace(microsecond=0).isoformat()


def _safe_float(value: Any, *, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _safe_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "on"}


def _rows_by_icao(payload: Any) -> Dict[str, Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    output: Dict[str, Mapping[str, Any]] = {}
    if not isinstance(rows, list):
        return output
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            output[icao] = row
    return output


def active_live_pool_icaos(live_pool_path: Path) -> set[str]:
    payload = read_json(live_pool_path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    if not isinstance(rows, list):
        return set()
    return {
        str(row.get("icao") or "").strip().upper()
        for row in rows
        if isinstance(row, Mapping) and row.get("icao")
    }


def filter_rows_to_active_live_pool(
    candidate_rows: Sequence[Mapping[str, Any]],
    config: AutoBotConfig,
) -> tuple[list[Mapping[str, Any]], int]:
    if not config.live_pool_guard_enabled:
        return list(candidate_rows), 0
    active_icaos = active_live_pool_icaos(config.live_pool_report_path)
    if not active_icaos:
        return list(candidate_rows), 0
    filtered = [row for row in candidate_rows if str(row.get("icao") or "").strip().upper() in active_icaos]
    return filtered, len(candidate_rows) - len(filtered)


def source_truth_live_blockers(
    order: Mapping[str, Any],
    *,
    source_thermal_json: Path = SOURCE_THERMAL_MOVEMENT_AUDIT_JSON,
) -> List[str]:
    """Block stale non-corridor live candidates after source truth has moved on."""
    if str(order.get("source") or "").strip() == "thermal_core_live_corridor" or is_thermal_core_post_peak_upper_no(order):
        return []
    side = str(order.get("side") or "").strip().upper()
    if side not in {"YES", "NO"}:
        return []
    icao = str(order.get("icao") or "").strip().upper()
    if not icao:
        return []

    row = _rows_by_icao(read_json(source_thermal_json, {})).get(icao, {})
    if not row:
        return []
    order_date = str(order.get("local_date") or "").strip()
    audit_date = str(row.get("local_date") or "").strip()
    if order_date and audit_date and order_date != audit_date:
        return []

    opportunity_class = str(row.get("opportunity_class") or "").strip()
    next_action = str(row.get("next_action") or "").strip()
    if (
        opportunity_class in LATE_REPRICING_OPPORTUNITY_CLASSES
        or next_action in LATE_REPRICING_NEXT_ACTIONS
    ):
        actual_bucket = row.get("actual_bucket")
        bucket = order.get("bucket_c")
        return [
            "source_truth_late_repricing_non_corridor:"
            f"{icao}:actual={actual_bucket}:candidate={bucket}"
        ]

    return []


def settlement_source_live_blockers(
    order: Mapping[str, Any],
    *,
    settlement_source_json: Path = SETTLEMENT_SOURCE_AUDIT_JSON,
) -> List[str]:
    """Block live if Polymarket rules disagree with configured station/source."""
    icao = str(order.get("icao") or "").strip().upper()
    local_date = str(order.get("local_date") or "").strip()
    if not icao or not local_date:
        return []
    payload = read_json(settlement_source_json, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    if not isinstance(rows, list):
        return []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("icao") or "").strip().upper() != icao:
            continue
        if str(row.get("local_date") or "").strip() != local_date:
            continue
        return settlement_source_audit_blockers(row)
    return []


def _branch_for_live_trade(order: Mapping[str, Any]) -> Optional[str]:
    side = str(order.get("side") or "").strip().upper()
    rule = str(order.get("rule_match") or "").strip().lower()
    action = str(order.get("operator_action") or "").strip().lower()
    strategy = str(order.get("strategy_code") or "").strip().lower()
    reason = str(order.get("reason") or "").strip().lower()
    source = str(order.get("source") or "").strip().lower()
    text = " ".join(part for part in (rule, action, strategy, reason) if part)

    if is_thermal_core_post_peak_upper_no(order):
        return "no_tail_overpriced"
    if side == "NO" and (
        strategy == "no_all_city_probe"
        or source == "all_city_no_probe_scanner"
        or "all-city controlled no probe" in text
    ):
        return "controlled_all_city_no"
    if rule == "dry_run_micro_probe" or "micro-probe" in text or "micro_probe" in text:
        return "research_micro_probe"
    if side == "YES":
        if "touched" in text or "yes_hot" in text or "yes_ladder" in text:
            return "yes_touched_bucket"
        if "next" in text or "breakout" in text or strategy == "yes_lr":
            return "yes_next_bucket_breakout"
        return "yes_unproven"
    if side != "NO":
        return None
    if (
        rule in {"city_avoid_memory", "anti_bad_yes_city_memory"}
        or "city memory" in text
        or "avoid bad yes" in text
        or "avoid_yes" in text
    ):
        return "avoid_bad_yes"
    if "upper_neighbor" in text or "upper-neighbor" in text or "tail" in text:
        return "no_tail_overpriced"
    if "no review" in text or _safe_float(order.get("edge_pct")) < 0:
        return "no_tail_overpriced"
    return None


def is_thermal_core_post_peak_upper_no(order: Mapping[str, Any]) -> bool:
    source = str(order.get("source") or "").strip()
    corridor_pass = (
        source == "thermal_core_live_corridor"
        and str(order.get("thermal_core_corridor_decision") or "") == "pass_live_corridor"
    )
    review_pass = (
        source == "thermal_core_live_review"
        and str(order.get("thermal_core_trade_permission") or "") == "supports_live_no"
    )
    return (
        str(order.get("side") or "").strip().upper() == "NO"
        and str(order.get("thermal_core_label") or "") == "post_peak_upper_NO"
        and (corridor_pass or review_pass)
    )


def is_thermal_core_upper_no_order(order: Mapping[str, Any]) -> bool:
    return (
        str(order.get("side") or "").strip().upper() == "NO"
        and str(order.get("thermal_core_label") or "") in UPPER_NO_LIVE_LABELS
    )


def upper_no_micro_live_corridor_blockers(order: Mapping[str, Any], config: AutoBotConfig) -> List[str]:
    if not config.live_upper_no_corridor_guard_enabled or not is_thermal_core_upper_no_order(order):
        return []

    blockers: List[str] = []
    if config.live_upper_no_confirm != UPPER_NO_LIVE_CONFIRM_PHRASE:
        blockers.append("upper_no_real_money_confirm_missing")

    report_path = config.live_upper_no_corridor_report_path
    payload = read_json(report_path, {})
    if not isinstance(payload, Mapping) or not payload:
        blockers.append(f"upper_no_micro_live_corridor_missing_or_invalid:{report_path}")
        return blockers

    if bool(payload.get("real_polymarket_order_sent")):
        blockers.append("upper_no_micro_live_corridor_reports_real_order_sent")
    if bool(payload.get("live_flags_changed")):
        blockers.append("upper_no_micro_live_corridor_reports_live_flags_changed")
    if payload.get("real_money_enabled") is not True:
        blockers.append("upper_no_micro_live_real_money_disabled")
    status = str(payload.get("status") or "").strip()
    if status != "ready_live":
        blockers.append(f"upper_no_micro_live_corridor_not_ready_live:{status or 'missing'}")

    policy = payload.get("policy") if isinstance(payload.get("policy"), Mapping) else {}
    if str(policy.get("allowed_side") or "").upper() != "NO":
        blockers.append("upper_no_micro_live_policy_side_not_no")
    allowed_labels = set(policy.get("allowed_labels") or [])
    label = str(order.get("thermal_core_label") or "")
    if label not in allowed_labels:
        blockers.append(f"upper_no_micro_live_label_not_allowed:{label or 'missing'}")
    max_price = _safe_float(policy.get("entry_no_price_max"), default=None)
    gold_max_price = _safe_float(policy.get("gold_tier_entry_no_price_max"), default=max_price)
    price = live_entry_price(order)
    if gold_max_price is not None and price > gold_max_price:
        blockers.append(f"upper_no_micro_live_price_above_cap:{price:.3f}>{gold_max_price:.3f}")
    elif max_price is not None and price > max_price and gold_max_price is None:
        blockers.append(f"upper_no_micro_live_price_above_cap:{price:.3f}>{max_price:.3f}")

    allowed_match = matching_upper_no_corridor_row(order, payload.get("allowed_rows") or [])
    if not allowed_match:
        blockers.append("upper_no_micro_live_order_not_in_allowed_rows")
    elif str(allowed_match.get("entry_tier") or "") == "gold_tier":
        max_gold_day = int(_safe_float(policy.get("gold_tier_max_trades_per_day"), default=1) or 1)
        if live_orders_today_for_tier(config, "gold_tier") >= max_gold_day:
            blockers.append(f"upper_no_micro_live_gold_tier_daily_limit:{max_gold_day}")
    return blockers


def live_candidate_pre_auto_bot_blocker(
    order: Mapping[str, Any],
    config: AutoBotConfig,
) -> Optional[str]:
    if config.mode != "live":
        return None
    if config.live_only_thermal_core_post_peak_no and not is_thermal_core_post_peak_upper_no(order):
        return THERMAL_CORE_POST_PEAK_ONLY_BLOCKER
    if is_thermal_core_upper_no_order(order):
        blockers = upper_no_micro_live_corridor_blockers(order, config)
        if blockers:
            return f"{WATCH_ONLY_BEFORE_AUTO_BOT_PREFIX}:" + ";".join(blockers)
    return None


def matching_upper_no_corridor_row(order: Mapping[str, Any], rows: Any) -> Optional[Mapping[str, Any]]:
    if not isinstance(rows, list):
        return None
    order_icao = str(order.get("icao") or "").upper()
    order_label = str(order.get("thermal_core_label") or "")
    order_side = str(order.get("side") or "").upper()
    order_date = str(order.get("local_date") or "")
    order_bucket = _safe_float(order.get("bucket_c"), default=None)
    order_price = live_entry_price(order)
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("icao") or "").upper() != order_icao:
            continue
        if str(row.get("label") or row.get("thermal_core_label") or "") != order_label:
            continue
        if str(row.get("side") or "").upper() != order_side:
            continue
        row_date = str(row.get("local_date") or "")
        if row_date and order_date and row_date != order_date:
            continue
        row_bucket = _safe_float(row.get("bucket_c"), default=None)
        if row_bucket is not None and order_bucket is not None and abs(row_bucket - order_bucket) > 1e-9:
            continue
        row_price = _safe_float(row.get("candidate_no_price") or row.get("candidate_side_price") or row.get("price"), default=None)
        if row_price is not None and abs(row_price - order_price) > 1e-6:
            continue
        return row
    return None


def live_orders_today_for_tier(config: AutoBotConfig, tier: str) -> int:
    today = current_market_local_date("UUWW") or datetime.now(timezone.utc).date().isoformat()
    count = 0
    for row in read_jsonl_rows(config.order_ledger_path):
        if not bool(row.get("real_polymarket_order_sent")):
            continue
        row_tier = str(row.get("entry_tier") or row.get("upper_no_entry_tier") or "")
        if not row_tier and tier == "gold_tier" and is_thermal_core_upper_no_order(row):
            row_price = live_entry_price(row)
            if 0.18 < row_price <= 0.25:
                row_tier = "gold_tier"
        if row_tier != tier:
            continue
        row_day = str(row.get("local_date") or row.get("date") or "")
        if row_day == today:
            count += 1
    return count


def matching_live_pool_row(order: Mapping[str, Any], rows: Any) -> Optional[Mapping[str, Any]]:
    if not isinstance(rows, list):
        return None
    order_icao = str(order.get("icao") or "").upper()
    order_strategy = str(order.get("thermal_core_label") or order.get("strategy") or "")
    order_side = str(order.get("side") or "").upper()
    order_date = str(order.get("local_date") or "")
    order_bucket = _safe_float(order.get("bucket_c"), default=None)
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("icao") or "").upper() != order_icao:
            continue
        if str(row.get("strategy") or row.get("thermal_core_label") or "") != order_strategy:
            continue
        if str(row.get("side") or "").upper() != order_side:
            continue
        row_date = str(row.get("local_date") or "")
        if row_date and order_date and row_date != order_date:
            continue
        row_bucket = _safe_float(row.get("bucket"), default=None)
        if row_bucket is not None and order_bucket is not None and abs(row_bucket - order_bucket) > 1e-9:
            continue
        return row
    return None


def live_pool_blockers(order: Mapping[str, Any], config: AutoBotConfig) -> List[str]:
    """Require the explicit city+strategy live pool for real-money execution."""
    if not config.live_pool_guard_enabled:
        return []

    payload = read_json(config.live_pool_report_path, {})
    if not isinstance(payload, Mapping) or not payload:
        return [f"live_pool_missing_or_invalid:{config.live_pool_report_path}"]
    if bool(payload.get("real_polymarket_order_sent")):
        return ["live_pool_reports_real_order_sent"]
    if bool(payload.get("live_flags_changed")):
        return ["live_pool_reports_live_flags_changed"]
    row = matching_live_pool_row(order, payload.get("rows") or [])
    if not row:
        return ["live_pool_order_not_allowed"]
    permission = str(row.get("permission") or "")
    if permission not in {"auto_live_allowed", "gold_tier_allowed"}:
        return [f"live_pool_permission_not_live:{permission or 'missing'}"]
    tier = str(row.get("live_tier") or "none")
    price = live_entry_price(order)
    policy = payload.get("policy") if isinstance(payload.get("policy"), Mapping) else {}
    base_cap = _safe_float(policy.get("base_live_cap"), default=0.18)
    gold_cap = _safe_float(policy.get("gold_live_cap"), default=0.25)
    if tier == "base" and base_cap is not None and price > base_cap:
        return [f"live_pool_base_price_above_cap:{price:.3f}>{base_cap:.3f}"]
    if tier == "gold" and gold_cap is not None and price > gold_cap:
        return [f"live_pool_gold_price_above_cap:{price:.3f}>{gold_cap:.3f}"]
    return []


def enrich_upper_no_order_from_corridor(order: Mapping[str, Any], config: AutoBotConfig) -> Dict[str, Any]:
    enriched = dict(order)
    if not config.live_upper_no_corridor_guard_enabled or not is_thermal_core_upper_no_order(order):
        return enriched
    payload = read_json(config.live_upper_no_corridor_report_path, {})
    if not isinstance(payload, Mapping):
        return enriched
    allowed_match = matching_upper_no_corridor_row(order, payload.get("allowed_rows") or [])
    if not allowed_match:
        return enriched
    for source_key, target_key in (
        ("model_spread_c", "model_spread_c"),
        ("fresh_age_min", "thermal_core_actual_temp_age_min"),
        ("expected_remaining_gain_c", "thermal_core_expected_remaining_gain_c"),
        ("entry_tier", "entry_tier"),
        ("quote_review_eligible", "thermal_core_review_eligible"),
        ("quote_review_reason", "thermal_core_review_reason"),
        ("topology_status", "topology_status"),
        ("token_bridge_status", "token_bridge_status"),
    ):
        value = allowed_match.get(source_key)
        if value not in (None, "", "—") and enriched.get(target_key) in (None, "", "—"):
            enriched[target_key] = value
    if allowed_match.get("no_token_id") and not enriched.get("no_token_id"):
        enriched["no_token_id"] = allowed_match.get("no_token_id")
    return enriched


def model_spread_from_order(order: Mapping[str, Any]) -> Optional[float]:
    for key in (
        "model_spread_c",
        "thermal_core_model_spread_c",
        "ensemble_model_spread_c",
        "consensus_spread",
    ):
        value = _safe_float(order.get(key), default=None)
        if value is not None:
            return value
    return None


def model_spread_gate(order: Mapping[str, Any]) -> tuple[List[str], List[str]]:
    """Require ensemble agreement for any final live thermal-core candidate."""
    if not is_thermal_core_post_peak_upper_no(order):
        return [], []
    spread = model_spread_from_order(order)
    if spread is None:
        return ["model_spread_unavailable_for_live"], []
    if spread > GOOD_TRADE_MAX_LIVE_MODEL_SPREAD_C:
        return [f"model_spread_too_wide:{spread:.2f}c>{GOOD_TRADE_MAX_LIVE_MODEL_SPREAD_C:.2f}c"], []
    if spread >= GOOD_TRADE_WARN_MODEL_SPREAD_C:
        return [], [f"model_spread_wide_warning:{spread:.2f}c"]
    return [], []


def _branch_stats_from_scoreboard(scoreboard_json: Path) -> Dict[str, Mapping[str, Any]]:
    payload = read_json(scoreboard_json, {})
    summary = payload.get("summary") if isinstance(payload, Mapping) else {}
    by_branch = summary.get("by_branch") if isinstance(summary, Mapping) else {}
    return by_branch if isinstance(by_branch, dict) else {}


def _branch_city_stats(branch: Mapping[str, Any], icao: str) -> Optional[Mapping[str, Any]]:
    cities = branch.get("top_cities") if isinstance(branch, Mapping) else []
    if not isinstance(cities, list):
        return None
    for row in cities:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("icao") or "").strip().upper() == icao:
            return row
    return None


def good_trade_detector(
    order: Mapping[str, Any],
    *,
    scoreboard_json: Path = STRATEGY_SCOREBOARD_JSON,
    maturity_json: Path = CITY_MATURITY_JSON,
    trust_radar_json: Path = CITY_TRUST_RADAR_JSON,
    allow_research_micro_probe: bool = False,
    research_probe_min_edge_pct: float = 40.0,
    research_probe_max_price: float = 0.55,
) -> Dict[str, Any]:
    """Explain whether a live candidate belongs to a historically tradable class.

    This is an evidence gate, not another weather forecast. It asks: do we know
    this signal family, has that family worked in closed replay, and is the city
    evidence obviously hostile? Unknown or research-only classes stay shadow.
    """
    icao = str(order.get("icao") or "").strip().upper()
    side = str(order.get("side") or "").strip().upper()
    edge = abs(_safe_float(order.get("edge_pct")))
    price = live_entry_price(order)
    confidence = str(order.get("confidence") or "").strip().lower()
    trust_level = str(order.get("trust_level") or "").strip().lower()
    branch_name = _branch_for_live_trade(order)
    blockers: List[str] = []
    warnings: List[str] = []
    branch_payload: Mapping[str, Any] = {}
    city_branch_payload: Optional[Mapping[str, Any]] = None
    blockers.extend(thermal_core_live_blockers(order))
    spread_blockers, spread_warnings = model_spread_gate(order)
    blockers.extend(spread_blockers)
    warnings.extend(spread_warnings)

    if branch_name is None:
        blockers.append("unknown_signal_family")
    elif branch_name == "research_micro_probe":
        if not allow_research_micro_probe:
            blockers.append("research_micro_probe")
        else:
            if side != "NO":
                blockers.append("research_probe_side_not_no")
            if edge < research_probe_min_edge_pct:
                blockers.append(f"research_probe_edge_too_small:{edge:.2f}pp")
            if price <= 0.0 or price > research_probe_max_price:
                blockers.append(f"research_probe_price_too_high:{price:.3f}>{research_probe_max_price:.3f}")
            if confidence not in {"medium", "high"}:
                blockers.append(f"research_probe_confidence_too_low:{confidence or 'missing'}")
            if trust_level not in {"medium", "high"}:
                blockers.append(f"research_probe_trust_too_low:{trust_level or 'missing'}")
    elif branch_name == "controlled_all_city_no":
        blockers.append("controlled_all_city_shadow_until_closed_edge_review")
        max_price = min(GOOD_TRADE_CONTROLLED_ALL_CITY_MAX_PRICE, max(research_probe_max_price, 0.0))
        min_edge = max(GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_EDGE, research_probe_min_edge_pct)
        if side != "NO":
            blockers.append("controlled_all_city_side_not_no")
        if edge < min_edge:
            blockers.append(f"controlled_all_city_edge_too_small:{edge:.2f}pp<{min_edge:.2f}pp")
        if price < GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_PRICE:
            blockers.append(
                "controlled_all_city_price_below_tick:"
                f"{price:.3f}<{GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_PRICE:.3f}"
            )
        elif price > max_price:
            blockers.append(f"controlled_all_city_price_too_high:{price:.3f}>{max_price:.3f}")
        if confidence not in {"medium", "high"}:
            blockers.append(f"controlled_all_city_confidence_too_low:{confidence or 'missing'}")
        if trust_level not in {"medium", "high"}:
            blockers.append(f"controlled_all_city_trust_too_low:{trust_level or 'missing'}")
        if not _safe_bool(order.get("scanner_live_eligible")):
            blockers.append("controlled_all_city_scanner_not_live_eligible")
    elif branch_name == "avoid_bad_yes":
        blockers.append("avoid_bad_yes_filter_only")
    elif branch_name not in GOOD_TRADE_LIVE_BRANCHES:
        blockers.append(f"unproven_live_branch:{branch_name}")

    branch_stats = _branch_stats_from_scoreboard(scoreboard_json)
    if branch_name and branch_name in branch_stats:
        branch_payload = branch_stats[branch_name]
        closed = int(branch_payload.get("closed") or 0)
        win_rate = _safe_float(branch_payload.get("win_rate"))
        avg_pnl = _safe_float(branch_payload.get("avg_sanity_pnl_per_closed"))
        verdict = str(branch_payload.get("verdict") or "")
        if branch_name in GOOD_TRADE_LIVE_BRANCHES:
            if closed < GOOD_TRADE_MIN_BRANCH_CLOSED:
                blockers.append(f"branch_sample_too_small:{branch_name}:{closed}")
            if win_rate < GOOD_TRADE_MIN_BRANCH_WIN_RATE:
                blockers.append(f"branch_win_rate_too_low:{branch_name}:{win_rate:.3f}")
            if avg_pnl <= 0:
                blockers.append(f"branch_avg_pnl_not_positive:{branch_name}:{avg_pnl:.2f}")
            if verdict and verdict != "promising_shadow":
                blockers.append(f"branch_verdict_not_promising:{branch_name}:{verdict}")
        city_branch_payload = _branch_city_stats(branch_payload, icao)
        if city_branch_payload:
            city_closed = int(city_branch_payload.get("closed") or 0)
            city_win_rate = _safe_float(city_branch_payload.get("win_rate"))
            city_pnl = _safe_float(city_branch_payload.get("sanity_pnl_per_100_total"))
            if city_closed >= GOOD_TRADE_MIN_CITY_CLOSED_FOR_BLOCK and (
                city_win_rate < GOOD_TRADE_MIN_CITY_WIN_RATE or city_pnl <= 0
            ):
                blockers.append(
                    "city_branch_evidence_bad:"
                    f"{icao}:{branch_name}:{city_closed}closed:{city_win_rate:.3f}wr:{city_pnl:.2f}pnl"
                )
        elif icao:
            warnings.append(f"city_branch_sample_missing:{icao}:{branch_name}")
    elif branch_name in GOOD_TRADE_LIVE_BRANCHES:
        warnings.append(f"scoreboard_missing_branch:{branch_name};fallback_rule_evidence")

    maturity = _rows_by_icao(read_json(maturity_json, {})).get(icao, {}) if icao else {}
    readiness = str(maturity.get("trade_readiness") or "")
    if readiness and readiness != "live_micro_allowed_by_current_guardrails":
        warnings.append(f"maturity_not_live_base:{readiness}")

    trust = _rows_by_icao(read_json(trust_radar_json, {})).get(icao, {}) if icao else {}
    no_wins = int(trust.get("no_wins") or 0) if trust else 0
    no_losses = int(trust.get("no_losses") or 0) if trust else 0
    no_candidates = int(trust.get("no_candidates") or 0) if trust else 0
    no_closed = no_wins + no_losses
    if side == "NO" and no_closed >= GOOD_TRADE_MIN_CITY_CLOSED_FOR_BLOCK and no_wins <= no_losses:
        blockers.append(f"city_no_record_not_positive:{icao}:{no_wins}w:{no_losses}l")
    elif side == "NO" and no_candidates > 0:
        warnings.append(f"city_no_record:{icao}:{no_wins}w:{no_losses}l")

    status = "pass" if not blockers else "block"
    return {
        "status": status,
        "branch": branch_name,
        "operator_trade_class": (
            "NO_upper_neighbor_overpriced"
            if branch_name == "no_tail_overpriced"
            else "NO_upper_neighbor_overpriced"
            if branch_name == "controlled_all_city_no" and not blockers
            else "controlled_all_city_no_probe"
            if branch_name == "controlled_all_city_no"
            else "research_micro_probe_live_controlled"
            if branch_name == "research_micro_probe" and allow_research_micro_probe
            else "avoid_bad_yes_filter_only"
            if branch_name == "avoid_bad_yes"
            else branch_name
        ),
        "side": side,
        "icao": icao,
        "blockers": blockers,
        "warnings": warnings,
        "evidence": {
            "branch": {
                "closed": branch_payload.get("closed"),
                "win_rate": branch_payload.get("win_rate"),
                "avg_sanity_pnl_per_closed": branch_payload.get("avg_sanity_pnl_per_closed"),
                "verdict": branch_payload.get("verdict"),
            }
            if branch_payload
            else {},
            "city_branch": dict(city_branch_payload) if city_branch_payload else {},
            "maturity": {
                "trade_readiness": maturity.get("trade_readiness"),
                "maturity_stage": maturity.get("maturity_stage"),
                "base_status": maturity.get("base_status"),
            }
            if maturity
            else {},
            "city_trust": {
                "city_status": trust.get("city_status"),
                "trust_level": trust.get("trust_level"),
                "no_candidates": trust.get("no_candidates"),
                "no_wins": trust.get("no_wins"),
                "no_losses": trust.get("no_losses"),
                "saved_yes_losses": trust.get("saved_yes_losses"),
                "missed_yes_winners": trust.get("missed_yes_winners"),
            }
            if trust
            else {},
        },
    }


def good_trade_blockers(order: Mapping[str, Any], *, config: AutoBotConfig | None = None) -> List[str]:
    verdict = good_trade_detector(
        order,
        allow_research_micro_probe=bool(config and config.live_allow_research_micro_probe),
        research_probe_min_edge_pct=(
            config.live_research_probe_min_edge_pct if config else 40.0
        ),
        research_probe_max_price=(
            config.live_research_probe_max_price if config else 0.55
        ),
    )
    return [f"{GOOD_TRADE_FAILOVER_PREFIX}{item}" for item in verdict.get("blockers") or []]


def is_live_ledger_row(row: Mapping[str, Any]) -> bool:
    execution = row.get("execution") if isinstance(row.get("execution"), Mapping) else {}
    return bool(row.get("real_polymarket_order_sent") or execution.get("real_polymarket_order_sent"))


def live_seen_signal_keys(rows: Sequence[Mapping[str, Any]]) -> set[str]:
    """Return signal keys that already produced a real live Polymarket order."""
    keys: set[str] = set()
    for row in rows:
        if not is_live_ledger_row(row):
            continue
        key = row.get("auto_paper_signal_key")
        if key:
            keys.add(str(key))
    return keys


def live_budget_usage(rows: Sequence[Mapping[str, Any]], *, now: Optional[datetime] = None) -> Dict[str, Any]:
    current = now or datetime.now(timezone.utc)
    today = current.date()
    live_rows = [row for row in rows if is_live_ledger_row(row)]
    total_stake = 0.0
    today_stake = 0.0
    today_orders = 0
    for row in live_rows:
        stake = float(row.get("stake_usd") or 0.0)
        total_stake += max(0.0, stake)
        row_dt = parse_datetime_utc(row.get("ledger_timestamp_utc") or row.get("timestamp_utc"))
        if row_dt and row_dt.date() == today:
            today_stake += max(0.0, stake)
            today_orders += 1
    return {
        "today": str(today),
        "live_orders_total": len(live_rows),
        "live_orders_today": today_orders,
        "live_stake_total_usd": round(total_stake, 6),
        "live_stake_today_usd": round(today_stake, 6),
    }


def _outcome_from_text(value: Any) -> Optional[str]:
    text = str(value or "").strip().lower()
    if not text:
        return None
    if any(token in text for token in ("lose", "loss", "lost")):
        return "loss"
    if any(token in text for token in ("win", "won", "profit")):
        return "win"
    if any(token in text for token in ("neutral", "push", "flat", "break_even")):
        return "neutral"
    return None


def _outcome_from_pnl(row: Mapping[str, Any]) -> Optional[str]:
    for key in ("pnl_usd", "realized_pnl_usd", "profit_loss_usd", "pnl"):
        raw = row.get(key)
        if raw in (None, "", "—"):
            continue
        try:
            pnl = float(str(raw).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if pnl < 0:
            return "loss"
        if pnl > 0:
            return "win"
        return "neutral"
    return None


def real_trade_outcome(row: Mapping[str, Any]) -> Optional[str]:
    """Classify a closed real trade row as win/loss/neutral.

    Paper entries, technical rejects and still-open submitted orders are ignored.
    The function accepts both auto-bot ledger rows and micro-live replay rows.
    """
    status = str(row.get("execution_status") or row.get("status") or "").strip().lower()
    if status in {"paper_recorded", "live_blocked", "live_error", "rejected", "pending", "missing_closeout"}:
        return None
    if row.get("paper_execution") or row.get("no_auto_execution") and str(row.get("mode") or "") == "auto_bot_paper":
        return None

    # Auto-bot ledger rows must prove a real order was sent. Micro replay rows are
    # already operator/live entries and carry a closed micro_outcome.
    has_micro_closeout = str(row.get("micro_outcome") or "") in {"YES_win", "YES_lose", "NO_win", "NO_lose"}
    if not has_micro_closeout and not is_live_ledger_row(row):
        return None

    for key in (
        "micro_outcome",
        "no_outcome",
        "avoid_effect",
        "closeout_result",
        "settlement_outcome",
        "outcome",
        "result",
    ):
        outcome = _outcome_from_text(row.get(key))
        if outcome:
            return outcome
    return _outcome_from_pnl(row)


def consecutive_real_loss_streak(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Return trailing consecutive losses among closed real trades only."""
    closed: List[Mapping[str, Any]] = []
    outcomes: List[str] = []
    for row in rows:
        outcome = real_trade_outcome(row)
        if outcome is None:
            continue
        closed.append(row)
        outcomes.append(outcome)

    count = 0
    last_loss_rows: List[Mapping[str, Any]] = []
    for row, outcome in zip(reversed(closed), reversed(outcomes)):
        if outcome != "loss":
            break
        count += 1
        last_loss_rows.append(row)

    last_row = closed[-1] if closed else {}
    return {
        "count": count,
        "closed_real_trades": len(closed),
        "last_outcome": outcomes[-1] if outcomes else None,
        "source": "rows",
        "last_trade": {
            "timestamp_utc": last_row.get("timestamp_utc") or last_row.get("ledger_timestamp_utc"),
            "icao": last_row.get("icao"),
            "local_date": last_row.get("local_date"),
            "bucket_c": last_row.get("bucket_c"),
            "side": last_row.get("side"),
            "outcome": outcomes[-1] if outcomes else None,
            "pnl_usd": last_row.get("pnl_usd") or last_row.get("realized_pnl_usd"),
        },
        "loss_rows": [
            {
                "timestamp_utc": row.get("timestamp_utc") or row.get("ledger_timestamp_utc"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": row.get("side"),
                "pnl_usd": row.get("pnl_usd") or row.get("realized_pnl_usd"),
            }
            for row in reversed(last_loss_rows)
        ],
    }


def consecutive_real_loss_streak_from_report(path: Path) -> Dict[str, Any]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        summary = payload.get("summary") if isinstance(payload, Mapping) else {}
        rows = summary.get("recent_closed_entries") if isinstance(summary, Mapping) else []
    if not isinstance(rows, list):
        rows = []
    info = consecutive_real_loss_streak([row for row in rows if isinstance(row, Mapping)])
    info["source"] = str(path)
    return info


def live_loss_streak_guard_info(
    config: AutoBotConfig,
    ledger_rows: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    report_info = consecutive_real_loss_streak_from_report(config.live_loss_streak_report_path)
    if report_info.get("closed_real_trades"):
        info = report_info
    else:
        info = consecutive_real_loss_streak(ledger_rows)
        info["source"] = "auto_bot_ledger"
    info["enabled"] = config.live_loss_streak_stop_enabled
    info["limit"] = config.live_max_consecutive_real_losses
    info["tripped"] = bool(
        config.live_loss_streak_stop_enabled
        and config.live_max_consecutive_real_losses > 0
        and int(info.get("count") or 0) >= config.live_max_consecutive_real_losses
    )
    return info


def _parse_local_market_date(value: Any) -> Optional[date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def _autopsy_replay_rows(path: Path) -> List[Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, Mapping)]


def live_autopsy_no_go_blockers(order: Mapping[str, Any], config: AutoBotConfig) -> List[str]:
    """Turn post-trade autopsy lessons into narrow live loss brakes."""
    if not config.live_autopsy_no_go_enabled:
        return []

    blockers: List[str] = []
    branch_name = _branch_for_live_trade(order)
    side = str(order.get("side") or "").strip().upper()
    icao = str(order.get("icao") or "").strip().upper()
    local_date = _parse_local_market_date(order.get("local_date"))
    bucket = _safe_float(order.get("bucket_c"))
    price = live_entry_price(order)
    priority = str(order.get("priority") or "").strip().lower()
    trust = str(order.get("trust_level") or "").strip().lower()
    confidence = str(order.get("confidence") or "").strip().lower()
    city_status = str(order.get("city_status") or "").strip().lower()
    rule_beneficial_rate = order.get("rule_beneficial_rate")

    if branch_name == "research_micro_probe":
        blockers.append("autopsy_no_go:micro_probe_shadow_only")

    if side == "NO" and price >= 0.75:
        blockers.append("autopsy_no_go:very_expensive_no")
    elif side == "NO" and price >= 0.60 and (
        branch_name == "research_micro_probe"
        or priority != "high"
        or trust == "low"
        or confidence == "low"
    ):
        blockers.append("autopsy_no_go:expensive_no_needs_high_trust")

    if (
        branch_name != "controlled_all_city_no"
        and city_status in {"wait", "micro_probe", "shadow_collecting", "shadow_collecting_forward"}
    ):
        blockers.append(f"autopsy_no_go:city_status_{city_status}_not_live")

    if rule_beneficial_rate is not None and _safe_float(rule_beneficial_rate) <= 0.50:
        blockers.append("autopsy_no_go:weak_city_memory_rate")

    rows = _autopsy_replay_rows(config.live_autopsy_report_path)
    for row in rows:
        row_icao = str(row.get("icao") or "").strip().upper()
        row_side = str(row.get("side") or "").strip().upper()
        if row_icao != icao or row_side != side:
            continue
        outcome = str(row.get("micro_outcome") or "")
        row_date = _parse_local_market_date(row.get("local_date"))
        if outcome in {"NO_lose", "YES_lose"} and local_date and row_date:
            age_days = (local_date - row_date).days
            if 0 < age_days <= 2:
                blockers.append(f"autopsy_no_go:same_city_side_recent_loss_{age_days}d")
                break

    for row in rows:
        row_icao = str(row.get("icao") or "").strip().upper()
        row_side = str(row.get("side") or "").strip().upper()
        row_date = _parse_local_market_date(row.get("local_date"))
        row_bucket = _safe_float(row.get("bucket_c"))
        outcome = str(row.get("micro_outcome") or "")
        if (
            outcome == "missing_closeout"
            and row_icao == icao
            and row_side == side
            and row_date == local_date
            and abs(row_bucket - bucket) < 1e-9
        ):
            blockers.append("autopsy_no_go:missing_closeout_same_signal")
            break

    return sorted(set(blockers))


def write_loss_streak_kill_switch(
    config: AutoBotConfig,
    info: Mapping[str, Any],
    *,
    timestamp_utc: Optional[str] = None,
) -> None:
    config.live_kill_switch_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at_utc": timestamp_utc or now_utc(),
        "reason": "consecutive_real_live_losses",
        "loss_streak": dict(info),
    }
    config.live_kill_switch_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def side_allowed(row: Mapping[str, Any], config: AutoBotConfig) -> bool:
    return str(row.get("side") or "").upper() in set(config.allowed_sides)


def live_stake_tier(entry: Mapping[str, Any], config: AutoBotConfig) -> Dict[str, Any]:
    """Return a conservative $1/$2 stake tier for micro-live training."""
    priority = str(entry.get("priority") or "").strip().lower()
    confidence = str(entry.get("confidence") or "").strip().lower()
    trust = str(entry.get("trust_level") or "").strip().lower()
    try:
        edge = float(entry.get("edge_pct") or 0.0)
    except (TypeError, ValueError):
        edge = 0.0
    try:
        priority_score = float(entry.get("priority_score") or 0.0)
    except (TypeError, ValueError):
        priority_score = 0.0
    beneficial_rate = entry.get("rule_beneficial_rate")
    try:
        beneficial_rate_float = float(beneficial_rate)
    except (TypeError, ValueError):
        beneficial_rate_float = 0.0

    strong_reasons: List[str] = []
    if confidence in {"high", "very_high", "strong"}:
        strong_reasons.append(f"confidence:{confidence}")
    if abs(edge) >= config.live_strong_edge_pct:
        strong_reasons.append(f"edge:{edge:.2f}pp")
    if priority_score >= config.live_strong_priority_score:
        strong_reasons.append(f"priority_score:{priority_score:.2f}")
    if beneficial_rate_float >= 0.75:
        strong_reasons.append(f"rule_beneficial_rate:{beneficial_rate_float:.2f}")

    can_be_strong = priority == "high" and trust != "low" and bool(strong_reasons)
    if can_be_strong:
        tier = "strong"
        stake = min(config.live_strong_stake_usd, config.live_max_stake_usd)
        reason = ",".join(strong_reasons[:3])
    else:
        tier = "base"
        stake = min(config.live_base_stake_usd, config.live_max_stake_usd)
        reason = "base_micro_live"

    price = live_entry_price(entry)
    min_order_notional = live_min_order_notional_usd(price, config)
    if min_order_notional and min_order_notional <= config.live_max_stake_usd:
        bumped = max(stake, min_order_notional)
        if bumped > stake:
            stake = bumped
            tier = f"{tier}_min_size"
            reason = f"{reason},min_order_size:{config.live_min_order_size_shares:.0f}@{price:.3f}"

    return {
        "tier": tier,
        "stake_usd": min(stake, config.live_max_stake_usd),
        "reason": reason,
    }


def live_entry_price(entry: Mapping[str, Any]) -> float:
    side = str(entry.get("side") or "").strip().upper()
    keys = ("price", "no_price") if side == "NO" else ("price", "yes_price")
    for key in keys:
        raw = entry.get(key)
        try:
            price = float(raw)
        except (TypeError, ValueError):
            continue
        if 0.0 < price < 1.0:
            return price
    return 0.0


def live_min_order_notional_usd(price: float, config: AutoBotConfig) -> float:
    if not (0.0 < price < 1.0):
        return 0.0
    shares = max(0.0, float(config.live_min_order_size_shares or 0.0))
    if shares <= 0.0:
        return 0.0
    # The live executor submits CLOB limit prices on a cent tick. Size the stake
    # against the next cent so 0.505 cannot become a $2.53 order at a $0.51 tick.
    tick_price = math.ceil(price * 100.0 - 1e-9) / 100.0
    return math.ceil(tick_price * shares * 100.0) / 100.0


def cap_order(entry: Mapping[str, Any], config: AutoBotConfig) -> Dict[str, Any]:
    row = dict(entry)
    if config.mode == "live":
        stake_plan = live_stake_tier(row, config)
        stake = float(stake_plan["stake_usd"])
        row["stake_tier"] = stake_plan["tier"]
        row["stake_reason"] = stake_plan["reason"]
    else:
        stake = min(float(row.get("stake_usd") or config.max_stake_usd), config.max_stake_usd)
        row["stake_tier"] = "paper"
        row["stake_reason"] = "paper_default"
    row["stake_usd"] = round(stake, 4)
    row["auto_bot_mode"] = config.mode
    row["auto_bot_enabled"] = config.enabled
    row["auto_bot_allowed_sides"] = list(config.allowed_sides)
    return row


def live_order_blockers(
    order: Mapping[str, Any],
    *,
    config: AutoBotConfig,
    ledger_rows: Sequence[Mapping[str, Any]],
    shortlist_generated_at_utc: Any = None,
    now: Optional[datetime] = None,
    require_executor_ready: bool = True,
) -> List[str]:
    blockers: List[str] = []
    current = now or datetime.now(timezone.utc)

    if not config.live_trading_enabled:
        blockers.append("POLYMETEO_LIVE_TRADING_ENABLED is not true")
    if config.live_confirm != LIVE_CONFIRM_PHRASE:
        blockers.append("POLYMETEO_LIVE_TRADING_CONFIRM is missing or invalid")
    if config.live_kill_switch_path.exists():
        blockers.append(f"kill_switch_exists:{config.live_kill_switch_path}")
    loss_streak = live_loss_streak_guard_info(config, ledger_rows)
    if loss_streak.get("tripped"):
        blockers.append(
            "consecutive_real_live_losses:"
            f"{loss_streak.get('count')}>={loss_streak.get('limit')}"
        )

    blockers.extend(runtime_health_blockers(config, order))
    if require_executor_ready:
        blockers.extend(live_executor_readiness_blockers())

    generated_at = parse_datetime_utc(shortlist_generated_at_utc)
    if generated_at is None:
        blockers.append("missing_shortlist_generated_at")
    else:
        age_minutes = (current - generated_at).total_seconds() / 60.0
        if age_minutes > config.live_max_signal_age_minutes:
            blockers.append(
                f"stale_signal:{age_minutes:.1f}m>{config.live_max_signal_age_minutes}m"
            )

    priority = str(order.get("priority") or "").strip().lower()
    priority_score = float(order.get("priority_score") or 0.0)
    confidence = str(order.get("confidence") or "").strip().lower()
    trust = str(order.get("trust_level") or "").strip().lower()
    rule_match = str(order.get("rule_match") or "").strip()
    operator_action = str(order.get("operator_action") or "").strip().lower()
    side = str(order.get("side") or "").strip().upper()
    edge = float(order.get("edge_pct") or 0.0)
    price = live_entry_price(order)
    branch_name = _branch_for_live_trade(order)

    if side not in set(config.allowed_sides):
        blockers.append(f"side_not_allowed:{side or 'missing'}")
    if config.live_only_thermal_core_post_peak_no and not is_thermal_core_post_peak_upper_no(order):
        blockers.append(THERMAL_CORE_POST_PEAK_ONLY_BLOCKER)
    blockers.extend(live_pool_blockers(order, config))
    blockers.extend(upper_no_micro_live_corridor_blockers(order, config))
    blockers.extend(
        source_truth_live_blockers(
            order,
            source_thermal_json=config.source_thermal_movement_audit_path,
        )
    )
    blockers.extend(
        settlement_source_live_blockers(
            order,
            settlement_source_json=config.settlement_source_audit_path,
        )
    )
    blockers.extend(market_date_blockers(order, now=current))
    is_research_probe = branch_name == "research_micro_probe"
    if not config.live_allow_research_micro_probe and is_research_probe:
        blockers.append("research_micro_probe_live_disabled")
    blockers.extend(live_autopsy_no_go_blockers(order, config))
    blockers.extend(good_trade_blockers(order, config=config))
    if confidence == "low":
        blockers.append("low_confidence")
    strong_medium_priority = (
        config.live_allow_strong_medium_priority
        and priority == "medium"
        and confidence == "high"
        and trust in {"medium", "high"}
        and abs(edge) >= config.live_strong_edge_pct
        and priority_score >= config.live_strong_priority_score
    )
    strong_research_probe_priority = (
        config.live_allow_research_micro_probe
        and is_research_probe
        and side == "NO"
        and priority == "medium"
        and confidence in {"medium", "high"}
        and trust in {"medium", "high"}
        and abs(edge) >= config.live_research_probe_min_edge_pct
        and 0.0 < price <= config.live_research_probe_max_price
    )
    controlled_all_city_priority = (
        branch_name == "controlled_all_city_no"
        and side == "NO"
        and priority == "medium"
        and confidence in {"medium", "high"}
        and trust in {"medium", "high"}
        and abs(edge) >= max(GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_EDGE, config.live_research_probe_min_edge_pct)
        and GOOD_TRADE_CONTROLLED_ALL_CITY_MIN_PRICE <= price <= GOOD_TRADE_CONTROLLED_ALL_CITY_MAX_PRICE
        and _safe_bool(order.get("scanner_live_eligible"))
    )
    if (
        config.live_require_high_priority
        and priority != "high"
        and not strong_medium_priority
        and not strong_research_probe_priority
        and not controlled_all_city_priority
    ):
        blockers.append(f"priority_not_high:{priority or 'missing'}")
    elif not config.live_require_high_priority and priority not in {"high", "medium"}:
        blockers.append(f"priority_too_low:{priority or 'missing'}")
    elif (
        priority == "medium"
        and not strong_medium_priority
        and not strong_research_probe_priority
        and not controlled_all_city_priority
    ):
        blockers.append("medium_priority_not_strong")
    if not config.live_allow_low_trust and trust == "low" and not memory_trust_override_allowed(order, config):
        blockers.append("low_trust")
    # Thermal-core post-peak NO has already passed the physics/price/source
    # corridor; its edge is represented by priority_score, not legacy edge_pct.
    if abs(edge) < config.live_min_abs_edge_pct and not is_thermal_core_post_peak_upper_no(order):
        blockers.append(f"edge_too_small:{edge:.2f}pp")
    if not (0.0 < price < 1.0):
        blockers.append("invalid_price")
    else:
        min_order_notional = live_min_order_notional_usd(price, config)
        stake = float(order.get("stake_usd") or 0.0)
        if min_order_notional and stake + 1e-9 < min_order_notional:
            blockers.append(
                "min_order_size_requires_stake:"
                f"{min_order_notional:.2f}>{stake:.2f} "
                f"at price {price:.2f} for {config.live_min_order_size_shares:.0f} shares"
            )

    usage = live_budget_usage(ledger_rows, now=current)
    stake = float(order.get("stake_usd") or 0.0)
    if usage["live_orders_today"] >= config.live_max_orders_per_day:
        blockers.append(f"daily_order_limit:{usage['live_orders_today']}>={config.live_max_orders_per_day}")
    if usage["live_stake_today_usd"] + stake > config.live_daily_budget_usd:
        blockers.append(
            f"daily_budget:{usage['live_stake_today_usd'] + stake:.2f}>{config.live_daily_budget_usd:.2f}"
        )
    if config.live_total_budget_usd > 0 and usage["live_stake_total_usd"] + stake > config.live_total_budget_usd:
        blockers.append(
            f"total_budget:{usage['live_stake_total_usd'] + stake:.2f}>{config.live_total_budget_usd:.2f}"
        )
    return blockers


def memory_trust_override_allowed(order: Mapping[str, Any], config: AutoBotConfig) -> bool:
    """Allow narrow live low-trust bypass only for proven anti-bad-YES memory.

    City-level trust can stay low because Herbie/weather-core is still noisy,
    while anti-bad-YES memory for that city is strong. This override is limited
    to NO, high-priority, high-confidence rows and never applies to YES.
    """
    if not config.live_allow_memory_trust_override:
        return False
    if str(order.get("side") or "").upper() != "NO":
        return False
    if str(order.get("memory_mode") or "") != "anti_bad_yes_city_memory":
        return False
    if str(order.get("priority") or "").lower() != "high":
        return False
    if str(order.get("confidence") or "").lower() != "high":
        return False
    saved = int(order.get("memory_saved") or 0)
    wrong = int(order.get("memory_wrong") or 0)
    saved_rate = float(order.get("memory_saved_rate") or order.get("rule_beneficial_rate") or 0.0)
    return saved >= 5 and saved_rate >= 0.50 and wrong <= max(1, saved // 4)


def runtime_health_blockers(config: AutoBotConfig, order: Optional[Mapping[str, Any]] = None) -> List[str]:
    """Fail closed for real-money mode when runtime problems affect this order.

    A partial/stale city should block its own live order, but it should not freeze
    unrelated markets. Global source failures and alert states still fail closed.
    """
    if not config.live_require_runtime_healthy:
        return []
    try:
        from core.bot_minute_runtime import read_minute_runtime_snapshot
    except Exception as exc:  # pragma: no cover - import guard.
        return [f"runtime_guard_unavailable:{type(exc).__name__}"]

    snapshot = read_minute_runtime_snapshot()
    if not isinstance(snapshot, Mapping) or not snapshot:
        return ["runtime_snapshot_missing"]

    blockers: List[str] = []
    overall = str(snapshot.get("overall_status") or "unknown")
    target_icao = str((order or {}).get("icao") or "").strip().upper()

    cycle = snapshot.get("cycle") if isinstance(snapshot.get("cycle"), Mapping) else {}
    cycle_age = cycle.get("cycle_age_seconds")
    if cycle_age is None:
        blockers.append("runtime_cycle_age_missing")
    else:
        try:
            cycle_age_seconds = int(cycle_age)
        except (TypeError, ValueError):
            blockers.append("runtime_cycle_age_invalid")
        else:
            if cycle_age_seconds > config.live_max_runtime_cycle_age_seconds:
                blockers.append(
                    f"runtime_cycle_stale:{cycle_age_seconds}s>{config.live_max_runtime_cycle_age_seconds}s"
                )

    issues = snapshot.get("issues") if isinstance(snapshot.get("issues"), Mapping) else {}
    blocking_issue_seen = False
    city_issue_keys = ("failed_cities", "stale_cities", "partial_cities", "publish_blocked_cities")
    global_issue_keys = ("failed_sources", "stale_sources", "partial_sources")
    for key in city_issue_keys:
        values = [str(v).strip().upper() for v in (issues.get(key) or []) if str(v).strip()]
        if values and (not target_icao or target_icao in values):
            blockers.append(f"runtime_{key}:{','.join(values[:8])}")
            blocking_issue_seen = True
    for key in global_issue_keys:
        values = issues.get(key) or []
        if key == "partial_sources":
            values = [
                value
                for value in values
                if str(value).strip() not in NON_BLOCKING_PARTIAL_RUNTIME_SOURCES
            ]
        if values:
            blockers.append(f"runtime_{key}:{','.join(str(v) for v in values[:8])}")
            blocking_issue_seen = True
    if overall == "alert":
        blockers.append("runtime_not_healthy:alert")
    elif overall not in {"healthy", "degraded"}:
        blockers.append(f"runtime_not_healthy:{overall}")
    elif overall == "degraded" and blocking_issue_seen:
        blockers.append("runtime_not_healthy:degraded")
    if issues.get("cycle_missing"):
        blockers.append("runtime_cycle_missing")
    if issues.get("listener_stale"):
        blockers.append("runtime_telegram_listener_stale")
    return blockers


def live_executor_readiness_blockers() -> List[str]:
    """Check SDK/credentials before the order adapter is invoked."""
    try:
        from trading.project_polymarket_live_executor import live_readiness
    except Exception as exc:  # pragma: no cover - import guard.
        return [f"live_readiness_unavailable:{type(exc).__name__}"]
    try:
        payload = live_readiness()
    except Exception as exc:  # pragma: no cover - defensive readiness guard.
        return [f"live_readiness_error:{type(exc).__name__}"]
    if payload.get("status") == "ready":
        return []
    return [f"live_readiness:{item}" for item in (payload.get("blockers") or ["not_ready"])]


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
            from trading.project_polymarket_live_executor import PolymarketLiveNotReady, execute_polymarket_live_order
        except Exception as exc:  # pragma: no cover - defensive import guard.
            raise AutoBotLiveBlocked(f"No live Polymarket executor adapter configured: {exc}") from exc
        live_executor = execute_polymarket_live_order
    else:
        PolymarketLiveNotReady = None  # type: ignore[assignment]
    try:
        result = dict(live_executor(order, config))
    except Exception as exc:
        if PolymarketLiveNotReady is not None and isinstance(exc, PolymarketLiveNotReady):
            raise AutoBotLiveBlocked(str(exc)) from exc
        raise
    result.setdefault("execution_mode", "live")
    result.setdefault("real_polymarket_order_sent", True)
    execution_info = live_execution_info(result)
    if execution_info["order_id"]:
        result.setdefault("order_id", execution_info["order_id"])
    result.setdefault("polymarket_order_status", execution_info["status"])
    if execution_info["raw_status"]:
        result.setdefault("polymarket_order_status_raw", execution_info["raw_status"])
    return result


def live_block_allows_next_candidate(reason: Any) -> bool:
    """Return true when a live block is local to this candidate's quote/market."""
    text = str(reason or "")
    if not text:
        return False
    if any(marker in text for marker in LIVE_FAILOVER_STOP_REASONS):
        return False
    return any(marker in text for marker in LIVE_CANDIDATE_FAILOVER_REASONS)


def record_auto_live_micro_entry(
    order: Mapping[str, Any],
    execution: Mapping[str, Any],
    *,
    entries_jsonl: Path,
) -> Optional[Dict[str, Any]]:
    execution_info = live_execution_info(execution)
    if execution_info["status"] == "rejected":
        return None
    if not bool(execution.get("real_polymarket_order_sent")):
        return None

    micro_row = dict(order)
    micro_row.update(
        {
            "mode": "auto_bot_live",
            "source": "auto_trading_bot",
            "paper_execution": False,
            "execution_logged_only": False,
            "no_auto_execution": False,
            "real_polymarket_order_sent": True,
            "execution_status": execution.get("status"),
            "polymarket_order_status": execution_info["status"],
            "polymarket_order_status_raw": execution_info["raw_status"],
            "polymarket_order_id": execution_info["order_id"],
        }
    )
    return append_micro_entry(micro_row, path=entries_jsonl)


def mapping_value(payload: Any, key: str) -> Any:
    if isinstance(payload, Mapping):
        return payload.get(key)
    return None


def nested_mapping(payload: Any, key: str) -> Mapping[str, Any]:
    value = mapping_value(payload, key)
    return value if isinstance(value, Mapping) else {}


def first_text(*values: Any) -> str:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def live_execution_info(payload: Mapping[str, Any]) -> Dict[str, str]:
    """Normalize CLOB execution response into operator-facing status fields."""
    execution = payload
    response = nested_mapping(execution, "polymarket_response")
    request = nested_mapping(execution, "request")
    raw_status = first_text(
        response.get("status"),
        response.get("orderStatus"),
        response.get("state"),
        response.get("result"),
        execution.get("polymarket_order_status_raw"),
        execution.get("polymarket_order_status"),
        execution.get("status"),
    )
    success = response.get("success")
    success_false = success is False or str(success).strip().lower() in {"false", "0", "no"}
    error_text = first_text(response.get("errorMsg"), response.get("error"), execution.get("error"))
    normalized = "submitted"
    status_lower = raw_status.lower()
    if "block" in status_lower:
        normalized = "blocked"
    elif success_false or error_text or any(word in status_lower for word in ("reject", "fail", "error", "cancel")):
        normalized = "rejected"
    elif any(word in status_lower for word in ("fill", "filled", "matched", "match")):
        normalized = "filled"
    elif any(word in status_lower for word in ("open", "resting", "book", "active")):
        normalized = "open"
    elif "submitted" in status_lower or "posted" in status_lower or status_lower == "live_submitted":
        normalized = "submitted"
    order_id = first_text(
        execution.get("order_id"),
        response.get("orderID"),
        response.get("orderId"),
        response.get("id"),
        response.get("order_id"),
        request.get("order_id"),
    )
    return {
        "status": normalized,
        "raw_status": raw_status,
        "order_id": order_id,
        "error": error_text,
    }


def trade_verdict_from_block_reason(reason: Any) -> tuple[str, str, str]:
    text = str(reason or "")
    if not text:
        return "WATCH only", "watch_only", "Кандидат не прошёл live-коридор."
    if "stale_signal:" in text:
        return "STALE", "stale", "Сигнал старый, покупать нельзя."
    if "active_window_too_early:" in text or "morning" in text.lower():
        return "MORNING blocked", "morning_blocked", "Слишком рано по локальному времени города."
    if "price_above_cap:" in text or "candidate_no_above_early_cap:" in text:
        return "PRICE blocked", "price_blocked", "Цена выше разрешённого cap."
    if "label_mismatch" in text or "bucket_label_mismatch" in text or "contract_label_mismatch" in text:
        return "LABEL mismatch", "label_mismatch", "Внутренний bucket не совпал с Polymarket outcome."
    if "not_in_allowed_rows" in text or "corridor_not_ready_live" in text or "live_pool_permission_not_live" in text:
        return "WATCH only", "watch_only", "Наблюдаем, но это не разрешённая live-сделка."
    return "WATCH only", "watch_only", "Кандидат заблокирован защитным правилом."


def format_live_order_notification(order: Mapping[str, Any], usage: Mapping[str, Any]) -> str:
    """Build a short operator notification for a real-money order."""
    side = str(order.get("side") or "?").upper()
    city = str(order.get("city") or order.get("icao") or "?")
    icao = str(order.get("icao") or "").upper()
    local_date = str(order.get("local_date") or "?")
    bucket = order.get("bucket_c")
    bucket_label = first_text(
        order.get("contract_label"),
        order.get("market_contract_label"),
        order.get("market_contract_label_at_log"),
        order.get("bucket_label"),
    )
    if bucket_label:
        bucket_text = bucket_label
    else:
        unit = str(order.get("bucket_unit") or order.get("temperature_unit") or "C").upper()
        unit_suffix = "°F" if unit in {"F", "FAHRENHEIT"} else "°C"
        bucket_text = f"{float(bucket):.0f}{unit_suffix}" if isinstance(bucket, (int, float)) else str(bucket or "?")
    execution = nested_mapping(order, "execution")
    request = nested_mapping(execution, "request")
    execution_info = live_execution_info(execution if execution else order)
    stake = float(request.get("stake_usd") or order.get("stake_usd") or 0.0)
    price = float(request.get("price") or order.get("price") or order.get("no_price") or order.get("yes_price") or 0.0)
    edge = order.get("edge_pct")
    try:
        edge_text = f"{float(edge):+.1f}pp"
    except (TypeError, ValueError):
        edge_text = "n/a"
    priority = str(order.get("priority") or "n/a")
    tier = str(order.get("stake_tier") or "n/a")
    reason = str(order.get("reason") or order.get("stake_reason") or "")
    url = str(order.get("polymarket_url") or "").strip()
    status = execution_info["status"]
    status_icon = {
        "filled": "✅",
        "open": "🟦",
        "submitted": "📨",
        "rejected": "❌",
        "blocked": "⛔",
    }.get(status, "📨")
    order_id = execution_info["order_id"] or "n/a"
    raw_status = execution_info["raw_status"]

    lines = [
        f"{status_icon} <b>LIVE ордер: {escape(status)}</b>",
        f"Статус: <b>{escape(status)}</b> · order_id: <code>{escape(order_id[:80])}</code>",
        f"{escape(side)} {escape(city)} {escape(icao)} · {escape(bucket_text)} · {escape(local_date)}",
        f"Ставка: <b>${stake:.2f}</b> · цена: <b>{price:.3f}</b> · tier: {escape(tier)}",
        f"Edge: {escape(edge_text)} · priority: {escape(priority)}",
        (
            "Бюджет: "
            f"${float(usage.get('live_stake_today_usd') or 0):.2f}/"
            f"${float(usage.get('live_daily_budget_usd') or 0):.2f} сегодня; "
            f"${float(usage.get('live_stake_total_usd') or 0):.2f}/"
            f"${float(usage.get('live_total_budget_usd') or 0):.2f} всего"
        ),
    ]
    if raw_status and raw_status.lower() != status:
        lines.append(f"CLOB raw: {escape(raw_status[:80])}")
    block_reason = first_text(
        order.get("block_reason"),
        execution.get("block_reason") if isinstance(execution, Mapping) else "",
    )
    if status == "blocked":
        verdict_label, verdict_code, verdict_note = trade_verdict_from_block_reason(block_reason)
        lines[0] = f"{status_icon} <b>{escape(verdict_label)}</b>"
        lines.append(f"Вердикт: <b>{escape(verdict_code)}</b> · {escape(verdict_note)}")
    error_text = first_text(
        execution_info.get("error"),
        execution.get("error") if isinstance(execution, Mapping) else "",
    )
    if block_reason:
        lines.append(f"Блокер: {escape(block_reason[:260])}")
    if error_text:
        lines.append(f"Ошибка: {escape(error_text[:260])}")
    if reason:
        lines.append(f"Почему: {escape(reason[:220])}")
    if url:
        lines.append(escape(url))
    return "\n".join(lines)


def send_live_order_notification(
    order: Mapping[str, Any],
    *,
    config: AutoBotConfig,
    ledger_rows_after_order: Sequence[Mapping[str, Any]],
    now: Optional[datetime] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    """Best-effort Telegram notification after a real live order."""
    if not config.notify_telegram_enabled:
        return {"status": "disabled", "ok": False}
    usage = live_budget_usage(ledger_rows_after_order, now=now)
    usage["live_daily_budget_usd"] = config.live_daily_budget_usd
    usage["live_total_budget_usd"] = config.live_total_budget_usd
    message = format_live_order_notification(order, usage)
    try:
        if telegram_notifier is not None:
            payload = telegram_notifier(message)
        else:
            from project_config import (  # noqa: WPS433 - keep tests and imports offline-safe.
                TELEGRAM_BOT_TOKEN,
                TELEGRAM_CHAT_ID,
                TRADING_TELEGRAM_BOT_TOKEN,
                TRADING_TELEGRAM_CHAT_ID,
            )
            from core.project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

            if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
                payload = send_trading_telegram(message, source="AutoBotTG")
            elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                payload = send_telegram(message, source="AutoBotTG")
            else:
                return {"status": "skipped_missing_telegram_credentials", "ok": False}
    except Exception as exc:  # pragma: no cover - defensive notification guard.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    return {"status": "sent" if ok else "failed", "ok": ok}


def should_send_live_execution_notification(
    ledger_row: Mapping[str, Any],
    *,
    live_executor: Optional[LiveExecutor],
    telegram_notifier: Optional[TelegramNotifier],
) -> bool:
    """Notify about every selected live execution outcome without test noise."""
    if live_executor is not None and telegram_notifier is None:
        return False
    if str(ledger_row.get("execution_mode") or ledger_row.get("mode") or "").lower() == "paper":
        return False
    if bool(ledger_row.get("real_polymarket_order_sent")):
        return True
    status = str(ledger_row.get("execution_status") or "").strip().lower()
    return status in {"live_blocked", "live_error"}


def live_order_id_from_row(row: Mapping[str, Any]) -> str:
    execution = nested_mapping(row, "execution")
    execution_info = live_execution_info(execution if execution else row)
    return first_text(
        row.get("polymarket_order_id"),
        row.get("order_id"),
        execution_info.get("order_id"),
    )


def is_live_order_fill_watch_candidate(row: Mapping[str, Any]) -> bool:
    if not is_live_ledger_row(row):
        return False
    if not live_order_id_from_row(row):
        return False
    execution = nested_mapping(row, "execution")
    status = live_execution_info(execution if execution else row)["status"]
    return status not in {"rejected"}


def format_live_order_filled_notification(
    order: Mapping[str, Any],
    status_payload: Mapping[str, Any],
) -> str:
    side = str(order.get("side") or "?").upper()
    city = str(order.get("city") or order.get("icao") or "?")
    icao = str(order.get("icao") or "").upper()
    local_date = str(order.get("local_date") or "?")
    bucket = order.get("bucket_c")
    bucket_label = first_text(
        order.get("contract_label"),
        order.get("market_contract_label"),
        order.get("market_contract_label_at_log"),
        order.get("bucket_label"),
    )
    if not bucket_label:
        unit = str(order.get("bucket_unit") or order.get("temperature_unit") or "C").upper()
        unit_suffix = "°F" if unit in {"F", "FAHRENHEIT"} else "°C"
        bucket_label = f"{float(bucket):.0f}{unit_suffix}" if isinstance(bucket, (int, float)) else str(bucket or "?")
    order_id = live_order_id_from_row(order)
    execution = nested_mapping(order, "execution")
    request = nested_mapping(execution, "request")
    stake = float(request.get("stake_usd") or order.get("stake_usd") or 0.0)
    price = float(request.get("price") or order.get("price") or order.get("no_price") or order.get("yes_price") or 0.0)
    raw_status = live_execution_info(status_payload)["raw_status"] or str(status_payload.get("status") or "filled")
    url = str(order.get("polymarket_url") or "").strip()
    lines = [
        "✅ <b>LIVE ордер ИСПОЛНЕН</b>",
        f"order_id: <code>{escape(order_id[:80])}</code> · CLOB: <b>{escape(raw_status[:80])}</b>",
        f"{escape(side)} {escape(city)} {escape(icao)} · {escape(bucket_label)} · {escape(local_date)}",
        f"Исполнено под контроль: ставка <b>${stake:.2f}</b> · лимит/цена <b>{price:.3f}</b>",
    ]
    if url:
        lines.append(escape(url))
    return "\n".join(lines)


def send_live_order_filled_notification(
    order: Mapping[str, Any],
    status_payload: Mapping[str, Any],
    *,
    config: AutoBotConfig,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    if not config.notify_telegram_enabled:
        return {"status": "disabled", "ok": False}
    message = format_live_order_filled_notification(order, status_payload)
    try:
        if telegram_notifier is not None:
            payload = telegram_notifier(message)
        else:
            from project_config import (  # noqa: WPS433 - keep tests and imports offline-safe.
                TELEGRAM_BOT_TOKEN,
                TELEGRAM_CHAT_ID,
                TRADING_TELEGRAM_BOT_TOKEN,
                TRADING_TELEGRAM_CHAT_ID,
            )
            from core.project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

            if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
                payload = send_trading_telegram(message, source="AutoBotFillTG")
            elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                payload = send_telegram(message, source="AutoBotFillTG")
            else:
                return {"status": "skipped_missing_telegram_credentials", "ok": False}
    except Exception as exc:  # pragma: no cover - defensive notification guard.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    return {"status": "sent" if ok else "failed", "ok": ok}


def _load_fill_alert_state(path: Path) -> Dict[str, Any]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        payload = {}
    notified = payload.get("notified_filled_order_ids")
    if isinstance(notified, list):
        notified_ids = [str(item) for item in notified if str(item).strip()]
    elif isinstance(notified, Mapping):
        notified_ids = [str(item) for item in notified.keys() if str(item).strip()]
    else:
        notified_ids = []
    return {"notified_filled_order_ids": notified_ids}


def run_live_order_fill_alert_watcher(
    *,
    config: Optional[AutoBotConfig] = None,
    ledger_jsonl: Path = AUTO_BOT_LEDGER_JSONL,
    state_json: Path = AUTO_BOT_FILL_ALERT_STATE_JSON,
    report_json: Path = AUTO_BOT_FILL_ALERT_REPORT_JSON,
    status_fetcher: Optional[OrderStatusFetcher] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    """Notify Telegram when a real Polymarket order becomes filled."""
    cfg = config or load_auto_bot_config()
    generated_at = now_utc()
    ledger_rows = read_jsonl_rows(ledger_jsonl)
    state = _load_fill_alert_state(state_json)
    notified_ids = set(state["notified_filled_order_ids"])
    checked: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    fills_notified = 0
    live_candidates = [
        row
        for row in ledger_rows
        if isinstance(row, Mapping) and is_live_order_fill_watch_candidate(row)
    ]

    status_fetcher_is_default = status_fetcher is None
    if status_fetcher is None:
        from trading.project_polymarket_live_executor import (  # noqa: WPS433
            fetch_polymarket_order_status,
            live_readiness,
        )

        readiness = live_readiness()
        if readiness.get("status") != "ready" and live_candidates:
            state_payload = {
                "updated_at_utc": generated_at,
                "notified_filled_order_ids": sorted(notified_ids),
            }
            write_json(state_json, state_payload)
            report = {
                "generated_at_utc": generated_at,
                "schema_version": 1,
                "mode": "live_order_fill_alert_watcher",
                "status": "skipped_missing_live_credentials",
                "source_paths": {
                    "ledger": str(ledger_jsonl),
                    "state": str(state_json),
                },
                "summary": {
                    "live_orders_seen": len(live_candidates),
                    "checked": 0,
                    "fills_notified": 0,
                    "errors": 0,
                    "skipped_missing_live_credentials": len(live_candidates),
                },
                "live_readiness": {
                    "status": readiness.get("status"),
                    "missing": readiness.get("missing") or [],
                    "blockers": readiness.get("blockers") or [],
                },
                "checked": [],
                "errors": [],
            }
            write_json(report_json, report)
            return report

        status_fetcher = fetch_polymarket_order_status

    for row in live_candidates:
        order_id = live_order_id_from_row(row)
        if order_id in notified_ids:
            continue
        execution = nested_mapping(row, "execution")
        current_status = live_execution_info(execution if execution else row)["status"]
        status_payload: Mapping[str, Any]
        if current_status == "filled":
            status_payload = execution if execution else row
        else:
            try:
                status_payload = dict(status_fetcher(order_id))
            except Exception as exc:
                errors.append(
                    {
                        "order_id": order_id,
                        "status": "status_fetch_error",
                        "error_type": type(exc).__name__,
                        "error": str(exc)[:300],
                    }
                )
                continue
        normalized = live_execution_info(status_payload)["status"]
        checked.append(
            {
                "order_id": order_id,
                "icao": row.get("icao"),
                "status": normalized,
                "raw_status": live_execution_info(status_payload)["raw_status"],
            }
        )
        if normalized != "filled":
            continue
        notification = send_live_order_filled_notification(
            row,
            status_payload,
            config=cfg,
            telegram_notifier=telegram_notifier,
        )
        checked[-1]["telegram_notification"] = notification
        if notification.get("ok"):
            notified_ids.add(order_id)
            fills_notified += 1

    state_payload = {
        "updated_at_utc": generated_at,
        "notified_filled_order_ids": sorted(notified_ids),
    }
    write_json(state_json, state_payload)
    report = {
        "generated_at_utc": generated_at,
        "schema_version": 1,
        "mode": "live_order_fill_alert_watcher",
        "source_paths": {
            "ledger": str(ledger_jsonl),
            "state": str(state_json),
        },
        "summary": {
            "live_orders_seen": len(live_candidates) if status_fetcher_is_default else sum(
                1 for row in ledger_rows if isinstance(row, Mapping) and is_live_ledger_row(row)
            ),
            "checked": len(checked),
            "fills_notified": fills_notified,
            "errors": len(errors),
        },
        "checked": checked[-100:],
        "errors": errors[-50:],
    }
    write_json(report_json, report)
    return report


def run_auto_trading_bot(
    *,
    config: Optional[AutoBotConfig] = None,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    state_json: Path = AUTO_PAPER_STATE_JSON,
    ledger_jsonl: Path = AUTO_BOT_LEDGER_JSONL,
    entries_jsonl: Path = MICRO_LIVE_ENTRIES_JSONL,
    report_json: Path = AUTO_BOT_REPORT_JSON,
    live_executor: Optional[LiveExecutor] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
    notification_state_json: Optional[Path] = None,
) -> Dict[str, Any]:
    cfg = config or load_auto_bot_config()
    generated_at = now_utc()
    shortlist_payload = read_json(shortlist_json, {})
    rows = shortlist_rows(shortlist_payload if isinstance(shortlist_payload, Mapping) else {})
    rows, inactive_market_rows_filtered = filter_rows_to_active_live_pool(rows, cfg)
    shortlist_generated_at = (
        shortlist_payload.get("generated_at_utc") if isinstance(shortlist_payload, Mapping) else None
    )
    ledger_rows = read_jsonl_rows(ledger_jsonl)
    notification_state_path = notification_state_json or live_blocked_notification_state_path(ledger_jsonl)
    notification_state = load_live_blocked_notification_state(notification_state_path)
    seen = load_seen_keys(state_json)
    seen_for_selection = live_seen_signal_keys(ledger_rows) if cfg.mode == "live" else seen
    working_seen = set(seen_for_selection)
    persist_seen = set(seen)
    loss_streak = live_loss_streak_guard_info(cfg, ledger_rows)
    if cfg.mode == "live" and loss_streak.get("tripped") and not cfg.live_kill_switch_path.exists():
        write_loss_streak_kill_switch(cfg, loss_streak, timestamp_utc=generated_at)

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

    candidates, skipped = build_auto_paper_entries(rows, seen_keys=working_seen, generated_at_utc=generated_at)
    side_rejected = [row for row in candidates if not side_allowed(row, cfg)]
    if side_rejected:
        skipped.extend(
            {
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": row.get("side"),
                "reason": "side_not_allowed",
            }
            for row in side_rejected
        )
    candidates = [cap_order(row, cfg) for row in candidates if side_allowed(row, cfg)]
    if cfg.mode == "live":
        live_candidates: List[Dict[str, Any]] = []
        for row in candidates:
            blocker = live_candidate_pre_auto_bot_blocker(row, cfg)
            if blocker:
                skipped.append(
                    {
                        "icao": row.get("icao"),
                        "local_date": row.get("local_date"),
                        "bucket_c": row.get("bucket_c"),
                        "side": row.get("side"),
                        "source": row.get("source"),
                        "reason": blocker,
                        "live_route": "WATCH only",
                    }
                )
                continue
            live_candidates.append(row)
        candidates = live_candidates
    max_orders = max(0, int(cfg.max_orders_per_run))
    if cfg.mode == "live":
        # Live mode should keep scanning the ranked shortlist until it either
        # sends the allowed number of real orders or hits a global safety block.
        limited = candidates if max_orders > 0 else []
        overflow = candidates if max_orders <= 0 else []
    else:
        limited = candidates[:max_orders]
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
    stop_live_scan = False
    for index, order in enumerate(limited):
        if cfg.mode == "live":
            order = enrich_upper_no_order_from_corridor(order, cfg)
        if cfg.mode == "live" and executed >= max_orders:
            skipped.extend(
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "bucket_c": row.get("bucket_c"),
                    "side": row.get("side"),
                    "reason": "max_orders_per_run",
                }
                for row in limited[index:]
            )
            break
        if stop_live_scan:
            skipped.extend(
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "bucket_c": row.get("bucket_c"),
                    "side": row.get("side"),
                    "reason": "live_global_block",
                }
                for row in limited[index:]
            )
            break
        ledger_row = dict(order)
        ledger_row["ledger_timestamp_utc"] = generated_at
        ledger_row["auto_bot_schema_version"] = 1
        if cfg.mode == "live":
            ledger_row["good_trade_detector"] = good_trade_detector(
                order,
                allow_research_micro_probe=cfg.live_allow_research_micro_probe,
                research_probe_min_edge_pct=cfg.live_research_probe_min_edge_pct,
                research_probe_max_price=cfg.live_research_probe_max_price,
            )
        try:
            if cfg.mode == "paper":
                execution = execute_paper_order(order, entries_jsonl=entries_jsonl)
            else:
                blockers = live_order_blockers(
                    order,
                    config=cfg,
                    ledger_rows=ledger_rows,
                    shortlist_generated_at_utc=shortlist_generated_at,
                    now=parse_datetime_utc(generated_at),
                    require_executor_ready=live_executor is None,
                )
                if blockers:
                    raise AutoBotLiveBlocked("; ".join(blockers))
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
        if ledger_row["real_polymarket_order_sent"]:
            saved_live_entry = record_auto_live_micro_entry(order, execution, entries_jsonl=entries_jsonl)
            if saved_live_entry:
                ledger_row["micro_live_entry_key"] = saved_live_entry.get("entry_key")
        if cfg.mode == "live" and should_send_live_execution_notification(
            ledger_row,
            live_executor=live_executor,
            telegram_notifier=telegram_notifier,
        ):
            should_notify = True
            if ledger_row["execution_status"] == "live_blocked":
                should_notify, signature, previous_sent_at = should_send_blocked_live_notification(
                    ledger_row,
                    state=notification_state,
                    ttl_minutes=cfg.live_blocked_notification_ttl_minutes,
                    now=parse_datetime_utc(generated_at),
                )
                ledger_row["telegram_dedupe_signature"] = signature
                if not should_notify:
                    ledger_row["telegram_notification"] = {
                        "status": "suppressed_duplicate_live_blocked",
                        "ok": False,
                        "previous_sent_at_utc": previous_sent_at,
                    }
            if should_notify:
                ledger_rows_after_order = [*ledger_rows, ledger_row]
                ledger_row["telegram_notification"] = send_live_order_notification(
                    ledger_row,
                    config=cfg,
                    ledger_rows_after_order=ledger_rows_after_order,
                    now=parse_datetime_utc(generated_at),
                    telegram_notifier=telegram_notifier,
                )
                if (
                    ledger_row["execution_status"] == "live_blocked"
                    and isinstance(ledger_row.get("telegram_notification"), Mapping)
                    and ledger_row["telegram_notification"].get("ok")
                ):
                    mark_blocked_live_notification_sent(
                        notification_state,
                        str(ledger_row.get("telegram_dedupe_signature") or ""),
                        now=parse_datetime_utc(generated_at),
                    )
                    save_live_blocked_notification_state(notification_state_path, notification_state)
        elif ledger_row["real_polymarket_order_sent"] and live_executor is not None and telegram_notifier is None:
            ledger_row["telegram_notification"] = {
                "status": "skipped_injected_live_executor",
                "ok": False,
            }
        append_jsonl(ledger_jsonl, ledger_row)
        ledger_rows.append(ledger_row)
        orders.append(ledger_row)
        signal_key_value = ledger_row.get("auto_paper_signal_key")
        if signal_key_value and (cfg.mode == "paper" or ledger_row["real_polymarket_order_sent"]):
            persist_seen.add(str(signal_key_value))
        if (
            cfg.mode == "live"
            and ledger_row["execution_status"] == "live_blocked"
            and not live_block_allows_next_candidate(execution.get("block_reason"))
        ):
            stop_live_scan = True

    # Paper rows are training observations, so they are marked as seen. Live
    # rows are marked only after a real Polymarket order was sent; infra or
    # readiness blockers must not burn the signal before it can be retried.
    save_seen_keys(state_json, persist_seen)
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
            "live_base_stake_usd": cfg.live_base_stake_usd,
            "live_strong_stake_usd": cfg.live_strong_stake_usd,
            "live_strong_edge_pct": cfg.live_strong_edge_pct,
            "live_strong_priority_score": cfg.live_strong_priority_score,
            "live_daily_budget_usd": cfg.live_daily_budget_usd,
            "live_total_budget_usd": cfg.live_total_budget_usd,
            "live_max_orders_per_day": cfg.live_max_orders_per_day,
            "live_max_signal_age_minutes": cfg.live_max_signal_age_minutes,
            "live_min_abs_edge_pct": cfg.live_min_abs_edge_pct,
            "live_require_high_priority": cfg.live_require_high_priority,
            "live_allow_strong_medium_priority": cfg.live_allow_strong_medium_priority,
            "live_allow_low_trust": cfg.live_allow_low_trust,
            "live_allow_memory_trust_override": cfg.live_allow_memory_trust_override,
            "live_allow_research_micro_probe": cfg.live_allow_research_micro_probe,
            "live_research_probe_min_edge_pct": cfg.live_research_probe_min_edge_pct,
            "live_research_probe_max_price": cfg.live_research_probe_max_price,
            "live_require_runtime_healthy": cfg.live_require_runtime_healthy,
            "live_max_runtime_cycle_age_seconds": cfg.live_max_runtime_cycle_age_seconds,
            "live_kill_switch_path": str(cfg.live_kill_switch_path),
            "live_kill_switch_active": cfg.live_kill_switch_path.exists(),
            "live_loss_streak_stop_enabled": cfg.live_loss_streak_stop_enabled,
            "live_max_consecutive_real_losses": cfg.live_max_consecutive_real_losses,
            "live_loss_streak_report_path": str(cfg.live_loss_streak_report_path),
            "live_autopsy_no_go_enabled": cfg.live_autopsy_no_go_enabled,
            "live_autopsy_report_path": str(cfg.live_autopsy_report_path),
            "live_only_thermal_core_post_peak_no": cfg.live_only_thermal_core_post_peak_no,
            "live_upper_no_corridor_guard_enabled": cfg.live_upper_no_corridor_guard_enabled,
            "live_upper_no_confirm_ok": cfg.live_upper_no_confirm == UPPER_NO_LIVE_CONFIRM_PHRASE,
            "live_upper_no_corridor_report_path": str(cfg.live_upper_no_corridor_report_path),
            "notify_telegram_enabled": cfg.notify_telegram_enabled,
            "live_blocked_notification_ttl_minutes": cfg.live_blocked_notification_ttl_minutes,
        },
        "source_paths": {
            "daily_shortlist": str(shortlist_json),
            "state": str(state_json),
            "ledger": str(ledger_jsonl),
            "entries": str(entries_jsonl),
        },
        "summary": {
            "selected": len(orders),
            "executed": executed,
            "blocked": blocked,
            "skipped": len(skipped),
            "inactive_market_rows_filtered": inactive_market_rows_filtered,
            "watch_only_before_auto_bot": sum(
                1
                for row in skipped
                if str(row.get("reason") or "").startswith(WATCH_ONLY_BEFORE_AUTO_BOT_PREFIX)
            ),
            "paper_orders": sum(1 for row in orders if row.get("execution_status") == "paper_recorded"),
            "live_orders": sum(1 for row in orders if row.get("real_polymarket_order_sent")),
            "good_trade_detector_pass": sum(
                1
                for row in orders
                if isinstance(row.get("good_trade_detector"), Mapping)
                and row["good_trade_detector"].get("status") == "pass"
            ),
            "good_trade_detector_block": sum(
                1
                for row in orders
                if isinstance(row.get("good_trade_detector"), Mapping)
                and row["good_trade_detector"].get("status") == "block"
            ),
            "telegram_notifications": sum(
                1
                for row in orders
                if isinstance(row.get("telegram_notification"), Mapping)
                and row["telegram_notification"].get("ok")
            ),
        },
        "live_loss_streak": live_loss_streak_guard_info(cfg, ledger_rows),
        "live_budget_usage": live_budget_usage(ledger_rows, now=parse_datetime_utc(generated_at)),
        "orders": orders,
        "skipped": skipped[:100],
    }
    write_json(report_json, report)
    return report
