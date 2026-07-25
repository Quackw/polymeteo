from typing import Dict, Optional


def is_peak_lock_allowed_by_local_time(
    local_hour: Optional[float],
    sunset_hour: Optional[float],
    *,
    buffer_hours: float = 0.25,
) -> bool:
    if local_hour is None or sunset_hour is None:
        return False
    try:
        return float(local_hour) >= float(sunset_hour) + float(buffer_hours)
    except Exception:
        return False


def compute_time_of_day_phase(
    *,
    local_hour: Optional[float],
    sunrise_hour: Optional[float] = None,
    sunset_hour: Optional[float] = None,
    peak_local_hour: Optional[float] = None,
) -> Dict[str, object]:
    if local_hour is None:
        return {
            "phase": "unknown",
            "title": "фаза суток не определена",
            "summary": "нужно ещё одно локальное обновление времени дня",
        }

    hour = float(local_hour) % 24.0
    sunrise = None if sunrise_hour is None else float(sunrise_hour)
    sunset = None if sunset_hour is None else float(sunset_hour)
    peak_hour = None if peak_local_hour is None else float(peak_local_hour)

    if sunrise is not None and hour < max(0.0, sunrise - 3.0):
        return {
            "phase": "late_night",
            "title": "поздняя ночь",
            "summary": "до дневного прогрева ещё далеко",
        }

    if sunrise is not None and hour < max(0.0, sunrise - 1.0):
        return {
            "phase": "night",
            "title": "ночь",
            "summary": "день ещё не вошёл в фазу прогрева",
        }

    if sunrise is not None and hour < sunrise + 1.0:
        return {
            "phase": "dawn",
            "title": "рассвет",
            "summary": "дневной прогрев только запускается",
        }

    if peak_hour is not None:
        if hour < peak_hour - 2.0:
            return {
                "phase": "morning",
                "title": "утро",
                "summary": "идёт основное окно набора температуры",
            }
        if hour <= peak_hour + 0.75:
            return {
                "phase": "midday",
                "title": "середина дня",
                "summary": "идём в главное окно Tmax",
            }

    if sunset is not None and hour < sunset - 1.0:
        return {
            "phase": "afternoon",
            "title": "день",
            "summary": "день близок к пику или уже начинает его выбирать",
        }

    if sunset is not None and hour < sunset + 2.0:
        return {
            "phase": "evening",
            "title": "вечер",
            "summary": "пик обычно уже рядом или позади",
        }

    if 0.0 <= hour < 4.0:
        return {
            "phase": "late_night",
            "title": "поздняя ночь",
            "summary": "до дневного прогрева ещё далеко",
        }
    if 4.0 <= hour < 5.5:
        return {
            "phase": "night",
            "title": "ночь",
            "summary": "день ещё не вошёл в фазу прогрева",
        }
    if 5.5 <= hour < 7.0:
        return {
            "phase": "dawn",
            "title": "рассвет",
            "summary": "дневной прогрев только запускается",
        }
    if 7.0 <= hour < 11.0:
        return {
            "phase": "morning",
            "title": "утро",
            "summary": "идёт основное окно набора температуры",
        }
    if 11.0 <= hour < 14.0:
        return {
            "phase": "midday",
            "title": "середина дня",
            "summary": "идём в главное окно Tmax",
        }
    if 14.0 <= hour < 18.0:
        return {
            "phase": "afternoon",
            "title": "день",
            "summary": "день близок к пику или уже начинает его выбирать",
        }
    if 18.0 <= hour < 22.0:
        return {
            "phase": "evening",
            "title": "вечер",
            "summary": "пик обычно уже рядом или позади",
        }
    return {
        "phase": "late_night",
        "title": "поздняя ночь",
        "summary": "до дневного прогрева ещё далеко",
    }


def compute_day_state(
    *,
    current_temp: Optional[float],
    predicted_max: Optional[float],
    day_max: Optional[float] = None,
    hours_to_peak: Optional[float] = None,
    past_peak: bool = False,
    local_hour: Optional[float] = None,
    sunrise_hour: Optional[float] = None,
    sunset_hour: Optional[float] = None,
    factors: Optional[Dict] = None,
    trajectory_info: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    time_of_day_phase: Optional[str] = None,
) -> Dict[str, object]:
    factors = factors or {}
    trajectory_info = trajectory_info or {}
    consensus_info = consensus_info or {}
    nowcast_info = nowcast_info or {}

    if current_temp is None or predicted_max is None:
        return {
            "state": "UNKNOWN",
            "title": "день пока не читается",
            "summary": "мало данных, чтобы понять, жив ли ещё прогрев",
            "trading_bias": "wait",
            "confidence": 0.25,
        }

    current_temp = float(current_temp)
    predicted_max = float(predicted_max)
    prior_observed_max = float(day_max) if day_max is not None else None
    fresh_observed_max = bool(
        factors.get("fresh_observed_max")
        or factors.get("new_observed_max")
        or (
            prior_observed_max is not None
            and current_temp > prior_observed_max + 0.05
        )
    )
    observed_max = (
        max(current_temp, prior_observed_max)
        if prior_observed_max is not None
        else current_temp
    )
    remaining_gain = max(0.0, predicted_max - observed_max)
    hours_left = None if hours_to_peak is None else max(0.0, float(hours_to_peak))
    local_hour = None if local_hour is None else float(local_hour)
    sunrise_hour = None if sunrise_hour is None else float(sunrise_hour)
    sunset_hour = None if sunset_hour is None else float(sunset_hour)

    trajectory_status = str(trajectory_info.get("status") or "unknown")
    trajectory_risk = str(trajectory_info.get("risk") or "unknown")
    trend_rate = trajectory_info.get("trend_rate")
    required_rate = trajectory_info.get("required_rate")
    consensus_status = str(consensus_info.get("status") or "")
    nowcast_status = str(nowcast_info.get("status") or "low")

    rain_penalty = float(factors.get("rain_penalty") or 0.0)
    cloud_penalty = float(factors.get("cloud_penalty") or 0.0)
    sea_breeze_penalty = float(factors.get("sea_breeze_penalty") or 0.0)
    wind_bonus = float(factors.get("wind_bonus") or 0.0)
    peak_locked = bool(factors.get("peak_locked"))

    negative_drag = 0
    if rain_penalty <= -0.5:
        negative_drag += 1
    if cloud_penalty <= -0.8:
        negative_drag += 1
    if sea_breeze_penalty <= -0.8:
        negative_drag += 1

    consensus_fragile = consensus_status in {"mixed", "local_hotspot", "local_cool_bias"}
    trend_supportive = (
        trend_rate is not None
        and required_rate is not None
        and float(trend_rate) >= float(required_rate) - 0.15
    )
    trend_weak = (
        trend_rate is not None
        and required_rate is not None
        and float(trend_rate) < float(required_rate) - 0.45
    )
    before_sunrise = (
        local_hour is not None
        and sunrise_hour is not None
        and local_hour < sunrise_hour
    )
    very_early_day = (
        local_hour is not None
        and sunrise_hour is not None
        and local_hour < sunrise_hour + 1.5
    )
    still_dark_or_preheating = before_sunrise or (
        very_early_day
        and not past_peak
        and remaining_gain >= 1.0
    )
    phase = str(
        time_of_day_phase
        or (
            compute_time_of_day_phase(
                local_hour=local_hour,
                sunrise_hour=sunrise_hour,
                sunset_hour=sunset_hour,
            ).get("phase")
            if local_hour is not None
            else "unknown"
        )
        or "unknown"
    )

    peak_lock_time_known = local_hour is not None and sunset_hour is not None
    peak_lock_time_allowed = (
        is_peak_lock_allowed_by_local_time(local_hour, sunset_hour)
        if peak_lock_time_known
        else True
    )
    closeout_signal = bool(
        past_peak
        or peak_locked
        or trajectory_status in {"closed_on_track", "already_near_target", "missed_low"}
        or (remaining_gain <= 0.3 and hours_left is not None and hours_left <= 1.5)
    )
    closeout_contradiction = bool(
        not past_peak
        and (fresh_observed_max or remaining_gain >= 0.7)
    )
    if closeout_contradiction:
        closeout_signal = False
    closeout_mode = bool(closeout_signal and peak_lock_time_allowed)
    if past_peak:
        temperature_phase = "past_peak"
    elif closeout_mode:
        temperature_phase = "closing_day"
    elif hours_left is not None and hours_left <= 1.0:
        temperature_phase = "near_peak"
    elif phase in {"late_night", "night", "dawn", "morning"} or still_dark_or_preheating:
        temperature_phase = "morning_build"
    elif phase in {"midday", "afternoon"}:
        temperature_phase = "afternoon_build"
    else:
        temperature_phase = "before_peak"

    if still_dark_or_preheating and not past_peak:
        return {
            "state": "PRE_SUNRISE",
            "title": "день ещё не начался",
            "summary": "до активного прогрева ещё далеко, и основной дневной ход начнётся после рассвета",
            "trading_bias": "wait",
            "confidence": 0.56,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": "morning_build",
            "closeout_mode": False,
        }

    if closeout_mode:
        return {
            "state": "PEAK_LOCKED",
            "title": "день почти закрыт",
            "summary": "пик уже был или основной максимум почти выбран",
            "trading_bias": "avoid_upper_tail",
            "confidence": 0.88,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": True,
        }

    if nowcast_status == "high" or (
        trajectory_status == "behind"
        and consensus_fragile
        and (negative_drag >= 1 or trajectory_risk == "high")
    ):
        return {
            "state": "UNSTABLE",
            "title": "день нервный",
            "summary": "сценарий легко может сломаться новым апдейтом",
            "trading_bias": "cancel_upper_tail",
            "confidence": 0.82,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": False,
        }

    if (
        trajectory_status == "on_track"
        and remaining_gain >= 0.8
        and hours_left is not None
        and hours_left >= 1.0
        and (trend_supportive or trend_rate is None or required_rate is None)
        and negative_drag == 0
        and nowcast_status == "low"
        and not consensus_fragile
    ):
        return {
            "state": "ACCELERATING",
            "title": "день ещё разгоняется",
            "summary": "темп роста пока позволяет добирать верхние бакеты",
            "trading_bias": "support_upper_tail",
            "confidence": 0.78,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": False,
        }

    if (
        trajectory_status in {"fragile", "behind"}
        or negative_drag >= 1
        or consensus_fragile
        or nowcast_status == "medium"
        or trend_weak
    ):
        if phase == "morning" and local_hour is not None and local_hour < 10.0 and remaining_gain >= 1.0:
            return {
                "state": "BUILDING",
                "title": "день ещё формируется",
                "summary": "утренний прогрев ещё рано закрывать как слабый, ждём следующий дневной апдейт",
                "trading_bias": "wait",
                "confidence": 0.6,
                "remaining_gain": round(remaining_gain, 2),
                "hours_to_peak": hours_left,
                "time_of_day_phase": phase,
                "temperature_phase": temperature_phase,
                "closeout_mode": False,
                "stalling_suppressed": True,
            }
        return {
            "state": "STALLING",
            "title": "день замедляется",
            "summary": "без нового импульса сильный добор сверху уже не выглядит надёжным",
            "trading_bias": "avoid_upper_tail",
            "confidence": 0.72,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": False,
        }

    if hours_left is not None and hours_left >= 3.5 and remaining_gain >= 1.5 and wind_bonus >= 0.0:
        return {
            "state": "BUILDING",
            "title": "день ещё формируется",
            "summary": "потенциал роста есть, но уверенный вывод лучше делать после ещё одного дневного обновления",
            "trading_bias": "wait",
            "confidence": 0.62,
            "remaining_gain": round(remaining_gain, 2),
            "hours_to_peak": hours_left,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": False,
        }

    return {
        "state": "NEUTRAL",
        "title": "день нейтральный",
        "summary": "явного ускорения или полного выдоха пока не видно",
        "trading_bias": "wait",
        "confidence": 0.58,
        "remaining_gain": round(remaining_gain, 2),
        "hours_to_peak": hours_left,
        "time_of_day_phase": phase,
        "temperature_phase": temperature_phase,
        "closeout_mode": False,
    }
