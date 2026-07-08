#!/usr/bin/env python3
"""Early watch board for fresh weather market-inertia upper-NO candidates.

This board is intentionally narrow: it reads the existing market-inertia
candidate board and keeps only rows that still look early enough to watch
before they become late/cancelled/after-fact artifacts.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_intel.liquidity_universe import group_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CANDIDATE_JSON = ANALYSIS_DIR / "weather_market_inertia_candidate_board.json"
QUOTE_CAPTURE_JSON = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.json"
FAST_QUOTE_RADAR_JSON = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.json"
PRE_SIGNAL_RADAR_JSON = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.csv"

EARLY_TIMING_LABELS = {"entry_window", "too_early_preheat", "watch_only", "unknown", ""}
BLOCKED_SIGNAL_STATUSES = {"cancelled", "not_active"}
BLOCKED_PERMISSIONS = {"paper_blocked_after_fact_market_moved"}
MAX_BUCKET_GAP_FOR_CLEAN_WATCH = 2
MAX_STALE_LOCAL_DATE_DAYS = 1
MAX_FUTURE_LOCAL_DATE_DAYS = 1
RAW_AFTER_FACT_CAPTURE_STATUSES = {"blocked_after_fact"}
FAST_RADAR_WATCH_STATUSES = {"cheap_no_visible"}
FAST_RADAR_PRE_CANCELLED_REPRICE_STATUSES = {"no_not_cheap_now"}
PRE_SIGNAL_WATCH_STATUSES = {"cheap_no_before_signal"}
LOCAL_WATCH_START_HOUR = 8
LOCAL_WATCH_END_HOUR = 14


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


def safe_int(value: Any, default: int | None = None) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else default


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return []


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def generated_date(generated_at_utc: str | None) -> date:
    value = generated_at_utc or now_utc()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def local_date_freshness_reason(row: Mapping[str, Any], generated_at_utc: str | None) -> str | None:
    row_date = parse_date(row.get("local_date"))
    if row_date is None:
        return "missing_local_date"
    delta_days = (row_date - generated_date(generated_at_utc)).days
    if delta_days < -MAX_STALE_LOCAL_DATE_DAYS:
        return f"stale_local_date:{row_date.isoformat()}"
    if delta_days > MAX_FUTURE_LOCAL_DATE_DAYS:
        return f"future_local_date:{row_date.isoformat()}"
    return None


def kyiv_hour_for_local(hour: int, kyiv_offset_hours: Any) -> tuple[int, str]:
    try:
        offset = int(kyiv_offset_hours)
    except (TypeError, ValueError):
        offset = 0
    raw_hour = hour - offset
    day_shift = "same_kyiv_day"
    if raw_hour < 0:
        day_shift = "previous_kyiv_day"
    elif raw_hour >= 24:
        day_shift = "next_kyiv_day"
    return raw_hour % 24, day_shift


def watch_window_hint(icao: Any) -> dict[str, Any]:
    group_name, kyiv_offset = group_for_icao(str(icao or ""))
    start_hour, start_shift = kyiv_hour_for_local(LOCAL_WATCH_START_HOUR, kyiv_offset)
    end_hour, end_shift = kyiv_hour_for_local(LOCAL_WATCH_END_HOUR, kyiv_offset)
    return {
        "timezone_group": group_name,
        "kyiv_offset_hours": kyiv_offset,
        "recommended_local_watch_window": f"{LOCAL_WATCH_START_HOUR:02d}:00-{LOCAL_WATCH_END_HOUR:02d}:00 local",
        "recommended_kyiv_watch_window": f"{start_hour:02d}:00-{end_hour:02d}:00 Kyiv",
        "recommended_kyiv_watch_day_shift": start_shift if start_shift == end_shift else f"{start_shift}_to_{end_shift}",
    }


def proof_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    proof = row.get("current_executable_proof")
    if isinstance(proof, Mapping):
        return {
            "current_executable_proof": dict(proof),
            "execution_proof_status": proof.get("proof_status"),
            "execution_proof_captured_at_utc": proof.get("signal_time_utc"),
            "execution_proof_missing_fields": proof.get("missing_fields"),
        }

    captured_at = row.get("snapshot_at_utc") or row.get("liquidity_snapshot_at_utc")
    best_no_ask = safe_float(row.get("best_no_ask"))
    no_depth = safe_float(row.get("no_pool_size"))
    missing: list[str] = []
    if not captured_at:
        missing.append("signal_time")
    if not row.get("no_token_id"):
        missing.append("no_token_id")
    if best_no_ask is None:
        missing.append("best_no_ask")
    if no_depth is None:
        missing.append("no_depth")
    status = "complete_current_quote_proof" if not missing else "incomplete_current_quote_proof"
    proof_payload = {
        "proof_status": status,
        "missing_fields": missing,
        "signal_time_utc": captured_at,
        "quote_time_utc": captured_at,
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "signal_status": row.get("seed_signal_status") or row.get("preflip_signal_status"),
        "timing_label": row.get("seed_timing_label") or row.get("timing_label") or row.get("paper_timing_label"),
        "paper_permission": row.get("seed_paper_permission") or row.get("paper_permission"),
        "best_no_ask": best_no_ask,
        "no_depth_usd": no_depth,
        "no_token_id": row.get("no_token_id"),
        "yes_token_id": row.get("yes_token_id"),
        "quote_status": row.get("quote_status") or row.get("liquidity_snapshot_status"),
        "quote_error": row.get("quote_error") or row.get("liquidity_snapshot_error"),
        "read_only": True,
    }
    return {
        "current_executable_proof": proof_payload,
        "execution_proof_status": status,
        "execution_proof_captured_at_utc": captured_at,
        "execution_proof_missing_fields": missing,
    }


def watch_status(row: Mapping[str, Any], generated_at_utc: str | None = None) -> tuple[str, str, str]:
    if str(row.get("outcome_class") or "") not in {"pending_truth", "open_or_unscored"}:
        return "not_watch", "already_closed_or_replay_scored", "keep in closeout/drilldown, not early watch"
    freshness_reason = local_date_freshness_reason(row, generated_at_utc)
    if freshness_reason is not None:
        return "not_watch", freshness_reason, "wait for a current local-date candidate"
    if as_list(row.get("blocker_flags")):
        return "blocked", "explicit_safety_flag", "wait for safety/source flags to clear upstream"
    permission = str(row.get("paper_permission") or "")
    if permission in BLOCKED_PERMISSIONS:
        return "not_watch", "after_fact_market_moved", "too late for early watch; keep as replay evidence"
    timing = str(row.get("timing_label") or "")
    signal = str(row.get("preflip_signal_status") or "")
    if timing not in EARLY_TIMING_LABELS:
        return "not_watch", f"timing_not_early:{timing or 'missing'}", "wait for a fresh entry/preheat/watch-only row"
    if signal in BLOCKED_SIGNAL_STATUSES:
        return "not_watch", f"signal_{signal}", "wait for active or watchable signal state"
    bucket_gap = safe_int(row.get("bucket_gap_above_primary"), 999) or 999
    if bucket_gap > MAX_BUCKET_GAP_FOR_CLEAN_WATCH:
        return "not_watch", f"bucket_gap_too_wide:{bucket_gap}", "keep only one/two bucket upper-NO gaps in early watch"
    return "watch", "clean_early_upper_no_watch", "track until truth/closeout; do not promote"


def early_row(row: Mapping[str, Any], generated_at_utc: str | None = None) -> dict[str, Any] | None:
    status, reason, next_action = watch_status(row, generated_at_utc)
    if status != "watch":
        return None
    return {
        "watch_status": status,
        "watch_reason": reason,
        "next_action": next_action,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "lane": row.get("lane"),
        "paper_permission": row.get("paper_permission"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "paper_case_history_key": row.get("paper_case_history_key"),
        "read_only": True,
    }


def raw_after_fact_row(row: Mapping[str, Any], generated_at_utc: str | None = None) -> dict[str, Any] | None:
    if str(row.get("capture_status") or "") not in RAW_AFTER_FACT_CAPTURE_STATUSES:
        return None
    freshness_reason = local_date_freshness_reason(row, generated_at_utc)
    if freshness_reason is not None:
        return None
    return {
        "watch_status": "raw_after_fact_watch",
        "watch_reason": "market_inertia_raw_after_fact_upper_no",
        "next_action": "track raw quote until truth/closeout; do not promote",
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "liquidity_snapshot_status": row.get("liquidity_snapshot_status"),
        "liquidity_snapshot_error": row.get("liquidity_snapshot_error"),
        "liquidity_snapshot_at_utc": row.get("liquidity_snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": row.get("best_yes_ask"),
        "best_no_ask": row.get("best_no_ask"),
        "yes_pool_size": row.get("yes_pool_size"),
        "no_pool_size": row.get("no_pool_size"),
        "lane": "quote_capture_raw_after_fact",
        "paper_permission": row.get("paper_permission"),
        "timing_label": row.get("paper_timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "paper_case_history_key": None,
        "quote_capture_status": row.get("capture_status"),
        "quote_capture_blocker_reason": row.get("capture_blocker_reason"),
        **proof_fields(row),
        "read_only": True,
    }


def fast_quote_radar_row(row: Mapping[str, Any], generated_at_utc: str | None = None) -> dict[str, Any] | None:
    if str(row.get("radar_status") or "") not in FAST_RADAR_WATCH_STATUSES:
        return None
    freshness_reason = local_date_freshness_reason(row, generated_at_utc)
    if freshness_reason is not None:
        return None
    window_hint = watch_window_hint(row.get("icao"))
    return {
        "watch_status": "fast_quote_radar_watch",
        "watch_reason": "market_inertia_fast_quote_upper_no",
        "next_action": "track fast quote snapshot until truth/closeout; do not promote",
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "liquidity_snapshot_status": row.get("quote_status"),
        "liquidity_snapshot_error": row.get("quote_error"),
        "liquidity_snapshot_at_utc": row.get("snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": row.get("best_yes_ask"),
        "best_no_ask": row.get("best_no_ask"),
        "yes_pool_size": row.get("yes_pool_size"),
        "no_pool_size": row.get("no_pool_size"),
        "lane": "fast_quote_radar",
        "paper_permission": row.get("seed_paper_permission"),
        "timing_label": row.get("seed_timing_label"),
        "preflip_signal_status": row.get("seed_signal_status"),
        "preflip_bucket_link_status": None,
        "weather_brain_gate": "fast_quote_radar_sensor",
        **window_hint,
        "paper_case_history_key": None,
        "quote_capture_status": row.get("radar_status"),
        "quote_capture_blocker_reason": row.get("radar_reason"),
        "fast_quote_radar_target_key": row.get("radar_target_key"),
        **proof_fields(row),
        "read_only": True,
    }


def fast_quote_pre_cancelled_reprice_row(
    row: Mapping[str, Any],
    generated_at_utc: str | None = None,
) -> dict[str, Any] | None:
    if str(row.get("radar_status") or "") not in FAST_RADAR_PRE_CANCELLED_REPRICE_STATUSES:
        return None
    if str(row.get("seed_signal_status") or "") != "cancelled":
        return None
    if not row.get("no_token_id") or safe_float(row.get("no_pool_size")) is None:
        return None
    bucket_gap = safe_int(row.get("bucket_gap_above_primary"), 999) or 999
    if bucket_gap > MAX_BUCKET_GAP_FOR_CLEAN_WATCH:
        return None
    freshness_reason = local_date_freshness_reason(row, generated_at_utc)
    if freshness_reason is not None:
        return None
    window_hint = watch_window_hint(row.get("icao"))
    return {
        "watch_status": "pre_cancelled_reprice_focus",
        "watch_reason": "book_visible_after_signal_cancelled_and_no_repriced",
        "next_action": "capture this one/two-bucket shape before preflip signal cancels; do not promote",
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "liquidity_snapshot_status": row.get("quote_status"),
        "liquidity_snapshot_error": row.get("quote_error"),
        "liquidity_snapshot_at_utc": row.get("snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": row.get("best_yes_ask"),
        "best_no_ask": row.get("best_no_ask"),
        "yes_pool_size": row.get("yes_pool_size"),
        "no_pool_size": row.get("no_pool_size"),
        "lane": "fast_quote_pre_cancelled_reprice_focus",
        "paper_permission": row.get("seed_paper_permission"),
        "timing_label": row.get("seed_timing_label"),
        "preflip_signal_status": row.get("seed_signal_status"),
        "preflip_bucket_link_status": None,
        "weather_brain_gate": "fast_quote_radar_sensor",
        **window_hint,
        "paper_case_history_key": None,
        "quote_capture_status": row.get("radar_status"),
        "quote_capture_blocker_reason": row.get("radar_reason"),
        "fast_quote_radar_target_key": row.get("radar_target_key"),
        **proof_fields(row),
        "read_only": True,
    }


def pre_signal_radar_row(row: Mapping[str, Any], generated_at_utc: str | None = None) -> dict[str, Any] | None:
    if str(row.get("pre_signal_status") or "") not in PRE_SIGNAL_WATCH_STATUSES:
        return None
    freshness_reason = local_date_freshness_reason(row, generated_at_utc)
    if freshness_reason is not None:
        return None
    window_hint = watch_window_hint(row.get("icao"))
    return {
        "watch_status": "pre_signal_radar_watch",
        "watch_reason": "market_inertia_pre_signal_upper_no",
        "next_action": "track pre-signal quote until paper/truth closeout; do not promote",
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "liquidity_snapshot_status": row.get("quote_status"),
        "liquidity_snapshot_error": row.get("quote_error"),
        "liquidity_snapshot_at_utc": row.get("snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": row.get("best_yes_ask"),
        "best_no_ask": row.get("best_no_ask"),
        "yes_pool_size": row.get("yes_pool_size"),
        "no_pool_size": row.get("no_pool_size"),
        "lane": "pre_signal_radar",
        "paper_permission": row.get("seed_paper_permission"),
        "timing_label": row.get("seed_timing_label"),
        "preflip_signal_status": row.get("seed_signal_status"),
        "preflip_bucket_link_status": None,
        "weather_brain_gate": "pre_signal_radar_sensor",
        **window_hint,
        "paper_case_history_key": None,
        "quote_capture_status": row.get("pre_signal_status"),
        "quote_capture_blocker_reason": row.get("radar_reason"),
        "fast_quote_radar_target_key": row.get("radar_target_key"),
        **proof_fields(row),
        "read_only": True,
    }


def focus_example(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "entry_no_price": row.get("entry_no_price"),
        "best_no_ask": row.get("best_no_ask"),
        "no_pool_size": row.get("no_pool_size"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "timezone_group": row.get("timezone_group"),
        "recommended_kyiv_watch_window": row.get("recommended_kyiv_watch_window"),
        "recommended_local_watch_window": row.get("recommended_local_watch_window"),
        "next_action": row.get("next_action"),
    }


def focus_window_plan(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        key = (
            str(row.get("timezone_group") or "UNKNOWN"),
            str(row.get("recommended_kyiv_watch_window") or "unknown"),
            str(row.get("recommended_local_watch_window") or "unknown"),
            str(row.get("recommended_kyiv_watch_day_shift") or "unknown"),
        )
        grouped.setdefault(key, []).append(row)

    plan: list[dict[str, Any]] = []
    for (group_name, kyiv_window, local_window, day_shift), group_rows in grouped.items():
        ordered = sorted(
            group_rows,
            key=lambda row: (
                safe_float(row.get("entry_no_price"), 999.0) or 999.0,
                -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
                str(row.get("icao") or ""),
            ),
        )
        timing_counts = Counter(str(row.get("timing_label") or "unknown") for row in group_rows)
        plan.append(
            {
                "timezone_group": group_name,
                "recommended_kyiv_watch_window": kyiv_window,
                "recommended_local_watch_window": local_window,
                "recommended_kyiv_watch_day_shift": day_shift,
                "rows": len(group_rows),
                "top_icaos": [str(row.get("icao")) for row in ordered[:6] if row.get("icao")],
                "min_live_no_price": safe_float(ordered[0].get("entry_no_price")) if ordered else None,
                "max_no_pool_size": max(
                    (safe_float(row.get("no_pool_size"), 0.0) or 0.0 for row in group_rows),
                    default=0.0,
                ),
                "timing_counts": dict(timing_counts.most_common(8)),
                "entry_window_rows": timing_counts["entry_window"],
                "watch_only_rows": timing_counts["watch_only"],
                "late_hold_rows": timing_counts["late_hold"],
                "next_action": "run bounded read-only capture inside this window before signal cancellation",
            }
        )
    return sorted(
        plan,
        key=lambda item: (
            safe_float(item.get("min_live_no_price"), 999.0) or 999.0,
            -int(item.get("rows") or 0),
            str(item.get("timezone_group") or ""),
        ),
    )


def build_rows(
    candidate_payload: Mapping[str, Any],
    generated_at_utc: str | None = None,
    quote_capture_payload: Mapping[str, Any] | None = None,
    fast_quote_radar_payload: Mapping[str, Any] | None = None,
    pre_signal_radar_payload: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    out = [watch for row in rows(candidate_payload) if (watch := early_row(row, generated_at_utc))]
    if quote_capture_payload is not None:
        out.extend(
            raw_watch
            for row in rows(quote_capture_payload)
            if (raw_watch := raw_after_fact_row(row, generated_at_utc))
        )
    if fast_quote_radar_payload is not None:
        out.extend(
            radar_watch
            for row in rows(fast_quote_radar_payload)
            if (radar_watch := fast_quote_radar_row(row, generated_at_utc))
        )
        out.extend(
            reprice_focus
            for row in rows(fast_quote_radar_payload)
            if (reprice_focus := fast_quote_pre_cancelled_reprice_row(row, generated_at_utc))
        )
    if pre_signal_radar_payload is not None:
        out.extend(
            pre_signal_watch
            for row in rows(pre_signal_radar_payload)
            if (pre_signal_watch := pre_signal_radar_row(row, generated_at_utc))
        )
    out.sort(key=lambda row: (str(row.get("icao")), str(row.get("local_date")), str(row.get("strategy"))))
    return out


def summarize(
    out_rows: Sequence[Mapping[str, Any]],
    candidate_payload: Mapping[str, Any],
    generated_at_utc: str | None = None,
    quote_capture_payload: Mapping[str, Any] | None = None,
    fast_quote_radar_payload: Mapping[str, Any] | None = None,
    pre_signal_radar_payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    candidate_rows = rows(candidate_payload)
    status_counts = Counter(watch_status(row, generated_at_utc)[0] for row in candidate_rows)
    reason_counts = Counter(watch_status(row, generated_at_utc)[1] for row in candidate_rows)
    watch_counts = Counter(str(row.get("watch_status")) for row in out_rows)
    quote_capture_rows = rows(quote_capture_payload or {})
    fast_quote_radar_rows = rows(fast_quote_radar_payload or {})
    pre_signal_radar_rows = rows(pre_signal_radar_payload or {})
    raw_quote_capture_status_counts = Counter(str(row.get("capture_status")) for row in quote_capture_rows)
    fast_quote_radar_status_counts = Counter(str(row.get("radar_status")) for row in fast_quote_radar_rows)
    pre_cancelled_focus_rows = [
        row for row in out_rows if str(row.get("watch_status")) == "pre_cancelled_reprice_focus"
    ]
    active_cheap_quote_rows = [
        row
        for row in out_rows
        if str(row.get("watch_status")) == "fast_quote_radar_watch"
        and row.get("no_token_id")
        and safe_float(row.get("no_pool_size")) is not None
    ]
    pre_signal_watch_rows = [
        row for row in out_rows if str(row.get("watch_status")) == "pre_signal_radar_watch"
    ]
    top_pre_cancelled_focus_rows = sorted(
        pre_cancelled_focus_rows,
        key=lambda row: (
            safe_float(row.get("entry_no_price"), 999.0) or 999.0,
            -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        ),
    )
    return {
        "watch_rows": watch_counts["watch"] + watch_counts["pre_signal_radar_watch"],
        "clean_candidate_watch_rows": watch_counts["watch"],
        "pre_signal_radar_watch_rows": watch_counts["pre_signal_radar_watch"],
        "raw_after_fact_watch_rows": watch_counts["raw_after_fact_watch"],
        "fast_quote_radar_watch_rows": watch_counts["fast_quote_radar_watch"],
        "pre_cancelled_reprice_focus_rows": watch_counts["pre_cancelled_reprice_focus"],
        "pre_cancelled_reprice_focus_by_timing": dict(
            Counter(str(row.get("timing_label") or "unknown") for row in pre_cancelled_focus_rows).most_common(12)
        ),
        "pre_cancelled_reprice_focus_by_signal_status": dict(
            Counter(str(row.get("preflip_signal_status") or "unknown") for row in pre_cancelled_focus_rows).most_common(12)
        ),
        "pre_cancelled_reprice_focus_by_timezone_group": dict(
            Counter(str(row.get("timezone_group") or "UNKNOWN") for row in pre_cancelled_focus_rows).most_common(12)
        ),
        "pre_cancelled_reprice_focus_examples": [
            focus_example(row) for row in top_pre_cancelled_focus_rows[:8]
        ],
        "pre_cancelled_reprice_focus_window_plan": focus_window_plan(pre_cancelled_focus_rows),
        "active_cheap_quote_focus_rows": len(active_cheap_quote_rows),
        "pre_signal_active_cheap_quote_rows": len(pre_signal_watch_rows),
        "pre_signal_active_cheap_quote_examples": [
            focus_example(row)
            for row in sorted(
                pre_signal_watch_rows,
                key=lambda row: (
                    safe_float(row.get("entry_no_price"), 999.0) or 999.0,
                    -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
                    str(row.get("icao") or ""),
                ),
            )[:8]
        ],
        "pre_signal_active_cheap_quote_window_plan": focus_window_plan(pre_signal_watch_rows),
        "complete_current_execution_proof_rows": sum(
            1
            for row in out_rows
            if str(row.get("execution_proof_status") or "").startswith("complete_")
        ),
        "incomplete_current_execution_proof_rows": sum(
            1 for row in out_rows if row.get("execution_proof_status") == "incomplete_current_quote_proof"
        ),
        "by_execution_proof_status": dict(
            Counter(str(row.get("execution_proof_status") or "missing") for row in out_rows).most_common(8)
        ),
        "active_cheap_quote_focus_by_timezone_group": dict(
            Counter(str(row.get("timezone_group") or "UNKNOWN") for row in active_cheap_quote_rows).most_common(12)
        ),
        "active_cheap_quote_focus_examples": [
            focus_example(row)
            for row in sorted(
                active_cheap_quote_rows,
                key=lambda row: (
                    safe_float(row.get("entry_no_price"), 999.0) or 999.0,
                    -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
                    str(row.get("icao") or ""),
                ),
            )[:8]
        ],
        "active_cheap_quote_focus_window_plan": focus_window_plan(active_cheap_quote_rows),
        "total_watch_rows": (
            watch_counts["watch"]
            + watch_counts["pre_signal_radar_watch"]
            + watch_counts["raw_after_fact_watch"]
            + watch_counts["fast_quote_radar_watch"]
        ),
        "total_output_rows": len(out_rows),
        "candidate_board_rows": len(candidate_rows),
        "quote_capture_board_rows": len(quote_capture_rows),
        "fast_quote_radar_board_rows": len(fast_quote_radar_rows),
        "pre_signal_radar_board_rows": len(pre_signal_radar_rows),
        "by_raw_quote_capture_status": dict(sorted(raw_quote_capture_status_counts.items())),
        "by_fast_quote_radar_status": dict(sorted(fast_quote_radar_status_counts.items())),
        "freshness_window_days": {
            "max_stale": MAX_STALE_LOCAL_DATE_DAYS,
            "max_future": MAX_FUTURE_LOCAL_DATE_DAYS,
        },
        "by_watch_status_all_candidates": dict(sorted(status_counts.items())),
        "top_non_watch_reasons": dict(reason_counts.most_common(10)),
        "by_output_watch_status": dict(sorted(watch_counts.items())),
        "top_watch_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "next_action": (
            "track clean watch separately; use active cheap quote and pre-cancelled focus plans to move read-only capture earlier"
        ),
    }


def build_payload(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    quote_capture_json: Path = QUOTE_CAPTURE_JSON,
    fast_quote_radar_json: Path = FAST_QUOTE_RADAR_JSON,
    pre_signal_radar_json: Path = PRE_SIGNAL_RADAR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    candidate_payload = read_json(candidate_json)
    quote_capture_payload = read_json(quote_capture_json)
    fast_quote_radar_payload = read_json(fast_quote_radar_json)
    pre_signal_radar_payload = read_json(pre_signal_radar_json)
    out_rows = build_rows(
        candidate_payload,
        generated,
        quote_capture_payload,
        fast_quote_radar_payload,
        pre_signal_radar_payload,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_early_watch_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(
            out_rows,
            candidate_payload,
            generated,
            quote_capture_payload,
            fast_quote_radar_payload,
            pre_signal_radar_payload,
        ),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "candidate_json": str(candidate_json),
            "quote_capture_json": str(quote_capture_json),
            "fast_quote_radar_json": str(fast_quote_radar_json),
            "pre_signal_radar_json": str(pre_signal_radar_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Early Watch Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only early watch**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Watch rows: **{summary.get('watch_rows')}**",
        f"- Clean candidate watch rows: **{summary.get('clean_candidate_watch_rows')}**",
        f"- Pre-signal radar watch rows: **{summary.get('pre_signal_radar_watch_rows')}**",
        f"- Pre-signal active cheap quote examples: `{summary.get('pre_signal_active_cheap_quote_examples')}`",
        f"- Pre-signal active cheap quote window plan: `{summary.get('pre_signal_active_cheap_quote_window_plan')}`",
        f"- Raw after-fact watch rows: **{summary.get('raw_after_fact_watch_rows')}**",
        f"- Fast quote radar watch rows: **{summary.get('fast_quote_radar_watch_rows')}**",
        f"- Active cheap quote focus rows: **{summary.get('active_cheap_quote_focus_rows')}**",
        f"- Complete current execution proof rows: **{summary.get('complete_current_execution_proof_rows')}**",
        f"- By execution proof: `{summary.get('by_execution_proof_status')}`",
        f"- Active cheap quote groups: `{summary.get('active_cheap_quote_focus_by_timezone_group')}`",
        f"- Active cheap quote examples: `{summary.get('active_cheap_quote_focus_examples')}`",
        f"- Active cheap quote window plan: `{summary.get('active_cheap_quote_focus_window_plan')}`",
        f"- Pre-cancelled reprice focus rows: **{summary.get('pre_cancelled_reprice_focus_rows')}**",
        f"- Pre-cancelled reprice timing: `{summary.get('pre_cancelled_reprice_focus_by_timing')}`",
        f"- Pre-cancelled reprice signal states: `{summary.get('pre_cancelled_reprice_focus_by_signal_status')}`",
        f"- Pre-cancelled reprice groups: `{summary.get('pre_cancelled_reprice_focus_by_timezone_group')}`",
        f"- Pre-cancelled reprice examples: `{summary.get('pre_cancelled_reprice_focus_examples')}`",
        f"- Pre-cancelled reprice window plan: `{summary.get('pre_cancelled_reprice_focus_window_plan')}`",
        f"- Total watch rows: **{summary.get('total_watch_rows')}**",
        f"- Total output rows: **{summary.get('total_output_rows')}**",
        f"- Candidate board rows: **{summary.get('candidate_board_rows')}**",
        f"- Quote capture board rows: **{summary.get('quote_capture_board_rows')}**",
        f"- By status: `{summary.get('by_watch_status_all_candidates')}`",
        f"- By output watch status: `{summary.get('by_output_watch_status')}`",
        f"- Top non-watch reasons: `{summary.get('top_non_watch_reasons')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "| Status | ICAO | Date | Strategy | Bucket | Primary | NO entry | Lane | Reason |",
        "|---|---:|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('watch_status')} | `{row.get('icao')}` | {row.get('local_date')} | {row.get('strategy')} | "
            f"{row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | "
            f"{row.get('entry_no_price')} | {row.get('lane')} | {row.get('watch_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "watch_status",
    "watch_reason",
    "next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "entry_no_price",
    "liquidity_snapshot_status",
    "liquidity_snapshot_error",
    "liquidity_snapshot_at_utc",
    "event_url",
    "yes_token_id",
    "no_token_id",
    "best_yes_ask",
    "best_no_ask",
    "yes_pool_size",
    "no_pool_size",
    "lane",
    "paper_permission",
    "timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "weather_brain_gate",
    "timezone_group",
    "kyiv_offset_hours",
    "recommended_local_watch_window",
    "recommended_kyiv_watch_window",
    "recommended_kyiv_watch_day_shift",
    "paper_case_history_key",
    "quote_capture_status",
    "quote_capture_blocker_reason",
    "fast_quote_radar_target_key",
    "execution_proof_status",
    "execution_proof_captured_at_utc",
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


def run_weather_market_inertia_early_watch_board(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    quote_capture_json: Path = QUOTE_CAPTURE_JSON,
    fast_quote_radar_json: Path = FAST_QUOTE_RADAR_JSON,
    pre_signal_radar_json: Path = PRE_SIGNAL_RADAR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        candidate_json=candidate_json,
        quote_capture_json=quote_capture_json,
        fast_quote_radar_json=fast_quote_radar_json,
        pre_signal_radar_json=pre_signal_radar_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_early_watch_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_early_watch_board "
        f"watch_rows={summary.get('watch_rows')} "
        f"candidate_rows={summary.get('candidate_board_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
