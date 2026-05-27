from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Optional

from forecast.project_nowcast import score_nowcast_support
from forecast.project_taf import score_taf_support


def _safe_float(value):
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_bool(value):
    if value in (None, ""):
        return None
    return bool(value)


def _normalize_model_family(value) -> str:
    family = str(value or "").strip().lower()
    family = family.replace(" ", "_").replace("-", "_")
    while "__" in family:
        family = family.replace("__", "_")
    return family.strip("_")


def _parse_hhmm_to_minutes(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        hour, minute = [int(part) for part in str(value).split(":")[:2]]
        return hour * 60 + minute
    except Exception:
        return None


def _hours_to_hhmm(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    try:
        total_minutes = int(round(float(value) * 60.0))
    except (TypeError, ValueError):
        return None
    hour = (total_minutes // 60) % 24
    minute = total_minutes % 60
    return f"{hour:02d}:{minute:02d}"


def _minutes_to_hhmm(total_minutes: Optional[int]) -> Optional[str]:
    if total_minutes is None:
        return None
    try:
        total_minutes = int(total_minutes)
    except (TypeError, ValueError):
        return None
    hour = (total_minutes // 60) % 24
    minute = total_minutes % 60
    return f"{hour:02d}:{minute:02d}"


def _float_hour_to_hhmm(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    try:
        return _minutes_to_hhmm(int(round(float(value) * 60.0)))
    except (TypeError, ValueError):
        return None


def _derive_runtime_issued_peak_local(last_signal: Dict) -> Optional[str]:
    explicit_peak = last_signal.get("issued_peak_local")
    if explicit_peak:
        return str(explicit_peak)

    peak_local = _float_hour_to_hhmm(_safe_float(last_signal.get("peak_local")))
    if peak_local:
        return peak_local

    issue_local_time = last_signal.get("issue_local_time") or last_signal.get("local_time")
    issue_minutes = _parse_hhmm_to_minutes(issue_local_time)
    hours_to_peak = _safe_float(last_signal.get("hours_to_peak"))
    if issue_minutes is not None and hours_to_peak is not None:
        peak_minutes = issue_minutes + int(round(hours_to_peak * 60.0))
        return _minutes_to_hhmm(peak_minutes)

    return None


def derive_issued_phase(
    *,
    issued_phase: Optional[str] = None,
    temperature_phase: Optional[str] = None,
    day_state: Optional[str] = None,
    local_time: Optional[str] = None,
) -> str:
    phase = str(issued_phase or temperature_phase or "").strip()
    if phase:
        return phase
    state = str(day_state or "").strip().upper()
    if state == "PEAK_LOCKED":
        return "closing_day"
    if state == "PAST_PEAK":
        return "past_peak"
    minute_of_day = _parse_hhmm_to_minutes(local_time)
    if minute_of_day is None:
        return "unknown"
    if minute_of_day < 360:
        return "night"
    if minute_of_day < 540:
        return "morning_build"
    if minute_of_day < 720:
        return "before_peak"
    if minute_of_day < 900:
        return "near_peak"
    if minute_of_day < 1140:
        return "afternoon_build"
    return "closing_day"


def grade_verification_quality(
    *,
    source_quality_grade: Optional[str],
    verification_ready_flag: Optional[bool],
    metar_age_at_issue: Optional[float],
    issued_display_tmax: Optional[float],
    actual_daymax: Optional[float],
    model_spread_at_issue: Optional[float],
    taf_present_at_issue: Optional[bool],
    wu_age_at_issue: Optional[float],
    pws_age_at_issue: Optional[float],
    nearby_count_at_issue: Optional[int],
    actual_peak_local: Optional[str],
) -> str:
    core_fields = (
        issued_display_tmax,
        actual_daymax,
        metar_age_at_issue,
        model_spread_at_issue,
    )
    support_fields = (
        taf_present_at_issue if taf_present_at_issue is not None else None,
        wu_age_at_issue,
        pws_age_at_issue,
        nearby_count_at_issue if nearby_count_at_issue is not None else None,
        actual_peak_local,
    )
    core_count = sum(1 for value in core_fields if value is not None)
    support_count = sum(1 for value in support_fields if value is not None)
    grade = str(source_quality_grade or "C").upper()

    if core_count <= 1:
        return "F"

    if not verification_ready_flag:
        if core_count >= 4 and support_count >= 2 and grade in {"A", "B"}:
            return "B"
        if core_count >= 3 and support_count >= 1:
            return "C"
        if core_count >= 3:
            return "D"
        return "F"

    if grade == "A" and core_count >= 4 and support_count >= 2:
        return "A"
    if grade in {"A", "B"} and core_count >= 3 and support_count >= 1:
        return "B"
    if core_count >= 3:
        return "C"
    if core_count >= 2:
        return "D"
    return "F"


def verification_row_usable_for_calibration(row: Optional[Dict]) -> bool:
    grade = str((row or {}).get("verification_quality_grade") or "").upper()
    return grade in {"A", "B", "C"}


def build_closeout_truth_path_guard(
    *,
    day_max: Optional[float],
    last_signal: Optional[Dict] = None,
    truth_contract: Optional[Dict] = None,
    threshold_c: float = 1.0,
) -> Dict:
    day_max_value = _safe_float(day_max)
    references = []
    last_signal = last_signal or {}
    truth_contract = truth_contract or {}
    for source, payload, keys in (
        (
            "last_signal",
            last_signal,
            (
                "market_reference_max_c",
                "temperature_truth_max_c",
                "wu_history_summary_max_c",
            ),
        ),
        (
            "truth_contract",
            truth_contract,
            (
                "canonical_max_c",
                "settlement_source_max_c",
                "market_reference_max_c",
            ),
        ),
    ):
        for key in keys:
            value = _safe_float(payload.get(key))
            if value is not None:
                references.append({"source": source, "field": key, "value": value})

    if day_max_value is None or not references:
        return {
            "allowed": True,
            "status": "ok",
            "reason": "no comparable closeout reference",
            "day_max_c": day_max_value,
            "reference_max_c": None,
            "reference_delta_c": None,
            "reference_field": None,
        }

    strongest = max(references, key=lambda item: item["value"])
    delta = round(float(strongest["value"]) - float(day_max_value), 1)
    if delta > float(threshold_c):
        return {
            "allowed": False,
            "status": "blocked_truth_path_loss",
            "reason": (
                "closeout day_max is below preserved market/source reference; "
                "do not write this row as final calibration truth"
            ),
            "day_max_c": day_max_value,
            "reference_max_c": strongest["value"],
            "reference_delta_c": delta,
            "reference_field": f"{strongest['source']}.{strongest['field']}",
        }
    return {
        "allowed": True,
        "status": "ok",
        "reason": "closeout day_max agrees with preserved source reference",
        "day_max_c": day_max_value,
        "reference_max_c": strongest["value"],
        "reference_delta_c": delta,
        "reference_field": f"{strongest['source']}.{strongest['field']}",
    }


def _build_conflict_flags_from_historical_row(row: Dict) -> list:
    flags = []
    if (_safe_float(row.get("metar_age_min")) or 0.0) >= 35.0:
        flags.append("stale_metar")
    if str(row.get("consensusstatus") or "") in {"mixed", "local_hotspot", "local_cool_bias"}:
        flags.append(f"consensus_{row.get('consensusstatus')}")
    if str(row.get("nowcaststatus") or "") in {"medium", "high"}:
        flags.append("nowcast_conflict")
    if str(row.get("daystate") or "").upper() == "PEAK_LOCKED":
        flags.append("closeout_mode")
        try:
            if row.get("forecast_finalmax") is not None and row.get("observed_daymax") is not None and float(row["forecast_finalmax"]) > float(row["observed_daymax"]) + 0.4:
                flags.append("forecast_above_daymax_after_peak")
        except (TypeError, ValueError):
            pass
    return sorted(set(flags))


def build_model_level_verification_fields(log_entry: Dict, actual_daymax: Optional[float]) -> Dict:
    model_maxes_raw = log_entry.get("model_maxes")
    if not isinstance(model_maxes_raw, dict):
        model_maxes_raw = {}

    model_maxes = {}
    for model_name, value in model_maxes_raw.items():
        family = _normalize_model_family(model_name)
        model_value = _safe_float(value)
        if not family or model_value is None:
            continue
        model_maxes[family] = round(float(model_value), 2)

    actual_value = _safe_float(actual_daymax)
    model_errors = {}
    models_performance = {}
    if actual_value is not None:
        for family, forecast_value in model_maxes.items():
            model_errors[family] = round(abs(float(forecast_value) - actual_value), 2)
            models_performance[family] = {
                "max": forecast_value,
                "err": model_errors[family],
                "weight_at_time": None,
            }
    else:
        for family, forecast_value in model_maxes.items():
            models_performance[family] = {
                "max": forecast_value,
                "err": None,
                "weight_at_time": None,
            }

    return {
        "model_maxes": model_maxes,
        "model_errors": model_errors,
        "models_performance": models_performance,
        "model_error_count": len(model_errors),
        "model_error_basis": "actual_daymax" if actual_value is not None else "missing_actual_daymax",
    }


def build_runtime_source_verification_row(
    *,
    icao: str,
    cfg: Dict,
    state_row: Dict,
    log_entry: Dict,
    now_utc: Optional[datetime] = None,
) -> Dict:
    now_utc = now_utc or datetime.now(timezone.utc)
    last_signal = state_row.get("last_signal_snapshot") or {}
    source_qc_info = dict(state_row.get("last_source_qc_info") or {})
    source_reliability_info = dict(state_row.get("last_source_reliability_info") or {})
    temperature_contract = dict(state_row.get("last_temperature_contract") or {})
    last_metar = state_row.get("last_metar") or {}
    taf_tx = log_entry.get("taf_tx")
    actual_daymax = log_entry.get("real_max")
    issued_forecast_max = (
        last_signal.get("forecast_max")
        if last_signal.get("forecast_max") is not None
        else log_entry.get("predicted_max")
    )
    issued_display_tmax = last_signal.get("display_tmax")
    if issued_display_tmax is None:
        issued_display_tmax = temperature_contract.get("display_tmax")

    issued_peak_local = _derive_runtime_issued_peak_local(last_signal)

    actual_peak_local = log_entry.get("actual_peak_local") or state_row.get("day_max_time_local")
    actual_peak_last_uptick_local = (
        log_entry.get("actual_peak_last_uptick_local")
        or state_row.get("day_max_time_local")
    )
    actual_peak_closeout_local = (
        log_entry.get("actual_peak_closeout_local")
        or state_row.get("peak_lock_first_local")
    )
    peak_timing_error = None
    pred_minutes = _parse_hhmm_to_minutes(issued_peak_local)
    actual_minutes = _parse_hhmm_to_minutes(actual_peak_local)
    if pred_minutes is not None and actual_minutes is not None:
        peak_timing_error = round(abs(pred_minutes - actual_minutes) / 60.0, 2)

    phenomena = [str(item or "") for item in (last_metar.get("phenomena") or [])]
    realized_rain_flag = any(code in {"RA", "SHRA", "DZ"} for code in phenomena)
    realized_ts_flag = any("TS" in code for code in phenomena)
    nowcast_support = score_nowcast_support(
        nowcast_info=state_row.get("last_nowcast_info"),
        realized_rain_flag=realized_rain_flag,
        realized_ts_flag=realized_ts_flag,
    )
    taf_support = score_taf_support(
        taf_tx=taf_tx,
        actual_daymax=actual_daymax,
        predicted_max=issued_forecast_max,
        taf_present=source_qc_info.get("taf_present"),
        taf_parse_ok=source_qc_info.get("taf_parse_ok"),
        taf_window_alignment_flag=source_qc_info.get("taf_window_alignment_flag"),
        used_taf_tx=log_entry.get("used_taf_tx"),
    )

    wu_supported_flag = None
    if source_qc_info.get("wu_metar_delta") is not None:
        try:
            wu_supported_flag = abs(float(source_qc_info["wu_metar_delta"])) <= 1.0
        except (TypeError, ValueError):
            wu_supported_flag = None
    pws_supported_flag = None
    if source_qc_info.get("pws_metar_delta") is not None:
        try:
            pws_supported_flag = abs(float(source_qc_info["pws_metar_delta"])) <= 1.0
        except (TypeError, ValueError):
            pws_supported_flag = None
    nearby_supported_flag = str(source_qc_info.get("consensus_status") or "") in {"confirmed", "soft_confirmed"}

    issued_phase = derive_issued_phase(
        issued_phase=temperature_contract.get("temperature_phase"),
        day_state=log_entry.get("day_state"),
        local_time=last_signal.get("local_time"),
    )

    verification_quality_grade = grade_verification_quality(
        source_quality_grade=source_qc_info.get("source_quality_grade"),
        verification_ready_flag=source_qc_info.get("verification_ready_flag"),
        metar_age_at_issue=source_qc_info.get("metar_age_min"),
        issued_display_tmax=issued_display_tmax,
        actual_daymax=actual_daymax,
        model_spread_at_issue=source_qc_info.get("model_spread"),
        taf_present_at_issue=source_qc_info.get("taf_present"),
        wu_age_at_issue=source_qc_info.get("wu_age_min"),
        pws_age_at_issue=source_qc_info.get("pws_age_min"),
        nearby_count_at_issue=source_qc_info.get("nearby_count"),
        actual_peak_local=actual_peak_local,
    )

    false_upside_after_closeout_flag = bool(
        temperature_contract.get("closeout_mode")
        and issued_forecast_max is not None
        and actual_daymax is not None
        and float(issued_forecast_max) > float(actual_daymax) + 0.4
    )

    issued_at_utc = last_signal.get("timestamp_iso_utc") or last_signal.get("timestamp_utc")
    if not issued_at_utc or "T" not in str(issued_at_utc):
        issued_at_utc = now_utc.isoformat(timespec="seconds")

    model_level_fields = build_model_level_verification_fields(log_entry, actual_daymax)

    return {
        "row_id": None,
        "date_local": log_entry.get("date"),
        "icao": icao,
        "issued_at_utc": issued_at_utc,
        "issued_phase": issued_phase,
        "issued_display_tmax": issued_display_tmax,
        "issued_forecast_max": issued_forecast_max,
        "actual_daymax": actual_daymax,
        "tmax_absolute_error": log_entry.get("error"),
        "issued_peak_local": issued_peak_local,
        "issued_peak_source_at_issue": last_signal.get("peak_local_source"),
        "issue_local_time_at_issue": last_signal.get("issue_local_time") or last_signal.get("local_time"),
        "actual_peak_local": actual_peak_local,
        "actual_peak_last_uptick_local": actual_peak_last_uptick_local,
        "actual_peak_closeout_local": actual_peak_closeout_local,
        "peak_timing_error": peak_timing_error,
        "past_peak_at_issue": last_signal.get("past_peak"),
        "closeout_mode_at_issue": last_signal.get("closeout_mode"),
        "metar_age_at_issue": source_qc_info.get("metar_age_min"),
        "metar_report_type_at_issue": source_qc_info.get("metar_report_type"),
        "metar_special_flag_at_issue": source_qc_info.get("metar_special_flag"),
        "metar_auto_flag_at_issue": source_qc_info.get("metar_auto_flag"),
        "taf_present_at_issue": source_qc_info.get("taf_present"),
        "taf_parse_ok_at_issue": source_qc_info.get("taf_parse_ok"),
        "taf_window_alignment_flag_at_issue": source_qc_info.get("taf_window_alignment_flag"),
        "taf_used_tx_at_issue": log_entry.get("used_taf_tx"),
        "taf_tx_at_issue": taf_tx,
        "taf_tx_abs_error": taf_support.get("taf_tx_abs_error"),
        "taf_delta_vs_prediction_at_issue": taf_support.get("delta_vs_prediction"),
        "taf_support_state": taf_support.get("state"),
        "taf_support_reason": taf_support.get("summary"),
        "wu_age_at_issue": source_qc_info.get("wu_age_min"),
        "pws_age_at_issue": source_qc_info.get("pws_age_min"),
        "nearby_count_at_issue": source_qc_info.get("nearby_count"),
        "model_spread_at_issue": source_qc_info.get("model_spread"),
        **model_level_fields,
        "source_conflict_flags_at_issue": list(source_qc_info.get("source_conflict_flags") or []),
        "confidence_at_issue": log_entry.get("confidence"),
        "confidence_reason": temperature_contract.get("confidence_reason"),
        "realized_rain_flag": realized_rain_flag,
        "realized_ts_flag": realized_ts_flag,
        "nowcast_status_at_issue": log_entry.get("nowcast_status"),
        "nowcast_signal_at_issue": nowcast_support.get("signal_at_issue"),
        "nowcast_support_state": nowcast_support.get("state"),
        "nowcast_support_reason": nowcast_support.get("summary"),
        "nowcast_expected_event_at_issue": nowcast_support.get("expected_event"),
        "nowcast_realized_event": nowcast_support.get("realized_event"),
        "nowcast_hit_flag": nowcast_support.get("hit_flag"),
        "nowcast_false_alarm_flag": nowcast_support.get("false_alarm_flag"),
        "taf_support_flag": taf_support.get("flag"),
        "wu_supported_flag": wu_supported_flag,
        "pws_supported_flag": pws_supported_flag,
        "nearby_supported_flag": nearby_supported_flag,
        "verification_quality_grade": verification_quality_grade,
        "source_qc_snapshot": source_qc_info,
        "source_reliability_snapshot": source_reliability_info,
        "confidence_reason_at_issue": temperature_contract.get("confidence_reason"),
        "conflict_flags_at_issue": list(temperature_contract.get("conflict_flags") or []),
        "false_upside_after_closeout_flag": false_upside_after_closeout_flag,
    }


def build_historical_source_verification_row(
    row: Dict,
    *,
    peak_local: Optional[int] = None,
) -> Dict:
    source_qc_snapshot = {
        "metar_age_min": row.get("metar_age_min"),
        "metar_parse_ok": row.get("metar_temp") is not None,
        "taf_present": None,
        "taf_parse_ok": None,
        "forecast_loaded": row.get("forecast_finalmax") is not None or row.get("predictedmax") is not None,
        "forecast_age_min": None,
        "model_cycle_age_min": None,
        "model_spread": row.get("model_range"),
        "wu_age_min": None,
        "pws_age_min": None,
        "nearby_count": None,
        "source_conflict_flags": _build_conflict_flags_from_historical_row(row),
        "stale_flags": ["stale_metar"] if (_safe_float(row.get("metar_age_min")) or 0.0) >= 35.0 else [],
        "parse_flags": [] if row.get("metar_temp") is not None else ["metar_temp_missing"],
        "consensus_status": row.get("consensusstatus"),
        "source_quality_grade": "B" if row.get("metar_temp") is not None and (_safe_float(row.get("metar_age_min")) or 0.0) < 35 else "C",
        "verification_ready_flag": True,
    }

    issued_phase = derive_issued_phase(
        temperature_phase=None,
        day_state=row.get("daystate"),
        local_time=row.get("local_time"),
    )
    closeout_mode = issued_phase in {"past_peak", "closing_day"} or str(row.get("daystate") or "").upper() == "PEAK_LOCKED"
    observed_daymax = row.get("observed_daymax")
    issued_display_tmax = row.get("forecast_finalmax")
    if closeout_mode and observed_daymax is not None:
        issued_display_tmax = observed_daymax
    elif issued_display_tmax is None:
        issued_display_tmax = row.get("predictedmax")

    issued_peak_local = f"{int(peak_local):02d}:00" if peak_local is not None else None
    actual_peak_local = None
    verification_quality_grade = grade_verification_quality(
        source_quality_grade=source_qc_snapshot.get("source_quality_grade"),
        verification_ready_flag=True,
        metar_age_at_issue=row.get("metar_age_min"),
        issued_display_tmax=issued_display_tmax,
        actual_daymax=row.get("realmax"),
        model_spread_at_issue=row.get("model_range"),
        taf_present_at_issue=None,
        wu_age_at_issue=None,
        pws_age_at_issue=None,
        nearby_count_at_issue=None,
        actual_peak_local=actual_peak_local,
    )

    return {
        "row_id": None,
        "date_local": row.get("localdate"),
        "icao": row.get("icao"),
        "issued_at_utc": row.get("timestamp_utc"),
        "issued_phase": issued_phase,
        "issued_display_tmax": issued_display_tmax,
        "issued_forecast_max": row.get("forecast_finalmax") if row.get("forecast_finalmax") is not None else row.get("predictedmax"),
        "actual_daymax": row.get("realmax"),
        "tmax_absolute_error": abs(float(row["error"])) if row.get("error") is not None else None,
        "issued_peak_local": issued_peak_local,
        "actual_peak_local": actual_peak_local,
        "peak_timing_error": None,
        "past_peak_at_issue": closeout_mode,
        "closeout_mode_at_issue": closeout_mode,
        "metar_age_at_issue": row.get("metar_age_min"),
        "metar_report_type_at_issue": None,
        "metar_special_flag_at_issue": None,
        "metar_auto_flag_at_issue": None,
        "taf_present_at_issue": None,
        "taf_parse_ok_at_issue": None,
        "taf_window_alignment_flag_at_issue": None,
        "taf_used_tx_at_issue": None,
        "taf_tx_at_issue": None,
        "taf_tx_abs_error": None,
        "taf_delta_vs_prediction_at_issue": None,
        "taf_support_state": "backfill_unavailable",
        "taf_support_reason": "historical backfill row does not persist issue-time TAF support metadata",
        "wu_age_at_issue": None,
        "pws_age_at_issue": None,
        "nearby_count_at_issue": None,
        "model_spread_at_issue": row.get("model_range"),
        "source_conflict_flags_at_issue": list(source_qc_snapshot.get("source_conflict_flags") or []),
        "confidence_at_issue": row.get("confidence") if row.get("confidence") is not None else row.get("confidence_daily"),
        "confidence_reason": "historical backfill row: source trust reconstructed from snapshot fields",
        "realized_rain_flag": "RA" in str(row.get("metar_phenomena") or "") or "DZ" in str(row.get("metar_phenomena") or ""),
        "realized_ts_flag": "TS" in str(row.get("metar_phenomena") or ""),
        "nowcast_status_at_issue": row.get("nowcaststatus") or row.get("nowcast_status_final"),
        "nowcast_signal_at_issue": None,
        "nowcast_support_state": "backfill_unavailable",
        "nowcast_support_reason": "historical backfill row does not persist issue-time nowcast support metadata",
        "nowcast_expected_event_at_issue": None,
        "nowcast_realized_event": None,
        "nowcast_hit_flag": None,
        "nowcast_false_alarm_flag": None,
        "taf_support_flag": None,
        "wu_supported_flag": None,
        "pws_supported_flag": None,
        "nearby_supported_flag": str(row.get("consensusstatus") or "") in {"confirmed", "soft_confirmed"},
        "verification_quality_grade": verification_quality_grade,
        "source_qc_snapshot": source_qc_snapshot,
        "source_reliability_snapshot": {},
        "confidence_reason_at_issue": "historical backfill row: source trust reconstructed from snapshot fields",
        "conflict_flags_at_issue": list(source_qc_snapshot.get("source_conflict_flags") or []),
        "false_upside_after_closeout_flag": bool(
            closeout_mode
            and row.get("forecast_finalmax") is not None
            and observed_daymax is not None
            and float(row["forecast_finalmax"]) > float(observed_daymax) + 0.4
        ),
    }
