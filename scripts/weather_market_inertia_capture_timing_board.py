#!/usr/bin/env python3
"""Timing board for market-inertia raw upper-NO capture.

The board explains whether the read-only early-capture loop is seeing cheap
upper-NO shapes early enough, or only after they become late/after-fact
artifacts. It does not promote rows, send Telegram, change risk/live flags, or
place orders.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
QUOTE_CAPTURE_JSON = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.json"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
FAST_QUOTE_RADAR_JSONL = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.jsonl"

LOOP_LOG = BASE_DIR / "logs" / "weather_market_inertia_early_capture_loop.log"
DAYTIME_TRIGGER_LOG = BASE_DIR / "logs" / "weather_market_inertia_daytime_runner.log"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_capture_timing_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_capture_timing_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_capture_timing_board.csv"

EARLIER_AFTER_FACT_MINUTES = 30
EARLIER_LATE_MINUTES = 15
PREOPEN_SUCCESS_MAX_MINUTES_AFTER_WINDOW_START = 15
KYIV_TZ = ZoneInfo("Europe/Kyiv")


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


def read_jsonl(path: Path, *, max_lines: int = 5000) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    for line in lines[-max_lines:]:
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, Mapping):
            out.append(payload)
    return out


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


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.replace(microsecond=0).isoformat() if dt else None


def kyiv_dt(value: Any) -> datetime | None:
    parsed = parse_dt(value)
    return parsed.astimezone(KYIV_TZ) if parsed else None


def parse_hour_window(value: Any) -> tuple[int, int] | None:
    match = re.search(r"(?P<start>\d{2}):00-(?P<end>\d{2}):00", str(value or ""))
    if not match:
        return None
    return int(match.group("start")), int(match.group("end"))


def window_bounds_for_generated_day(window: str, generated_at_utc: str | None) -> tuple[datetime, datetime] | None:
    parsed = parse_hour_window(window)
    generated_kyiv = kyiv_dt(generated_at_utc or now_utc())
    if parsed is None or generated_kyiv is None:
        return None
    start_hour, end_hour = parsed
    start = generated_kyiv.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    end = generated_kyiv.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def ranges_overlap(left_start: datetime, left_end: datetime, right_start: datetime, right_end: datetime) -> bool:
    return left_start <= right_end and right_start <= left_end


def first_snapshot_for_window(
    radar_history_rows: Sequence[Mapping[str, Any]],
    *,
    top_icaos: Any,
    window_bounds: tuple[datetime, datetime] | None,
) -> Mapping[str, Any] | None:
    icaos = {str(icao).strip().upper() for icao in top_icaos if str(icao).strip()} if isinstance(top_icaos, list) else set()
    if not icaos or window_bounds is None:
        return None
    start, end = window_bounds
    candidates: list[tuple[datetime, Mapping[str, Any]]] = []
    for row in radar_history_rows:
        if str(row.get("icao") or "").strip().upper() not in icaos:
            continue
        snapshot_kyiv = kyiv_dt(row.get("snapshot_at_utc"))
        if snapshot_kyiv is None or not (start <= snapshot_kyiv <= end):
            continue
        candidates.append((snapshot_kyiv, row))
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1] if candidates else None


def first_snapshot_context(
    row: Mapping[str, Any] | None,
    window_bounds: tuple[datetime, datetime] | None,
) -> dict[str, Any]:
    if row is None:
        return {
            "first_radar_snapshot_at_kyiv": None,
            "first_radar_snapshot_minutes_after_window_start": None,
            "first_radar_status": None,
            "first_seed_signal_status": None,
            "first_seed_timing_label": None,
            "first_live_no_price": None,
            "first_snapshot_read": "no_radar_snapshot_inside_window",
            "preopen_result": "waiting_for_first_window_snapshot",
        }
    snapshot_kyiv = kyiv_dt(row.get("snapshot_at_utc"))
    minutes_after_start = (
        round((snapshot_kyiv - window_bounds[0]).total_seconds() / 60, 2)
        if snapshot_kyiv is not None and window_bounds is not None
        else None
    )
    radar_status = str(row.get("radar_status") or "")
    signal_status = str(row.get("seed_signal_status") or "")
    if radar_status == "cheap_no_visible":
        read = "first_snapshot_still_cheap"
    elif signal_status in {"cancelled", "not_active"}:
        read = "first_snapshot_signal_already_blocked"
    elif radar_status == "no_not_cheap_now":
        read = "first_snapshot_already_repriced"
    else:
        read = "first_snapshot_needs_review"
    if read == "first_snapshot_still_cheap":
        preopen_result = "preopen_success_cheap_visible"
    elif (
        minutes_after_start is not None
        and minutes_after_start <= PREOPEN_SUCCESS_MAX_MINUTES_AFTER_WINDOW_START
        and signal_status not in {"cancelled", "not_active"}
    ):
        preopen_result = "preopen_timing_improved_wait_signal"
    elif read in {"first_snapshot_signal_already_blocked", "first_snapshot_already_repriced"}:
        preopen_result = "preopen_still_late_or_blocked"
    else:
        preopen_result = "preopen_needs_review"
    return {
        "first_radar_snapshot_at_kyiv": iso(snapshot_kyiv),
        "first_radar_snapshot_minutes_after_window_start": minutes_after_start,
        "first_radar_status": row.get("radar_status"),
        "first_seed_signal_status": row.get("seed_signal_status"),
        "first_seed_timing_label": row.get("seed_timing_label"),
        "first_live_no_price": row.get("entry_no_price"),
        "first_snapshot_read": read,
        "preopen_result": preopen_result,
    }


def case_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            "NO",
            str(bucket_int(row.get("strategy_bucket")) or ""),
        ]
    )


def loop_log_summary(path: Path = LOOP_LOG) -> dict[str, Any]:
    if not path.exists():
        return {
            "log_present": False,
            "trigger_runs": 0,
            "skipped_high_load": 0,
            "last_event_at_utc": None,
            "latest_session_started_at_utc": None,
            "latest_session_interval_seconds": None,
            "latest_session_max_runs": None,
            "latest_session_max_load_1m": None,
            "latest_session_trigger_runs": 0,
            "latest_session_skipped_high_load": 0,
            "latest_session_last_event_at_utc": None,
            "latest_trigger_started_at_utc": None,
            "latest_trigger_done_at_utc": None,
            "latest_trigger_duration_seconds": None,
            "latest_trigger_in_progress": False,
            "latest_completed_trigger_started_at_utc": None,
            "latest_completed_trigger_done_at_utc": None,
            "latest_completed_trigger_duration_seconds": None,
        }
    trigger_runs = 0
    skipped = 0
    last_dt: datetime | None = None
    latest_session_started_at: datetime | None = None
    latest_session_interval_seconds: int | None = None
    latest_session_max_runs: int | None = None
    latest_session_max_load_1m: float | None = None
    latest_session_trigger_runs = 0
    latest_session_skipped = 0
    latest_session_last_dt: datetime | None = None
    latest_trigger_started_at: datetime | None = None
    latest_trigger_done_at: datetime | None = None
    current_trigger_started_at: datetime | None = None
    latest_completed_trigger_started_at: datetime | None = None
    latest_completed_trigger_done_at: datetime | None = None
    event_pattern = re.compile(r"^\[(?P<ts>[^\]]+)\].*(?P<event>trigger_start|trigger_done|skipped_high_load)")
    start_pattern = re.compile(
        r"^\[(?P<ts>[^\]]+)\].*market_inertia_early_capture_loop start "
        r"interval=(?P<interval>\d+)s max_runs=(?P<max_runs>\d+) max_load_1m=(?P<max_load>[0-9.]+)"
    )
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        lines = []
    for line in lines:
        start_match = start_pattern.search(line)
        if start_match:
            latest_session_started_at = parse_dt(start_match.group("ts"))
            latest_session_interval_seconds = int(start_match.group("interval"))
            latest_session_max_runs = int(start_match.group("max_runs"))
            latest_session_max_load_1m = safe_float(start_match.group("max_load"))
            latest_session_trigger_runs = 0
            latest_session_skipped = 0
            latest_session_last_dt = latest_session_started_at
            continue
        match = event_pattern.search(line)
        if not match:
            continue
        event = match.group("event")
        event_dt = parse_dt(match.group("ts"))
        if event == "trigger_start":
            current_trigger_started_at = event_dt
            latest_trigger_started_at = event_dt or latest_trigger_started_at
            last_dt = event_dt or last_dt
            continue
        trigger_runs += int(event == "trigger_done")
        skipped += int(event == "skipped_high_load")
        last_dt = event_dt or last_dt
        if event == "trigger_done":
            latest_completed_trigger_started_at = current_trigger_started_at
            latest_completed_trigger_done_at = event_dt
            latest_trigger_done_at = event_dt or latest_trigger_done_at
            current_trigger_started_at = None
        if latest_session_started_at is None and event_dt is not None:
            latest_session_started_at = event_dt
            latest_session_last_dt = event_dt
        if latest_session_started_at:
            latest_session_trigger_runs += int(event == "trigger_done")
            latest_session_skipped += int(event == "skipped_high_load")
            latest_session_last_dt = event_dt or latest_session_last_dt
    latest_trigger_duration_seconds = (
        round((latest_trigger_done_at - latest_trigger_started_at).total_seconds(), 3)
        if latest_trigger_started_at and latest_trigger_done_at and latest_trigger_done_at >= latest_trigger_started_at
        else None
    )
    latest_completed_trigger_duration_seconds = (
        round((latest_completed_trigger_done_at - latest_completed_trigger_started_at).total_seconds(), 3)
        if latest_completed_trigger_started_at
        and latest_completed_trigger_done_at
        and latest_completed_trigger_done_at >= latest_completed_trigger_started_at
        else None
    )
    return {
        "log_present": True,
        "trigger_runs": trigger_runs,
        "skipped_high_load": skipped,
        "last_event_at_utc": iso(last_dt),
        "latest_session_started_at_utc": iso(latest_session_started_at),
        "latest_session_interval_seconds": latest_session_interval_seconds,
        "latest_session_max_runs": latest_session_max_runs,
        "latest_session_max_load_1m": latest_session_max_load_1m,
        "latest_session_trigger_runs": latest_session_trigger_runs,
        "latest_session_skipped_high_load": latest_session_skipped,
        "latest_session_last_event_at_utc": iso(latest_session_last_dt),
        "latest_trigger_started_at_utc": iso(latest_trigger_started_at),
        "latest_trigger_done_at_utc": iso(latest_trigger_done_at),
        "latest_trigger_duration_seconds": latest_trigger_duration_seconds,
        "latest_trigger_in_progress": bool(
            current_trigger_started_at and (latest_trigger_done_at is None or current_trigger_started_at > latest_trigger_done_at)
        ),
        "latest_completed_trigger_started_at_utc": iso(latest_completed_trigger_started_at),
        "latest_completed_trigger_done_at_utc": iso(latest_completed_trigger_done_at),
        "latest_completed_trigger_duration_seconds": latest_completed_trigger_duration_seconds,
    }


def daytime_trigger_log_summary(path: Path = DAYTIME_TRIGGER_LOG) -> dict[str, Any]:
    if not path.exists():
        return {
            "log_present": False,
            "trigger_status_done": 0,
            "trigger_status_lock_busy_skip": 0,
            "trigger_status_failed": 0,
            "trigger_status_last_event_at_utc": None,
        }
    done = 0
    lock_busy = 0
    failed = 0
    last_dt: datetime | None = None
    start_pattern = re.compile(r"^=== (?P<ts>\S+) weather_market_inertia_daytime_trigger start ===")
    status_pattern = re.compile(r"weather_market_inertia_daytime_trigger status=(?P<status>\S+)")
    current_dt: datetime | None = None
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        lines = []
    for line in lines:
        start_match = start_pattern.search(line)
        if start_match:
            current_dt = parse_dt(start_match.group("ts"))
            continue
        status_match = status_pattern.search(line)
        if not status_match:
            continue
        status = status_match.group("status")
        done += int(status == "done")
        lock_busy += int(status == "lock_busy_skip")
        failed += int(status == "failed")
        last_dt = current_dt or last_dt
    return {
        "log_present": True,
        "trigger_status_done": done,
        "trigger_status_lock_busy_skip": lock_busy,
        "trigger_status_failed": failed,
        "trigger_status_last_event_at_utc": iso(last_dt),
    }


def timing_status(row: Mapping[str, Any]) -> str:
    capture = str(row.get("capture_status") or row.get("quote_capture_status") or "")
    permission = str(row.get("paper_permission") or "")
    closeout = str(row.get("closeout_status") or "")
    watch = str(row.get("watch_status") or "")
    if capture == "raw_quote_visible" or watch == "watch":
        return "early_visible"
    if capture == "blocked_after_fact" or permission == "paper_blocked_after_fact_market_moved":
        return "after_fact"
    if capture == "blocked_late_hold" or "late" in str(row.get("capture_blocker_reason") or ""):
        return "late"
    if watch == "pre_cancelled_reprice_focus":
        return "signal_state_blocked"
    if closeout in {"raw_watch_win", "raw_watch_loss", "pending_truth"}:
        return "after_fact"
    if capture == "blocked_signal_state":
        return "signal_state_blocked"
    return "unknown"


def recommended_start(first_seen: datetime | None, status: str) -> tuple[str, str | None]:
    if status == "after_fact":
        target = first_seen - timedelta(minutes=EARLIER_AFTER_FACT_MINUTES) if first_seen else None
        return "start_at_least_30m_before_first_seen", iso(target)
    if status == "late":
        target = first_seen - timedelta(minutes=EARLIER_LATE_MINUTES) if first_seen else None
        return "start_at_least_15m_before_first_seen", iso(target)
    if status == "early_visible":
        return "keep_current_window_and_collect_closeout", iso(first_seen)
    if status == "signal_state_blocked":
        target = first_seen - timedelta(minutes=EARLIER_LATE_MINUTES) if first_seen else None
        return "capture_before_signal_cancels", iso(target)
    return "collect_more_timing_evidence", iso(first_seen)


def next_action_for(status: str, entry_no_price: float | None) -> str:
    if entry_no_price is not None and entry_no_price < 0.005:
        return "verify_micro_price_liquidity_before_any_promotion"
    if status == "after_fact":
        return "move read-only capture earlier for this city and keep separated from live gates"
    if status == "late":
        return "run read-only capture before late_hold/cancelled state dominates"
    if status == "early_visible":
        return "track truth closeout; do not promote before sample and liquidity checks"
    if status == "signal_state_blocked":
        return "audit why pre-flip signal cancels before paper collection"
    return "collect more read-only timing samples"


def source_rows(
    raw_closeout_payload: Mapping[str, Any],
    quote_capture_payload: Mapping[str, Any],
    early_watch_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in rows(raw_closeout_payload):
        key = case_key(row)
        if key:
            merged[key] = dict(row)
    quote_generated = str(quote_capture_payload.get("generated_at_utc") or "")
    for row in rows(quote_capture_payload):
        key = case_key(row)
        if not key:
            continue
        out = merged.setdefault(key, dict(row))
        out.update({f"quote_{k}": v for k, v in row.items() if k in {"capture_status", "capture_blocker_reason"}})
        out.setdefault("capture_status", row.get("capture_status"))
        out.setdefault("capture_blocker_reason", row.get("capture_blocker_reason"))
        out.setdefault("first_seen_at_utc", quote_generated)
        out.setdefault("last_seen_at_utc", quote_generated)
    early_generated = str(early_watch_payload.get("generated_at_utc") or "")
    for row in rows(early_watch_payload):
        key = case_key(row)
        if not key:
            continue
        out = merged.setdefault(key, dict(row))
        out.setdefault("watch_status", row.get("watch_status"))
        out.setdefault("first_seen_at_utc", early_generated)
        out.setdefault("last_seen_at_utc", early_generated)
    return list(merged.values())


def focus_window_coverage(
    early_watch_payload: Mapping[str, Any],
    loop_summary: Mapping[str, Any],
    generated_at_utc: str | None,
    radar_history_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    early_summary = early_watch_payload.get("summary") if isinstance(early_watch_payload.get("summary"), Mapping) else {}
    plan_rows: list[Mapping[str, Any]] = []
    for field, source in (
        ("active_cheap_quote_focus_window_plan", "active_cheap_quote_focus"),
        ("pre_cancelled_reprice_focus_window_plan", "pre_cancelled_reprice_focus"),
    ):
        value = early_summary.get(field)
        if not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, Mapping):
                plan_rows.append({**dict(item), "focus_plan_source": source})
    if not plan_rows:
        return []

    session_start = kyiv_dt(loop_summary.get("latest_session_started_at_utc"))
    session_end = kyiv_dt(loop_summary.get("latest_session_last_event_at_utc")) or session_start
    generated_kyiv = kyiv_dt(generated_at_utc or now_utc())
    coverage: list[dict[str, Any]] = []

    for item in plan_rows:
        if not isinstance(item, Mapping):
            continue
        kyiv_window = str(item.get("recommended_kyiv_watch_window") or "")
        bounds = window_bounds_for_generated_day(kyiv_window, generated_at_utc)
        first_snapshot = first_snapshot_for_window(
            radar_history_rows,
            top_icaos=item.get("top_icaos"),
            window_bounds=bounds,
        )
        snapshot_context = first_snapshot_context(first_snapshot, bounds)
        covered = bool(session_start and session_end and bounds and ranges_overlap(session_start, session_end, bounds[0], bounds[1]))
        if covered:
            status = "covered_by_latest_session"
            if snapshot_context.get("first_snapshot_read") == "first_snapshot_signal_already_blocked":
                next_action = "start bounded read-only capture before this window opens; first radar snapshot was already signal-blocked"
            elif snapshot_context.get("first_snapshot_read") == "first_snapshot_already_repriced":
                next_action = "start bounded read-only capture earlier inside this window; first radar snapshot was already repriced"
            else:
                next_action = "review captured rows from this window before widening anything"
        elif session_start is None:
            status = "no_recent_loop_session"
            next_action = "start bounded read-only loop inside this window when server load allows"
        elif bounds is None or generated_kyiv is None:
            status = "unknown_window"
            next_action = "repair missing window metadata before changing capture"
        elif generated_kyiv < bounds[0]:
            status = "upcoming_not_covered"
            next_action = "run bounded read-only loop when this window opens"
        elif generated_kyiv > bounds[1]:
            status = "missed_not_covered"
            next_action = "next local day: start bounded read-only loop inside this window"
        else:
            status = "current_window_not_covered"
            next_action = "start bounded read-only loop now if load is below limit"
        coverage.append(
            {
                "timezone_group": item.get("timezone_group"),
                "recommended_kyiv_watch_window": kyiv_window,
                "recommended_local_watch_window": item.get("recommended_local_watch_window"),
                "rows": item.get("rows"),
                "top_icaos": item.get("top_icaos"),
                "min_live_no_price": item.get("min_live_no_price"),
                "latest_session_started_at_kyiv": iso(session_start),
                "latest_session_last_event_at_kyiv": iso(session_end),
                "window_start_at_kyiv": iso(bounds[0]) if bounds else None,
                "window_end_at_kyiv": iso(bounds[1]) if bounds else None,
                "coverage_status": status,
                "focus_plan_source": item.get("focus_plan_source"),
                "next_action": next_action,
                **snapshot_context,
            }
        )
    order = {
        "current_window_not_covered": 0,
        "upcoming_not_covered": 1,
        "missed_not_covered": 2,
        "no_recent_loop_session": 3,
        "covered_by_latest_session": 4,
        "unknown_window": 5,
    }
    return sorted(
        coverage,
        key=lambda row: (
            order.get(str(row.get("coverage_status")), 9),
            safe_float(row.get("min_live_no_price"), 999.0) or 999.0,
            str(row.get("timezone_group") or ""),
        ),
    )


def build_rows(
    raw_closeout_payload: Mapping[str, Any],
    quote_capture_payload: Mapping[str, Any],
    early_watch_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in source_rows(raw_closeout_payload, quote_capture_payload, early_watch_payload):
        first_seen = parse_dt(row.get("first_seen_at_utc"))
        last_seen = parse_dt(row.get("last_seen_at_utc")) or first_seen
        status = timing_status(row)
        recommendation, recommended_start_at = recommended_start(first_seen, status)
        entry_price = safe_float(row.get("entry_no_price"))
        out.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": "NO",
                "strategy_bucket": bucket_int(row.get("strategy_bucket")),
                "entry_no_price": entry_price,
                "first_seen_at_utc": iso(first_seen),
                "last_seen_at_utc": iso(last_seen),
                "seen_span_minutes": round((last_seen - first_seen).total_seconds() / 60, 2) if first_seen and last_seen else None,
                "capture_timing_status": status,
                "recommended_capture_shift": recommendation,
                "recommended_start_at_utc": recommended_start_at,
                "next_action": next_action_for(status, entry_price),
                "capture_status": row.get("capture_status") or row.get("quote_capture_status"),
                "capture_blocker_reason": row.get("capture_blocker_reason") or row.get("quote_capture_blocker_reason"),
                "closeout_status": row.get("closeout_status"),
                "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
                "truth_bucket": bucket_int(row.get("truth_bucket")),
                "paper_permission": row.get("paper_permission"),
                "preflip_signal_status": row.get("preflip_signal_status"),
                "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "read_only": True,
            }
        )
    order = {"early_visible": 0, "late": 1, "after_fact": 2, "signal_state_blocked": 3, "unknown": 4}
    out.sort(key=lambda row: (order.get(str(row.get("capture_timing_status")), 9), str(row.get("icao")), str(row.get("local_date"))))
    return out


def summarize(
    out_rows: Sequence[Mapping[str, Any]],
    loop_summary: Mapping[str, Any],
    trigger_summary: Mapping[str, Any],
    early_watch_payload: Mapping[str, Any],
    generated_at_utc: str | None,
    radar_history_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    statuses = Counter(str(row.get("capture_timing_status")) for row in out_rows)
    closed = [row for row in out_rows if str(row.get("closeout_status")) in {"raw_watch_win", "raw_watch_loss"}]
    wins = [row for row in out_rows if str(row.get("closeout_status")) == "raw_watch_win"]
    losses = [row for row in out_rows if str(row.get("closeout_status")) == "raw_watch_loss"]
    pending = [row for row in out_rows if str(row.get("closeout_status")) == "pending_truth"]
    micro = [row for row in out_rows if (safe_float(row.get("entry_no_price")) or 999) < 0.005]
    window_coverage = focus_window_coverage(early_watch_payload, loop_summary, generated_at_utc, radar_history_rows)
    coverage_statuses = Counter(str(row.get("coverage_status")) for row in window_coverage)
    first_snapshot_reads = Counter(str(row.get("first_snapshot_read")) for row in window_coverage)
    preopen_results = Counter(str(row.get("preopen_result")) for row in window_coverage)
    return {
        "rows": len(out_rows),
        "city_count": len({str(row.get("icao")) for row in out_rows if row.get("icao")}),
        "by_capture_timing_status": dict(sorted(statuses.items())),
        "early_visible_rows": statuses["early_visible"],
        "late_or_after_fact_rows": statuses["late"] + statuses["after_fact"],
        "signal_state_blocked_rows": statuses["signal_state_blocked"],
        "closed_rows": len(closed),
        "pending_truth_rows": len(pending),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in out_rows), 4),
        "micro_price_rows": len(micro),
        "loop_trigger_runs": loop_summary.get("trigger_runs", 0),
        "loop_skipped_high_load": loop_summary.get("skipped_high_load", 0),
        "loop_last_event_at_utc": loop_summary.get("last_event_at_utc"),
        "trigger_status_done": trigger_summary.get("trigger_status_done", 0),
        "trigger_status_lock_busy_skip": trigger_summary.get("trigger_status_lock_busy_skip", 0),
        "trigger_status_failed": trigger_summary.get("trigger_status_failed", 0),
        "trigger_status_last_event_at_utc": trigger_summary.get("trigger_status_last_event_at_utc"),
        "latest_session_started_at_utc": loop_summary.get("latest_session_started_at_utc"),
        "latest_session_interval_seconds": loop_summary.get("latest_session_interval_seconds"),
        "latest_session_max_runs": loop_summary.get("latest_session_max_runs"),
        "latest_session_max_load_1m": loop_summary.get("latest_session_max_load_1m"),
        "latest_session_trigger_runs": loop_summary.get("latest_session_trigger_runs", 0),
        "latest_session_skipped_high_load": loop_summary.get("latest_session_skipped_high_load", 0),
        "latest_session_last_event_at_utc": loop_summary.get("latest_session_last_event_at_utc"),
        "latest_trigger_started_at_utc": loop_summary.get("latest_trigger_started_at_utc"),
        "latest_trigger_done_at_utc": loop_summary.get("latest_trigger_done_at_utc"),
        "latest_trigger_duration_seconds": loop_summary.get("latest_trigger_duration_seconds"),
        "latest_trigger_in_progress": loop_summary.get("latest_trigger_in_progress", False),
        "latest_completed_trigger_started_at_utc": loop_summary.get("latest_completed_trigger_started_at_utc"),
        "latest_completed_trigger_done_at_utc": loop_summary.get("latest_completed_trigger_done_at_utc"),
        "latest_completed_trigger_duration_seconds": loop_summary.get("latest_completed_trigger_duration_seconds"),
        "focus_window_coverage_rows": len(window_coverage),
        "focus_window_coverage_by_status": dict(sorted(coverage_statuses.items())),
        "focus_window_first_snapshot_reads": dict(sorted(first_snapshot_reads.items())),
        "focus_window_preopen_results": dict(sorted(preopen_results.items())),
        "preopen_success_max_minutes_after_window_start": PREOPEN_SUCCESS_MAX_MINUTES_AFTER_WINDOW_START,
        "focus_window_coverage": window_coverage[:8],
        "top_timing_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "next_action": (
            "capture before signal cancels for signal-state blocked rows; shift read-only capture earlier for after-fact/late cities"
        ),
    }


def build_payload(
    *,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    quote_capture_json: Path = QUOTE_CAPTURE_JSON,
    early_watch_json: Path = EARLY_WATCH_JSON,
    fast_quote_radar_jsonl: Path = FAST_QUOTE_RADAR_JSONL,
    loop_log: Path = LOOP_LOG,
    daytime_trigger_log: Path = DAYTIME_TRIGGER_LOG,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    raw_payload = read_json(raw_closeout_json)
    quote_payload = read_json(quote_capture_json)
    early_payload = read_json(early_watch_json)
    radar_history_rows = read_jsonl(fast_quote_radar_jsonl)
    loop_summary = loop_log_summary(loop_log)
    trigger_summary = daytime_trigger_log_summary(daytime_trigger_log)
    out_rows = build_rows(raw_payload, quote_payload, early_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_capture_timing_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows, loop_summary, trigger_summary, early_payload, generated, radar_history_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "raw_closeout_json": str(raw_closeout_json),
            "quote_capture_json": str(quote_capture_json),
            "early_watch_json": str(early_watch_json),
            "fast_quote_radar_jsonl": str(fast_quote_radar_jsonl),
            "loop_log": str(loop_log),
            "daytime_trigger_log": str(daytime_trigger_log),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Capture Timing Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only timing diagnostics**. No promotion, Telegram/live eligibility, risk changes, or orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By timing: `{summary.get('by_capture_timing_status')}`",
        f"- Early visible / late-or-after-fact: **{summary.get('early_visible_rows')}/{summary.get('late_or_after_fact_rows')}**",
        f"- Signal-state blocked rows: **{summary.get('signal_state_blocked_rows')}**",
        f"- Closed / pending / wins / losses: **{summary.get('closed_rows')}/{summary.get('pending_truth_rows')}/{summary.get('wins')}/{summary.get('losses')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- Micro-price rows: **{summary.get('micro_price_rows')}**",
        f"- Loop trigger/skipped-high-load: **{summary.get('loop_trigger_runs')}/{summary.get('loop_skipped_high_load')}**",
        f"- Trigger done/lock-busy/failed: **{summary.get('trigger_status_done')}/{summary.get('trigger_status_lock_busy_skip')}/{summary.get('trigger_status_failed')}**",
        f"- Latest session start / interval / max load: **{summary.get('latest_session_started_at_utc')} / {summary.get('latest_session_interval_seconds')}s / {summary.get('latest_session_max_load_1m')}**",
        f"- Latest session trigger/skipped-high-load: **{summary.get('latest_session_trigger_runs')}/{summary.get('latest_session_skipped_high_load')}**",
        f"- Latest trigger start/done/duration/in-progress: **{summary.get('latest_trigger_started_at_utc')} / {summary.get('latest_trigger_done_at_utc')} / {summary.get('latest_trigger_duration_seconds')}s / {summary.get('latest_trigger_in_progress')}**",
        f"- Latest completed trigger start/done/duration: **{summary.get('latest_completed_trigger_started_at_utc')} / {summary.get('latest_completed_trigger_done_at_utc')} / {summary.get('latest_completed_trigger_duration_seconds')}s**",
        f"- Focus window coverage rows: **{summary.get('focus_window_coverage_rows')}**",
        f"- Focus window coverage by status: `{summary.get('focus_window_coverage_by_status')}`",
        f"- Focus window first snapshot reads: `{summary.get('focus_window_first_snapshot_reads')}`",
        f"- Focus window preopen results: `{summary.get('focus_window_preopen_results')}`",
        f"- Focus window coverage: `{summary.get('focus_window_coverage')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "| Status | ICAO | Date | First seen UTC | Suggested start UTC | NO | Closeout | PnL | Next action |",
        "|---|---:|---:|---:|---:|---:|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('capture_timing_status')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('first_seen_at_utc')} | {row.get('recommended_start_at_utc')} | "
            f"{row.get('entry_no_price')} | {row.get('closeout_status')} | {row.get('paper_pnl_usd')} | "
            f"{row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_no_price",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "seen_span_minutes",
    "capture_timing_status",
    "recommended_capture_shift",
    "recommended_start_at_utc",
    "next_action",
    "capture_status",
    "capture_blocker_reason",
    "closeout_status",
    "paper_pnl_usd",
    "truth_bucket",
    "paper_permission",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "weather_brain_gate",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_capture_timing_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_capture_timing_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_capture_timing_board "
        f"rows={summary.get('rows')} early={summary.get('early_visible_rows')} "
        f"late_or_after_fact={summary.get('late_or_after_fact_rows')} "
        f"wins={summary.get('wins')} losses={summary.get('losses')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
