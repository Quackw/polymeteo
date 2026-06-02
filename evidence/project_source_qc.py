from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

from forecast.project_airport_live import compute_observation_trust_score
from project_station_consensus import compute_reliability_aware_consensus_score


def _safe_float(value) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value) -> Optional[int]:
    try:
        return None if value is None else int(float(value))
    except (TypeError, ValueError):
        return None


def _valid_model_maxes(state_row: Dict) -> Dict[str, float]:
    model_maxes = state_row.get("model_maxes")
    if not isinstance(model_maxes, dict):
        return {}
    valid: Dict[str, float] = {}
    for name, value in model_maxes.items():
        parsed = _safe_float(value)
        if parsed is not None:
            valid[str(name)] = parsed
    return valid


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, round(float(value), 3)))


def _parse_timestamp_to_age_minutes(value, now_utc: Optional[datetime] = None) -> Optional[int]:
    if value in (None, "", 0):
        return None
    now_utc = now_utc or datetime.now(timezone.utc)

    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
            return max(0, int((now_utc - dt).total_seconds() / 60))
        except Exception:
            return None

    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int((now_utc - dt.astimezone(timezone.utc)).total_seconds() / 60))
    except Exception:
        pass

    if len(text) >= 4 and text[2] == ":":
        try:
            hour = int(text[:2])
            minute = int(text[3:5])
            obs_dt = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if obs_dt > now_utc:
                obs_dt = obs_dt - timedelta(days=1)
            return max(0, int((now_utc - obs_dt).total_seconds() / 60))
        except Exception:
            return None
    return None


def _metar_temp(metar: Optional[Dict]) -> Optional[float]:
    metar = metar or {}
    if metar.get("temp_c_precise") is not None:
        return _safe_float(metar.get("temp_c_precise"))
    return _safe_float(metar.get("temp_c"))


def _metar_dewpoint(metar: Optional[Dict]) -> Optional[float]:
    metar = metar or {}
    if metar.get("dewpoint_c_precise") is not None:
        return _safe_float(metar.get("dewpoint_c_precise"))
    return _safe_float(metar.get("dewpoint_c"))


def _fresh_nearby_count(nearby: Iterable[Dict], threshold_min: int = 20) -> int:
    total = 0
    for row in nearby or []:
        age = _safe_float((row or {}).get("obs_age_min"))
        if age is not None and age <= threshold_min:
            total += 1
    return total


def _observation_key(time_value, temp_value) -> Optional[str]:
    if time_value in (None, "") and temp_value in (None, ""):
        return None
    temp_part = "na" if temp_value is None else f"{float(temp_value):.1f}"
    time_part = str(time_value or "na")
    return f"{time_part}|{temp_part}"


def _detect_metar_report_type(raw_text: Optional[str]) -> str:
    text = str(raw_text or "").upper()
    if " SPECI " in f" {text} ":
        return "SPECI"
    return "METAR"


def _detect_metar_auto_flag(raw_text: Optional[str]) -> bool:
    text = str(raw_text or "").upper()
    return " AUTO " in f" {text} "


def _quality_grade(
    freshness_score: float,
    source_consistency_score: float,
    observation_trust_score: float,
    conflict_flags: Iterable[str],
    stale_flags: Iterable[str],
    parse_flags: Iterable[str],
) -> str:
    hard_conflict_flags = {
        "wu_metar_divergence",
        "pws_metar_divergence",
        "taf_conflict",
        "consensus_mixed",
        "consensus_local_hotspot",
        "consensus_local_cool_bias",
    }
    penalty = 0
    penalty += sum(1 for flag in conflict_flags if flag in hard_conflict_flags)
    penalty += len(list(parse_flags))
    if "stale_metar" in stale_flags:
        penalty += 2
    if "forecast_stale" in stale_flags or "model_cycle_stale" in stale_flags:
        penalty += 1
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.85 and penalty == 0:
        return "A"
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.65 and penalty <= 2:
        return "B"
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.45 and penalty <= 5:
        return "C"
    return "D"


def _quality_reason(
    grade: str,
    *,
    source_conflict_flags: Iterable[str],
    stale_flags: Iterable[str],
    parse_flags: Iterable[str],
    observation_preference: str,
) -> str:
    conflicts = list(source_conflict_flags)
    stale = list(stale_flags)
    parse = list(parse_flags)
    if grade == "A":
        return f"quality grade A: fresh and internally consistent; preferred obs = {observation_preference}"
    if "stale_metar" in stale:
        return "quality grade degraded: airport METAR is stale"
    if "forecast_above_daymax_after_peak" in conflicts:
        return "quality grade degraded: forecast conflicts with fact-first closeout"
    if "wu_metar_divergence" in conflicts or "pws_metar_divergence" in conflicts:
        return "quality grade degraded: live sources diverge from airport observations"
    if parse:
        return "quality grade degraded: key source fields are missing or parse failed"
    return f"quality grade {grade}: usable but without strong source margin"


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


def update_verification_counters(counters: Optional[Dict], verification_row: Dict) -> Dict[str, int]:
    row = verification_row or {}
    result = dict(counters or {})
    result["rows"] = int(result.get("rows") or 0) + 1
    grade = str(row.get("verification_quality_grade") or "").upper()
    usable_for_calibration = grade in {"A", "B", "C"}
    if usable_for_calibration:
        result["usable_verification_rows"] = int(result.get("usable_verification_rows") or 0) + 1

    source_snapshot = row.get("source_qc_snapshot") or {}
    if "stale_metar" in (source_snapshot.get("stale_flags") or []):
        result["stale_metar_rows"] = int(result.get("stale_metar_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_stale_metar_rows"] = int(result.get("usable_stale_metar_rows") or 0) + 1
    if "wu_metar_divergence" in (source_snapshot.get("source_conflict_flags") or []):
        result["wu_divergence_rows"] = int(result.get("wu_divergence_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_divergence_rows"] = int(result.get("usable_wu_divergence_rows") or 0) + 1
    if "pws_metar_divergence" in (source_snapshot.get("source_conflict_flags") or []):
        result["pws_divergence_rows"] = int(result.get("pws_divergence_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_divergence_rows"] = int(result.get("usable_pws_divergence_rows") or 0) + 1
    if str(source_snapshot.get("consensus_status") or "") in {"mixed", "local_hotspot", "local_cool_bias"}:
        result["nearby_break_rows"] = int(result.get("nearby_break_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_break_rows"] = int(result.get("usable_nearby_break_rows") or 0) + 1
    if row.get("taf_support_flag") is True:
        result["taf_support_hits"] = int(result.get("taf_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_taf_support_hits"] = int(result.get("usable_taf_support_hits") or 0) + 1
    elif row.get("taf_support_flag") is False:
        result["taf_support_misses"] = int(result.get("taf_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_taf_support_misses"] = int(result.get("usable_taf_support_misses") or 0) + 1
    if row.get("nowcast_hit_flag"):
        result["nowcast_hits"] = int(result.get("nowcast_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_nowcast_hits"] = int(result.get("usable_nowcast_hits") or 0) + 1
    if row.get("nowcast_false_alarm_flag"):
        result["nowcast_false_alarms"] = int(result.get("nowcast_false_alarms") or 0) + 1
        if usable_for_calibration:
            result["usable_nowcast_false_alarms"] = int(result.get("usable_nowcast_false_alarms") or 0) + 1
    if row.get("false_upside_after_closeout_flag"):
        result["false_upside_after_closeout_rows"] = int(result.get("false_upside_after_closeout_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_false_upside_after_closeout_rows"] = int(result.get("usable_false_upside_after_closeout_rows") or 0) + 1
    if grade in {"C", "D", "F"}:
        result["weak_quality_rows"] = int(result.get("weak_quality_rows") or 0) + 1
    if grade == "D":
        result["very_weak_quality_rows"] = int(result.get("very_weak_quality_rows") or 0) + 1
    if grade == "F":
        result["unusable_quality_rows"] = int(result.get("unusable_quality_rows") or 0) + 1
    if (source_snapshot.get("parse_flags") or []):
        result["parse_failure_rows"] = int(result.get("parse_failure_rows") or 0) + 1
        if usable_for_calibration:
            result["usable_parse_failure_rows"] = int(result.get("usable_parse_failure_rows") or 0) + 1
    if row.get("wu_supported_flag") is True:
        result["wu_support_hits"] = int(result.get("wu_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_support_hits"] = int(result.get("usable_wu_support_hits") or 0) + 1
    elif row.get("wu_supported_flag") is False:
        result["wu_support_misses"] = int(result.get("wu_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_wu_support_misses"] = int(result.get("usable_wu_support_misses") or 0) + 1
    if row.get("pws_supported_flag") is True:
        result["pws_support_hits"] = int(result.get("pws_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_support_hits"] = int(result.get("usable_pws_support_hits") or 0) + 1
    elif row.get("pws_supported_flag") is False:
        result["pws_support_misses"] = int(result.get("pws_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_pws_support_misses"] = int(result.get("usable_pws_support_misses") or 0) + 1
    if row.get("nearby_supported_flag") is True:
        result["nearby_support_hits"] = int(result.get("nearby_support_hits") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_support_hits"] = int(result.get("usable_nearby_support_hits") or 0) + 1
    elif row.get("nearby_supported_flag") is False:
        result["nearby_support_misses"] = int(result.get("nearby_support_misses") or 0) + 1
        if usable_for_calibration:
            result["usable_nearby_support_misses"] = int(result.get("usable_nearby_support_misses") or 0) + 1
    confidence_value = _safe_float(row.get("confidence_at_issue"))
    error_value = _safe_float(row.get("tmax_absolute_error"))
    if confidence_value is not None and error_value is not None:
        if confidence_value >= 75 and error_value >= 1.0:
            result["overconfidence_rows"] = int(result.get("overconfidence_rows") or 0) + 1
            if usable_for_calibration:
                result["usable_overconfidence_rows"] = int(result.get("usable_overconfidence_rows") or 0) + 1
        if confidence_value <= 55 and error_value <= 0.5:
            result["underconfidence_rows"] = int(result.get("underconfidence_rows") or 0) + 1
            if usable_for_calibration:
                result["usable_underconfidence_rows"] = int(result.get("usable_underconfidence_rows") or 0) + 1
    return result


def build_source_reliability_profile(
    *,
    stats_log: Optional[Iterable[Dict]] = None,
    source_qc_history: Optional[Iterable[Dict]] = None,
    verification_counters: Optional[Dict] = None,
) -> Dict[str, object]:
    stats_rows = [dict(row) for row in (stats_log or []) if isinstance(row, dict)]
    qc_rows = [dict(row) for row in (source_qc_history or []) if isinstance(row, dict)]
    counters = dict(verification_counters or {})

    verification_rows = [row for row in stats_rows if row.get("verification_quality_grade")]
    usable_verification_rows = [
        row
        for row in verification_rows
        if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
    ]
    verified_sample_size = len(verification_rows) if verification_rows else int(counters.get("rows") or 0)
    usable_verified_sample_size = (
        len(usable_verification_rows)
        if verification_rows
        else int(counters.get("usable_verification_rows") or 0)
    )

    sample_size = max(
        int(counters.get("rows") or 0),
        len([row for row in stats_rows if row.get("tmax_absolute_error") is not None]),
    )
    if sample_size <= 0:
        sample_size = len(stats_rows)

    def _rate(counter_key: str, *, denominator_key: str = "rows") -> Optional[float]:
        rows = int(counters.get(denominator_key) or 0)
        if rows <= 0:
            return None
        return round(float(counters.get(counter_key) or 0) / rows, 3)

    def _row_rate(rows: List[Dict], predicate) -> Optional[float]:
        if not rows:
            return None
        return round(sum(1 for row in rows if predicate(row)) / len(rows), 3)

    stale_metar_rate = _row_rate(
        usable_verification_rows,
        lambda row: "stale_metar" in ((row.get("source_qc_snapshot") or {}).get("stale_flags") or []),
    ) if usable_verification_rows else _rate("usable_stale_metar_rows", denominator_key="usable_verification_rows")
    wu_divergence_rate = _row_rate(
        usable_verification_rows,
        lambda row: "wu_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
    ) if usable_verification_rows else _rate("usable_wu_divergence_rows", denominator_key="usable_verification_rows")
    pws_divergence_rate = _row_rate(
        usable_verification_rows,
        lambda row: "pws_metar_divergence" in ((row.get("source_qc_snapshot") or {}).get("source_conflict_flags") or []),
    ) if usable_verification_rows else _rate("usable_pws_divergence_rows", denominator_key="usable_verification_rows")
    nearby_break_rate = _row_rate(
        usable_verification_rows,
        lambda row: str((row.get("source_qc_snapshot") or {}).get("consensus_status") or "") in {"mixed", "local_hotspot", "local_cool_bias"},
    ) if usable_verification_rows else _rate("usable_nearby_break_rows", denominator_key="usable_verification_rows")
    false_upside_rate = _row_rate(
        usable_verification_rows,
        lambda row: bool(row.get("false_upside_after_closeout_flag")),
    ) if usable_verification_rows else _rate("usable_false_upside_after_closeout_rows", denominator_key="usable_verification_rows")
    parse_failure_rate = _row_rate(
        usable_verification_rows,
        lambda row: bool((row.get("source_qc_snapshot") or {}).get("parse_flags")),
    ) if usable_verification_rows else _rate("usable_parse_failure_rows", denominator_key="usable_verification_rows")
    weak_quality_rate = (
        round(
            sum(1 for row in verification_rows if str(row.get("verification_quality_grade") or "").upper() in {"C", "D", "F"})
            / len(verification_rows),
            3,
        )
        if verification_rows
        else _rate("weak_quality_rows")
    )
    overconfidence_rate = _row_rate(
        usable_verification_rows,
        lambda row: (_safe_float(row.get("confidence_at_issue")) or -1) >= 75 and (_safe_float(row.get("tmax_absolute_error")) or -1) >= 1.0,
    ) if usable_verification_rows else _rate("usable_overconfidence_rows", denominator_key="usable_verification_rows")
    underconfidence_rate = _row_rate(
        usable_verification_rows,
        lambda row: (_safe_float(row.get("confidence_at_issue")) or 999) <= 55 and (_safe_float(row.get("tmax_absolute_error")) or 999) <= 0.5,
    ) if usable_verification_rows else _rate("usable_underconfidence_rows", denominator_key="usable_verification_rows")

    if usable_verification_rows:
        wu_flags = [row.get("wu_supported_flag") for row in usable_verification_rows if row.get("wu_supported_flag") is not None]
        pws_flags = [row.get("pws_supported_flag") for row in usable_verification_rows if row.get("pws_supported_flag") is not None]
        taf_flags = [row.get("taf_support_flag") for row in usable_verification_rows if row.get("taf_support_flag") is not None]
        nearby_flags = [row.get("nearby_supported_flag") for row in usable_verification_rows if row.get("nearby_supported_flag") is not None]
        nowcast_rows = [row for row in usable_verification_rows if row.get("nowcast_hit_flag") is not None or row.get("nowcast_false_alarm_flag") is not None]
        wu_support_rate = None if not wu_flags else round(sum(1 for flag in wu_flags if flag) / len(wu_flags), 3)
        pws_support_rate = None if not pws_flags else round(sum(1 for flag in pws_flags if flag) / len(pws_flags), 3)
        taf_support_rate = None if not taf_flags else round(sum(1 for flag in taf_flags if flag) / len(taf_flags), 3)
        nearby_support_rate = None if not nearby_flags else round(sum(1 for flag in nearby_flags if flag) / len(nearby_flags), 3)
        nowcast_hit_rate = None if not nowcast_rows else round(sum(1 for row in nowcast_rows if row.get("nowcast_hit_flag")) / len(nowcast_rows), 3)
        nowcast_false_alarm_rate = None if not nowcast_rows else round(sum(1 for row in nowcast_rows if row.get("nowcast_false_alarm_flag")) / len(nowcast_rows), 3)
    else:
        wu_denominator = int(counters.get("usable_wu_support_hits") or 0) + int(counters.get("usable_wu_support_misses") or 0)
        wu_support_rate = None if wu_denominator <= 0 else round(int(counters.get("usable_wu_support_hits") or 0) / wu_denominator, 3)
        pws_denominator = int(counters.get("usable_pws_support_hits") or 0) + int(counters.get("usable_pws_support_misses") or 0)
        pws_support_rate = None if pws_denominator <= 0 else round(int(counters.get("usable_pws_support_hits") or 0) / pws_denominator, 3)
        taf_denominator = int(counters.get("usable_taf_support_hits") or 0) + int(counters.get("usable_taf_support_misses") or 0)
        taf_support_rate = None if taf_denominator <= 0 else round(int(counters.get("usable_taf_support_hits") or 0) / taf_denominator, 3)
        nearby_denominator = int(counters.get("usable_nearby_support_hits") or 0) + int(counters.get("usable_nearby_support_misses") or 0)
        nearby_support_rate = None if nearby_denominator <= 0 else round(int(counters.get("usable_nearby_support_hits") or 0) / nearby_denominator, 3)
        nowcast_denominator = int(counters.get("usable_verification_rows") or 0)
        nowcast_hit_rate = None if nowcast_denominator <= 0 else round(int(counters.get("usable_nowcast_hits") or 0) / nowcast_denominator, 3)
        nowcast_false_alarm_rate = None if nowcast_denominator <= 0 else round(int(counters.get("usable_nowcast_false_alarms") or 0) / nowcast_denominator, 3)

    tmax_errors = [
        _safe_float(row.get("tmax_absolute_error") if row.get("tmax_absolute_error") is not None else row.get("error"))
        for row in stats_rows
    ]
    tmax_errors = [value for value in tmax_errors if value is not None]
    avg_tmax_abs_error = None if not tmax_errors else round(sum(tmax_errors) / len(tmax_errors), 3)

    freshness_scores = [_safe_float(row.get("freshness_score")) for row in qc_rows]
    freshness_scores = [value for value in freshness_scores if value is not None]
    consistency_scores = [_safe_float(row.get("source_consistency_score")) for row in qc_rows]
    consistency_scores = [value for value in consistency_scores if value is not None]
    trust_scores = [_safe_float(row.get("observation_trust_score")) for row in qc_rows]
    trust_scores = [value for value in trust_scores if value is not None]

    reliability_score = 0.75
    if freshness_scores:
        reliability_score = (reliability_score + sum(freshness_scores) / len(freshness_scores)) / 2
    if consistency_scores:
        reliability_score = (reliability_score + sum(consistency_scores) / len(consistency_scores)) / 2
    if trust_scores:
        reliability_score = (reliability_score + sum(trust_scores) / len(trust_scores)) / 2
    if avg_tmax_abs_error is not None:
        if avg_tmax_abs_error >= 1.5:
            reliability_score -= 0.18
        elif avg_tmax_abs_error >= 1.0:
            reliability_score -= 0.10
    for rate in (stale_metar_rate, wu_divergence_rate, pws_divergence_rate, nearby_break_rate, false_upside_rate, parse_failure_rate, weak_quality_rate):
        if rate is not None:
            reliability_score -= rate * 0.20
    if taf_support_rate is not None:
        reliability_score += (taf_support_rate - 0.5) * 0.12
    if wu_support_rate is not None:
        reliability_score += (wu_support_rate - 0.5) * 0.08
    if pws_support_rate is not None:
        reliability_score += (pws_support_rate - 0.5) * 0.08
    if nearby_support_rate is not None:
        reliability_score += (nearby_support_rate - 0.5) * 0.10
    if nowcast_false_alarm_rate is not None:
        reliability_score -= nowcast_false_alarm_rate * 0.10
    if overconfidence_rate is not None:
        reliability_score -= overconfidence_rate * 0.10
    if underconfidence_rate is not None:
        reliability_score -= underconfidence_rate * 0.05
    reliability_score = _clamp01(reliability_score)

    if reliability_score >= 0.80:
        reliability_bucket = "high"
    elif reliability_score >= 0.60:
        reliability_bucket = "medium"
    else:
        reliability_bucket = "low"

    effective_sample_size = usable_verified_sample_size or sample_size
    weak_sample_flag = effective_sample_size < 5
    if effective_sample_size >= 12:
        reliability_caution = "strong"
    elif effective_sample_size >= 6:
        reliability_caution = "limited"
    elif effective_sample_size >= 1:
        reliability_caution = "weak"
    else:
        reliability_caution = "none"
    approx_rate_band_95 = None if effective_sample_size <= 0 else round(0.98 / (effective_sample_size ** 0.5), 3)

    return {
        "sample_size": sample_size,
        "verified_sample_size": verified_sample_size,
        "usable_verified_sample_size": usable_verified_sample_size,
        "stale_metar_rate": stale_metar_rate,
        "wu_metar_divergence_rate": wu_divergence_rate,
        "pws_metar_divergence_rate": pws_divergence_rate,
        "nearby_consensus_break_rate": nearby_break_rate,
        "taf_support_rate": taf_support_rate,
        "nowcast_hit_rate": nowcast_hit_rate,
        "nowcast_false_alarm_rate": nowcast_false_alarm_rate,
        "false_upside_after_closeout_rate": false_upside_rate,
        "parse_failure_rate": parse_failure_rate,
        "wu_support_rate": wu_support_rate,
        "pws_support_rate": pws_support_rate,
        "nearby_support_rate": nearby_support_rate,
        "weak_quality_rate": weak_quality_rate,
        "overconfidence_rate": overconfidence_rate,
        "underconfidence_rate": underconfidence_rate,
        "avg_tmax_abs_error": avg_tmax_abs_error,
        "reliability_score": reliability_score,
        "reliability_bucket": reliability_bucket,
        "weak_sample_flag": weak_sample_flag,
        "reliability_caution": reliability_caution,
        "approx_rate_band_95": approx_rate_band_95,
    }
