"""Predicate and snapshot helpers for thermal core candidate generation.

These helpers only inspect thermal snapshots/source-opportunity rows. They do
not build candidates, rank rows, write reports, or touch live/order state.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Tuple

from core.project_thermal_core import safe_float


PRE_PEAK_STALL_MIN_LOCAL_HOUR = 10.5
POST_PEAK_UPPER_NO_MIN_LOCAL_HOUR = 12.0
PRE_PEAK_STALL_MAX_WARM30_C_H = 0.8
PRE_PEAK_STALL_MAX_WARM60_C_H = 1.1
PRE_PEAK_STALL_MAX_REMAINING_GAIN_C = 1.2
PRE_PEAK_STALL_MIN_YES = 0.18
CONFIRMED_LAG_MIN_UPPER_NEIGHBOR_YES = 0.20
CONFIRMED_LAG_MIN_LOWER_NEIGHBOR_YES = 0.60
YES_LADDER_HOT_MAX_ENTRY_YES = 0.55
PRINTED_BUCKET_MARKET_LAG_MAX_ENTRY_YES = 0.35
SOURCE_BRIDGE_HARD_ISSUES = {
    "actual_bucket_not_scanned",
    "market_topology_unavailable",
    "missing_actual_bucket",
    "no_actual_bucket",
    "no_feature_rows",
    "source_conflict",
    "weak_source_grade",
}
PRE_PEAK_SOURCE_OPPORTUNITY_CLASSES = {
    "pre_peak_stall_upper_NO_candidate",
    "pre_peak_stall_upper_NO_watch",
}


def source_blocked(snapshot: Mapping[str, Any]) -> bool:
    klass = str(snapshot.get("thermal_core_class") or "")
    risk = str(snapshot.get("thermal_core_source_risk") or "")
    return (
        "source_conflict" in klass
        or "source_divergence" in risk
        or "actual_temp_stale_for_live" in klass
        or "city_passport_degraded" in klass
    )


def candidate_identity(row: Mapping[str, Any]) -> Tuple[str, str, float, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("local_date") or ""),
        float(row.get("bucket_c") or 0.0),
        str(row.get("side") or ""),
        str(row.get("strategy_code") or ""),
    )


def local_hour(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        return int(hour) + int(minute[:2]) / 60.0
    except (TypeError, ValueError):
        return None


def pre_peak_stall_setup(snapshot: Mapping[str, Any]) -> bool:
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    if "post_peak_stall" in thermal_class or "fast_warm" in thermal_class:
        return False
    latest_hour = local_hour(snapshot.get("thermal_core_last_local"))
    if latest_hour is not None and latest_hour < PRE_PEAK_STALL_MIN_LOCAL_HOUR:
        return False
    warm30 = safe_float(snapshot.get("thermal_core_warm_rate_30m_c_h"))
    warm60 = safe_float(snapshot.get("thermal_core_warm_rate_60m_c_h"))
    remaining_gain = safe_float(snapshot.get("thermal_core_expected_remaining_gain_c"))
    slow_recent = warm30 is not None and warm30 <= PRE_PEAK_STALL_MAX_WARM30_C_H
    slow_hour = warm60 is not None and warm60 <= PRE_PEAK_STALL_MAX_WARM60_C_H
    little_left = remaining_gain is not None and remaining_gain <= PRE_PEAK_STALL_MAX_REMAINING_GAIN_C
    return (slow_recent and slow_hour) or (slow_recent and little_left) or (slow_hour and little_left)


def post_peak_upper_no_setup(snapshot: Mapping[str, Any]) -> bool:
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    if "post_peak_stall" not in thermal_class:
        return False
    latest_hour = local_hour(snapshot.get("thermal_core_last_local"))
    if latest_hour is not None and latest_hour < POST_PEAK_UPPER_NO_MIN_LOCAL_HOUR:
        return False
    return True


def snapshot_from_source_opportunity(row: Mapping[str, Any]) -> Dict[str, Any]:
    peak_local = row.get("peak_local")
    peak_hour = local_hour(peak_local)
    age_values = [
        safe_float(row.get("metar_age_min")),
        safe_float(row.get("wu_age_min")),
    ]
    age_values = [value for value in age_values if value is not None]
    source_flags = row.get("source_flags") if isinstance(row.get("source_flags"), list) else []
    return {
        "thermal_core_available": True,
        "thermal_core_class": row.get("thermal_class"),
        "thermal_core_points": row.get("thermal_points"),
        "thermal_core_current_c": row.get("current_c"),
        "thermal_core_day_max_c": row.get("day_max_c"),
        "thermal_core_peak_local": peak_local,
        "thermal_core_peak_hour": round(peak_hour, 3) if peak_hour is not None else None,
        "thermal_core_post_peak_stall_h": row.get("stall_h"),
        "thermal_core_warm_rate_30m_c_h": row.get("warm30_c_h"),
        "thermal_core_warm_rate_60m_c_h": row.get("warm60_c_h"),
        "thermal_core_warm_rate_120m_c_h": row.get("warm120_c_h"),
        "thermal_core_expected_remaining_gain_c": row.get("expected_remaining_gain_c"),
        "thermal_core_latest_utc": row.get("generated_at_utc") or row.get("upper_yes_source_timestamp_utc"),
        "thermal_core_actual_temp_age_min": min(age_values) if age_values else None,
        "thermal_core_freshness_status": "fresh",
        "thermal_core_fresh_for_live": True,
        "thermal_core_city_passport_status": "normal",
        "thermal_core_source_risk": ";".join(str(item) for item in source_flags),
    }
