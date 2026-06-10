"""Source detail assembler for weather-brain source reliability drilldown.

Pure helper extracted from the runner-facing source reliability board. It
assembles already-loaded source/response/conflict rows into operator diagnostic
fields only; it does not read/write files or change paper permissions, Telegram
readiness, live gates, or source policy.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from scripts.weather_brain_nowcast_repair import nowcast_repair_detail
from scripts.weather_brain_source_context_repairs import (
    post_peak_closeout_repair_detail,
    preview_policy_detail,
    taf_conflict_repair_detail,
)
from scripts.weather_brain_source_split_detail import observed_source_split_detail


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def _observed_temp_from_key(value: Any) -> float | None:
    text = str(value or "").strip()
    if "|" not in text:
        return None
    return _safe_float(text.rsplit("|", 1)[-1])


def source_detail(
    *,
    source_row: Mapping[str, Any],
    response_row: Mapping[str, Any],
    conflict_row: Mapping[str, Any],
    root_cause_name: str,
    tg_row: Mapping[str, Any],
    source_registry_row: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source_flags = sorted(
        set(
            _listify(source_row.get("source_flags"))
            + _listify(response_row.get("source_flags"))
            + _listify(conflict_row.get("source_flags"))
        )
    )
    issues = sorted(
        set(
            _listify(source_row.get("issues"))
            + _listify(response_row.get("issues"))
            + _listify(conflict_row.get("issues"))
        )
    )
    fastest_source = str(source_row.get("freshest_source") or response_row.get("fastest_obs_source") or "")
    metar_age = _safe_float(source_row.get("metar_age_min") or response_row.get("metar_age_min"))
    wu_age = _safe_float(source_row.get("wu_age_min") or response_row.get("wu_age_min"))
    pws_age = _safe_float(source_row.get("pws_age_min") or response_row.get("pws_age_min"))
    freshest_age = _safe_float(source_row.get("freshest_age_min") or response_row.get("fastest_obs_age_min"))
    detail = {
        "source_flags": source_flags,
        "issues": issues,
        "current_response_source_flags": _listify(response_row.get("source_flags")),
        "current_response_issues": _listify(response_row.get("issues")),
        "fastest_source": fastest_source or None,
        "freshest_age_min": freshest_age,
        "metar_age_min": metar_age,
        "wu_age_min": wu_age,
        "pws_age_min": pws_age,
        "wu_metar_delta_c": _safe_float(response_row.get("wu_metar_delta_c")),
        "pws_metar_delta_c": _safe_float(response_row.get("pws_metar_delta_c")),
        "source_consistency_score": _safe_float(response_row.get("source_consistency_score")),
        "observation_trust_score": _safe_float(response_row.get("observation_trust_score")),
        "pws_support_rate": _safe_float(response_row.get("pws_support_rate")),
        "pws_metar_divergence_rate": _safe_float(response_row.get("pws_metar_divergence_rate")),
        "nearby_support_rate": _safe_float(response_row.get("nearby_support_rate")),
        "source_reliability_score": _safe_float(response_row.get("source_reliability_score")),
        "source_reliability_sample_size": response_row.get("source_reliability_sample_size"),
        "local_date": response_row.get("local_date"),
        "metar_observation_key": response_row.get("metar_observation_key"),
        "wu_observation_key": response_row.get("wu_observation_key"),
        "pws_observation_key": response_row.get("pws_observation_key"),
        "metar_observed_temp_c": _observed_temp_from_key(response_row.get("metar_observation_key"))
        if _observed_temp_from_key(response_row.get("metar_observation_key")) is not None
        else _safe_float(response_row.get("metar_observed_temp_c")),
        "wu_observed_temp_c": _observed_temp_from_key(response_row.get("wu_observation_key"))
        if _observed_temp_from_key(response_row.get("wu_observation_key")) is not None
        else _safe_float(response_row.get("wu_observed_temp_c")),
        "pws_observed_temp_c": _observed_temp_from_key(response_row.get("pws_observation_key"))
        if _observed_temp_from_key(response_row.get("pws_observation_key")) is not None
        else _safe_float(response_row.get("pws_observed_temp_c")),
        "day_max_c": _safe_float(response_row.get("day_max_c")),
        "runtime_cycle_status": response_row.get("runtime_cycle_status"),
        "runtime_updated_this_cycle": response_row.get("runtime_updated_this_cycle"),
        "preview_verdict": response_row.get("preview_verdict") or conflict_row.get("preview_verdict"),
        "preview_blocking_gates": response_row.get("preview_blocking_gates") or conflict_row.get("preview_blocking_gates"),
        "preview_blocking_reason": response_row.get("preview_blocking_reason") or conflict_row.get("preview_blocking_reason"),
        "thermal_issues": _listify(response_row.get("thermal_issues")),
        "day_max_time_local": response_row.get("day_max_time_local"),
        "day_state": response_row.get("day_state"),
        "temperature_phase": response_row.get("temperature_phase"),
        "thermal_movement": response_row.get("thermal_movement"),
        "actual_bucket_unit": response_row.get("unit") or response_row.get("market_unit"),
        "actual_bucket": response_row.get("actual_bucket"),
        "actual_bucket_scanned": response_row.get("actual_bucket_scanned"),
        "tg_row_state": tg_row.get("row_state"),
        "source_role": (source_registry_row or {}).get("source_role"),
        "taf_context_policy": (source_registry_row or {}).get("taf_context_policy"),
        "settlement_reference_source": (source_registry_row or {}).get("settlement_reference_source"),
        "support_hourly_icao": (source_registry_row or {}).get("support_hourly_icao"),
    }
    detail.update(observed_source_split_detail(detail))
    detail.update(preview_policy_detail(detail))
    if root_cause_name == "taf_context_bypass_recorded":
        detail["data_gap_type"] = "taf_context_bypass_recorded"
        detail["promotion_safety_state"] = "blocked_until_bypass_is_validated_by_forward_evidence"
        detail["unblock_conditions"] = [
            "city registry explicitly marks TAF as support-only optional for this settlement source",
            "settlement source remains HKO daily extract, not the airport support source",
            "forward source/truth samples prove airport support divergence is not driving bucket judgment",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "taf_missing":
        detail["data_gap_type"] = "taf_context_missing"
        detail["promotion_safety_state"] = "blocked_until_taf_context_or_multisource_bypass"
        detail["unblock_conditions"] = [
            "TAF context restored or explicitly marked unavailable for this city",
            "observed source remains fresh during local entry window",
            "at least one supporting observed source is fresh or missing-TAF bypass is explicitly allowed",
            "nowcast conflict is absent or explained by observed heating path",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "intraday_pending_bucket":
        detail["data_gap_type"] = "actual_bucket_pending_intraday"
        detail["promotion_safety_state"] = "waiting_for_first_usable_intraday_bucket"
        detail["unblock_conditions"] = [
            "first usable intraday actual bucket is visible",
            "observed source remains fresh during local entry window",
            "missing TAF remains support-only or is restored",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "nowcast_conflict":
        detail.update(nowcast_repair_detail(detail))
        detail["data_gap_type"] = "nowcast_vs_observed_conflict"
        detail["promotion_safety_state"] = "blocked_until_nowcast_matches_observed_heating"
        detail["unblock_conditions"] = [
            "nowcast agrees with observed heating path or is downgraded as noisy",
            "temperature trace is present and fresh enough for bucket judgment",
            "primary/supporting observed sources agree on the active bucket",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "pws_metar_local_hotspot_conflict":
        detail["data_gap_type"] = "pws_metar_local_hotspot_divergence"
        detail["promotion_safety_state"] = "blocked_until_local_hotspot_source_split_resolved"
        detail["unblock_conditions"] = [
            "PWS and METAR agree on the active bucket or the local hotspot source is explicitly deweighted",
            "observed heating path supports the chosen bucket without runner-up ambiguity",
            "temperature trace is present and fresh enough for bucket judgment",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "post_peak_forecast_above_daymax_conflict":
        detail.update(post_peak_closeout_repair_detail(detail))
        detail["data_gap_type"] = "post_peak_forecast_vs_observed_daymax_conflict"
        detail["promotion_safety_state"] = "blocked_until_post_peak_forecast_conflict_resolved"
        detail["unblock_conditions"] = [
            "post-peak forecast-above-daymax conflict is replayed against official observed bucket",
            "stale support source is refreshed or explicitly marked support-only",
            "settlement/source closeout review is complete for the city",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "late_context_conflict":
        detail["data_gap_type"] = "late_context_or_stale_observed_support"
        detail["promotion_safety_state"] = "blocked_until_fresh_entry_window_context"
        detail["unblock_conditions"] = [
            "city is inside local entry window rather than post-peak/closeout context",
            "observed source freshness is acceptable for bucket judgment",
            "temperature trace is present when the city needs heating-path validation",
            "nowcast conflict advisory is absent or downgraded by fresh observed support",
            "candidate has real market price, not defaulted price",
        ]
    elif root_cause_name == "taf_conflict":
        detail.update(taf_conflict_repair_detail(detail))
        detail["data_gap_type"] = "taf_vs_observed_conflict"
        detail["promotion_safety_state"] = "blocked_until_taf_conflict_resolved"
        detail["unblock_conditions"] = [
            "TAF conflict is reconciled against observed heating path",
            "supporting observed sources agree with the chosen bucket",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "observed_source_preference_conflict":
        detail["data_gap_type"] = "observed_source_preference_conflict"
        detail["promotion_safety_state"] = "blocked_until_operator_source_preference_review"
        detail["unblock_conditions"] = [
            "durable observed-source samples identify a preferred source or unresolved split",
            "operator accepts/deweights the observed-source preference without changing TG/live gates",
            "current city row has clean source, fresh timing, and real price",
            "Telegram gate remains strict-paper clean before any operator-watch send",
        ]
    elif root_cause_name == "taf_observed_source_divergence":
        detail["data_gap_type"] = "taf_plus_observed_source_divergence"
        detail["promotion_safety_state"] = "blocked_until_taf_and_source_divergence_resolved"
        detail["unblock_conditions"] = [
            "TAF conflict is reconciled against observed heating path",
            "METAR/WU/PWS observed sources agree on active bucket or one source is explicitly deweighted",
            "current active bucket matches replay/closeout truth for this regime",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        detail["data_gap_type"] = "nocturnal_daymax_vs_daytime_heating_conflict"
        detail["promotion_safety_state"] = "blocked_until_nocturnal_daymax_replay_resolved"
        detail["unblock_conditions"] = [
            "overnight daymax is replayed against daytime heating path",
            "TAF/nowcast disagreement is explained by local regime or corrected",
            "supporting observed sources agree with the active daytime bucket",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    else:
        detail["data_gap_type"] = root_cause_name
        detail["promotion_safety_state"] = "blocked_until_source_root_cause_resolved"
        detail["unblock_conditions"] = [
            "source root cause is resolved or explicitly downgraded",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    return detail
