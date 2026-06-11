"""Pure watch/event evaluators for signal_alerter.

These helpers classify thermal/watch opportunities from already loaded payloads.
They do not send Telegram messages, write runtime state, or change publication
policy on their own.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional, Sequence


def evaluate_thermal_breakout(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
    *,
    threshold: float,
    time_of_day_phase: Callable[[Mapping[str, Any]], str],
    breakout_phases: Sequence[str],
    observation_sample: Callable[[Mapping[str, Any]], Optional[Dict[str, Any]]],
    compute_temperature_velocity: Callable[[Mapping[str, Any], Mapping[str, Any]], Optional[Dict[str, float]]],
) -> Optional[Dict[str, Any]]:
    phase = time_of_day_phase(station_payload)
    if phase not in breakout_phases:
        return None

    current = observation_sample(station_payload)
    previous = previous_observations.get(icao)
    if not current or not isinstance(previous, Mapping):
        return None
    if previous.get("key") == current.get("key"):
        return None

    velocity_metrics = compute_temperature_velocity(previous, current)
    if not velocity_metrics:
        return None
    delta_t = velocity_metrics["delta_t"]
    minutes = velocity_metrics["minutes"]
    velocity = velocity_metrics["temp_velocity"]
    if delta_t <= 0 or velocity < threshold:
        return None

    return {
        "icao": icao,
        "phase": phase,
        "delta_t": delta_t,
        "minutes": minutes,
        "temp_velocity": velocity,
        "current_observation": current,
        "previous_observation": dict(previous),
    }


def evaluate_thermal_breakout_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    breakout: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_thermal_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
    telegram_enabled: bool,
    city_alert_cooldown_open: Callable[[str, Mapping[str, Any]], bool],
    has_thermal_watch_blocking_weather: Callable[[Mapping[str, Any], Mapping[str, Any]], bool],
    safe_float: Callable[[Any], Optional[float]],
    first_float_from_payload: Callable[[Mapping[str, Any], Sequence[str]], Optional[float]],
    thermal_watch_market_context: Callable[[Mapping[str, Any]], Mapping[str, Any]],
    local_day_key: Callable[[str], str],
    min_edge_pct: float,
    cooldown_min: int,
    alert_level_watch: str,
) -> Optional[Dict[str, Any]]:
    code = str(icao or "").strip().upper()
    if not telegram_enabled:
        return None
    if not bool(temporal_gate.get("passed")) or str(temporal_gate.get("phase") or "") != "SNIPER_WINDOW":
        return None
    if not city_alert_cooldown_open(code, last_city_alerts):
        return None

    current = breakout.get("current_observation")
    if not isinstance(current, Mapping):
        return None
    if has_thermal_watch_blocking_weather(station_payload, current):
        return None
    current_temp = safe_float(current.get("temp"))
    day_max = first_float_from_payload(station_payload, ("day_max", "wu_daily_max", "daily_max_c"))
    context = thermal_watch_market_context(station_payload)
    target = safe_float(context.get("target_strike"))
    market_implied = safe_float(context.get("market_implied_prob"))
    bot_true_prob = safe_float(context.get("bot_true_prob"))
    edge_pct = safe_float(context.get("edge_pct"))

    if not bool(context.get("active_market")):
        return None
    if current_temp is None or day_max is None or target is None:
        return None
    if current_temp >= target or day_max >= target:
        return None
    if market_implied is None or bot_true_prob is None or edge_pct is None:
        return None
    if edge_pct < min_edge_pct:
        return None

    day_key = local_day_key(code)
    strike_key = f"{code}:{day_key}:{target:.1f}:thermal_watch"
    if last_thermal_watch_alerts.get(strike_key):
        return None

    return {
        **dict(breakout),
        "alert_level": alert_level_watch,
        "watch_type": "THERMAL_BREAKOUT_WATCH",
        "target_strike": round(float(target), 1),
        "target_label": context.get("target_label") or f"≥{float(target):.1f}°C",
        "market_implied_prob": round(float(market_implied), 1),
        "bot_true_prob": round(float(bot_true_prob), 1),
        "edge_pct": round(float(edge_pct), 1),
        "day_max": round(float(day_max), 1),
        "current_temp": round(float(current_temp), 1),
        "dedupe_key": strike_key,
        "cooldown_min": cooldown_min,
    }


def evaluate_false_cap_dry_mixing(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
    *,
    coastal_volatility_roster: Sequence[str],
    time_of_day_phase: Callable[[Mapping[str, Any]], str],
    false_cap_phases: Sequence[str],
    observation_sample: Callable[[Mapping[str, Any]], Optional[Dict[str, Any]]],
    safe_float: Callable[[Any], Optional[float]],
    is_clear_sky_category: Callable[[Any], bool],
    temp_dip_limit_c: float,
    temp_plateau_max_c: float,
    dewpoint_drop_c: float,
    wind_increase_kt: float,
) -> Optional[Dict[str, Any]]:
    code = str(icao or "").strip().upper()
    if code not in coastal_volatility_roster:
        return None

    phase = time_of_day_phase(station_payload)
    if phase not in false_cap_phases:
        return None

    current = observation_sample(station_payload)
    previous = previous_observations.get(code)
    if not current or not isinstance(previous, Mapping):
        return None
    if previous.get("key") == current.get("key"):
        return None

    current_temp = safe_float(current.get("temp"))
    previous_temp = safe_float(previous.get("temp"))
    current_dew = safe_float(current.get("dew_point"))
    previous_dew = safe_float(previous.get("dew_point"))
    current_wind = safe_float(current.get("wind_kt"))
    previous_wind = safe_float(previous.get("wind_kt"))
    if None in (current_temp, previous_temp, current_dew, previous_dew, current_wind, previous_wind):
        return None

    temp_delta = current_temp - previous_temp
    dew_delta = current_dew - previous_dew
    wind_delta = current_wind - previous_wind
    temp_plateau = temp_dip_limit_c <= temp_delta <= temp_plateau_max_c
    dew_drop = dew_delta <= -dewpoint_drop_c
    wind_increase = wind_delta >= wind_increase_kt
    clear_sky = is_clear_sky_category(current.get("cloud_category"))
    if not (temp_plateau and dew_drop and wind_increase and clear_sky):
        return None

    return {
        "icao": code,
        "phase": phase,
        "temp_delta": temp_delta,
        "dew_delta": dew_delta,
        "wind_delta": wind_delta,
        "cloud_category": current.get("cloud_category"),
        "current_observation": current,
        "previous_observation": dict(previous),
    }


def evaluate_exact_bucket_opportunity_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_exact_bucket_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
    telegram_enabled: bool,
    city_alert_cooldown_open: Callable[[str, Mapping[str, Any]], bool],
    time_of_day_phase: Callable[[Mapping[str, Any]], str],
    exact_bucket_watch_phases: Sequence[str],
    has_exact_bucket_blocking_weather: Callable[[Mapping[str, Any]], bool],
    observation_sample: Callable[[Mapping[str, Any]], Optional[Dict[str, Any]]],
    safe_float: Callable[[Any], Optional[float]],
    first_float_from_payload: Callable[[Mapping[str, Any], Sequence[str]], Optional[float]],
    thermal_watch_market_context: Callable[[Mapping[str, Any]], Mapping[str, Any]],
    is_exact_bucket_label: Callable[[str], bool],
    round_half_up_bucket: Callable[[Optional[float]], Optional[float]],
    expected_peak_ceiling: Callable[[Mapping[str, Any]], Optional[float]],
    market_price_for_target: Callable[[Mapping[str, Any], float], tuple[Optional[float], str]],
    local_day_key: Callable[[str], str],
    cooldown_min: int,
    alert_level_watch: str,
) -> Optional[Dict[str, Any]]:
    code = str(icao or "").strip().upper()
    if not telegram_enabled:
        return None
    if not bool(temporal_gate.get("passed")) or str(temporal_gate.get("phase") or "") != "SNIPER_WINDOW":
        return None
    if not city_alert_cooldown_open(code, last_city_alerts):
        return None

    phase = time_of_day_phase(station_payload)
    if phase and phase not in exact_bucket_watch_phases:
        return None
    if has_exact_bucket_blocking_weather(station_payload):
        return None

    observation = observation_sample(station_payload)
    current_temp = safe_float((observation or {}).get("temp"))
    day_max = first_float_from_payload(station_payload, ("day_max", "wu_daily_max", "daily_max_c"))
    if current_temp is None or day_max is None:
        return None

    context = thermal_watch_market_context(station_payload)
    target = safe_float(context.get("target_strike"))
    target_label = str(context.get("target_label") or "").strip()
    if not bool(context.get("active_market")) or target is None or not is_exact_bucket_label(target_label):
        return None

    observed_peak = max(float(current_temp), float(day_max))
    observed_bucket = round_half_up_bucket(observed_peak)
    target_bucket = round_half_up_bucket(target)
    if observed_bucket is None or target_bucket is None or abs(observed_bucket - target_bucket) > 0.05:
        return None

    expected_peak = expected_peak_ceiling(station_payload)
    expected_bucket = round_half_up_bucket(expected_peak)
    if expected_peak is None or expected_bucket is None or expected_bucket > target_bucket:
        return None

    upper_bucket_threshold = target_bucket + 0.5
    upper_risk_margin_c = float(expected_peak) - float(upper_bucket_threshold)
    if upper_risk_margin_c >= 0:
        return None

    market_price = safe_float(context.get("market_price"))
    market_implied = safe_float(context.get("market_implied_prob"))
    bot_true_prob = safe_float(context.get("bot_true_prob"))
    edge_pct = safe_float(context.get("edge_pct"))
    next_bucket = target_bucket + 1.0
    next_bucket_price, next_bucket_label = market_price_for_target(station_payload, next_bucket)

    day_key = local_day_key(code)
    strike_key = f"{code}:{day_key}:{target_bucket:.1f}:exact_bucket"
    if last_exact_bucket_watch_alerts.get(strike_key):
        return None

    return {
        "icao": code,
        "alert_level": alert_level_watch,
        "watch_type": "EXACT_BUCKET_WATCH",
        "phase": phase,
        "target_strike": round(float(target_bucket), 1),
        "target_label": target_label or f"{target_bucket:.1f}°C",
        "market_price": market_price,
        "market_implied_prob": None if market_implied is None else round(float(market_implied), 1),
        "bot_true_prob": None if bot_true_prob is None else round(float(bot_true_prob), 1),
        "edge_pct": None if edge_pct is None else round(float(edge_pct), 1),
        "next_bucket_c": round(float(next_bucket), 1),
        "next_bucket_label": next_bucket_label,
        "next_bucket_price": next_bucket_price,
        "current_temp": round(float(current_temp), 1),
        "day_max": round(float(day_max), 1),
        "observed_bucket": round(float(observed_bucket), 1),
        "expected_peak_c": round(float(expected_peak), 1),
        "expected_bucket": round(float(expected_bucket), 1),
        "upper_risk_margin_c": round(float(upper_risk_margin_c), 1),
        "dedupe_key": strike_key,
        "cooldown_min": cooldown_min,
        "current_observation": observation,
    }


def evaluate_buy_the_dip_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    source_disagreement: Mapping[str, Any],
    *,
    source_disagreement_flag: str,
    safe_float: Callable[[Any], Optional[float]],
    min_source_delta_c: float,
    time_of_day_phase: Callable[[Mapping[str, Any]], str],
    buy_the_dip_watch_phases: Sequence[str],
    observation_sample: Callable[[Mapping[str, Any]], Optional[Dict[str, Any]]],
    has_blocking_weather: Callable[[Mapping[str, Any], Mapping[str, Any]], bool],
    market_target_with_price: Callable[[Mapping[str, Any]], tuple[Optional[float], Optional[str], Optional[float]]],
    max_strike_distance_c: float,
    expected_peak: Callable[[Mapping[str, Any]], Optional[float]],
) -> Optional[Dict[str, Any]]:
    if source_disagreement.get("flag") != source_disagreement_flag:
        return None
    signed_delta = safe_float(source_disagreement.get("signed_delta_c"))
    if signed_delta is None or signed_delta > -min_source_delta_c:
        return None

    phase = time_of_day_phase(station_payload)
    if phase and phase not in buy_the_dip_watch_phases:
        return None

    observation = observation_sample(station_payload)
    if not observation or has_blocking_weather(station_payload, observation):
        return None

    metar_temp = safe_float(source_disagreement.get("metar_temp_c"))
    wu_temp = safe_float(source_disagreement.get("wu_temp_c"))
    if metar_temp is None or wu_temp is None or metar_temp <= wu_temp:
        return None

    market_target, market_label, market_price = market_target_with_price(station_payload)
    if market_target is None:
        return None
    strike_distance = market_target - metar_temp
    if strike_distance < -0.2 or strike_distance > max_strike_distance_c:
        return None

    expected_peak_value = expected_peak(station_payload)
    if expected_peak_value is not None and expected_peak_value < market_target - 0.2:
        return None

    return {
        "icao": str(icao or "").strip().upper(),
        "phase": phase,
        "watch_type": "BUY_THE_DIP_WATCH",
        "wu_temp_c": round(float(wu_temp), 1),
        "metar_temp_c": round(float(metar_temp), 1),
        "source_delta_c": round(abs(float(signed_delta)), 1),
        "signed_delta_c": round(float(signed_delta), 1),
        "market_target_c": round(float(market_target), 1),
        "market_label": market_label,
        "market_price": market_price,
        "strike_distance_c": round(float(strike_distance), 1),
        "expected_peak_c": None if expected_peak_value is None else round(float(expected_peak_value), 1),
        "cloud_category": observation.get("cloud_category"),
        "wind_kt": observation.get("wind_kt"),
        "current_observation": observation,
        "source_disagreement": dict(source_disagreement),
    }
