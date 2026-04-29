from typing import Dict, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


def build_temperature_trajectory(
    current_temp: Optional[float],
    predicted_max: Optional[float],
    day_max: Optional[float],
    hours_to_peak: Optional[float],
    past_peak: bool,
    temp_history: Optional[List],
    satellite_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
) -> Dict:
    if current_temp is None or predicted_max is None:
        return {
            "status": "unknown",
            "line": "📈 Траектория: пока мало данных, чтобы оценить путь к дневному максимуму.",
            "detail_line": None,
            "risk": "unknown",
        }

    current_temp = float(current_temp)
    predicted_max = float(predicted_max)
    observed_max = float(day_max) if day_max is not None else current_temp
    trend_rate = compute_recent_temp_trend(temp_history or [], window_points=12)
    remaining_gain = max(0.0, predicted_max - observed_max)
    hours_to_peak = 0.0 if past_peak else (None if hours_to_peak is None else max(0.0, float(hours_to_peak)))

    sat_status = (satellite_info or {}).get("status")
    nowcast_status = (nowcast_info or {}).get("status")

    if past_peak or hours_to_peak == 0:
        if observed_max >= predicted_max - 0.3:
            line = f"📈 Траектория: пик уже был, аэропорт дошёл до ожидаемого MAX ({observed_max:.1f}/{predicted_max:.1f}°C)."
            status = "closed_on_track"
            risk = "low"
        else:
            line = f"📈 Траектория: пик уже был, но факт ниже прогноза ({observed_max:.1f}/{predicted_max:.1f}°C) — сценарий недобрал."
            status = "missed_low"
            risk = "high"
        return {
            "status": status,
            "line": line,
            "detail_line": None,
            "risk": risk,
            "trend_rate": trend_rate,
            "required_rate": 0.0,
        }

    if remaining_gain <= 0.3:
        return {
            "status": "already_near_target",
            "line": f"📈 Траектория: аэропорт уже почти у нашего MAX ({observed_max:.1f}/{predicted_max:.1f}°C), крупный добор не нужен.",
            "detail_line": None,
            "risk": "low",
            "trend_rate": trend_rate,
            "required_rate": 0.0,
        }

    if hours_to_peak is None:
        trend_txt = "мало истории" if trend_rate is None else f"текущий темп {trend_rate:+.1f}°C/ч"
        return {
            "status": "hours_to_peak_unknown",
            "line": f"📈 Траектория: до {predicted_max:.1f}°C ещё есть ход, но время до пика сейчас не подтверждено.",
            "detail_line": f"📐 Нужно добрать +{remaining_gain:.1f}°C, но окно до пика пока неясно ({trend_txt}).",
            "risk": "medium",
            "trend_rate": trend_rate,
            "required_rate": None,
        }

    required_rate = remaining_gain / max(hours_to_peak, 0.25)
    trend_txt = "мало истории" if trend_rate is None else f"текущий темп {trend_rate:+.1f}°C/ч"
    detail_line = (
        f"📐 Нужно добрать +{remaining_gain:.1f}°C за ~{hours_to_peak:.1f}ч "
        f"(нужно ~{required_rate:.1f}°C/ч, {trend_txt})."
    )

    if required_rate >= 1.4 and (trend_rate is None or trend_rate < required_rate - 0.6):
        status = "behind"
        risk = "high"
        line = f"📈 Траектория: аэропорт отстаёт от пути к {predicted_max:.1f}°C — нужен резкий прогрев."
    elif trend_rate is not None and trend_rate >= required_rate - 0.2:
        status = "on_track"
        risk = "low"
        line = f"📈 Траектория: аэропорт идёт по плану к {predicted_max:.1f}°C."
    else:
        status = "fragile"
        risk = "medium"
        line = f"📈 Траектория: путь к {predicted_max:.1f}°C пока хрупкий, нужен ещё один airport update."

    if status in ("behind", "fragile") and sat_status in ("weak", "blocked"):
        line += " Спутник тоже не подтверждает сильный прогрев."
        risk = "high"
    elif status in ("on_track", "fragile") and sat_status == "strong":
        line += " Спутник поддерживает прогрев."
        if risk == "medium":
            risk = "low"
    elif nowcast_status == "high":
        line += " Nowcast показывает риск резкой смены сценария."
        risk = "high"

    return {
        "status": status,
        "line": line,
        "detail_line": detail_line,
        "risk": risk,
        "trend_rate": trend_rate,
        "required_rate": required_rate,
    }
