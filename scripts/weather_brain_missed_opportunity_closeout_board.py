#!/usr/bin/env python3
"""Closeout board for all weather-brain paper-seen rows.

This board is diagnostic only. It scores strict/soft/trial/watch/blocked rows
after truth appears so operators can see what was passed, blocked, or missed.
It never promotes rows and never changes Telegram/live/risk behavior.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
PAPER_HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_missed_opportunity_closeout_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_missed_opportunity_closeout_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_missed_opportunity_closeout_board.csv"

STRICT_PERMISSION = "paper_sim_weather_supported"
SOFT_PERMISSION = "paper_sim_weather_supported_soft"
TRIAL_PERMISSION = "paper_trial_weather_supported"
WATCH_PERMISSION = "paper_watch_only_brain_uncertain"
SUPPORTED_LANES = {STRICT_PERMISSION, SOFT_PERMISSION, TRIAL_PERMISSION}
BLOCKED_PERMISSIONS = {
    "paper_blocked_missing_local_date",
    "paper_review_only_city_quarantine",
    "paper_blocked_by_signal_state",
    "paper_blocked_waiting_near_peak",
    "paper_blocked_after_fact_market_moved",
    "paper_blocked_by_weather_brain",
    "paper_shadow_only_strategy_policy",
}
PAPER_CLOSED_OUTCOMES = {"paper_win", "paper_loss", "paper_blocked_replay_would_win", "paper_blocked_replay_would_lose"}
PRIORITY_2026_06_09_ICAOS = ["CYYZ", "KORD", "KLAX", "KAUS", "KDAL", "KHOU", "KSFO", "KSEA", "MMMX", "EPWA", "KBKF"]
REQUIRED_LINEAGE_FIELDS = [
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "paper_case_history_key",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "candidate_bucket_source",
    "truth_source",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or row.get("source_icao") or "").strip().upper(), str(row.get("local_date") or "").strip())


def latest_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao, local_date = row_key(row)
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        ts = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or row.get("timestamp_utc") or "")
        old = out.get(key) or {}
        old_ts = str(old.get("detected_at_utc") or old.get("snapshot_hour_utc") or old.get("timestamp_utc") or "")
        if key not in out or ts >= old_ts:
            out[key] = row
    return out


def closeout_indexes(payload: Mapping[str, Any]) -> tuple[dict[tuple[str, str], Mapping[str, Any]], dict[str, list[Mapping[str, Any]]]]:
    by_date: dict[tuple[str, str], Mapping[str, Any]] = {}
    by_icao: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao, local_date = row_key(row)
        if not icao:
            continue
        by_icao.setdefault(icao, []).append(row)
        if not local_date:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or "")
        old_ts = str((by_date.get(key) or {}).get("timestamp_utc") or "")
        if key not in by_date or ts >= old_ts:
            by_date[key] = row
    return by_date, by_icao


def case_key(row: Mapping[str, Any]) -> str:
    existing = str(row.get("paper_case_history_key") or "").strip()
    if existing:
        return existing
    parts = [
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
        str(bucket_int(row.get("strategy_bucket")) or ""),
    ]
    return "|".join(parts)


def case_prefix(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
    )


def merged_seen_rows(paper_payload: Mapping[str, Any], history_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    current_with_bucket = {
        case_prefix(row)
        for row in rows(paper_payload)
        if bucket_int(row.get("strategy_bucket")) is not None
    }
    for row in rows(history_payload):
        if (
            bucket_int(row.get("strategy_bucket")) is None
            and str(row.get("side") or "").strip().upper() in {"YES", "NO"}
            and case_prefix(row) in current_with_bucket
        ):
            continue
        key = case_key(row)
        if key:
            by_key[key] = dict(row)
    for row in rows(paper_payload):
        key = case_key(row)
        if key:
            previous = by_key.get(key, {})
            merged = dict(previous)
            merged.update(dict(row))
            merged.setdefault("paper_case_history_key", key)
            if previous:
                merged["history_seen_count"] = previous.get("history_seen_count")
                merged["first_seen_at_utc"] = previous.get("first_seen_at_utc")
            by_key[key] = merged
    return list(by_key.values())


def lane_for(row: Mapping[str, Any]) -> str:
    permission = str(row.get("paper_permission") or row.get("current_paper_permission") or "")
    permissions_seen = {str(value) for value in row.get("paper_permissions_seen_history") or [] if str(value)}
    permissions_seen.add(permission)
    if STRICT_PERMISSION in permissions_seen:
        return "supported_closeout"
    if SOFT_PERMISSION in permissions_seen:
        return "soft_closeout"
    if TRIAL_PERMISSION in permissions_seen:
        return "trial_closeout"
    if WATCH_PERMISSION in permissions_seen:
        return "missed_opportunity_closeout"
    if permissions_seen & BLOCKED_PERMISSIONS:
        return "blocked_seen_closeout"
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    preflip_status = str(row.get("preflip_signal_status") or "")
    timing_label = str(row.get("paper_timing_label") or "")
    if diagnostic_class and diagnostic_class != "passed":
        return "blocked_seen_closeout"
    if preflip_status in {"cancelled", "weakened", "not_active"} or timing_label in {"late_hold", "too_early_preheat"}:
        return "blocked_seen_closeout"
    return "missed_opportunity_closeout"


def truth_bucket_from_closeout(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("actual_market_bucket") or row.get("actual_bucket") or row.get("truth_bucket"))


def direction_win(*, side: str, strategy_bucket: int | None, truth_bucket: int | None) -> bool | None:
    if strategy_bucket is None or truth_bucket is None:
        return None
    normalized = side.upper()
    if normalized == "YES":
        return truth_bucket == strategy_bucket
    if normalized == "NO":
        return truth_bucket != strategy_bucket
    return None


def lineage_value(row: Mapping[str, Any], field: str, *, truth_source: str | None) -> Any:
    if field == "candidate_bucket_source":
        return row.get("candidate_bucket_source") or row.get("preflip_bucket_used_source")
    if field == "truth_source":
        return truth_source
    return row.get(field)


def strategy_bucket_missing_class(row: Mapping[str, Any]) -> str | None:
    if row.get("strategy_bucket") not in (None, "", [], {}):
        return row.get("strategy_bucket_missing_class")
    side = str(row.get("side") or "").strip().upper()
    if side in {"WAIT", "DO_NOT_TOUCH", "OBSERVE", "WATCH"}:
        return "strategy_bucket_missing_non_trade_diagnostic"
    if side in {"YES", "NO"}:
        return "strategy_bucket_missing_trade_gap"
    return "strategy_bucket_missing_unknown_side"


def classify_closeout(
    row: Mapping[str, Any],
    *,
    truth: Mapping[str, Any],
    closeout: Mapping[str, Any],
    closeout_by_icao: Mapping[str, list[Mapping[str, Any]]],
    today: date,
) -> tuple[str, str, int | None, str | None]:
    icao, local_date = row_key(row)
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    truth_source = str(truth.get("truth_source") or "").strip() or None
    if truth_bucket is not None and str(truth.get("audit_verdict") or "") != "pending_truth":
        return "closed_scored", "truth audit has usable truth bucket", truth_bucket, truth_source or "weather_brain_truth_audit"
    local_dt = parse_date(local_date)
    if truth:
        if local_dt is not None and local_dt >= today:
            return "pending_open_day", "truth audit has exact-date pending row for open/current day", None, truth_source
        return "missing_truth_source", "truth audit has exact-date pending row but no usable bucket/source", None, truth_source
    closeout_bucket = truth_bucket_from_closeout(closeout)
    closeout_status = str(closeout.get("status") or "")
    if closeout_bucket is not None and closeout_status in {"win", "loss", "closed"}:
        return "closed_scored", "thermal closeout has closed bucket", closeout_bucket, "thermal_core_paper_order_closeout"
    if not icao or not local_date:
        return "missing_lineage", "missing ICAO/local_date join keys", None, truth_source
    if local_dt is not None and local_dt >= today:
        return "pending_open_day", "local_date is today or future", None, truth_source
    if closeout:
        status = str(closeout.get("status") or "unknown")
        basis = str(closeout.get("resolution_basis") or "")
        if status == "pending_closeout" and basis:
            return "missing_closeout", f"closeout pending: {basis}", None, truth_source
        return "missing_closeout", f"closeout status={status}; bucket unavailable", None, truth_source
    if closeout_by_icao.get(icao):
        dates = sorted({str(item.get("local_date") or "") for item in closeout_by_icao.get(icao, []) if item.get("local_date")})
        return "date_mismatch", f"no closeout for {local_date}; closeout has dates={dates[-5:]}", None, truth_source
    return "missing_truth_source", "no truth/closeout row for this ICAO/local_date", None, truth_source


def scored_row(
    row: Mapping[str, Any],
    *,
    truth: Mapping[str, Any],
    closeout: Mapping[str, Any],
    closeout_by_icao: Mapping[str, list[Mapping[str, Any]]],
    settlement: Mapping[str, Any],
    today: date,
) -> dict[str, Any]:
    icao, local_date = row_key(row)
    status, detail, truth_bucket, truth_source = classify_closeout(
        row,
        truth=truth,
        closeout=closeout,
        closeout_by_icao=closeout_by_icao,
        today=today,
    )
    side = str(row.get("side") or "").upper()
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    diagnostic_win = direction_win(side=side, strategy_bucket=strategy_bucket, truth_bucket=truth_bucket)
    paper_outcome = str(row.get("paper_outcome") or row.get("historical_paper_outcome") or "")
    paper_permission = str(row.get("paper_permission") or row.get("current_paper_permission") or "")
    paper_pnl = safe_float(row.get("paper_pnl_usd") if row.get("paper_pnl_usd") is not None else row.get("historical_paper_pnl_usd"))
    diagnostic_pnl = paper_pnl if paper_permission in SUPPORTED_LANES and paper_outcome in PAPER_CLOSED_OUTCOMES else None
    if paper_outcome == "paper_win":
        diagnostic_win = True
    elif paper_outcome == "paper_loss":
        diagnostic_win = False
    elif paper_outcome == "paper_blocked_replay_would_win":
        diagnostic_win = True
    elif paper_outcome == "paper_blocked_replay_would_lose":
        diagnostic_win = False

    missing_lineage = [
        field
        for field in REQUIRED_LINEAGE_FIELDS
        if lineage_value(row, field, truth_source=truth_source) in (None, "", [], {})
    ]
    missing_bucket_class = strategy_bucket_missing_class(row)
    critical_missing = set(missing_lineage) & {"icao", "local_date", "strategy", "side"}
    if "strategy_bucket" in missing_lineage and missing_bucket_class != "strategy_bucket_missing_non_trade_diagnostic":
        critical_missing.add("strategy_bucket")
    local_dt = parse_date(local_date)
    is_historical = local_dt is not None and local_dt < today
    lineage_gap_scope = "joinable"
    if critical_missing:
        lineage_gap_scope = "current_unjoinable_lineage_gap"
        if is_historical:
            lineage_gap_scope = "historical_unrecoverable_lineage_gap"
    return {
        "lane": lane_for(row),
        "closeout_status": status,
        "pending_reason": status if status != "closed_scored" else None,
        "closeout_detail": detail,
        "icao": icao,
        "city": row.get("city"),
        "local_date": local_date or None,
        "strategy": row.get("strategy"),
        "source_board": row.get("source_board"),
        "side": side,
        "strategy_bucket": strategy_bucket,
        "strategy_bucket_missing_class": missing_bucket_class,
        "paper_case_history_key": row.get("paper_case_history_key") or case_key(row),
        "paper_permission": paper_permission,
        "base_paper_permission": row.get("base_paper_permission"),
        "most_conservative_permission_seen": row.get("most_conservative_permission_seen"),
        "paper_case_permissions_seen": row.get("paper_case_permissions_seen") or row.get("paper_permissions_seen_history"),
        "paper_outcome": paper_outcome or None,
        "paper_win": row.get("paper_win") if row.get("paper_win") is not None else row.get("historical_paper_win"),
        "paper_pnl_usd": paper_pnl,
        "diagnostic_win": diagnostic_win,
        "diagnostic_pnl_usd": diagnostic_pnl,
        "diagnostic_price_status": "paper_price_available" if diagnostic_pnl is not None else "price_unavailable_direction_only",
        "truth_bucket": truth_bucket,
        "truth_source": truth_source,
        "truth_audit_verdict": truth.get("audit_verdict") or row.get("truth_audit_verdict"),
        "closeout_bucket": truth_bucket_from_closeout(closeout),
        "closeout_source_status": closeout.get("status"),
        "closeout_basis": closeout.get("resolution_basis"),
        "settlement_match_status": settlement.get("source_match_status"),
        "settlement_event_closed": settlement.get("event_closed"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
        "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
        "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
        "paper_timing_label": row.get("paper_timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "candidate_bucket_source": row.get("candidate_bucket_source") or row.get("preflip_bucket_used_source"),
        "preflip_bucket_used_source": row.get("preflip_bucket_used_source"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "missing_lineage_fields": missing_lineage,
        "lineage_joinable": not critical_missing,
        "lineage_gap_scope": lineage_gap_scope,
        "active_lineage_repair_required": bool(critical_missing) and not is_historical,
        "promotion_allowed_by_this_board": False,
        "tg_eligible_by_this_board": False,
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def closed_performance(rows_in: list[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows_in if row.get("closeout_status") == "closed_scored"]
    wins = sum(1 for row in closed if row.get("diagnostic_win") is True)
    losses = sum(1 for row in closed if row.get("diagnostic_win") is False)
    pnl_rows = [row for row in closed if row.get("diagnostic_pnl_usd") is not None]
    pnl = round(sum(safe_float(row.get("diagnostic_pnl_usd"), 0.0) or 0.0 for row in pnl_rows), 4)
    return {
        "closed_rows": len(closed),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "pnl_usd": pnl,
        "pnl_rows": len(pnl_rows),
    }


def summarize(out_rows: list[Mapping[str, Any]], *, today: date) -> dict[str, Any]:
    by_lane = Counter(str(row.get("lane")) for row in out_rows)
    by_status = Counter(str(row.get("closeout_status")) for row in out_rows)
    by_lane_status = Counter(f"{row.get('lane')}:{row.get('closeout_status')}" for row in out_rows)
    missing_lineage_by_field: Counter[str] = Counter()
    missing_strategy_bucket_by_class: Counter[str] = Counter()
    for row in out_rows:
        for field in row.get("missing_lineage_fields") or []:
            missing_lineage_by_field[str(field)] += 1
        if "strategy_bucket" in (row.get("missing_lineage_fields") or []):
            missing_strategy_bucket_by_class[str(row.get("strategy_bucket_missing_class") or "strategy_bucket_missing_unknown")] += 1
    lane_perf = {
        lane: closed_performance([row for row in out_rows if row.get("lane") == lane])
        for lane in ["supported_closeout", "soft_closeout", "trial_closeout", "blocked_seen_closeout", "missed_opportunity_closeout"]
    }
    priority_rows = [
        row
        for row in out_rows
        if row.get("local_date") == "2026-06-09" and str(row.get("icao") or "").upper() in PRIORITY_2026_06_09_ICAOS
    ]
    stale_rows = [
        row
        for row in out_rows
        if parse_date(row.get("local_date")) is not None and parse_date(row.get("local_date")) < today
    ]
    current_unjoinable_rows = [
        row
        for row in out_rows
        if row.get("lineage_joinable") is not True and row.get("lineage_gap_scope") == "current_unjoinable_lineage_gap"
    ]
    historical_unrecoverable_rows = [
        row
        for row in out_rows
        if row.get("lineage_joinable") is not True and row.get("lineage_gap_scope") == "historical_unrecoverable_lineage_gap"
    ]
    return {
        "rows": len(out_rows),
        "by_lane": dict(by_lane),
        "by_closeout_status": dict(by_status),
        "by_lane_closeout_status": dict(by_lane_status),
        "closed_rows": sum(1 for row in out_rows if row.get("closeout_status") == "closed_scored"),
        "missing_truth_source_rows": by_status.get("missing_truth_source", 0),
        "pending_open_day_rows": by_status.get("pending_open_day", 0),
        "missing_closeout_rows": by_status.get("missing_closeout", 0),
        "date_mismatch_rows": by_status.get("date_mismatch", 0),
        "ready_to_score_rows": 0,
        "joinable_rows": sum(1 for row in out_rows if row.get("lineage_joinable") is True),
        "unjoinable_rows": sum(1 for row in out_rows if row.get("lineage_joinable") is not True),
        "current_unjoinable_rows": len(current_unjoinable_rows),
        "historical_unrecoverable_rows": len(historical_unrecoverable_rows),
        "stale_local_date_rows": len(stale_rows),
        "lineage_missing_by_field": dict(missing_lineage_by_field),
        "missing_strategy_bucket_by_class": dict(missing_strategy_bucket_by_class),
        "historical_unrecoverable_lineage_gaps": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "side", "strategy_bucket", "paper_case_history_key", "closeout_status", "closeout_detail"]}
            for row in historical_unrecoverable_rows
        ][:20],
        "current_unjoinable_lineage_gaps": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "side", "strategy_bucket", "paper_case_history_key", "closeout_status", "closeout_detail"]}
            for row in current_unjoinable_rows
        ][:20],
        "closed_performance_by_lane": lane_perf,
        "blocked_seen_closed_rows": lane_perf["blocked_seen_closeout"]["closed_rows"],
        "missed_opportunity_closed_rows": lane_perf["missed_opportunity_closeout"]["closed_rows"],
        "trial_closed_rows": lane_perf["trial_closeout"]["closed_rows"],
        "supported_closed_rows": lane_perf["supported_closeout"]["closed_rows"],
        "soft_closed_rows": lane_perf["soft_closeout"]["closed_rows"],
        "priority_2026_06_09_rows": len(priority_rows),
        "priority_2026_06_09_by_status": dict(Counter(str(row.get("closeout_status")) for row in priority_rows)),
        "priority_2026_06_09_by_icao": dict(Counter(str(row.get("icao")) for row in priority_rows)),
        "top_missing_truth_source": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "side", "strategy_bucket", "closeout_detail"]}
            for row in out_rows
            if row.get("closeout_status") == "missing_truth_source"
        ][:20],
        "top_closed_blocked_or_missed": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "side", "strategy_bucket", "diagnostic_win", "truth_bucket", "diagnostic_blocker_reason_group"]}
            for row in out_rows
            if row.get("lane") in {"blocked_seen_closeout", "missed_opportunity_closeout"} and row.get("closeout_status") == "closed_scored"
        ][:20],
        "promotion_allowed_by_this_board": False,
        "tg_eligible_by_this_board": False,
        "next_action": next_action(out_rows),
    }


def next_action(out_rows: list[Mapping[str, Any]]) -> str:
    if any(row.get("lineage_gap_scope") == "current_unjoinable_lineage_gap" for row in out_rows):
        return "repair current unjoinable lineage gaps before using missed-opportunity diagnostics"
    if any(row.get("closeout_status") == "missing_truth_source" for row in out_rows):
        return "backfill missing truth/settlement sources for past seen rows; do not promote missed-opportunity evidence"
    if any(row.get("closeout_status") == "missing_closeout" for row in out_rows):
        return "repair closeout source coverage for listed past rows"
    if any(row.get("closeout_status") == "pending_open_day" for row in out_rows):
        return "wait for open-day truth, then rebuild truth audit and missed-opportunity closeout"
    return "diagnostic closeout coverage OK; keep strict money-lane decisions on supported boards only"


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    paper_history_json: Path = PAPER_HISTORY_JSON,
    truth_json: Path = TRUTH_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    generated_at_utc: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    run_today = today or datetime.now(timezone.utc).date()
    paper_payload = read_json(paper_json)
    history_payload = read_json(paper_history_json)
    truth_by_date = latest_by_icao_date(read_json(truth_json))
    closeout_by_date, closeout_by_icao = closeout_indexes(read_json(closeout_json))
    settlement_by_date = latest_by_icao_date(read_json(settlement_json))

    out_rows: list[dict[str, Any]] = []
    for row in merged_seen_rows(paper_payload, history_payload):
        icao, local_date = row_key(row)
        key = (icao, local_date)
        out_rows.append(
            scored_row(
                row,
                truth=truth_by_date.get(key, {}),
                closeout=closeout_by_date.get(key, {}),
                closeout_by_icao=closeout_by_icao,
                settlement=settlement_by_date.get(key, {}),
                today=run_today,
            )
        )
    lane_order = {
        "supported_closeout": 0,
        "soft_closeout": 1,
        "trial_closeout": 2,
        "missed_opportunity_closeout": 3,
        "blocked_seen_closeout": 4,
    }
    status_order = {"closed_scored": 0, "missing_truth_source": 1, "missing_closeout": 2, "date_mismatch": 3, "pending_open_day": 4}
    out_rows.sort(
        key=lambda row: (
            lane_order.get(str(row.get("lane")), 9),
            status_order.get(str(row.get("closeout_status")), 9),
            str(row.get("icao")),
            str(row.get("local_date")),
            str(row.get("strategy")),
            str(row.get("strategy_bucket")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_missed_opportunity_closeout_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows, today=run_today),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "priority_2026_06_09_icaos": PRIORITY_2026_06_09_ICAOS,
        },
        "source_paths": {
            "paper_json": str(paper_json),
            "paper_history_json": str(paper_history_json),
            "truth_json": str(truth_json),
            "closeout_json": str(closeout_json),
            "settlement_json": str(settlement_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Missed Opportunity Closeout Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **diagnostic-only closeout for all paper-seen rows**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By lane: `{s.get('by_lane')}`",
        f"- By closeout status: `{s.get('by_closeout_status')}`",
        f"- Blocked-seen closed rows: **{s.get('blocked_seen_closed_rows')}**",
        f"- Missed-opportunity closed rows: **{s.get('missed_opportunity_closed_rows')}**",
        f"- Missing truth source rows: **{s.get('missing_truth_source_rows')}**",
        f"- Missing closeout rows: **{s.get('missing_closeout_rows')}**",
        f"- Priority 2026-06-09 status: `{s.get('priority_2026_06_09_by_status')}`",
        f"- Lineage missing: `{s.get('lineage_missing_by_field')}`",
        f"- Current unjoinable lineage gaps: **{s.get('current_unjoinable_rows')}**",
        f"- Historical unrecoverable lineage gaps: **{s.get('historical_unrecoverable_rows')}**",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Lane | Status | ICAO | Date | Strategy | Side | Bucket | Permission | Win | Truth | Detail |",
        "|---|---|---:|---:|---|---:|---:|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {lane} | {status} | `{icao}` | {date} | {strategy} | {side} | {bucket} | {permission} | {win} | {truth} | {detail} |".format(
                lane=row.get("lane"),
                status=row.get("closeout_status"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                permission=row.get("paper_permission"),
                win=row.get("diagnostic_win"),
                truth=row.get("truth_bucket"),
                detail=row.get("closeout_detail"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lane",
    "closeout_status",
    "pending_reason",
    "closeout_detail",
    "icao",
    "city",
    "local_date",
    "strategy",
    "source_board",
    "side",
    "strategy_bucket",
    "paper_case_history_key",
    "paper_permission",
    "base_paper_permission",
    "most_conservative_permission_seen",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "diagnostic_win",
    "diagnostic_pnl_usd",
    "diagnostic_price_status",
    "truth_bucket",
    "truth_source",
    "truth_audit_verdict",
    "closeout_bucket",
    "closeout_source_status",
    "closeout_basis",
    "settlement_match_status",
    "weather_brain_gate",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
    "diagnostic_blocker_reason_group",
    "paper_timing_label",
    "preflip_signal_status",
    "candidate_bucket_source",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "lineage_joinable",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_missed_opportunity_closeout_board(
    *,
    paper_json: Path = PAPER_JSON,
    paper_history_json: Path = PAPER_HISTORY_JSON,
    truth_json: Path = TRUTH_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        paper_json=paper_json,
        paper_history_json=paper_history_json,
        truth_json=truth_json,
        closeout_json=closeout_json,
        settlement_json=settlement_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_missed_opportunity_closeout_board()
    print(f"weather_brain_missed_opportunity_closeout_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
