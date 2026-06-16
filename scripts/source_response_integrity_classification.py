"""Source conflict/advisory classification for source response integrity audit.

Pure classification helpers only. They inspect already-built row dictionaries
and do not read/write reports, change gates, send Telegram messages, or touch
live/order state.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.source_response_classification_constants import (
    FORECAST_ABOVE_HARD_BLOCKER_FLAGS,
    HARD_GRADE_PRESSURE_FLAGS,
    HARD_SOURCE_CONFLICT_FLAGS,
)
from scripts.source_response_integrity_advisories import (
    clean_observed_support_divergence_advisory,
    late_context_clean_metar_wu_taf_nowcast_advisory,
    late_context_local_hotspot_advisory,
    late_context_metar_wu_support_advisory,
    late_context_pws_metar_support_advisory,
    late_context_wu_metar_support_advisory,
    late_context_wu_primary_support_advisory,
    metar_wu_support_divergence_advisory,
    metar_primary_wu_taf_missing_support_advisory,
    soft_wu_metar_divergence_advisory,
    stale_metar_wu_support_divergence_advisory,
    support_only_nowcast_conflict,
    supported_pws_nowcast_conflict_advisory,
    wu_primary_taf_missing_support_advisory,
    wu_primary_taf_support_advisory,
)
from scripts.source_response_integrity_freshness import OBS_STALE_WARNING_MIN, safe_float
from scripts.source_response_scan_state import actual_bucket_pending_intraday, fact_and_market_scan_clean


def grade_d_obs_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when grade D is caused by stale support, not stale fact.

    Some hourly-METAR cities carry ``stale_metar`` while a fresher WU/PWS fact,
    the actual bucket, and market scan coverage are already present. For the
    weather brain this is a source-quality note, not a reason to pretend the
    observed bucket is invisible. Hard divergence/nowcast/TAF conflicts still
    stay blocking.
    """

    if str(row.get("source_grade") or "").upper() != "D":
        return False
    if late_context_wu_primary_support_advisory(row, flag_set):
        return True
    if late_context_metar_wu_support_advisory(row, flag_set):
        return True
    if late_context_wu_metar_support_advisory(row, flag_set):
        return True
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return True
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return True
    if metar_wu_support_divergence_advisory(row, flag_set):
        return True
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return True
    if wu_primary_taf_support_advisory(row, flag_set):
        return True
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return True
    if metar_primary_wu_taf_missing_support_advisory(row, flag_set):
        return True
    if late_context_local_hotspot_advisory(row, flag_set):
        return True
    if late_context_pws_metar_support_advisory(row, flag_set):
        return True
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return True
    if clean_observed_support_divergence_advisory(row, flag_set):
        return True
    if support_only_nowcast_conflict(row, flag_set):
        return True
    if "stale_metar" not in flag_set:
        return False
    if HARD_SOURCE_CONFLICT_FLAGS & flag_set or "nowcast_conflict" in flag_set:
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"wu", "pws"}:
        return False
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    return obs_age is not None and obs_age < OBS_STALE_WARNING_MIN


def classify_source_conflict(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Split real source conflicts from conservative nowcast-only advisories.

    A fresh observed actual bucket with scan/topology coverage can still carry
    nowcast conflict when the forecast/model side is stale. That should stay
    visible, but it should not be treated as the same source failure as hard
    source divergence.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    grade_d_obs_advisory = grade_d_obs_support_advisory(row, flag_set)
    hard_source_flags = HARD_SOURCE_CONFLICT_FLAGS & flag_set
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    taf_post_peak_clean = (
        hard_source_flags == {"taf_conflict"}
        and "forecast_above_daymax_after_peak" in flag_set
        and source_grade in {"A", "B", "C"}
        and fact_and_market_scan_clean(row)
        and late_context
    )
    if (
        hard_source_flags == {"taf_conflict"}
        and (
            ("forecast_above_daymax_after_peak" not in flag_set and source_grade in {"A", "B", "C"} and fact_and_market_scan_clean(row))
            or taf_post_peak_clean
        )
    ):
        return "taf_advisory"
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "late_advisory"
    if late_context_metar_wu_support_advisory(row, flag_set):
        return "late_advisory"
    if late_context_wu_metar_support_advisory(row, flag_set):
        return "late_advisory"
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if metar_wu_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "late_advisory"
    if wu_primary_taf_support_advisory(row, flag_set):
        return "taf_advisory"
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if metar_primary_wu_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if late_context_local_hotspot_advisory(row, flag_set):
        return "late_advisory"
    if late_context_pws_metar_support_advisory(row, flag_set):
        return "late_advisory"
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return "advisory"
    if clean_observed_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if actual_bucket_pending_intraday(row):
        if "taf_conflict" in flag_set and source_grade in {"A", "B", "C"}:
            return "taf_advisory"
        if "nowcast_conflict" in flag_set and source_grade in {"A", "B", "C"} and not hard_source_flags:
            return "advisory"
    if late_context and (source_grade in {"A", "B", "C"} or grade_d_obs_advisory) and fact_and_market_scan_clean(row):
        conflict_bits = {"nowcast_conflict", "taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flag_set
        if conflict_bits and "taf_conflict" not in conflict_bits:
            return "late_advisory"
    if support_only_nowcast_conflict(row, flag_set):
        return "advisory"
    if hard_source_flags:
        return "hard"
    if (
        "forecast_above_daymax_after_peak" in flag_set
        and classify_forecast_above_daymax(row, flag_set) != "post_peak_edge"
    ):
        return "hard"
    if "nowcast_conflict" not in flag_set:
        return ""
    if source_grade not in {"A", "B"}:
        if not (
            source_grade == "C"
            and fact_and_market_scan_clean(row)
            and not (HARD_GRADE_PRESSURE_FLAGS & flag_set)
        ):
            return "hard"
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return "hard"
    if not str(row.get("scanned_strikes") or "").strip():
        return "hard"
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return "hard"
    try:
        if float(obs_age) > 20.0:
            return "hard"
    except (TypeError, ValueError):
        return "hard"
    return "advisory"


def classify_forecast_above_daymax(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Classify forecast-above-daymax after peak as edge candidate or hard risk."""

    if "forecast_above_daymax_after_peak" not in flag_set:
        return ""
    if "closeout_mode" not in flag_set:
        return "hard"
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "post_peak_edge"
    if late_context_metar_wu_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if metar_wu_support_divergence_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "post_peak_edge"
    if wu_primary_taf_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if wu_primary_taf_missing_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if metar_primary_wu_taf_missing_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    grade_d_obs_advisory = grade_d_obs_support_advisory(row, flag_set)
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    hard_flags = FORECAST_ABOVE_HARD_BLOCKER_FLAGS & flag_set
    if (
        "taf_conflict" in hard_flags
        and hard_flags <= {"taf_conflict", "stale_metar"}
        and str(row.get("source_grade") or "").upper() in {"A", "B", "C"}
        and fact_and_market_scan_clean(row)
        and late_context
    ):
        return "post_peak_edge"
    if hard_flags and not (grade_d_obs_advisory and hard_flags <= {"stale_metar"}):
        return "hard"
    if (
        str(row.get("source_grade") or "").upper() not in {"A", "B", "C"}
        and not grade_d_obs_advisory
    ):
        return "hard"
    if not fact_and_market_scan_clean(row):
        return "hard"
    return "post_peak_edge"


def classify_grade_pressure(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Return advisory when C grade comes from stale model/closeout pressure.

    Grade C is still important, but if the current observed bucket and market
    scan are clean, and there is no hard source divergence, it should be tracked
    as source-grade pressure instead of a source failure.
    """

    if str(row.get("source_grade") or "").upper() != "C":
        return ""
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "advisory"
    if late_context_metar_wu_support_advisory(row, flag_set):
        return "advisory"
    if late_context_wu_metar_support_advisory(row, flag_set):
        return "advisory"
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return "advisory"
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return "advisory"
    if metar_wu_support_divergence_advisory(row, flag_set):
        return "advisory"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "advisory"
    if wu_primary_taf_support_advisory(row, flag_set):
        return "advisory"
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if metar_primary_wu_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return "advisory"
    if not fact_and_market_scan_clean(row):
        return "hard"
    if "forecast_above_daymax_after_peak" in flag_set and classify_forecast_above_daymax(row, flag_set) != "post_peak_edge":
        return "hard"
    if (HARD_GRADE_PRESSURE_FLAGS & flag_set) == {"taf_conflict"}:
        return "advisory"
    if (HARD_GRADE_PRESSURE_FLAGS - {"forecast_above_daymax_after_peak"}) & flag_set:
        return "hard"
    return "advisory"
