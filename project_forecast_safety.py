from typing import Optional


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
