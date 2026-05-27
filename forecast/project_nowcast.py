from typing import Dict, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


def _has_reason(reasons: List[str], pattern: str) -> bool:
    pattern = str(pattern or "").lower()
    return any(pattern in str(item).lower() for item in reasons)


def _slice_recent_temp_history(temp_history, window: int = 8):
    if not temp_history:
        return []
    recent = [entry[1] for entry in temp_history[-window:] if len(entry) >= 2 and entry[1] is not None]
    return [float(v) for v in recent if v is not None]


def _temp_acceleration(temp_history) -> Optional[float]:
    recent = _slice_recent_temp_history(temp_history, window=10)
    if len(recent) < 4:
        return None

    split = max(len(recent) // 2, 2)
    older = recent[:split]
    newer = recent[split:]
    if len(newer) < 2:
        return None

    older_trend = float(older[-1]) - float(older[0])
    newer_trend = float(newer[-1]) - float(newer[0])
    return round(newer_trend - older_trend, 2)


def _sky_severity(sky) -> int:
    if not sky:
        return 0

    layers = [str(item) for item in sky]
    if any("OVC" in layer for layer in layers):
        return 3
    if any("BKN" in layer for layer in layers):
        return 2
    if any("SCT" in layer for layer in layers):
        return 1
    return 0


def _wind_shift_delta_deg(prev_dir, curr_dir) -> Optional[int]:
    if prev_dir in (None, "", "VRB") or curr_dir in (None, "", "VRB"):
        return None
    try:
        prev_val = int(float(prev_dir)) % 360
        curr_val = int(float(curr_dir)) % 360
    except (TypeError, ValueError):
        return None

    raw_delta = abs(curr_val - prev_val)
    return min(raw_delta, 360 - raw_delta)


def compute_nowcast_risk(
    fh: Optional[Dict],
    fd: Optional[Dict],
    pressure_history: Optional[List],
    temp_history,
    factors: Optional[Dict] = None,
    external_obs: Optional[Dict] = None,
    station_obs: Optional[Dict] = None,
    wind_history: Optional[List] = None,
) -> Dict[str, object]:
    fh = fh or {}
    fd = fd or {}
    factors = factors or {}
    external_obs = external_obs or {}
    station_obs = station_obs or {}
    wind_history = wind_history or []
    reasons = []
    score = 0

    precip_now = fh.get("precip")
    precip_prob = fd.get("precip_prob") or 0
    cape = fh.get("cape")
    lifted_index = fh.get("lifted_index")
    cloud_low = fh.get("cloud_low")
    cloud_cover = fh.get("cloud_cover")
    shortwave = fh.get("shortwave") or fh.get("radiation")

    if precip_now is not None and precip_now > 0:
        score += 3
        reasons.append("осадки уже начались")
    elif precip_prob >= 60:
        score += 2
        reasons.append("высокий риск осадков до пика")
    elif precip_prob >= 30:
        score += 1
        reasons.append("есть риск осадков")

    if factors.get("ts_penalty", 0) < -1.0 or (cape and cape > 1000 and lifted_index is not None and lifted_index < 0):
        score += 3
        reasons.append("конвекция может быстро сломать прогрев")
    elif cape and cape > 500:
        score += 1
        reasons.append("атмосфера нестабильна")

    if cloud_low is not None and cloud_low >= 70:
        score += 2
        reasons.append("низкая облачность режет инсоляцию")
    elif cloud_cover is not None and cloud_cover >= 85 and shortwave is not None and shortwave < 350:
        score += 2
        reasons.append("плотная облачность держит слабую радиацию")

    if abs(factors.get("sea_breeze_penalty", 0.0)) >= 1.0:
        score += 1
        reasons.append("морской бриз может быстро охладить станцию")

    obs_sky = station_obs.get("sky") or []
    obs_phenomena = [str(item or "") for item in (station_obs.get("phenomena") or [])]
    observed_cloud = _sky_severity(obs_sky)
    if observed_cloud >= 3:
        score += 2
        reasons.append("airport METAR показывает сплошную облачность")
    elif observed_cloud >= 2:
        score += 1
        reasons.append("airport METAR показывает плотную облачность")

    if any(code in ("FG", "BR", "HZ", "FU") for code in obs_phenomena):
        score += 1
        reasons.append("airport METAR показывает ухудшение прозрачности воздуха")

    trend = compute_recent_temp_trend(temp_history)
    acceleration = _temp_acceleration(temp_history)
    if trend is not None and trend <= -0.5:
        score += 2
        reasons.append("температура уже пошла вниз")
    elif trend is not None and trend <= -0.2:
        score += 1
        reasons.append("температура начала замедляться")
    elif trend is not None and trend >= 0.4 and (cloud_cover is None or cloud_cover <= 30) and precip_prob < 20:
        score = max(0, score - 1)
        reasons.append("прогрев пока уверенно продолжается")

    if acceleration is not None and acceleration <= -0.4:
        score += 1
        reasons.append("охлаждение ускоряется")
    elif acceleration is not None and acceleration >= 0.4 and (cloud_cover is None or cloud_cover <= 35):
        score = max(0, score - 1)
        reasons.append("температурный рост ускоряется")

    if pressure_history and len(pressure_history) >= 2:
        p_change = pressure_history[-1][1] - pressure_history[0][1]
        if p_change <= -1.5:
            score += 1
            reasons.append("давление падает, сценарий менее устойчив")
        elif p_change >= 1.0 and score > 0:
            score -= 1
            reasons.append("давление растёт, сценарий стабилизируется")

    # Внешний nowcast-сигнал (WU/PWS и др.)
    ext_precip_rate = external_obs.get("precip_rate")
    ext_rh = external_obs.get("rh")
    ext_temp = external_obs.get("temp")
    ext_dewpt = external_obs.get("dewpt")
    ext_wspd = external_obs.get("wspd")
    ext_pressure = external_obs.get("pressure")

    if ext_precip_rate is not None:
        try:
            if float(ext_precip_rate) > 0:
                score += 2
                reasons.append("внешний источник фиксирует осадки уже сейчас")
        except (TypeError, ValueError):
            pass

    try:
        if ext_rh is not None and ext_temp is not None and ext_dewpt is not None:
            dew_spread = float(ext_temp) - float(ext_dewpt)
            if float(ext_rh) >= 88 and dew_spread <= 1.5:
                score += 1
                reasons.append("внешний сигнал: влажность близка к насыщению")
    except (TypeError, ValueError):
        pass

    try:
        if ext_wspd is not None and float(ext_wspd) >= 35 and (cloud_cover is not None and cloud_cover >= 70):
            score += 1
            reasons.append("внешний сигнал: сильный ветер при плотной облачности")
    except (TypeError, ValueError):
        pass

    try:
        if ext_pressure is not None and float(ext_pressure) <= 1006:
            # Просто дополнительный маркер нестабильного режима, без дубля с pressure_history.
            score += 1
            reasons.append("внешний сигнал: пониженное давление")
    except (TypeError, ValueError):
        pass

    station_temp = station_obs.get("temp")
    try:
        if station_temp is not None and ext_temp is not None:
            ext_delta = float(ext_temp) - float(station_temp)
            if abs(ext_delta) >= 1.2:
                score += 1
                reasons.append("WU и airport METAR заметно расходятся")
    except (TypeError, ValueError):
        pass

    valid_winds = [item for item in wind_history if len(item) >= 3]
    if len(valid_winds) >= 2:
        prev_dir, prev_kt = valid_winds[-2][1], valid_winds[-2][2]
        curr_dir, curr_kt = valid_winds[-1][1], valid_winds[-1][2]
        shift_deg = _wind_shift_delta_deg(prev_dir, curr_dir)
        try:
            curr_kt_val = float(curr_kt or 0)
        except (TypeError, ValueError):
            curr_kt_val = 0.0
        if shift_deg is not None and shift_deg >= 60 and curr_kt_val >= 10:
            score += 1
            reasons.append("ветер на станции резко сменился")

    signal = "watch"
    if _has_reason(reasons, "морской бриз") and trend is not None and trend <= -0.1:
        signal = "marine_turn"
    elif _has_reason(reasons, "ветер на станции резко сменился") and trend is not None and trend <= 0.0:
        signal = "wind_shift_break"
    elif trend is not None and trend <= -0.4 and acceleration is not None and acceleration <= -0.3:
        signal = "reversal"
    elif (_has_reason(reasons, "осадки") or _has_reason(reasons, "облач")) and trend is not None and trend <= 0.0:
        signal = "convective_break"
    elif (
        trend is not None
        and trend >= 0.4
        and acceleration is not None
        and acceleration >= 0.2
        and (cloud_cover is None or cloud_cover <= 35)
        and precip_prob < 20
    ):
        signal = "stable_heating"

    if score >= 6:
        status = "high"
    elif score >= 3:
        status = "medium"
    else:
        status = "low"

    if signal == "wind_shift_break" and status == "low":
        score = max(score, 3)
        status = "medium"

    if status == "high":
        if signal == "reversal":
            summary = "температура уже разворачивается вниз, сценарий роста ломается"
        elif signal == "marine_turn":
            summary = "морской поток уже начинает ломать прогрев станции"
        elif signal == "wind_shift_break":
            summary = "станция поймала резкий разворот ветра, сценарий прогрева может ломаться"
        elif signal == "convective_break":
            summary = "облака или осадки уже мешают сценарию прогрева"
        else:
            summary = "сценарий может резко измениться в ближайшие часы"
    elif status == "medium":
        if signal == "marine_turn":
            summary = "видны первые признаки морского разворота, нужен дополнительный контроль"
        elif signal == "wind_shift_break":
            summary = "ветер на аэропорту уже меняется, нужен дополнительный контроль"
        elif signal == "convective_break":
            summary = "сценарий уже не такой чистый, облачность или влага могут срезать максимум"
        else:
            summary = "нужны дополнительные подтверждения перед ставкой"
    else:
        if signal == "stable_heating":
            summary = "прогрев пока держится уверенно, явных признаков поломки мало"
        else:
            summary = "прямо сейчас признаков резкой поломки сценария мало"

    return {
        "status": status,
        "signal": signal,
        "score": score,
        "reasons": reasons[:3],
        "summary": summary,
        "temp_trend_rate": trend,
        "temp_acceleration": acceleration,
    }


def score_nowcast_support(
    *,
    nowcast_info: Optional[Dict],
    realized_rain_flag: bool,
    realized_ts_flag: bool,
) -> Dict[str, object]:
    info = nowcast_info or {}
    status = str(info.get("status") or "low")
    signal = str(info.get("signal") or "")
    expected_event = status in {"medium", "high"} or signal in {
        "reversal",
        "marine_turn",
        "wind_shift_break",
        "convective_break",
    }
    realized_event = bool(realized_rain_flag or realized_ts_flag)

    if expected_event and realized_event:
        return {
            "hit_flag": True,
            "false_alarm_flag": False,
            "score": 1.0,
            "state": "verified_hit",
            "reason_code": signal or status or "event_hit",
            "expected_event": expected_event,
            "realized_event": realized_event,
            "status_at_issue": status,
            "signal_at_issue": signal or None,
            "summary": "Nowcast заранее увидел реализовавшийся погодный риск.",
        }
    if expected_event and not realized_event:
        return {
            "hit_flag": False,
            "false_alarm_flag": True,
            "score": 0.0,
            "state": "false_alarm",
            "reason_code": signal or status or "false_alarm",
            "expected_event": expected_event,
            "realized_event": realized_event,
            "status_at_issue": status,
            "signal_at_issue": signal or None,
            "summary": "Nowcast поднял риск, но событие не реализовалось.",
        }
    if not expected_event and realized_event:
        return {
            "hit_flag": False,
            "false_alarm_flag": False,
            "score": 0.0,
            "state": "miss",
            "reason_code": "missed_event",
            "expected_event": expected_event,
            "realized_event": realized_event,
            "status_at_issue": status,
            "signal_at_issue": signal or None,
            "summary": "Nowcast пропустил реализовавшийся погодный риск.",
        }
    return {
        "hit_flag": True,
        "false_alarm_flag": False,
        "score": 0.7,
        "state": "quiet_day_supported",
        "reason_code": signal or status or "quiet_day",
        "expected_event": expected_event,
        "realized_event": realized_event,
        "status_at_issue": status,
        "signal_at_issue": signal or None,
        "summary": "Nowcast не поднимал лишний риск и день прошёл спокойно.",
    }
