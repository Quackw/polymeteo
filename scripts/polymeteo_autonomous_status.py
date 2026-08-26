#!/usr/bin/env python3
"""Build one operator-facing status report for the autonomous server product.

This script is intentionally read-only with respect to trading: it reads the
minute runtime snapshot, auto-bot reports, live readiness, ledgers, and safe env
flags, then writes a status JSON/Markdown report. It never places orders.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_paper_executor import DAILY_SHORTLIST_JSON  # noqa: E402
from trading.project_auto_trading_bot import (  # noqa: E402
    AUTO_BOT_LEDGER_JSONL,
    AUTO_BOT_REPORT_JSON,
    LIVE_CONFIRM_PHRASE,
    live_budget_usage,
    load_auto_bot_config,
    parse_datetime_utc,
    read_jsonl_rows,
)
from trading.project_micro_live_entries import MICRO_LIVE_ENTRIES_JSONL  # noqa: E402
from project_paths import BASE_DIR, log_file, runtime_file  # noqa: E402
from trading.project_polymarket_live_executor import (  # noqa: E402
    LIVE_READINESS_JSON,
    live_readiness,
    load_polymarket_executor_config,
)
from scripts.polymeteo_2_0_yes_ladder_candidates import OUTPUT_JSON as YES_LADDER_JSON  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_autonomous_status.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_autonomous_status.md"
DEFAULT_ENV_FILE = BASE_DIR / ".env"
DEFAULT_MINUTE_SNAPSHOT_JSON = runtime_file("polymeteo_minute_state.json")
DEFAULT_PAPER_LOOP_JSONL = log_file("intraday_auto_paper_loop.jsonl")
DEFAULT_LIVE_LOOP_JSONL = log_file("intraday_auto_live_loop.jsonl")
LOOP_STALE_AFTER_MINUTES = 45

SECRET_MARKERS = ("TOKEN", "KEY", "SECRET", "PASSPHRASE", "PRIVATE", "FUNDER", "ADDRESS")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def read_jsonl_tail(path: Path, limit: int = 20) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines[-max(1, limit) :]:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        try:
            parts = shlex.split(value, comments=False, posix=True)
        except ValueError:
            parts = [value.strip("\"'")]
        values[key] = parts[0] if parts else ""
    return values


def merged_env(env_file: Path) -> dict[str, str]:
    env = dict(os.environ)
    # The status report is anchored to the deployment .env file. Let explicit
    # file values win over shell leftovers so tests and server checks are
    # deterministic.
    file_values = parse_env_file(env_file)
    env.update(file_values)
    return env


def safe_env_flags(env: Mapping[str, str]) -> dict[str, Any]:
    interesting = [
        "APP_ENV",
        "POLYMETEO_AUTO_BOT_ENABLED",
        "POLYMETEO_AUTO_BOT_MODE",
        "POLYMETEO_AUTO_BOT_ALLOWED_SIDES",
        "POLYMETEO_AUTO_BOT_MAX_STAKE_USD",
        "POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN",
        "POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM",
        "POLYMETEO_LIVE_TRADING_ENABLED",
        "POLYMETEO_LIVE_DAILY_BUDGET_USD",
        "POLYMETEO_LIVE_TOTAL_BUDGET_USD",
        "POLYMETEO_LIVE_BASE_STAKE_USD",
        "POLYMETEO_LIVE_STRONG_STAKE_USD",
        "POLYMETEO_LIVE_STRONG_EDGE_PCT",
        "POLYMETEO_LIVE_STRONG_PRIORITY_SCORE",
        "POLYMETEO_LIVE_MAX_ORDERS_PER_DAY",
        "POLYMETEO_LIVE_MAX_SIGNAL_AGE_MINUTES",
        "POLYMETEO_LIVE_MIN_ABS_EDGE_PCT",
        "POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY",
        "POLYMETEO_LIVE_ALLOW_LOW_TRUST",
        "POLYMETEO_LIVE_REQUIRE_RUNTIME_HEALTHY",
        "POLYMETEO_LIVE_MAX_RUNTIME_CYCLE_AGE_SECONDS",
        "POLYMETEO_AUTO_BOT_KILL_SWITCH_PATH",
    ]
    safe = {key: env.get(key, "") for key in interesting if key in env}
    safe["POLYMETEO_LIVE_TRADING_CONFIRM_OK"] = env.get("POLYMETEO_LIVE_TRADING_CONFIRM") == LIVE_CONFIRM_PHRASE
    safe["TELEGRAM_CHAT_ID_PRESENT"] = bool(env.get("TELEGRAM_CHAT_ID"))
    safe["TELEGRAM_BOT_TOKEN_PRESENT"] = bool(env.get("TELEGRAM_BOT_TOKEN"))
    return safe


def age_minutes(value: Any, *, now: Optional[datetime] = None) -> Optional[float]:
    dt = parse_datetime_utc(value)
    if dt is None:
        return None
    current = now or datetime.now(timezone.utc)
    return max(0.0, (current - dt).total_seconds() / 60.0)


def count_by(rows: Iterable[Mapping[str, Any]], key: str) -> dict[str, int]:
    result: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key) or "unknown")
        result[value] = result.get(value, 0) + 1
    return dict(sorted(result.items()))


def summarize_minute_runtime(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    if not snapshot:
        return {"status": "missing", "blockers": ["minute_runtime_snapshot_missing"]}
    counts = snapshot.get("counts") if isinstance(snapshot.get("counts"), Mapping) else {}
    cycle = snapshot.get("cycle") if isinstance(snapshot.get("cycle"), Mapping) else {}
    issues = snapshot.get("issues") if isinstance(snapshot.get("issues"), Mapping) else {}
    blockers: list[str] = []
    if snapshot.get("overall_status") == "alert":
        blockers.append("minute_runtime_alert")
    elif snapshot.get("overall_status") != "healthy":
        blockers.append(f"minute_runtime_not_healthy:{snapshot.get('overall_status') or 'unknown'}")
    if issues.get("cycle_missing"):
        blockers.append("minute_cycle_missing")
    if counts.get("cities_failed"):
        blockers.append(f"failed_cities:{counts.get('cities_failed')}")
    if counts.get("sources_failed"):
        blockers.append(f"failed_sources:{counts.get('sources_failed')}")
    return {
        "status": snapshot.get("overall_status") or "unknown",
        "last_successful_cycle_at": cycle.get("last_successful_cycle_at"),
        "cycle_status": cycle.get("cycle_status"),
        "cycle_age_seconds": cycle.get("cycle_age_seconds"),
        "cycle_duration_sec": cycle.get("cycle_duration_sec"),
        "cities_fresh": counts.get("cities_fresh"),
        "cities_total": counts.get("cities_total"),
        "issues": {
            "stale_cities": issues.get("stale_cities") or [],
            "partial_cities": issues.get("partial_cities") or [],
            "failed_cities": issues.get("failed_cities") or [],
            "stale_sources": issues.get("stale_sources") or [],
            "partial_sources": issues.get("partial_sources") or [],
            "failed_sources": issues.get("failed_sources") or [],
            "non_critical_source_issues": issues.get("non_critical_source_issues") or [],
        },
        "blockers": blockers,
    }


def summarize_loop(loop_rows: Sequence[Mapping[str, Any]], *, now: Optional[datetime] = None) -> dict[str, Any]:
    if not loop_rows:
        return {"status": "missing", "blockers": ["autobot_loop_log_missing"]}
    last = loop_rows[-1]
    last_age = age_minutes(last.get("timestamp_utc"), now=now)
    blockers: list[str] = []
    if last.get("status") != "ok":
        blockers.append(f"autobot_loop_last_status:{last.get('status')}")
    if last_age is None or last_age > LOOP_STALE_AFTER_MINUTES:
        blockers.append(f"autobot_loop_stale:{last_age if last_age is not None else 'unknown'}m")
    return {
        "status": "healthy" if not blockers else "stale",
        "last_timestamp_utc": last.get("timestamp_utc"),
        "last_age_minutes": None if last_age is None else round(last_age, 2),
        "last_duration_s": last.get("duration_s"),
        "last_summary": last.get("summary") or {},
        "recent_statuses": count_by(loop_rows, "status"),
        "blockers": blockers,
    }


def loop_health_for_path(path: Path, *, now: datetime) -> dict[str, Any]:
    """Return a small freshness summary for one loop log candidate."""
    rows = read_jsonl_tail(path, limit=20)
    summary = summarize_loop(rows, now=now)
    summary["path"] = str(path)
    summary["rows"] = len(rows)
    return summary


def select_loop_log(env: Mapping[str, str], *, now: datetime) -> tuple[Path, dict[str, Any]]:
    """Choose the active auto-bot loop log without being fooled by base mode.

    Deployments can intentionally keep `POLYMETEO_AUTO_BOT_MODE=paper` in the
    base env while systemd runs the explicit live-loop wrapper. In that case the
    monitor must follow the fresh live-loop log instead of reporting the stale
    paper-loop as a blocker.
    """
    cfg = load_auto_bot_config(env)
    preferred = DEFAULT_LIVE_LOOP_JSONL if cfg.mode == "live" else DEFAULT_PAPER_LOOP_JSONL
    alternate = DEFAULT_PAPER_LOOP_JSONL if preferred == DEFAULT_LIVE_LOOP_JSONL else DEFAULT_LIVE_LOOP_JSONL
    preferred_summary = loop_health_for_path(preferred, now=now)
    alternate_summary = loop_health_for_path(alternate, now=now)
    if preferred_summary.get("status") == "healthy":
        return preferred, {"selection_reason": "preferred_mode", "candidates": [preferred_summary, alternate_summary]}
    if alternate_summary.get("status") == "healthy":
        return alternate, {"selection_reason": "fresh_alternate_loop", "candidates": [preferred_summary, alternate_summary]}
    return preferred, {"selection_reason": "preferred_mode_stale", "candidates": [preferred_summary, alternate_summary]}


def summarize_shortlist(payload: Mapping[str, Any]) -> dict[str, Any]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    mapped_rows = [row for row in rows if isinstance(row, Mapping)]
    return {
        "generated_at_utc": payload.get("generated_at_utc"),
        "rows": len(mapped_rows),
        "by_side": count_by(mapped_rows, "side"),
        "by_priority": count_by(mapped_rows, "priority"),
        "top": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "priority": row.get("priority"),
                "confidence": row.get("confidence"),
                "edge_pct": row.get("edge_pct"),
            }
            for row in mapped_rows[:5]
        ],
    }


def summarize_yes_ladder(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    mapped_rows = [row for row in rows if isinstance(row, Mapping)]
    return {
        "generated_at_utc": payload.get("generated_at_utc"),
        "rows": int(summary.get("rows") or len(mapped_rows)),
        "future_micro_candidates": int(summary.get("future_micro_candidates") or 0),
        "by_operator_bucket": dict(summary.get("by_operator_bucket") or {}),
        "by_action": dict(summary.get("by_action") or {}),
        "top": [
            {
                "operator_bucket": row.get("operator_bucket"),
                "action": row.get("action"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "bucket_c": row.get("bucket_c"),
                "edge_pp": row.get("edge_pp"),
                "market_probability": row.get("market_probability"),
            }
            for row in mapped_rows[:5]
        ],
    }


def summarize_auto_bot(payload: Mapping[str, Any]) -> dict[str, Any]:
    config = payload.get("config") if isinstance(payload.get("config"), Mapping) else {}
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return {
        "generated_at_utc": payload.get("generated_at_utc"),
        "mode": config.get("mode") or "unknown",
        "enabled": config.get("enabled"),
        "live_trading_enabled": config.get("live_trading_enabled"),
        "live_confirm_ok": config.get("live_confirm_ok"),
        "live_kill_switch_active": config.get("live_kill_switch_active"),
        "summary": dict(summary),
        "live_budget_usage": payload.get("live_budget_usage") or {},
    }


def summarize_entries(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "rows_tail_count": len(entries),
        "by_mode": count_by(entries, "mode"),
        "by_side": count_by(entries, "side"),
        "last_entry": entries[-1] if entries else None,
    }


def live_component(
    *,
    env: Mapping[str, str],
    live_readiness_payload: Optional[Mapping[str, Any]],
    ledger_rows: Sequence[Mapping[str, Any]],
    now_dt: datetime,
) -> dict[str, Any]:
    cfg = load_auto_bot_config(env)
    readiness = (
        dict(live_readiness_payload)
        if live_readiness_payload
        else live_readiness(load_polymarket_executor_config(env))
    )
    blockers: list[str] = []
    if cfg.mode == "live":
        if readiness.get("status") != "ready":
            blockers.extend(str(item) for item in readiness.get("blockers") or [])
        if not cfg.live_trading_enabled:
            blockers.append("POLYMETEO_LIVE_TRADING_ENABLED=false")
        if cfg.live_confirm != LIVE_CONFIRM_PHRASE:
            blockers.append("POLYMETEO_LIVE_TRADING_CONFIRM_INVALID")
        if cfg.live_kill_switch_path.exists():
            blockers.append(f"kill_switch_active:{cfg.live_kill_switch_path}")
    return {
        "mode": cfg.mode,
        "enabled": cfg.enabled,
        "allowed_sides": list(cfg.allowed_sides),
        "paper_only": cfg.mode != "live" or not cfg.live_trading_enabled,
        "readiness_status": readiness.get("status"),
        "readiness_blockers": readiness.get("blockers") or [],
        "live_flags": {
            "live_trading_enabled": cfg.live_trading_enabled,
            "live_confirm_ok": cfg.live_confirm == LIVE_CONFIRM_PHRASE,
            "kill_switch_active": cfg.live_kill_switch_path.exists(),
            "kill_switch_path": str(cfg.live_kill_switch_path),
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
            "live_allow_low_trust": cfg.live_allow_low_trust,
            "live_require_runtime_healthy": cfg.live_require_runtime_healthy,
            "live_max_runtime_cycle_age_seconds": cfg.live_max_runtime_cycle_age_seconds,
            "notify_telegram_enabled": cfg.notify_telegram_enabled,
        },
        "budget_usage": live_budget_usage(ledger_rows, now=now_dt),
        "blockers": blockers,
    }


def operator_message(payload: Mapping[str, Any]) -> str:
    status = payload.get("status")
    mode = ((payload.get("components") or {}).get("live") or {}).get("mode")
    runtime = ((payload.get("components") or {}).get("runtime") or {})
    live = ((payload.get("components") or {}).get("live") or {})
    if status == "ready":
        return (
            f"Серверный контур работает автономно в режиме {mode}. "
            f"Города свежие: {runtime.get('cities_fresh')}/{runtime.get('cities_total')}. "
            "Реальные деньги заблокированы/разрешены только по live-флагам и budget guard."
        )
    return (
        "Автономный контур требует внимания: "
        + "; ".join(str(item) for item in (payload.get("blockers") or [])[:5])
        + ("." if payload.get("blockers") else "нужен ручной осмотр.")
    )


def render_markdown(payload: Mapping[str, Any]) -> str:
    components = payload.get("components") if isinstance(payload.get("components"), Mapping) else {}
    runtime = components.get("runtime") or {}
    loop = components.get("autobot_loop") or {}
    auto_bot = components.get("auto_bot") or {}
    live = components.get("live") or {}
    shortlist = components.get("shortlist") or {}
    yes_ladder = components.get("yes_ladder") or {}
    entries = components.get("micro_entries") or {}
    blockers = payload.get("blockers") or []
    readiness_blockers = live.get("readiness_blockers") or []

    lines = [
        "# Polymeteo Autonomous Server Status",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Status: **{payload.get('status')}**",
        f"Mode: **{live.get('mode')}**",
        "",
        "## Коротко",
        "",
        operator_message(payload),
        "",
        "## Runtime",
        "",
        f"- Minute runtime: **{runtime.get('status')}**; cities: **{runtime.get('cities_fresh')}/{runtime.get('cities_total')}**",
        f"- Last cycle: `{runtime.get('last_successful_cycle_at')}`; age: `{runtime.get('cycle_age_seconds')}` sec; duration: `{runtime.get('cycle_duration_sec')}` sec",
        f"- Issues: `{runtime.get('issues')}`",
        "",
        "## Auto Loop",
        "",
        f"- Loop: **{loop.get('status')}**; last: `{loop.get('last_timestamp_utc')}`; age: `{loop.get('last_age_minutes')}` min",
        f"- Last run summary: `{loop.get('last_summary')}`",
        "",
        "## Trading Guard",
        "",
        f"- Auto-bot enabled: **{auto_bot.get('enabled')}**; mode: **{auto_bot.get('mode')}**",
        f"- Auto-bot summary: `{auto_bot.get('summary')}`",
        f"- Live readiness: **{live.get('readiness_status')}**",
        f"- Live flags: `{live.get('live_flags')}`",
        f"- Live budget usage: `{live.get('budget_usage')}`",
        "",
        "## Signals",
        "",
        f"- Shortlist rows: **{shortlist.get('rows')}**; by side: `{shortlist.get('by_side')}`; by priority: `{shortlist.get('by_priority')}`",
        f"- YES ladder shadow: **{yes_ladder.get('rows')}** rows; future micro: **{yes_ladder.get('future_micro_candidates')}**; by bucket: `{yes_ladder.get('by_operator_bucket')}`",
        f"- Micro/live ledger tail: `{entries.get('by_mode')}` / `{entries.get('by_side')}`",
        "",
        "## Blockers",
        "",
    ]
    if blockers:
        lines.extend(f"- `{item}`" for item in blockers)
    else:
        lines.append("- none")
    lines.extend(["", "## Live Readiness Blockers", ""])
    if readiness_blockers:
        lines.extend(f"- `{item}`" for item in readiness_blockers)
    else:
        lines.append("- none")
    return "\n".join(lines).rstrip() + "\n"


def run_autonomous_status(
    *,
    env_file: Path = DEFAULT_ENV_FILE,
    minute_snapshot_json: Path = DEFAULT_MINUTE_SNAPSHOT_JSON,
    loop_jsonl: Optional[Path] = None,
    auto_bot_json: Path = AUTO_BOT_REPORT_JSON,
    live_readiness_json: Path = LIVE_READINESS_JSON,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    yes_ladder_json: Path = YES_LADDER_JSON,
    ledger_jsonl: Path = AUTO_BOT_LEDGER_JSONL,
    entries_jsonl: Path = MICRO_LIVE_ENTRIES_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    env = merged_env(env_file)
    selected_loop_jsonl = loop_jsonl
    loop_selection: dict[str, Any] = {}
    if selected_loop_jsonl is None:
        selected_loop_jsonl, loop_selection = select_loop_log(env, now=now_dt)
    minute_snapshot = read_json(minute_snapshot_json, {})
    loop_rows = read_jsonl_tail(selected_loop_jsonl, limit=20)
    auto_bot_payload = read_json(auto_bot_json, {})
    readiness_payload = read_json(live_readiness_json, {})
    shortlist_payload = read_json(shortlist_json, {})
    yes_ladder_payload = read_json(yes_ladder_json, {})
    ledger_rows = read_jsonl_rows(ledger_jsonl)
    entries_rows = read_jsonl_tail(entries_jsonl, limit=50)

    components = {
        "runtime": summarize_minute_runtime(minute_snapshot if isinstance(minute_snapshot, Mapping) else {}),
        "autobot_loop": {
            **summarize_loop(loop_rows, now=now_dt),
            "selection": loop_selection,
        },
        "auto_bot": summarize_auto_bot(auto_bot_payload if isinstance(auto_bot_payload, Mapping) else {}),
        "live": live_component(
            env=env,
            live_readiness_payload=readiness_payload if isinstance(readiness_payload, Mapping) else None,
            ledger_rows=ledger_rows,
            now_dt=now_dt,
        ),
        "shortlist": summarize_shortlist(shortlist_payload if isinstance(shortlist_payload, Mapping) else {}),
        "yes_ladder": summarize_yes_ladder(
            yes_ladder_payload if isinstance(yes_ladder_payload, Mapping) else {}
        ),
        "micro_entries": summarize_entries(entries_rows),
        "env_flags": safe_env_flags(env),
    }

    blockers: list[str] = []
    for name in ("runtime", "autobot_loop", "live"):
        blockers.extend(f"{name}:{item}" for item in components[name].get("blockers", []))
    live = components["live"]
    if live.get("mode") == "live" and live.get("readiness_status") != "ready":
        blockers.append("live_mode_but_executor_not_ready")

    status = "ready" if not blockers else "attention"
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "schema_version": 1,
        "status": status,
        "blockers": blockers,
        "operator_message": "",
        "components": components,
        "source_paths": {
            "env_file": str(env_file),
            "minute_snapshot": str(minute_snapshot_json),
            "loop_log": str(selected_loop_jsonl),
            "auto_bot": str(auto_bot_json),
            "live_readiness": str(live_readiness_json),
            "shortlist": str(shortlist_json),
            "yes_ladder": str(yes_ladder_json),
            "ledger": str(ledger_jsonl),
            "entries": str(entries_jsonl),
        },
    }
    payload["operator_message"] = operator_message(payload)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    args = parser.parse_args()
    payload = run_autonomous_status(
        env_file=args.env_file,
        output_json=args.output_json,
        output_md=args.output_md,
    )
    print(
        "autonomous_status "
        f"status={payload.get('status')} "
        f"blockers={len(payload.get('blockers') or [])} "
        f"report={args.output_md}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
