"""Consolidated forecast safety, early-warning, and temperature anomaly checks."""

from __future__ import annotations

import statistics
from typing import Dict, Optional


# ---------------------------------------------------------------------------
# Forecast safety audit
# ---------------------------------------------------------------------------


def _as_float(value):
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _add_issue(issues, priority: int, message: str, cap: Optional[int] = None):
    issues.append({"priority": int(priority), "message": message, "confidence_cap": cap})


def audit_forecast_safety(
    *,
    icao: str,
    current_temp: Optional[float],
    day_max: Optional[float],
    forecast: Optional[float],
    model_ref: Optional[float],
    model_range=None,
    hours_to_peak: Optional[float],
    past_peak: bool,
    confidence: Optional[float],
    factors: Optional[dict] = None,
    metar_age_min: Optional[float] = None,
    context_forecast: Optional[float] = None,
    day_max_local_hour: Optional[float] = None,
    day_max_time_unknown: bool = False,
) -> dict:
    """Final sanity-check layer for money-sensitive weather decisions."""
    factors = factors or {}
    issues = []

    current_temp = _as_float(current_temp)
    day_max = _as_float(day_max)
    forecast = _as_float(forecast)
    model_ref = _as_float(model_ref)
    hours_to_peak = _as_float(hours_to_peak)
    confidence = 50.0 if confidence is None else float(confidence)
    metar_age_min = _as_float(metar_age_min)
    context_forecast = _as_float(context_forecast)
    day_max_local_hour = _as_float(day_max_local_hour)

    adjusted = forecast
    observed_values = [v for v in (current_temp, day_max) if v is not None]
    observed_floor = max(observed_values) if observed_values else None

    if forecast is None:
        _add_issue(issues, 3, "финальный прогноз отсутствует", 35)
        adjusted = observed_floor
    elif observed_floor is not None and forecast < observed_floor - 0.05:
        _add_issue(
            issues,
            3,
            f"прогноз ниже уже увиденного аэропортом MAX ({forecast:.1f} < {observed_floor:.1f})",
            45,
        )
        adjusted = observed_floor

    if current_temp is not None and day_max is not None and current_temp > day_max + 0.3:
        _add_issue(
            issues,
            2,
            f"текущая T выше сохранённого day_max на {current_temp - day_max:.1f}°C",
            60,
        )
        adjusted = max(adjusted if adjusted is not None else current_temp, current_temp)

    temp_trend_rate = _as_float(factors.get("temp_trend_rate") or factors.get("growth_trend_rate"))
    if (
        not past_peak
        and current_temp is not None
        and day_max is not None
        and adjusted is not None
        and day_max_local_hour is not None
        and day_max_local_hour < 8.0
        and current_temp <= day_max - 1.0
        and adjusted > day_max + 0.4
    ):
        if hours_to_peak is not None and hours_to_peak > 3.0:
            _add_issue(
                issues,
                1,
                (
                    f"ночной MAX был около {day_max_local_hour:.0f}:00; "
                    "до дневного пика ещё далеко, поэтому не считаем его потолком дня"
                ),
                72,
            )
        else:
            _add_issue(
                issues,
                2,
                (
                    f"суточный MAX был ночью около {day_max_local_hour:.0f}:00; "
                    "для нового дневного пробоя нужен свежий рост"
                ),
                60,
            )
            adjusted = min(adjusted, day_max)

    if (
        day_max_time_unknown
        and not past_peak
        and current_temp is not None
        and day_max is not None
        and adjusted is not None
        and current_temp <= day_max - 0.5
        and adjusted > day_max + 0.6
    ):
        _add_issue(
            issues,
            2,
            "время сохранённого MAX неизвестно, нельзя уверенно отличить ночной пик от дневного",
            62,
        )
        adjusted = min(adjusted, day_max + 0.5)

    if (
        not past_peak
        and current_temp is not None
        and day_max is not None
        and adjusted is not None
        and current_temp <= day_max - 1.5
        and adjusted > day_max + 0.6
    ):
        strong_rebound = temp_trend_rate is not None and temp_trend_rate >= 0.6
        clear_rebound = bool(factors.get("clear_morning_label")) and current_temp >= day_max - 2.0
        early_day_rebuild = (
            day_max_local_hour is not None
            and day_max_local_hour < 8.0
            and hours_to_peak is not None
            and hours_to_peak > 3.0
        )
        if early_day_rebuild:
            _add_issue(
                issues,
                1,
                (
                    f"аэропорт ниже ночного MAX на {day_max - current_temp:.1f}°C, "
                    "но до дневного пика ещё достаточно времени"
                ),
                72,
            )
        elif not (strong_rebound or clear_rebound):
            _add_issue(
                issues,
                2,
                (
                    f"аэропорт откатился от дневного MAX на {day_max - current_temp:.1f}°C; "
                    "добор сверху требует нового подтверждения"
                ),
                62,
            )
            adjusted = min(adjusted, day_max + 0.5)

    if metar_age_min is not None:
        if metar_age_min >= 45:
            _add_issue(issues, 2, f"METAR старый: {int(metar_age_min)} мин, прогноз нельзя считать свежим", 50)
        elif metar_age_min >= 30:
            _add_issue(issues, 1, f"METAR начинает стареть: {int(metar_age_min)} мин", 68)

    if context_forecast is not None and adjusted is not None and abs(context_forecast - adjusted) >= 1.0:
        _add_issue(
            issues,
            2,
            f"разные части бота дают разные MAX ({adjusted:.1f} vs {context_forecast:.1f})",
            55,
        )

    effective_forecast = adjusted if adjusted is not None else forecast
    if (
        not past_peak
        and hours_to_peak is not None
        and hours_to_peak >= 2.0
        and observed_floor is not None
        and (current_temp is None or current_temp >= observed_floor - 0.8)
        and model_ref is not None
        and observed_floor >= model_ref - 0.8
        and effective_forecast is not None
        and effective_forecast <= observed_floor + 1.0
    ):
        min_candidate = observed_floor + min(3.0, max(1.5, hours_to_peak * 0.65))
        _add_issue(
            issues,
            3,
            "аэропорт уже у модельного потолка задолго до пика, низкий MAX опасен",
            55,
        )
        adjusted = max(effective_forecast, min_candidate)

    clear_explain = bool(factors.get("clear_morning_label"))
    growth_explain = bool(factors.get("growth_label")) and abs(float(factors.get("growth_bias") or 0.0)) >= 0.2
    wind_explain = abs(float(factors.get("wind_bonus") or 0.0)) >= 0.5
    explained_upside = clear_explain or growth_explain or wind_explain
    effective_forecast = adjusted if adjusted is not None else forecast

    if model_ref is not None and effective_forecast is not None:
        upside_vs_model = effective_forecast - model_ref
        if upside_vs_model >= 4.0 and not explained_upside:
            _add_issue(
                issues,
                3,
                f"прогноз выше модели на {upside_vs_model:.1f}°C без сильного объяснения",
                55,
            )
            adjusted = min(effective_forecast, model_ref + 3.5)
        elif upside_vs_model >= 4.8 and clear_explain:
            _add_issue(
                issues,
                1,
                f"очень высокий верхний сценарий: +{upside_vs_model:.1f}°C к модели",
                70,
            )

    effective_forecast = adjusted if adjusted is not None else forecast
    if past_peak and observed_floor is not None and effective_forecast is not None and effective_forecast > observed_floor + 0.8:
        _add_issue(issues, 3, "пик уже прошёл, но прогноз выше фактического MAX", 50)
        adjusted = observed_floor

    if model_range and len(model_range) >= 2 and None not in model_range:
        spread = float(model_range[1]) - float(model_range[0])
        if spread >= 3.0:
            _add_issue(issues, 1, f"модели расходятся на {spread:.1f}°C", 72)

    cap_values = [issue["confidence_cap"] for issue in issues if issue.get("confidence_cap") is not None]
    adjusted_confidence = confidence
    if cap_values:
        adjusted_confidence = min(confidence, min(cap_values))

    max_priority = max((issue["priority"] for issue in issues), default=0)
    if max_priority >= 3:
        status = "danger"
        title = "красный флаг"
    elif max_priority >= 2:
        status = "watch"
        title = "есть риск"
    elif max_priority >= 1:
        status = "caution"
        title = "нужна осторожность"
    else:
        status = "ok"
        title = "OK"

    return {
        "status": status,
        "title": title,
        "issues": issues,
        "adjusted_forecast": None if adjusted is None else round(float(adjusted), 1),
        "confidence": int(round(adjusted_confidence)),
        "confidence_was_capped": int(round(adjusted_confidence)) < int(round(confidence)),
        "max_priority": max_priority,
    }


def format_safety_lines(audit: dict, detailed: bool = False) -> list:
    if not audit:
        return []
    status = audit.get("status")
    if status == "ok":
        return ["🛡 Проверка прогноза: OK, грубых противоречий не найдено."] if detailed else []

    prefix = {
        "danger": "🔴",
        "watch": "🟠",
        "caution": "🟡",
    }.get(status, "🛡")
    issues = audit.get("issues") or []
    limit = 3 if detailed else 2
    lines = [f"{prefix} Проверка прогноза: {audit.get('title', 'есть риск')}"]
    for issue in issues[:limit]:
        lines.append(f"• {issue.get('message')}")
    if audit.get("confidence_was_capped"):
        lines.append(f"• уверенность ограничена до {audit.get('confidence')}%")
    return lines


# ---------------------------------------------------------------------------
# Early warning
# ---------------------------------------------------------------------------


def compute_early_warning(
    *,
    hours_to_peak: Optional[float],
    past_peak: bool,
    factors: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    airport_live_info: Optional[Dict] = None,
    upstream_info: Optional[Dict] = None,
) -> Dict[str, object]:
    factors = factors or {}
    nowcast_info = nowcast_info or {}
    consensus_info = consensus_info or {}
    airport_live_info = airport_live_info or {}
    upstream_info = upstream_info or {}

    hours_to_peak = None if hours_to_peak is None else max(0.0, float(hours_to_peak))
    trend_rate = factors.get("growth_trend_rate")
    growth_bias = float(factors.get("growth_bias") or 0.0)
    nowcast_status = str(nowcast_info.get("status") or "low")
    nowcast_signal = str(nowcast_info.get("signal") or "")
    consensus_status = str(consensus_info.get("status") or "")
    airport_quality = float(airport_live_info.get("quality_score") or 0.5)
    upstream_status = str(upstream_info.get("status") or "")
    upstream_signal = str(upstream_info.get("signal") or "")
    peak_locked = bool(factors.get("peak_locked"))

    status = "stable"
    title = "сценарий стабилен"
    summary = "пока нет сильных сигналов, что airport-сценарий меняется раньше ожиданий"
    lead_minutes = 30
    score = 0.55

    if past_peak or peak_locked:
        status = "closed"
        title = "день почти закрыт"
        summary = "новый сильный добор уже маловероятен, теперь важнее не ждать лишний рост"
        score = 0.9
    elif nowcast_signal in {"reversal", "convective_break", "wind_shift_break", "marine_turn"} or nowcast_status == "high":
        status = "break_risk"
        title = "ранний риск поломки"
        if nowcast_signal == "marine_turn":
            summary = "есть ранние признаки, что охлаждающий поток уже ломает airport-сценарий"
        elif nowcast_signal == "wind_shift_break":
            summary = "ветер на станции уже разворачивается, и прогрев может сломаться раньше, чем это видно рынку"
        elif nowcast_signal == "reversal":
            summary = "температура на аэропорту уже разворачивается вниз, сценарий начинает ломаться"
        elif nowcast_signal == "convective_break":
            summary = "облачность или осадки уже мешают сценарию, поздний добор под угрозой"
        else:
            summary = "краткосрочные airport-сигналы говорят, что сценарий может быстро уйти в другую сторону"
        lead_minutes = 20
        score = 0.85
    elif upstream_status == "risk" or upstream_signal in {"cooler_upstream", "weather_upstream"}:
        status = "upstream_risk"
        title = "риск подходит к аэропорту"
        if upstream_signal == "cooler_upstream":
            summary = "наветренные METAR-станции уже холоднее, поэтому добор на аэропорту может ослабнуть заранее"
        elif upstream_signal == "weather_upstream":
            summary = "в наветренном секторе уже есть облачность или осадки, сценарий может испортиться до следующего airport print"
        else:
            summary = "upstream METAR показывает риск, который ещё не полностью проявился на аэропорту"
        lead_minutes = int(upstream_info.get("lead_minutes") or 35)
        score = 0.8
    elif upstream_status == "supportive" and trend_rate is not None and trend_rate >= 0.2 and nowcast_status == "low":
        status = "strengthening"
        title = "сценарий усиливается"
        summary = "наветренный сектор поддерживает дальнейший прогрев аэропорта"
        lead_minutes = int(upstream_info.get("lead_minutes") or 45)
        score = 0.76
    elif consensus_status in {"local_hotspot", "local_cool_bias", "mixed"} and airport_quality < 0.7:
        status = "fragile"
        title = "сигнал хрупкий"
        summary = "аэропортовая станция сейчас живёт не так, как окружение, поэтому сценарий стоит перепроверять раньше рынка"
        lead_minutes = 40
        score = 0.72
    elif trend_rate is not None and growth_bias >= 0.3 and nowcast_status == "low" and airport_quality >= 0.8:
        status = "strengthening"
        title = "сценарий усиливается"
        summary = "airport-прогрев идёт лучше базового ожидания, и рынок может недооценивать ещё живой добор"
        lead_minutes = 45
        score = 0.78
    elif trend_rate is not None and trend_rate <= 0.1 and hours_to_peak is not None and hours_to_peak <= 2.0:
        status = "stalling"
        title = "прогрев затухает"
        summary = "до пика ещё есть время, но airport-рост уже тухнет и апсайд становится уже, чем кажется"
        lead_minutes = 35
        score = 0.7

    if status == "stable" and hours_to_peak is not None and hours_to_peak <= 1.0:
        summary = "до пика уже недалеко, поэтому теперь любой новый airport update особенно важен"
        lead_minutes = 15
        score = 0.62

    return {
        "status": status,
        "title": title,
        "summary": summary,
        "lead_minutes": lead_minutes,
        "score": round(score, 2),
    }


# ---------------------------------------------------------------------------
# Temperature anomalies
# ---------------------------------------------------------------------------


def _median_of_half(values):
    if not values:
        return None
    mid = len(values) // 2
    if len(values) % 2 == 0:
        return statistics.median(values[:mid]), statistics.median(values[mid:])
    return statistics.median(values[:mid]), statistics.median(values[mid + 1 :])


def _robust_sigma(iqr: float, std: Optional[float]) -> Optional[float]:
    if iqr and iqr > 0:
        return iqr / 1.349
    if std not in (None, 0):
        return float(std)
    return None


def compute_temperature_anomaly(predicted_max, hist_stats: Optional[Dict]) -> Optional[Dict]:
    if predicted_max is None or not hist_stats:
        return None

    mean = hist_stats.get("mean")
    maxes = hist_stats.get("maxes") or []
    std = hist_stats.get("std")
    if mean is None or not maxes:
        return None

    predicted_max = float(predicted_max)
    mean = float(mean)
    anomaly = predicted_max - mean
    sorted_maxes = sorted(float(value) for value in maxes if value is not None)
    median = statistics.median(sorted_maxes)
    q25, q75 = _median_of_half(sorted_maxes)
    iqr = round(float(q75) - float(q25), 2) if q25 is not None and q75 is not None else None
    robust_sigma = _robust_sigma(iqr, std)

    percentile = 100.0 * sum(1 for value in sorted_maxes if value <= predicted_max) / len(sorted_maxes)
    percentile = int(round(percentile))

    z_score = None
    if std not in (None, 0):
        try:
            z_score = round(anomaly / float(std), 2)
        except ZeroDivisionError:
            z_score = None

    robust_z = None
    if robust_sigma not in (None, 0):
        try:
            robust_z = round(anomaly / float(robust_sigma), 2)
        except ZeroDivisionError:
            robust_z = None

    if anomaly >= 4.0:
        category = "much_warmer"
    elif anomaly >= 2.0:
        category = "warmer"
    elif anomaly >= 0.8:
        category = "slightly_warmer"
    elif anomaly <= -4.0:
        category = "much_colder"
    elif anomaly <= -2.0:
        category = "colder"
    elif anomaly <= -0.8:
        category = "slightly_colder"
    else:
        category = "near_normal"

    if percentile >= 90:
        rarity = "very_warm"
    elif percentile >= 75:
        rarity = "warm"
    elif percentile <= 10:
        rarity = "very_cold"
    elif percentile <= 25:
        rarity = "cold"
    else:
        rarity = "normal"

    if robust_z is not None and abs(robust_z) >= 2.5:
        intensity = "extreme"
    elif robust_z is not None and abs(robust_z) >= 1.5:
        intensity = "strong"
    elif robust_z is not None and abs(robust_z) >= 0.8:
        intensity = "moderate"
    else:
        intensity = "light"

    if iqr is None:
        station_climate = "unknown"
    elif iqr <= 1.5:
        station_climate = "tight"
    elif iqr <= 3.0:
        station_climate = "moderate"
    else:
        station_climate = "wide"

    return {
        "mean": round(mean, 1),
        "median": round(float(median), 1),
        "q25": round(float(q25), 1) if q25 is not None else None,
        "q75": round(float(q75), 1) if q75 is not None else None,
        "iqr": round(float(iqr), 2) if iqr is not None else None,
        "anomaly": round(anomaly, 1),
        "percentile": percentile,
        "z_score": z_score,
        "robust_z": robust_z,
        "category": category,
        "rarity": rarity,
        "intensity": intensity,
        "station_climate": station_climate,
        "robust_sigma": round(float(robust_sigma), 2) if robust_sigma is not None else None,
        "sample_size": len(maxes),
    }
