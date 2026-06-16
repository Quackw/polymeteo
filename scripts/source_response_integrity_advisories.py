"""Advisory predicate helpers for source response integrity classification.

These helpers are pure predicates over prebuilt row dictionaries and flag sets.
They do not read/write reports, change gates, send Telegram messages, or touch
live/order state.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.source_response_classification_constants import (
    CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS,
    LATE_CONTEXT_CLEAN_METAR_WU_TAF_NOWCAST_FLAGS,
    LATE_CONTEXT_LOCAL_HOTSPOT_FLAGS,
    LATE_CONTEXT_METAR_WU_SUPPORT_FLAGS,
    LATE_CONTEXT_PWS_METAR_SUPPORT_FLAGS,
    LATE_CONTEXT_WU_METAR_SUPPORT_FLAGS,
    LATE_CONTEXT_WU_PRIMARY_SUPPORT_FLAGS,
    METAR_WU_SUPPORT_DIVERGENCE_FLAGS,
    SOFT_WU_METAR_SUPPORT_FLAGS,
    SUPPORTED_PWS_NOWCAST_ADVISORY_FLAGS,
    SUPPORT_ONLY_NOWCAST_FLAGS,
    WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS,
    WU_PRIMARY_TAF_SUPPORT_FLAGS,
)
from scripts.source_response_integrity_freshness import OBS_STALE_WARNING_MIN, safe_float
from scripts.source_response_scan_state import fact_and_market_scan_clean


def support_only_nowcast_conflict(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    if "nowcast_conflict" not in flag_set:
        return False
    if {"wu_metar_divergence", "pws_metar_divergence", "taf_conflict"} & flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if row.get("topology_status") in {"", None, "missing"}:
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"wu", "pws"}:
        return False
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    if obs_age is None or obs_age >= OBS_STALE_WARNING_MIN:
        return False
    return flag_set <= SUPPORT_ONLY_NOWCAST_FLAGS


def late_context_local_hotspot_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "pws_metar_divergence" not in flag_set or "nowcast_conflict" not in flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar"} & flag_set:
        return False
    if not {"consensus_local_hotspot", "consensus_local_bias_detected"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_LOCAL_HOTSPOT_FLAGS


def late_context_pws_metar_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "pws_metar_divergence" not in flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar", "nowcast_conflict"} & flag_set:
        return False
    if not {"consensus_mixed", "consensus_mixed_support", "pws_duplicate"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    pws_support = safe_float(row.get("pws_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    pws_delta = safe_float(row.get("pws_metar_delta_c"))
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if pws_support is None or pws_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    if pws_delta is None or abs(pws_delta) > 2.0:
        return False
    if wu_delta is not None and abs(wu_delta) > 1.0:
        return False
    return flag_set <= LATE_CONTEXT_PWS_METAR_SUPPORT_FLAGS


def supported_pws_nowcast_conflict_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if not {"nowcast_conflict", "pws_metar_divergence"} <= flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar"} & flag_set:
        return False
    if not {"consensus_mixed", "consensus_mixed_support", "pws_duplicate"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"metar", "wu"}:
        return False
    pws_support = safe_float(row.get("pws_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    pws_delta = safe_float(row.get("pws_metar_delta_c"))
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    trust = safe_float(row.get("observation_trust_score"))
    consistency = safe_float(row.get("source_consistency_score"))
    if pws_support is None or pws_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    if pws_delta is None or abs(pws_delta) > 3.0:
        return False
    if wu_delta is not None and abs(wu_delta) > 1.0:
        return False
    if trust is not None and trust < 0.6:
        clean_primary_observation = (
            trust >= 0.4
            and fastest_source == "wu"
            and wu_delta is not None
            and abs(wu_delta) <= 0.5
            and consistency is not None
            and consistency >= 0.5
            and pws_support >= 0.9
            and (pws_divergence is None or pws_divergence <= 0.05)
            and abs(pws_delta) <= 2.0
        )
        if not clean_primary_observation:
            return False
    if consistency is not None and consistency < 0.5:
        return False
    return flag_set <= SUPPORTED_PWS_NOWCAST_ADVISORY_FLAGS


def clean_observed_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"A", "B", "C"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"pws_metar_divergence", "taf_conflict", "nowcast_conflict"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row, max_obs_age_min=12.0):
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if wu_delta is None or abs(wu_delta) > 1.0:
        return False
    consistency = safe_float(row.get("source_consistency_score"))
    trust = safe_float(row.get("observation_trust_score"))
    nearby_support = safe_float(row.get("nearby_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    if consistency is None or consistency < 0.9:
        return False
    if trust is None or trust < 0.8:
        return False
    if nearby_support is not None and nearby_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    return flag_set <= CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS


def late_context_clean_metar_wu_taf_nowcast_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"B", "C"}:
        return False
    if not {"nowcast_conflict", "taf_conflict", "wu_metar_divergence"} <= flag_set:
        return False
    if "forecast_above_daymax_after_peak" not in flag_set:
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"} or fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row, max_obs_age_min=12.0):
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT", "UNSTABLE"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    consistency = safe_float(row.get("source_consistency_score"))
    trust = safe_float(row.get("observation_trust_score"))
    if wu_delta is None or abs(wu_delta) > 0.5:
        return False
    if consistency is None or consistency < 0.5:
        return False
    if trust is None:
        return False
    if trust < 0.75:
        metar_age = safe_float(row.get("metar_age_min"))
        fresh_wu_confirms_recent_metar = (
            trust >= 0.55
            and fastest_source == "wu"
            and metar_age is not None
            and metar_age <= 30.0
            and abs(wu_delta) <= 0.25
            and consistency >= 0.55
        )
        if not fresh_wu_confirms_recent_metar:
            return False
    return flag_set <= LATE_CONTEXT_CLEAN_METAR_WU_TAF_NOWCAST_FLAGS


def late_context_wu_primary_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if "forecast_above_daymax_after_peak" not in flag_set:
        return False
    if not {"nowcast_conflict", "taf_conflict"} & flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_WU_PRIMARY_SUPPORT_FLAGS


def metar_wu_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"pws_metar_divergence", "taf_conflict", "nowcast_conflict"} & flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"}:
        return False
    if fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if source_grade == "D":
        metar_age = safe_float(row.get("metar_age_min"))
        if metar_age is None or metar_age > OBS_STALE_WARNING_MIN:
            return False
    return flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS


def soft_wu_metar_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"nowcast_conflict", "taf_conflict", "pws_metar_divergence"} & flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"}:
        return False
    if fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if "stale_metar" not in flag_set:
        return False
    metar_age = safe_float(row.get("metar_age_min"))
    if metar_age is None or metar_age <= OBS_STALE_WARNING_MIN:
        return False
    if "wu_metar_soft_divergence" in flag_set:
        return flag_set <= SOFT_WU_METAR_SUPPORT_FLAGS
    return (
        source_grade == "D"
        and primary_source == "metar"
        and fastest_source == "wu"
        and flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS
    )


def stale_metar_wu_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    if str(row.get("source_grade") or "").upper() != "D":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"nowcast_conflict", "taf_conflict", "pws_metar_divergence"} & flag_set:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "metar":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if not fact_and_market_scan_clean(row):
        return False
    metar_age = safe_float(row.get("metar_age_min"))
    if metar_age is None or metar_age <= OBS_STALE_WARNING_MIN:
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if wu_delta is None or abs(wu_delta) > 2.0:
        return False
    consistency = safe_float(row.get("source_consistency_score"))
    if consistency is not None and consistency < 0.65:
        return False
    nearby_support = safe_float(row.get("nearby_support_rate"))
    if nearby_support is not None and nearby_support < 0.75:
        return False
    return flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS - {"stale_metar"}


def wu_primary_taf_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "taf_conflict" not in flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if {"wu_metar_divergence", "pws_metar_divergence"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    return flag_set <= WU_PRIMARY_TAF_SUPPORT_FLAGS


def wu_primary_taf_missing_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "taf_missing" not in flag_set or "nowcast_conflict" not in flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if {"taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    return flag_set <= WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS


def metar_primary_wu_taf_missing_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "metar":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "taf_missing" not in flag_set or "nowcast_conflict" not in flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if {"taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    metar_age = safe_float(row.get("metar_age_min"))
    if metar_age is None or metar_age <= OBS_STALE_WARNING_MIN:
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if wu_delta is None or abs(wu_delta) > 1.0:
        return False
    nearby_support = safe_float(row.get("nearby_support_rate"))
    if nearby_support is not None and nearby_support < 0.8:
        return False
    consistency = safe_float(row.get("source_consistency_score"))
    if consistency is not None and consistency < 0.8:
        return False
    trust = safe_float(row.get("observation_trust_score"))
    if trust is not None and trust < 0.4:
        return False
    return flag_set <= WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS


def late_context_metar_wu_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "metar":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "stale_metar" not in flag_set:
        return False
    if not ({"nowcast_conflict", "taf_conflict", "wu_metar_divergence"} & flag_set):
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_METAR_WU_SUPPORT_FLAGS


def late_context_wu_metar_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"B", "C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "metar":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if not ({"nowcast_conflict", "taf_conflict"} & flag_set):
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_WU_METAR_SUPPORT_FLAGS
