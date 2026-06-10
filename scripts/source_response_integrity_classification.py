"""Source conflict/advisory classification for source response integrity audit.

Pure classification helpers only. They inspect already-built row dictionaries
and do not read/write reports, change gates, send Telegram messages, or touch
live/order state.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.source_response_classification_constants import (
    CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS,
    FORECAST_ABOVE_HARD_BLOCKER_FLAGS,
    HARD_GRADE_PRESSURE_FLAGS,
    HARD_SOURCE_CONFLICT_FLAGS,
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
from scripts.source_response_scan_state import actual_bucket_pending_intraday, fact_and_market_scan_clean


def support_only_nowcast_conflict(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when nowcast conflict is only a stale-support disagreement.

    These rows still carry a fresh WU/PWS fact and a visible actual bucket, but
    the slower METAR/nearby support layer is stale enough to trip the generic
    nowcast-conflict bit. That should be treated as advisory unless we also see
    an explicit source divergence or TAF disagreement.
    """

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
    """Return true for post-peak local-hotspot divergence that should stay advisory.

    Some closeout/post-peak cities can show a fresh, scanned actual bucket while
    PWS-vs-METAR disagrees because a local hotspot lingers after the peak. That
    is useful context, but once the observed bucket and market scan are clean it
    should not be promoted into the same hard source failure bucket as a live
    transport or broad-source divergence.
    """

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
    """Return true for supported PWS/METAR split in late/post-peak context.

    This is the EGLC-like case: WU/METAR agree, PWS is slightly warmer, source
    split sample is still tiny, and the city is already in post-peak/noisy
    market context. That should stay out of Telegram, but it should not look
    like the LLBG-style hard source bug where PWS has no support and diverges
    strongly from METAR.
    """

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
    """Return true when PWS/nowcast friction is support noise, not source failure.

    EGLC-like rows can have fresh WU/METAR agreement while a warmer PWS support
    trace and stale nearby layer trip generic nowcast/source conflict. Keep that
    out of Telegram, but classify it as source advisory so the real blocker can
    remain weather-variable or surface quality.
    """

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
    """Return true when divergence flags are stale but observed sources agree.

    OEJN-like rows can carry old support flags such as ``wu_metar_divergence``
    while the current observed evidence is clean: fresh METAR, WU agrees with
    METAR, nearby support is high, and source consistency/trust are strong.
    Those rows still should not jump into Telegram if preview/closeout gates
    block them, but they should not be represented as source repair required.
    """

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
    """Return true for late TAF/nowcast friction when observed truth is clean.

    This is the ZBAA-like closeout case: TAF/nowcast/support flags still look
    noisy, but the actual bucket is scanned, WU is fresh, WU agrees with METAR,
    and observation trust is good. That should stay out of Telegram, but it is
    not the same as a live source divergence where observed truth is unreliable.
    """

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
    """Return true for WU-primary closeout rows where stale METAR support is the only drag.

    Chengdu-like rows can be physically clean on the observed WU bucket while
    the slower METAR/nearby support layer and late TAF disagreement keep the
    generic grade at D. In closeout/post-peak context that should be tracked as
    late-context evidence, not as a fresh hard source transport failure.
    """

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
    """Return true when METAR-vs-WU divergence is only sparse/stale support noise.

    These rows still have a fresh observed actual bucket and full scan coverage,
    but one of the observation sources lags enough to trip a generic
    ``wu_metar_divergence`` flag. Treat that as advisory unless we also see
    TAF/nowcast/PWS conflict.
    """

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
    """Return true when wu/metar divergence is explicitly marked soft support-only.

    This covers fast-heating intraday rows where the observed bucket and market
    scan are already clean, the only drag is a stale/duplicate METAR support
    layer, and the source feed explicitly labels the divergence as soft rather
    than a real live nowcast split.
    """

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
    """Return true when stale METAR support lags a fresh WU fact.

    LEMD-like rows can show a visible actual bucket and fresh WU observation
    while the METAR support layer is old enough to create a WU/METAR split.
    That is source caution, not a fresh hard transport/source failure. Keep it
    out of Telegram, but do not require a source repair before normal late
    context handling.
    """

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
    """Return true when WU-primary fact is clean and TAF conflict is support-only.

    Mexico-City-like rows can have a fresh WU fact plus scanned actual bucket
    while slower METAR support and TAF disagreement keep the generic runtime
    source grade at D. That should stay advisory unless we also see a direct
    source divergence such as WU-vs-METAR or PWS conflict.
    """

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
    """Return true when missing TAF is only support friction for a fresh WU fact.

    Some market stations settle from a WU station while METAR/TAF context is
    supporting evidence. If the WU observation is fresh, the actual bucket is
    visible, and market scan coverage is present, missing TAF context should
    stay advisory until it combines with a real source divergence.
    """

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


def late_context_metar_wu_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for metar-primary late rows where WU is fresher but only support is stale.

    These rows are already in late/closeout context, the actual bucket is
    visible, and the disagreement comes from stale METAR support versus a
    fresher WU trace. That should remain a late-context advisory, not a fresh
    hard runtime source failure.
    """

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
    """Return true for wu-primary late rows where fresher METAR is only support friction."""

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
