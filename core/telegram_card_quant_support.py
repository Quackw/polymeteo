from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.telegram_card_primitives import (
    _as_text,
    _display_city_name,
    _fmt_clock,
    _fmt_wind_dir,
    _sky_label,
    _to_float,
)
from core.telegram_card_quant_primitives import (
    _bold_temperature_text,
    _display_probability_and_edge,
    _first_present,
    _fmt_bucket_label,
    _fmt_bucket_label_bold,
    _fmt_card_prob,
    _fmt_card_temp,
    _fmt_card_temp_bold,
    _humanize_token,
)


def _card_city_header(snapshot: Dict[str, Any]) -> str:
    icao = str(snapshot.get("icao") or "").upper()
    city = str(_first_present(snapshot, "city_name", "city") or icao or "CITY").strip()
    city = _display_city_name({"city_name": city, "icao": icao})
    return f"{_as_text(city)} ({_as_text(icao)})"


def _weather_description(snapshot: Dict[str, Any]) -> str:
    explicit = _first_present(snapshot, "weather_description", "weather_description_ru")
    if explicit:
        return _as_text(str(explicit))
    return _as_text(_sky_label(snapshot.get("sky_codes") or [], snapshot.get("cloud_cover_pct")))


def _physics_profile(snapshot: Dict[str, Any]) -> str:
    profile = _first_present(
        snapshot,
        "physics_profile",
        "physics_profile_modifier",
        "physics_modifier",
        "sea_breeze_desc",
        "main_limiter",
        "primary_driver",
    )
    return _as_text(str(profile or "нейтральный профиль"))


def _physics_taf_brief_lines(snapshot: Dict[str, Any]) -> List[str]:
    raw = snapshot.get("physics_taf_brief")
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [line.strip() for line in raw.splitlines()]
    elif isinstance(raw, (list, tuple)):
        items = [str(line or "").strip() for line in raw]
    else:
        return []
    return [_as_text(line) for line in items if line][:7]


def _current_weather_scene_line(snapshot: Dict[str, Any]) -> str:
    parts: List[str] = []

    if snapshot.get("closeout_mode") or snapshot.get("peak_locked") or str(snapshot.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}:
        parts.append("день уже близок к закрытию")

    temp = _to_float(_first_present(snapshot, "temperature_c", "live_temp", "current_temp_c"))
    day_max = _to_float(_first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c"))
    if temp is not None and day_max is not None:
        if day_max - temp <= 0.2:
            parts.append(f"{_fmt_card_temp(temp)} у максимума дня")
        else:
            parts.append(f"{_fmt_card_temp(temp)}, максимум уже {_fmt_card_temp(day_max)}")
    elif temp is not None:
        parts.append(f"{_fmt_card_temp(temp)} сейчас")

    trend = _to_float(_first_present(snapshot, "temperature_trend_1h_c_per_h", "temp_trend_1h_c_per_h"))
    if trend is not None:
        if abs(trend) > 8.0:
            parts.append("резкий скачок датчика, ждём следующую точку")
        elif trend >= 0.7:
            parts.append(f"быстро греется ({trend:+.1f}°C/ч)")
        elif trend >= 0.2:
            parts.append(f"медленно греется ({trend:+.1f}°C/ч)")
        elif trend <= -0.3:
            parts.append(f"остывает ({trend:+.1f}°C/ч)")
        else:
            parts.append("ход почти плоский")

    wind = _to_float(snapshot.get("wind_kt"))
    if wind is not None:
        direction = str(snapshot.get("wind_dir_text") or _fmt_wind_dir(snapshot.get("wind_dir_deg"))).strip()
        if wind >= 18:
            parts.append(f"сильный {direction} ветер {wind:.0f} kt")
        elif wind >= 10:
            parts.append(f"{direction} ветер {wind:.0f} kt")
        else:
            parts.append(f"слабый ветер {wind:.0f} kt")

    cover = _to_float(snapshot.get("cloud_cover_pct"))
    sun_status = str(snapshot.get("sun_status") or "").strip().lower()
    shortwave = _to_float(snapshot.get("sun_shortwave_wm2"))
    if cover is not None:
        if cover <= 25:
            parts.append("небо открыто")
        elif cover <= 60:
            parts.append(f"облака частично ({cover:.0f}%)")
        else:
            parts.append(f"облачность давит ({cover:.0f}%)")
    elif sun_status in {"strong", "good"}:
        parts.append("солнце работает")
    elif sun_status in {"blocked", "weak"}:
        parts.append("солнце слабое")
    elif shortwave is not None and shortwave >= 550:
        parts.append("солнце работает")

    humidity = _to_float(snapshot.get("humidity_pct"))
    dew_gap = _to_float(snapshot.get("dewpoint_gap_c"))
    if dew_gap is not None:
        if dew_gap >= 8:
            parts.append("воздух сухой")
        elif dew_gap <= 3:
            parts.append("влажно, прогрев тяжелее")
    elif humidity is not None:
        if humidity >= 80:
            parts.append("очень влажно")
        elif humidity <= 45:
            parts.append("воздух сухой")

    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    phenomena = [str(item).upper() for item in (snapshot.get("phenomena") or [])]
    if precip_now is not None and precip_now > 0:
        parts.append(f"идут осадки {precip_now:.1f} мм/ч")
    elif any("RA" in item or "SH" in item or "TS" in item for item in phenomena):
        parts.append("есть осадочные признаки")

    if not parts:
        return "• Сейчас: живых деталей по станции пока мало"
    return "• Сейчас: " + _as_text("; ".join(parts[:5]))


def _truncate_card_line(text: str, max_chars: int = 170) -> str:
    line = str(text or "").strip()
    if len(line) <= max_chars:
        return line
    return line[: max(0, max_chars - 1)].rstrip(" ;,.") + "…"


def _compact_contract_compat_line(snapshot: Dict[str, Any]) -> str:
    current = _first_present(snapshot, "temperature_c", "live_temp", "current_temp_c")
    day_max = _first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c")
    why = _weather_description(snapshot)
    airport = str(_first_present(snapshot, "airport_consensus_summary", "airport_truth_line", "source") or "источники читаются через проверку").strip()
    airport = airport.replace("Airport source:", "Источник аэропорта:")
    return _truncate_card_line(
        f"• <b>Температура:</b> {_fmt_card_temp_bold(current)}; "
        f"<b>Максимум дня:</b> {_fmt_card_temp_bold(day_max)}; "
        f"<b>Почему:</b> {_as_text(why)}; <b>Вывод</b>; "
        f"<b>Аэропорт:</b> {_as_text(airport)}",
        240,
    )


def _confidence_contract_compat_line(snapshot: Dict[str, Any]) -> str:
    confidence = _first_present(snapshot, "confidence", "confidence_pct", "confidence_percent")
    confidence_value = _to_float(confidence)
    if confidence_value is None:
        confidence_text = "нет данных"
    else:
        confidence_text = f"{confidence_value:.0f}%"
    return f"• <b>Уверенность:</b> {_as_text(confidence_text)}"


def _monte_carlo_range_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if snapshot.get("monte_carlo_available") is False:
        base_days = _to_float(_first_present(snapshot, "monte_carlo_base_days", "mc_base_days"))
        min_base_days = _to_float(_first_present(snapshot, "monte_carlo_min_base_days", "mc_min_base_days")) or 8
        method = str(_first_present(snapshot, "monte_carlo_method", "mc_method") or "").strip()
        if base_days is not None:
            return f"• 🎲 MC: мало базы {int(base_days)}/{int(min_base_days)} дней"
        if method:
            return f"• 🎲 MC: нет входных данных ({_as_text(method)})"
        return None
    p50 = _to_float(_first_present(snapshot, "monte_carlo_p50_tmax_c", "mc_p50_tmax_c"))
    p80 = _to_float(_first_present(snapshot, "monte_carlo_p80_tmax_c", "mc_p80_tmax_c"))
    p95 = _to_float(_first_present(snapshot, "monte_carlo_p95_tmax_c", "mc_p95_tmax_c"))
    if p50 is None or p80 is None or p95 is None:
        return None
    base_days = _first_present(snapshot, "monte_carlo_base_days", "mc_base_days")
    meta = f" (база {int(_to_float(base_days) or 0)})" if base_days else ""
    return (
        f"• 🎲 MC: P50 {_fmt_card_temp_bold(p50)} / "
        f"P80 {_fmt_card_temp_bold(p80)} / P95 {_fmt_card_temp_bold(p95)}{meta}"
    )


def _monte_carlo_strike_line(snapshot: Dict[str, Any], target_strike: Any) -> Optional[str]:
    probabilities = snapshot.get("monte_carlo_strike_probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    strike = _to_float(target_strike)
    if strike is None:
        return None
    value = probabilities.get(f"{strike:.1f}")
    if value is None:
        return None
    return f"• 🎲 Monte Carlo: P(≥{_fmt_card_temp_bold(strike)}) = {_fmt_card_prob(value)}"


def _anchor_source_label(snapshot: Dict[str, Any]) -> str:
    source = str(_first_present(snapshot, "gamma_anchor_source", "anchor_source") or "").strip()
    status = str(_first_present(snapshot, "gamma_anchor_status", "anchor_status") or "").strip()
    if source == "gamma_anchors_live_cache":
        label = "заморожен утром"
    elif source == "open_meteo_daily_forecast":
        label = "live forecast"
    elif source == "missing_live_anchor":
        label = "не получен"
    else:
        label = _humanize_token(source or "источник не указан")
    if status and status not in {"exact_station_day_cache", "live_forecast_fallback"}:
        label = f"{label}, {_humanize_token(status)}"
    return label


def _open_meteo_anchor_line(snapshot: Dict[str, Any]) -> str:
    value = _first_present(snapshot, "anchor_tmax_c", "gamma_anchor_tmax", "morning_anchor_tmax")
    target_date = _first_present(snapshot, "gamma_anchor_target_local_date", "target_local_date", "local_date")
    date_text = f" на {_as_text(str(target_date))}" if target_date else ""
    return (
        f"• Прогноз Open-Meteo{date_text}: {_fmt_card_temp_bold(value)} "
        f"({_as_text(_anchor_source_label(snapshot))})"
    )


def _market_leader_conflict_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("market_leader_conflict"):
        return None
    label = str(snapshot.get("market_leader_label") or "").strip()
    bucket = _to_float(snapshot.get("market_leader_bucket"))
    probability = _to_float(snapshot.get("market_leader_probability"))
    reference = _to_float(
        _first_present(
            snapshot,
            "market_reference_bucket",
            "temperature_truth_bucket",
            "day_max_c",
        )
    )
    if not label and bucket is not None:
        label = f"{bucket:g}"
    label_text = _bold_temperature_text(label if "°C" in label else f"{label}°C")
    probability_text = f" {_fmt_card_prob(probability)}" if probability is not None else ""
    reference_text = _fmt_bucket_label(reference) if reference is not None else "нет данных"
    return (
        f"• ⚠️ Рынок/источник: Polymarket держит {label_text}{probability_text}, "
        f"WU пока {_as_text(reference_text)} — не считаем это финалом без settlement"
    )


def _raw_metar_touch_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("raw_metar_touch_active"):
        return None

    raw_bucket = _to_float(snapshot.get("raw_metar_touch_bucket"))
    raw_temp = _to_float(snapshot.get("raw_metar_touch_temp_c"))
    reference_bucket = _to_float(
        _first_present(
            snapshot,
            "raw_metar_touch_reference_bucket",
            "market_reference_bucket",
            "temperature_truth_bucket",
        )
    )
    severity = str(snapshot.get("raw_metar_touch_severity") or "").lower()
    icon = "🔴" if severity == "red" else "🟡"
    metar_time = _fmt_clock(
        _first_present(
            snapshot,
            "raw_metar_touch_metar_time_utc",
            "metar_time",
            "metar_time_utc",
            "observation_time_utc",
        )
    )
    raw_bucket_text = _bold_temperature_text(_fmt_bucket_label(raw_bucket))
    raw_temp_text = _fmt_card_temp(raw_temp)
    reference_text = _fmt_bucket_label(reference_bucket) if reference_bucket is not None else "нет данных"

    market_suffix = ""
    leader_bucket = _to_float(snapshot.get("market_leader_bucket"))
    leader_probability = _to_float(snapshot.get("market_leader_probability"))
    if leader_bucket is not None and raw_bucket is not None and leader_bucket >= raw_bucket and leader_probability is not None:
        market_suffix = f"; Polymarket уже смотрит туда {_fmt_card_prob(leader_probability)}"

    return (
        f"• {icon} Raw METAR {raw_bucket_text} ({_as_text(raw_temp_text)}, {metar_time}); "
        f"WU {_as_text(reference_text)}{market_suffix}"
    )


def _anti_upper_neighbor_guard_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("anti_upper_neighbor_guard_active"):
        return None
    level = str(snapshot.get("anti_upper_neighbor_guard_level") or "").lower()
    icon = "🛑" if level == "hard" else "🟡"
    reason = str(snapshot.get("anti_upper_neighbor_guard_reason") or "").strip()
    target = _to_float(_first_present(snapshot, "target_strike", "next_level_target_c"))
    target_text = f" для {_fmt_bucket_label_bold(target)}" if target is not None else ""
    if not reason:
        reason = "верхний сосед требует нового raw/WU подтверждения"
    return f"• {icon} Анти-верхний сосед{target_text}: {_as_text(reason)}"


def _herbie_model_voice_line(snapshot: Dict[str, Any]) -> Optional[str]:
    voice = snapshot.get("herbie_model_voice")
    if not isinstance(voice, dict) or not voice.get("available"):
        return None
    left_label = _as_text(str(voice.get("left_label") or "GFS"))
    right_label = _as_text(str(voice.get("right_label") or "GEFS"))
    left_bucket = _fmt_bucket_label_bold(voice.get("left_bucket_c"))
    right_bucket = _fmt_bucket_label_bold(voice.get("right_bucket_c"))
    status = str(voice.get("status") or "").lower()
    reason = _as_text(str(voice.get("short_reason") or "shadow-only наблюдение"))
    if status == "ok":
        marker = "🟢"
    elif status == "conflict":
        marker = "🔴"
    else:
        marker = "🟡"
    return f"• {marker} Модельный голос: {left_label} {left_bucket} / {right_label} {right_bucket} — {reason}"


def _herbie_risk_filter_line(snapshot: Dict[str, Any]) -> Optional[str]:
    risk = snapshot.get("herbie_risk_filter")
    if not isinstance(risk, dict) or not risk.get("available"):
        return None
    severity = str(risk.get("severity") or "").lower()
    if severity == "high":
        marker = "🔴"
    elif severity == "medium":
        marker = "🟡"
    else:
        marker = "⚪"
    bucket = _fmt_bucket_label_bold(risk.get("bucket_c"))
    action = _as_text(str(risk.get("action_text") or "YES не усиливать"))
    reason = _as_text(str(risk.get("short_reason") or "shadow-only риск"))
    market_probability = _to_float(risk.get("market_probability"))
    edge_pct = _to_float(risk.get("edge_pct"))
    price_part = f"; рынок {_fmt_card_prob(market_probability)}" if market_probability is not None else ""
    edge_part = f"; edge {edge_pct:+.1f}pp" if edge_pct is not None else ""
    return f"• {marker} Herbie-риск {bucket}: {action}{price_part}{edge_part} — {reason}"


def _weather_core_pick(snapshot: Dict[str, Any]) -> Optional[float]:
    weather_core = snapshot.get("weather_core") or {}
    if not isinstance(weather_core, dict):
        weather_core = {}
    for value in (
        weather_core.get("corrected_forecast_bucket"),
        weather_core.get("forecast_bucket"),
        snapshot.get("temperature_truth_bucket"),
        snapshot.get("market_reference_bucket"),
        _to_float(_first_present(snapshot, "forecast_max_c", "projected_tmax", "predicted_max")),
    ):
        number = _to_float(value)
        if number is not None:
            return round(number)
    return None


def _battle_decision_text(snapshot: Dict[str, Any], display_edge: str) -> str:
    if snapshot.get("anti_upper_neighbor_guard_active"):
        return "WAIT/NO: верхний сосед заблокирован до нового raw/WU подтверждения"
    decision = str(snapshot.get("decision") or "").strip().upper()
    reason = str(snapshot.get("decision_reason") or "").strip()
    if decision in {"BUY", "YES"}:
        base = "YES-кандидат"
    elif decision == "WAIT":
        base = "WAIT"
    elif decision in {"NO_TRADE", "NO TRADE"}:
        base = "NO_TRADE"
    elif decision:
        base = _humanize_token(decision)
    else:
        edge_number = _to_float(snapshot.get("edge_pct"))
        base = "WAIT" if edge_number is not None and edge_number > 0 else "наблюдать"
    if reason and len(reason) <= 95:
        return f"{base}: {reason}"
    return f"{base}: edge {display_edge}"


def _money_side_line(snapshot: Dict[str, Any], display_edge: str) -> str:
    context = snapshot.get("money_side_context")
    if not isinstance(context, dict) or not context.get("available"):
        desk = snapshot.get("today_strategy_desk")
        if isinstance(desk, dict) and desk.get("available"):
            side = str(desk.get("battle_side") or "WATCH").upper()
            label = str(desk.get("battle_label") or ("NO" if side == "NO" else "только наблюдать"))
            priority = str(desk.get("priority") or "").strip()
            reason = str(desk.get("reason") or "today desk shadow-only")
            if priority:
                reason = f"{priority}: {reason}"
            context = {
                "available": True,
                "side": side,
                "label": label,
                "bucket_c": desk.get("bucket_c"),
                "reason": reason,
            }
        else:
            context = {}

    if not isinstance(context, dict) or not context.get("available"):
        risk = snapshot.get("herbie_risk_filter")
        if isinstance(risk, dict) and risk.get("available"):
            action = str(risk.get("action") or "")
            action_text = str(risk.get("action_text") or "").lower()
            if action == "NO_candidate_shadow" or "no/avoid" in action_text:
                context = {
                    "side": "NO",
                    "label": "NO-кандидат",
                    "bucket_c": risk.get("bucket_c"),
                    "reason": risk.get("short_reason") or "YES выглядит переоценённым",
                }
            elif action in {"avoid_yes", "watch_only"}:
                context = {
                    "side": "WAIT",
                    "label": "WAIT",
                    "bucket_c": risk.get("bucket_c"),
                    "reason": risk.get("short_reason") or "YES не усиливать",
                }
            else:
                context = {}
        else:
            context = {}

    if isinstance(context, dict) and context.get("side"):
        side = str(context.get("side") or "WAIT").upper()
        label = str(context.get("label") or side)
        bucket = _to_float(context.get("bucket_c"))
        reason = _as_text(str(context.get("reason") or "shadow-only наблюдение"))
        display_side = "только наблюдать" if side in {"WATCH", "OBSERVE"} else _as_text(side)
        bucket_part = f" по {_fmt_bucket_label_bold(bucket)}" if bucket is not None and side in {"NO", "WATCH", "OBSERVE"} else ""
        label_part = f" ({_as_text(label)})" if label and label.upper() != side and side not in {"WATCH", "OBSERVE"} else ""
        return f"• Деньги: <b>{_as_text(display_side)}</b>{bucket_part}{label_part}: {reason}"

    if snapshot.get("anti_upper_neighbor_guard_active"):
        return "• Деньги: <b>WAIT/NO</b>: верхний сосед заблокирован до нового подтверждения"

    decision = str(snapshot.get("decision") or "").strip().upper()
    if decision in {"BUY", "YES"}:
        return f"• Деньги: <b>YES</b> (кандидат): edge {display_edge}"
    if decision == "WAIT":
        return "• Деньги: <b>WAIT</b>: ждём подтверждения"
    return "• Деньги: <b>WAIT</b>: сделки нет или данных мало"


def _compact_model_risk_line(snapshot: Dict[str, Any], target_strike: Any) -> str:
    parts: List[str] = []

    boundary = str(snapshot.get("boundary_risk_status") or "").strip().lower()
    if boundary and boundary not in {"none", "low", "unknown"}:
        parts.append(f"граница {boundary}")

    voice = snapshot.get("herbie_model_voice")
    if isinstance(voice, dict) and voice.get("available"):
        left_label = str(voice.get("left_label") or "GFS")
        right_label = str(voice.get("right_label") or "GEFS")
        left_bucket = _to_float(voice.get("left_bucket_c"))
        right_bucket = _to_float(voice.get("right_bucket_c"))
        status = str(voice.get("status") or "").strip().lower()
        if left_bucket is not None and right_bucket is not None:
            voice_text = (
                f"{left_label} {_fmt_bucket_label(left_bucket)} / "
                f"{right_label} {_fmt_bucket_label(right_bucket)}"
            )
        else:
            voice_text = "GFS/GEFS"
        reason = str(voice.get("short_reason") or "").strip()
        if status == "conflict":
            parts.append(f"{voice_text}: {reason or 'конфликт'}")
        elif status in {"neighbor", "adjacent"}:
            parts.append(f"{voice_text}: {reason or 'соседний бакет'}")
        elif status == "watch":
            parts.append(f"{voice_text}: {reason or 'соседний бакет, уверенность не повышать'}")
        elif status == "ok":
            parts.append(f"{voice_text}: {reason or 'согласие моделей'}")
        elif status:
            parts.append(f"{voice_text}: {status}")

    risk = snapshot.get("herbie_risk_filter")
    if isinstance(risk, dict) and risk.get("available"):
        action_text = str(risk.get("action_text") or "YES не усиливать").strip()
        bucket = _to_float(risk.get("bucket_c") or target_strike)
        bucket_text = f" {_fmt_bucket_label(bucket)}" if bucket is not None else ""
        parts.append(f"{action_text}{bucket_text}")

    if snapshot.get("anti_upper_neighbor_guard_active"):
        parts.append("верхний сосед заблокирован")

    if not parts:
        parts.append("жёстких флагов нет")
    return _truncate_card_line("• Риски: " + "; ".join(parts[:3]), 180)


def _battle_summary_lines(
    snapshot: Dict[str, Any],
    *,
    target_strike: Any,
    market_implied: str,
    bot_true_prob: str,
    display_edge: str,
) -> List[str]:
    pick = _weather_core_pick(snapshot)
    current = _first_present(snapshot, "temperature_c", "live_temp", "current_temp_c")
    day_max = _first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c")
    base = _first_present(snapshot, "projected_tmax", "forecast_max_c", "predicted_max")
    leader_bucket = _to_float(snapshot.get("market_leader_bucket"))
    leader_probability = _to_float(snapshot.get("market_leader_probability"))
    leader_text = (
        f"; лидер {_fmt_bucket_label_bold(leader_bucket)} {_fmt_card_prob(leader_probability)}"
        if leader_bucket is not None and leader_probability is not None
        else ""
    )
    return [
        "⚡ БЫСТРЫЙ ВЫВОД",
        f"• Погода: бакет {_fmt_bucket_label_bold(pick)}; сейчас {_fmt_card_temp_bold(current)}, max {_fmt_card_temp_bold(day_max)}, база ~{_fmt_card_temp_bold(base)}",
        f"• Рынок: цель {_fmt_bucket_label_bold(target_strike)} = {_as_text(market_implied)}{leader_text}; наша оценка {_as_text(bot_true_prob)}",
        f"• Действие: {_as_text(_battle_decision_text(snapshot, display_edge))}",
        _money_side_line(snapshot, display_edge),
        "",
    ]
