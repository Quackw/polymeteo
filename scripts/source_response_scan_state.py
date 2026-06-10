"""Scan-state helpers for source response integrity audit.

Pure helpers extracted from the runner-facing source response audit. They
classify already-built row dictionaries for scan/freshness state only; they do
not read/write files, change source policy, or touch TG/live behavior.
"""

from __future__ import annotations

from typing import Any, Mapping


def fact_and_market_scan_clean(row: Mapping[str, Any], *, max_obs_age_min: float = 20.0) -> bool:
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return False
    try:
        return float(obs_age) <= max_obs_age_min
    except (TypeError, ValueError):
        return False


def actual_bucket_pending_intraday(row: Mapping[str, Any], *, max_obs_age_min: float = 20.0) -> bool:
    """Return true when the actual bucket is not due yet for a fresh intraday city.

    Early in a local day, US city cards can have fresh METAR/market coverage but
    no accumulated day max yet. That is still a no-trade state, but it should not
    page as a source critical until the city is actually in a closeout/post-peak
    state or observations are missing/stale.
    """

    if row.get("actual_bucket") not in (None, ""):
        return False
    if str(row.get("scanned_strikes") or "").strip() == "":
        return False
    try:
        if int(row.get("open_child_market_count") or 0) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return False
    try:
        if float(obs_age) > max_obs_age_min:
            return False
    except (TypeError, ValueError):
        return False
    phase = str(row.get("temperature_phase") or "").lower()
    day_state = str(row.get("day_state") or "").lower()
    movement = str(row.get("thermal_movement") or "").lower()
    if row.get("day_max_c") is not None:
        day_max_time_local = str(row.get("day_max_time_local") or "")
        rollover_carry = (
            day_max_time_local.startswith(("00:", "01:"))
            and phase in {"morning_build", "pre_sunrise"}
            and day_state in {"pre_sunrise", "preheat"}
            and movement in {"", "normal", "insufficient_trace"}
        )
        if not rollover_carry:
            return False
    if phase in {"past_peak", "closing_day"} or day_state in {"stalled", "peak_locked", "closeout"}:
        return False
    if movement == "post_peak_or_stalling":
        return False
    return True
