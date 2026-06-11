#!/usr/bin/env python3
from __future__ import annotations

"""Compatibility wrapper layer for signal_alerter runtime helpers."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

from core.time_oracle import TimeOracle
from scripts.signal_alerter_event_gates import (
    city_alert_cooldown_open,
    has_blocking_weather,
    has_padded_blocking_weather,
    has_thermal_watch_blocking_weather,
    local_day_key,
)
from scripts.signal_alerter_formatting import (
    _format_c,
    _format_plain_c,
    _format_step,
    _safe_float,
    _state_label,
    city_label_for_icao,
)
from scripts.signal_alerter_market_context import (
    _first_float_from_payload,
    _is_exact_bucket_label,
    _market_price_for_target,
    _market_target,
    _market_target_with_price,
    _nested_values,
    _round_half_up_bucket,
    _thermal_watch_market_context,
)
from scripts.signal_alerter_message_outputs import (
    _buy_the_dip_watch_message,
    _exact_bucket_watch_message,
    _false_cap_message,
    _temperature_step_digest_message,
    _thermal_breakout_watch_message,
)
from scripts.signal_alerter_memory import load_signal_memory, memory_is_stale
from scripts.signal_alerter_observations import (
    _is_clear_sky_category,
    _observation_sample,
    _parse_iso_datetime,
    compute_temperature_velocity,
)
from scripts.signal_alerter_runtime_config import *  # noqa: F403,F405
from scripts.signal_alerter_source_sanity import (
    _source_grade_rank,
    _source_qc,
    _wu_temp_candidate,
    evaluate_source_disagreement_event,
    fetch_noaa_awc_metar_temp as _fetch_noaa_awc_metar_temp,
)
from scripts.signal_alerter_source_gate_diagnostics import source_gate_diagnostic_row
from scripts.signal_alerter_source_gate_runtime import (
    build_source_block_breakdown,
    build_source_gate_report,
)
from scripts.signal_alerter_station_state import (
    day_info,
    expected_peak,
    expected_peak_ceiling,
    remaining_gain,
    state_for_station,
    suppress_morning_momentum_loss,
    time_of_day_phase,
)
from scripts.signal_alerter_state_io import (
    load_day_state,
    load_signal_context,
    merge_station_and_signal_context,
    read_json,
    write_json,
)
from scripts.signal_alerter_temperature_steps import (
    temperature_step_event,
    temperature_step_suppression_reason,
)
from scripts.signal_alerter_telegram import send_telegram, telegram_credentials
from scripts.signal_alerter_watch_events import (
    evaluate_buy_the_dip_watch,
    evaluate_exact_bucket_opportunity_watch,
    evaluate_false_cap_dry_mixing,
    evaluate_thermal_breakout,
    evaluate_thermal_breakout_watch,
)


def _log_manual_silent(message: str) -> None:
    try:
        BOT_MANUAL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with BOT_MANUAL_LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"{_utc_now_iso()} signal_alerter {message}\n")
    except Exception:
        return


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_noaa_awc_metar_temp(icao: str, *, timeout_sec: float = NOAA_AWC_TIMEOUT_SEC) -> Dict[str, Any]:
    return _fetch_noaa_awc_metar_temp(icao, timeout_sec=timeout_sec, log_manual_silent=_log_manual_silent)


def _read_json(path: Path) -> Any:
    return read_json(path)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    write_json(path, payload)


def _load_day_state(path: Path) -> Dict[str, Any]:
    return load_day_state(path)


def _load_signal_context(path: Path) -> Dict[str, Mapping[str, Any]]:
    return load_signal_context(path)


def _merge_station_and_signal_context(
    station_payload: Mapping[str, Any],
    signal_context: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    return merge_station_and_signal_context(station_payload, signal_context)


def _load_memory(path: Path) -> Dict[str, Any]:
    return load_signal_memory(path, _read_json)


def _memory_is_stale(memory: Mapping[str, Any], *, max_age_sec: int) -> bool:
    return memory_is_stale(memory, max_age_sec=max_age_sec, parse_iso_datetime=_parse_iso_datetime)


def _state_for_station(station_payload: Mapping[str, Any]) -> str:
    return state_for_station(station_payload)


def _day_info(station_payload: Mapping[str, Any]) -> Mapping[str, Any]:
    return day_info(station_payload)


def _source_disagreement_event(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    noaa_timeout_sec: float = NOAA_AWC_TIMEOUT_SEC,
) -> Optional[Dict[str, Any]]:
    return evaluate_source_disagreement_event(
        icao,
        station_payload,
        noaa_timeout_sec=noaa_timeout_sec,
        fetch_noaa=lambda code, timeout: fetch_noaa_awc_metar_temp(code, timeout_sec=timeout),
        log_manual_silent=_log_manual_silent,
    )


def _expected_peak(station_payload: Mapping[str, Any]) -> Optional[float]:
    return expected_peak(station_payload, safe_float=_safe_float)


def _remaining_gain(station_payload: Mapping[str, Any]) -> Optional[float]:
    return remaining_gain(station_payload, safe_float=_safe_float)


def _expected_peak_ceiling(station_payload: Mapping[str, Any]) -> Optional[float]:
    return expected_peak_ceiling(station_payload, nested_values=_nested_values, safe_float=_safe_float)


def _time_of_day_phase(station_payload: Mapping[str, Any]) -> str:
    return time_of_day_phase(station_payload)


def _suppress_morning_momentum_loss(station_payload: Mapping[str, Any]) -> bool:
    return suppress_morning_momentum_loss(
        station_payload,
        suppressed_phases=MORNING_MOMENTUM_LOSS_SUPPRESSION_PHASES,
    )


def _thermal_breakout(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
    *,
    threshold: float = THERMAL_BREAKOUT_VELOCITY_C_PER_HOUR,
) -> Optional[Dict[str, Any]]:
    return evaluate_thermal_breakout(
        icao,
        station_payload,
        previous_observations,
        threshold=threshold,
        time_of_day_phase=_time_of_day_phase,
        breakout_phases=THERMAL_BREAKOUT_PHASES,
        observation_sample=_observation_sample,
        compute_temperature_velocity=compute_temperature_velocity,
    )


def _local_day_key(icao: str) -> str:
    return local_day_key(icao, local_time_for_icao=TimeOracle.get_local_time)


def _city_alert_cooldown_open(
    icao: str,
    last_city_alerts: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
    cooldown_min: int = THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
) -> bool:
    return city_alert_cooldown_open(
        icao,
        last_city_alerts,
        parse_iso_datetime=_parse_iso_datetime,
        now=now,
        cooldown_min=cooldown_min,
    )


def _thermal_breakout_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    breakout: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_thermal_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    return evaluate_thermal_breakout_watch(
        icao,
        station_payload,
        breakout,
        temporal_gate=temporal_gate,
        last_thermal_watch_alerts=last_thermal_watch_alerts,
        last_city_alerts=last_city_alerts,
        telegram_enabled=TELEGRAM_THERMAL_BREAKOUT_WATCH_ENABLED,
        city_alert_cooldown_open=_city_alert_cooldown_open,
        has_thermal_watch_blocking_weather=_has_thermal_watch_blocking_weather,
        safe_float=_safe_float,
        first_float_from_payload=_first_float_from_payload,
        thermal_watch_market_context=_thermal_watch_market_context,
        local_day_key=_local_day_key,
        min_edge_pct=THERMAL_BREAKOUT_WATCH_MIN_EDGE_PCT,
        cooldown_min=THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
        alert_level_watch=ALERT_LEVEL_WATCH,
    )


def _false_cap_dry_mixing(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    return evaluate_false_cap_dry_mixing(
        icao,
        station_payload,
        previous_observations,
        coastal_volatility_roster=COASTAL_VOLATILITY_ROSTER,
        time_of_day_phase=_time_of_day_phase,
        false_cap_phases=FALSE_CAP_PHASES,
        observation_sample=_observation_sample,
        safe_float=_safe_float,
        is_clear_sky_category=_is_clear_sky_category,
        temp_dip_limit_c=FALSE_CAP_TEMP_DIP_LIMIT_C,
        temp_plateau_max_c=FALSE_CAP_TEMP_PLATEAU_MAX_C,
        dewpoint_drop_c=FALSE_CAP_DEWPOINT_DROP_C,
        wind_increase_kt=FALSE_CAP_WIND_INCREASE_KT,
    )


def _has_blocking_weather(station_payload: Mapping[str, Any], observation: Mapping[str, Any]) -> bool:
    return has_blocking_weather(
        station_payload,
        observation,
        blocking_clouds=BUY_THE_DIP_WATCH_BLOCKING_CLOUDS,
        blocking_weather=BUY_THE_DIP_WATCH_BLOCKING_WEATHER,
    )


def _has_thermal_watch_blocking_weather(station_payload: Mapping[str, Any], observation: Mapping[str, Any]) -> bool:
    return has_thermal_watch_blocking_weather(
        station_payload,
        observation,
        blocking_clouds=THERMAL_WATCH_BLOCKING_CLOUDS,
        blocking_weather=THERMAL_WATCH_BLOCKING_WEATHER,
    )


def _has_exact_bucket_blocking_weather(station_payload: Mapping[str, Any]) -> bool:
    return has_padded_blocking_weather(
        station_payload,
        blocking_weather=EXACT_BUCKET_WATCH_BLOCKING_WEATHER,
    )


def _exact_bucket_opportunity_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_exact_bucket_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    return evaluate_exact_bucket_opportunity_watch(
        icao,
        station_payload,
        temporal_gate=temporal_gate,
        last_exact_bucket_watch_alerts=last_exact_bucket_watch_alerts,
        last_city_alerts=last_city_alerts,
        telegram_enabled=TELEGRAM_EXACT_BUCKET_WATCH_ENABLED,
        city_alert_cooldown_open=_city_alert_cooldown_open,
        time_of_day_phase=_time_of_day_phase,
        exact_bucket_watch_phases=EXACT_BUCKET_WATCH_PHASES,
        has_exact_bucket_blocking_weather=_has_exact_bucket_blocking_weather,
        observation_sample=_observation_sample,
        safe_float=_safe_float,
        first_float_from_payload=_first_float_from_payload,
        thermal_watch_market_context=_thermal_watch_market_context,
        is_exact_bucket_label=_is_exact_bucket_label,
        round_half_up_bucket=_round_half_up_bucket,
        expected_peak_ceiling=_expected_peak_ceiling,
        market_price_for_target=_market_price_for_target,
        local_day_key=_local_day_key,
        cooldown_min=THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
        alert_level_watch=ALERT_LEVEL_WATCH,
    )


def _buy_the_dip_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    source_disagreement: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    return evaluate_buy_the_dip_watch(
        icao,
        station_payload,
        source_disagreement,
        source_disagreement_flag=SOURCE_DISAGREEMENT_FLAG,
        safe_float=_safe_float,
        min_source_delta_c=BUY_THE_DIP_WATCH_MIN_SOURCE_DELTA_C,
        time_of_day_phase=_time_of_day_phase,
        buy_the_dip_watch_phases=BUY_THE_DIP_WATCH_PHASES,
        observation_sample=_observation_sample,
        has_blocking_weather=_has_blocking_weather,
        market_target_with_price=_market_target_with_price,
        max_strike_distance_c=BUY_THE_DIP_WATCH_MAX_STRIKE_DISTANCE_C,
        expected_peak=_expected_peak,
    )


def _temperature_step_event(
    icao: str,
    station_payload: Mapping[str, Any],
    last_alerted_temps: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    return temperature_step_event(icao, station_payload, last_alerted_temps)


def _temperature_step_suppression_reason(
    event: Mapping[str, Any],
    station_payload: Mapping[str, Any],
    source_disagreement: Optional[Mapping[str, Any]],
) -> Optional[str]:
    return temperature_step_suppression_reason(
        event,
        station_payload,
        source_disagreement,
        source_grade_rank=_source_grade_rank,
    )


def _alert_message(icao: str, station_payload: Mapping[str, Any], *, lost_from: Optional[str] = None) -> str:
    city_label = city_label_for_icao(icao)
    current_state = _state_for_station(station_payload)
    peak = _expected_peak(station_payload)
    gain = _remaining_gain(station_payload)
    market_target, market_label = _market_target(station_payload)
    edge = None if peak is None or market_target is None else peak - market_target

    if lost_from:
        return f"⚠️ [{city_label}] Темп роста ослаб: {_state_label(lost_from)} → {_state_label(current_state)}"

    lines = [
        f"🚀 [{city_label}] Сигнал усилился: {_state_label(current_state)}",
        f"🧠 Наш расчетный пик: {_format_c(peak)}",
        f"⏱ Ход до пика: {_format_plain_c(gain)}",
    ]
    if market_target is not None:
        lines.append(f"🎯 Цель рынка: {market_label}")
        lines.append(f"💰 EDGE: {_format_plain_c(edge, signed=True)}")
    return "\n".join(lines)


def _temperature_step_message(
    event: Mapping[str, Any],
    station_payload: Mapping[str, Any],
    source_disagreement: Optional[Mapping[str, Any]] = None,
) -> str:
    city_label = city_label_for_icao(event.get("icao"))
    current_temp = _safe_float(event.get("current_temp"))
    delta_t = _safe_float(event.get("delta_t"))
    peak = _expected_peak(station_payload)
    market_target, market_label = _market_target(station_payload)
    edge = None if peak is None or market_target is None else peak - market_target

    arrow = "📈" if (delta_t or 0.0) > 0 else "📉"
    lines = [
        f"🌡 [{city_label}] Температура изменилась!",
        f"{arrow} Текущая: {_format_plain_c(current_temp)} ({_format_step(delta_t)})",
        f"🧠 Наш расчетный пик: {_format_c(peak)}",
    ]
    if source_disagreement:
        lines.append(
            f"{SOURCE_DISAGREEMENT_FLAG} Δ {source_disagreement.get('delta_c')}°C — market edge скрыт, только наблюдение."
        )
    elif market_target is not None:
        lines.append(f"🎯 Цель рынка: {market_label}")
        lines.append(f"💰 EDGE: {_format_plain_c(edge, signed=True)}")
    return "\n".join(lines)


def _telegram_credentials(args: argparse.Namespace) -> tuple[str, str]:
    return telegram_credentials(args)


def _send_telegram(message: str, *, token: str, chat_id: str, dry_run: bool) -> bool:
    return send_telegram(
        message,
        token=token,
        chat_id=chat_id,
        dry_run=dry_run,
        legacy_spam_patterns=LEGACY_TELEGRAM_SPAM_PATTERNS,
        log_manual_silent=_log_manual_silent,
    )


def _source_block_breakdown(source_blocks: Iterable[Mapping[str, Any]]) -> Dict[str, int]:
    return build_source_block_breakdown(source_blocks, safe_float=_safe_float)


def _source_gate_diagnostic_row(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    noaa_timeout_sec: float = NOAA_AWC_TIMEOUT_SEC,
) -> Dict[str, Any]:
    return source_gate_diagnostic_row(
        icao,
        station_payload,
        fetch_noaa_temp=fetch_noaa_awc_metar_temp,
        noaa_timeout_sec=noaa_timeout_sec,
        safe_float=_safe_float,
        source_qc=_source_qc,
        wu_temp_candidate=_wu_temp_candidate,
        city_label=city_label_for_icao,
        source_disagreement_threshold_c=SOURCE_DISAGREEMENT_THRESHOLD_C,
    )


def diagnose_source_gate(args: argparse.Namespace) -> Dict[str, Any]:
    day_state = _load_day_state(args.day_state)
    report = build_source_gate_report(
        day_state,
        icaos=args.icaos,
        default_icaos=DEFAULT_ICAOS,
        noaa_timeout_sec=float(getattr(args, "noaa_timeout_sec", NOAA_AWC_TIMEOUT_SEC)),
        fetch_noaa_temp=fetch_noaa_awc_metar_temp,
        safe_float=_safe_float,
        source_qc=_source_qc,
        wu_temp_candidate=_wu_temp_candidate,
        city_label=city_label_for_icao,
        source_disagreement_threshold_c=SOURCE_DISAGREEMENT_THRESHOLD_C,
    )
    report["day_state"] = str(args.day_state)
    return report
