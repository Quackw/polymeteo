from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

from forecast.project_airport_live import compute_observation_trust_score
from evidence.project_station_consensus import compute_reliability_aware_consensus_score
from evidence.source_qc_reliability import build_source_reliability_profile, update_verification_counters
from evidence.source_qc_utils import (
    _clamp01,
    _detect_metar_auto_flag,
    _detect_metar_report_type,
    _fresh_nearby_count,
    _metar_dewpoint,
    _metar_temp,
    _observation_key,
    _parse_timestamp_to_age_minutes,
    _quality_grade,
    _quality_reason,
    _safe_float,
    _safe_int,
    _valid_model_maxes,
)


def build_source_qc_contract(
    *,
    cycle_utc: Optional[str],
    icao: str,
    state_row: Dict,
    metar: Optional[Dict],
    taf_raw: Optional[str],
    taf_parsed: Optional[Dict],
    nearby: Optional[List[Dict]] = None,
    consensus_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    day_state_info: Optional[Dict] = None,
    temperature_contract: Optional[Dict] = None,
    local_hour: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, object]:
    now_utc = now_utc or datetime.now(timezone.utc)
    metar = metar or {}
    taf_parsed = taf_parsed or {}
    nearby = nearby or []
    consensus_info = consensus_info or {}
    nowcast_info = nowcast_info or {}
    day_state_info = day_state_info or {}
    temperature_contract = temperature_contract or {}

    metar_age_min = _safe_int(state_row.get("metar_age_min"))
    forecast_age_min = _parse_timestamp_to_age_minutes(state_row.get("forecast_loaded_at"), now_utc=now_utc)
    model_cycle_age_min = _parse_timestamp_to_age_minutes(state_row.get("model_cycle_updated_at"), now_utc=now_utc)
    primary_forecast_loaded = bool(state_row.get("forecast_full") is not None)
    valid_model_maxes = _valid_model_maxes(state_row)
    ensemble_loaded = bool(valid_model_maxes or _safe_float(state_row.get("model_max_avg")) is not None)
    forecast_loaded = bool(primary_forecast_loaded or ensemble_loaded)
    wu_age_min = _parse_timestamp_to_age_minutes(
        (state_row.get("last_wu_obs") or {}).get("obs_epoch") or state_row.get("wu_time_utc"),
        now_utc=now_utc,
    )
    pws_age_min = _parse_timestamp_to_age_minutes(state_row.get("pws_time"), now_utc=now_utc)

    metar_temp = _metar_temp(metar)
    metar_dewpoint = _metar_dewpoint(metar)
    wu_temp = _safe_float(state_row.get("wu_temp"))
    pws_temp = _safe_float(state_row.get("pws_temp"))
    wu_metar_delta = None if wu_temp is None or metar_temp is None else round(wu_temp - metar_temp, 1)
    pws_metar_delta = None if pws_temp is None or metar_temp is None else round(pws_temp - metar_temp, 1)
    metar_raw = metar.get("raw") or state_row.get("last_metar_raw") or ""
    metar_report_type = _detect_metar_report_type(metar_raw)
    metar_special_flag = metar_report_type == "SPECI"
    metar_auto_flag = _detect_metar_auto_flag(metar_raw)

    taf_meta = dict((taf_parsed or {}).get("_meta") or {})
    taf_present = bool(str(taf_raw or "").strip())
    taf_parse_ok = bool(taf_meta.get("parse_ok")) if taf_present else False

    model_range = state_row.get("model_max_range") or []
    model_spread = None
    if len(model_range) >= 2 and None not in model_range:
        model_spread = round(float(model_range[1]) - float(model_range[0]), 1)
    elif len(valid_model_maxes) >= 2:
        model_values = list(valid_model_maxes.values())
        model_spread = round(max(model_values) - min(model_values), 1)

    nearby_count = len(nearby)
    nearby_fresh_count = _fresh_nearby_count(nearby)
    consensus_reliability = compute_reliability_aware_consensus_score(consensus_info, nearby=nearby)
    previous_qc = dict(state_row.get("last_source_qc_info") or {})

    source_conflict_flags: List[str] = []
    stale_flags: List[str] = []
    parse_flags: List[str] = []

    metar_observation_key = _observation_key(
        metar.get("time_utc") or state_row.get("metar_time_utc"),
        metar_temp,
    )
    wu_observation_key = _observation_key(
        (state_row.get("last_wu_obs") or {}).get("obs_epoch") or state_row.get("wu_time_utc"),
        wu_temp,
    )
    pws_observation_key = _observation_key(state_row.get("pws_time"), pws_temp)
    metar_duplicate_flag = bool(
        metar_observation_key
        and metar_observation_key == previous_qc.get("metar_observation_key")
        and metar_age_min is not None
        and metar_age_min >= 20
    )
    wu_duplicate_flag = bool(
        wu_observation_key
        and wu_observation_key == previous_qc.get("wu_observation_key")
        and wu_age_min is not None
        and wu_age_min >= 15
    )
    pws_duplicate_flag = bool(
        pws_observation_key
        and pws_observation_key == previous_qc.get("pws_observation_key")
        and pws_age_min is not None
        and pws_age_min >= 10
    )

    if metar_age_min is None:
        stale_flags.append("metar_age_unknown")
    elif metar_age_min >= 35:
        stale_flags.append("stale_metar")
    if forecast_age_min is None and not ensemble_loaded:
        stale_flags.append("forecast_age_unknown")
    elif forecast_age_min is not None and forecast_age_min >= 180:
        stale_flags.append("forecast_stale")
    if model_cycle_age_min is None:
        stale_flags.append("model_cycle_age_unknown")
    elif model_cycle_age_min >= 120:
        stale_flags.append("model_cycle_stale")
    if wu_temp is not None and wu_age_min is not None and wu_age_min >= 25:
        stale_flags.append("stale_wu")
    if pws_temp is not None and pws_age_min is not None and pws_age_min >= 15:
        stale_flags.append("stale_pws")
    if nearby_count > 0 and nearby_fresh_count == 0:
        stale_flags.append("nearby_all_stale")
    elif nearby_count > 0 and nearby_fresh_count < max(1, nearby_count // 2):
        stale_flags.append("nearby_partly_stale")

    if metar_temp is None:
        parse_flags.append("metar_temp_missing")
    if metar_dewpoint is None:
        parse_flags.append("metar_dewpoint_missing")
    if metar.get("wind_dir") is None or metar.get("wind_kt") is None:
        parse_flags.append("metar_wind_missing")
    if taf_present and not taf_parse_ok:
        parse_flags.append("taf_parse_failed")
    if not taf_present:
        parse_flags.append("taf_missing")
    if metar_duplicate_flag:
        parse_flags.append("metar_duplicate")
    if wu_duplicate_flag:
        parse_flags.append("wu_duplicate")
    if pws_duplicate_flag:
        parse_flags.append("pws_duplicate")

    if wu_metar_delta is not None:
        if abs(wu_metar_delta) >= 2.0:
            source_conflict_flags.append("wu_metar_divergence")
        elif abs(wu_metar_delta) >= 1.2:
            source_conflict_flags.append("wu_metar_soft_divergence")
    if pws_metar_delta is not None:
        if abs(pws_metar_delta) >= 2.0:
            source_conflict_flags.append("pws_metar_divergence")
        elif abs(pws_metar_delta) >= 1.2:
            source_conflict_flags.append("pws_metar_soft_divergence")

    consensus_status = str(consensus_info.get("status") or "")
    if consensus_status in {"mixed", "local_hotspot", "local_cool_bias"}:
        source_conflict_flags.append(f"consensus_{consensus_status}")
    if consensus_reliability.get("flags"):
        source_conflict_flags.extend(
            [f"consensus_{flag}" for flag in consensus_reliability.get("flags") or []]
        )

    if "taf_conflict" in (temperature_contract.get("conflict_flags") or []):
        source_conflict_flags.append("taf_conflict")
    if "forecast_above_daymax_after_peak" in (temperature_contract.get("conflict_flags") or []):
        source_conflict_flags.append("forecast_above_daymax_after_peak")
    if str(nowcast_info.get("status") or "") in {"medium", "high"}:
        source_conflict_flags.append("nowcast_conflict")
    if bool(temperature_contract.get("closeout_mode")):
        source_conflict_flags.append("closeout_mode")

    forecast_semantic_stale_flag = bool(
        "forecast_above_daymax_after_peak" in source_conflict_flags
        or (
            bool(temperature_contract.get("closeout_mode"))
            and forecast_age_min is not None
            and forecast_age_min >= 90
        )
    )
    taf_window_alignment_flag = bool(
        taf_present and (taf_meta.get("has_tx") or taf_meta.get("has_precip_window") or taf_meta.get("has_ts_window"))
    )
    nearby_sparse_flag = bool(nearby_count < 2 or nearby_fresh_count < 2 or "sparse_support" in (consensus_reliability.get("flags") or []))
    nearby_cluster_bias_flag = bool(
        "clustered_nearby" in (consensus_reliability.get("flags") or [])
        or consensus_status in {"local_hotspot", "local_cool_bias"}
    )
    day_boundary_risk_flag = bool(local_hour is not None and local_hour in {23, 0, 1, 2} and (metar_age_min is None or metar_age_min >= 20))

    freshness_score = 1.0
    if metar_age_min is None:
        freshness_score -= 0.25
    elif metar_age_min > 35:
        freshness_score -= 0.35
    elif metar_age_min > 20:
        freshness_score -= 0.18
    elif metar_age_min > 10:
        freshness_score -= 0.06

    if forecast_age_min is None and not ensemble_loaded:
        freshness_score -= 0.12
    elif forecast_age_min is not None and forecast_age_min > 180:
        freshness_score -= 0.18
    elif forecast_age_min is not None and forecast_age_min > 120:
        freshness_score -= 0.08

    if model_cycle_age_min is None:
        freshness_score -= 0.12
    elif model_cycle_age_min > 120:
        freshness_score -= 0.18
    elif model_cycle_age_min > 60:
        freshness_score -= 0.08

    if "stale_wu" in stale_flags:
        freshness_score -= 0.08
    if "stale_pws" in stale_flags:
        freshness_score -= 0.08
    if "nearby_all_stale" in stale_flags:
        freshness_score -= 0.10
    elif "nearby_partly_stale" in stale_flags:
        freshness_score -= 0.05
    if metar_duplicate_flag:
        freshness_score -= 0.08
    if wu_duplicate_flag:
        freshness_score -= 0.05
    if pws_duplicate_flag:
        freshness_score -= 0.05
    freshness_score = _clamp01(freshness_score)

    source_consistency_score = 1.0
    if "wu_metar_divergence" in source_conflict_flags:
        source_consistency_score -= 0.30
    elif "wu_metar_soft_divergence" in source_conflict_flags:
        source_consistency_score -= 0.15
    if "pws_metar_divergence" in source_conflict_flags:
        source_consistency_score -= 0.25
    elif "pws_metar_soft_divergence" in source_conflict_flags:
        source_consistency_score -= 0.12
    if consensus_status == "mixed":
        source_consistency_score -= 0.15
    elif consensus_status in {"local_hotspot", "local_cool_bias"}:
        source_consistency_score -= 0.22
    if "taf_conflict" in source_conflict_flags:
        source_consistency_score -= 0.10
    if "nowcast_conflict" in source_conflict_flags:
        source_consistency_score -= 0.08
    if "forecast_above_daymax_after_peak" in source_conflict_flags:
        source_consistency_score -= 0.20
    if nearby_cluster_bias_flag:
        source_consistency_score -= 0.08
    if forecast_semantic_stale_flag:
        source_consistency_score -= 0.06
    source_consistency_score = _clamp01(source_consistency_score)

    observation_trust_score = compute_observation_trust_score(
        metar_age_min=metar_age_min,
        consensus_info=consensus_info,
        wu_temp=wu_temp,
        metar_temp=metar_temp,
        metar_has_temp=metar_temp is not None,
        metar_has_dewpoint=metar_dewpoint is not None,
        metar_has_wind=metar.get("wind_dir") is not None and metar.get("wind_kt") is not None,
    )
    if metar_duplicate_flag:
        observation_trust_score = _clamp01(observation_trust_score - 0.08)
    if wu_duplicate_flag or pws_duplicate_flag:
        observation_trust_score = _clamp01(observation_trust_score - 0.04)

    observation_preference = "metar"
    if metar_age_min is not None and metar_age_min > 35 and wu_temp is not None and "wu_metar_divergence" not in source_conflict_flags:
        observation_preference = "wu_corroboration"
    elif metar_age_min is not None and metar_age_min > 35 and pws_temp is not None and "pws_metar_divergence" not in source_conflict_flags:
        observation_preference = "pws_corroboration"
    elif consensus_status in {"confirmed", "soft_confirmed"} and nearby_fresh_count >= 2:
        observation_preference = "metar+nearby"
    elif metar_age_min is None or metar_age_min > 45:
        observation_preference = "degraded_metar"

    observation_cadence_grade = "standard"
    if metar_special_flag:
        observation_cadence_grade = "special_report"
    elif metar_auto_flag:
        observation_cadence_grade = "auto_report"
    elif metar_age_min is not None and metar_age_min <= 10:
        observation_cadence_grade = "fresh_standard"

    source_quality_grade = _quality_grade(
        freshness_score,
        source_consistency_score,
        observation_trust_score,
        source_conflict_flags,
        stale_flags,
        parse_flags,
    )
    source_quality_reason = _quality_reason(
        source_quality_grade,
        source_conflict_flags=source_conflict_flags,
        stale_flags=stale_flags,
        parse_flags=parse_flags,
        observation_preference=observation_preference,
    )
    verification_ready_flag = bool(
        metar_temp is not None
        and forecast_loaded
        and model_spread is not None
        and temperature_contract.get("display_tmax") is not None
    )

    if freshness_score >= 0.8 and source_consistency_score >= 0.8 and observation_trust_score >= 0.8:
        quality_summary = "источники сейчас выглядят чисто и согласованно"
    elif freshness_score < 0.45 or observation_trust_score < 0.45:
        quality_summary = "источники сейчас хрупкие: свежесть или live-support слабые"
    elif source_consistency_score < 0.50:
        quality_summary = "источники сейчас спорят между собой, поэтому сценарий лучше читать осторожно"
    else:
        quality_summary = "источники рабочие, но без запаса по качеству"

    return {
        "cycle_utc": cycle_utc or now_utc.isoformat(timespec="seconds"),
        "icao": icao,
        "metar_source": metar.get("source"),
        "metar_report_type": metar_report_type,
        "metar_special_flag": metar_special_flag,
        "metar_auto_flag": metar_auto_flag,
        "metar_age_min": metar_age_min,
        "metar_parse_ok": metar_temp is not None,
        "taf_present": taf_present,
        "taf_parse_ok": taf_parse_ok,
        "forecast_loaded": forecast_loaded,
        "primary_forecast_loaded": primary_forecast_loaded,
        "ensemble_loaded": ensemble_loaded,
        "model_count": len(valid_model_maxes),
        "model_names": sorted(valid_model_maxes),
        "forecast_age_min": forecast_age_min,
        "model_cycle_age_min": model_cycle_age_min,
        "model_spread": model_spread,
        "wu_present": wu_temp is not None,
        "wu_age_min": wu_age_min,
        "pws_present": pws_temp is not None,
        "pws_age_min": pws_age_min,
        "nearby_count": nearby_count,
        "nearby_fresh_count": nearby_fresh_count,
        "wu_metar_delta": wu_metar_delta,
        "pws_metar_delta": pws_metar_delta,
        "consensus_status": consensus_status or None,
        "metar_observation_key": metar_observation_key,
        "wu_observation_key": wu_observation_key,
        "pws_observation_key": pws_observation_key,
        "forecast_semantic_stale_flag": forecast_semantic_stale_flag,
        "metar_duplicate_flag": metar_duplicate_flag,
        "wu_duplicate_flag": wu_duplicate_flag,
        "pws_duplicate_flag": pws_duplicate_flag,
        "day_boundary_risk_flag": day_boundary_risk_flag,
        "taf_window_alignment_flag": taf_window_alignment_flag,
        "nearby_sparse_flag": nearby_sparse_flag,
        "nearby_cluster_bias_flag": nearby_cluster_bias_flag,
        "observation_preference": observation_preference,
        "observation_cadence_grade": observation_cadence_grade,
        "source_quality_grade": source_quality_grade,
        "source_quality_reason": source_quality_reason,
        "verification_ready_flag": verification_ready_flag,
        "source_conflict_flags": sorted(set(source_conflict_flags)),
        "stale_flags": sorted(set(stale_flags)),
        "parse_flags": sorted(set(parse_flags)),
        "freshness_score": freshness_score,
        "source_consistency_score": source_consistency_score,
        "observation_trust_score": observation_trust_score,
        "quality_summary": quality_summary,
    }


def update_source_qc_history(
    history: Optional[List[Dict]],
    contract: Dict,
    limit: int = 288,
) -> List[Dict]:
    rows = list(history or [])
    cycle_utc = contract.get("cycle_utc")
    if rows and rows[-1].get("cycle_utc") == cycle_utc:
        rows[-1] = dict(contract)
    else:
        rows.append(dict(contract))
    return rows[-limit:]
