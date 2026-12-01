"""Consolidated physics signals: weather regimes, satellite heating,
temperature trajectory, and upstream METAR analysis.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


# ---------------------------------------------------------------------------
# Weather regimes
# ---------------------------------------------------------------------------


def compute_weather_regime(
    *,
    icao=None,
    predicted_max,
    current_temp,
    confidence,
    hours_to_peak=None,
    factors: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    boundary_risk_info: Optional[Dict] = None,
) -> Dict[str, object]:
    factors = factors or {}
    consensus_info = consensus_info or {}
    nowcast_info = nowcast_info or {}
    boundary_risk_info = boundary_risk_info or {}
    station = str(icao or "").upper()

    rain_penalty = float(factors.get("rain_penalty") or 0.0)
    sea_breeze_penalty = float(factors.get("sea_breeze_penalty") or 0.0)
    cloud_penalty = float(factors.get("cloud_penalty") or 0.0)
    peak_locked = bool(factors.get("peak_locked"))
    past_peak = bool(factors.get("past_peak"))
    nowcast_status = str(nowcast_info.get("status") or "low")
    consensus_status = str(consensus_info.get("status") or "")
    boundary_status = str(boundary_risk_info.get("status") or "low")

    regime = "stable_heating"
    title = "устойчивый прогрев"
    summary = "день движется по базовому сценарию без сильных помех"
    trading_note = "такие дни проще читать по рынку и по станции"
    score = 0.8
    remaining = None

    if predicted_max is not None and current_temp is not None:
        try:
            remaining = max(0.0, float(predicted_max) - float(current_temp))
        except (TypeError, ValueError):
            remaining = None

    if peak_locked or past_peak:
        regime = "post_peak_lock"
        title = "день после пика"
        summary = "основной пик, похоже, уже сформирован и новый сильный добор маловероятен"
        trading_note = "после пика важнее не ждать лишний рост без нового сигнала"
        score = 0.9
    elif station in {"UUWW", "EPWA", "EFHK"} and boundary_status in {"medium", "high"} and hours_to_peak is not None and hours_to_peak <= 3.0:
        regime = "continental_boundary_day"
        title = "континентальный пограничный день"
        summary = "в таких городах поздний сдвиг на 1-2°C ещё может перевернуть исход рядом с границей"
        trading_note = "для Москвы и похожих станций особенно важен запас по бакету, если день ещё не закрыт"
        score = 0.54
    elif station in {"ZSPD", "ZSQD"} and (
        rain_penalty <= -0.5
        or cloud_penalty <= -0.8
        or nowcast_status in {"medium", "high"}
    ):
        regime = "china_coastal_regime_switch"
        title = "china coast: влажный переходный режим"
        summary = "облачность, влага и смена фона могут быстро сломать прямолинейный сценарий прогрева"
        trading_note = "по Шанхаю особенно важно не брать сигнал без свежего подтверждения nowcast"
        score = 0.56
    elif station in {"LLBG", "EGLC"} and (sea_breeze_penalty <= -0.8 or consensus_status in {"mixed", "local_hotspot", "local_cool_bias"}):
        regime = "coastal_station_trap"
        title = "прибрежная station-ловушка"
        summary = "бриз и локальный station-эффект могут сделать главную станцию заметно коварнее соседей"
        trading_note = "для прибрежных городов nearby важнее обычного, особенно перед пиком"
        score = 0.6
    elif station in {"LEMD", "LTAC"} and remaining is not None and remaining >= 2.0 and sea_breeze_penalty == 0.0 and rain_penalty > -0.5 and cloud_penalty > -0.8:
        regime = "dry_heat_extension"
        title = "сухой дневной добор"
        summary = "сухой континентальный фон оставляет больше пространства для позднего добора температуры"
        trading_note = "в таких городах рост часто умирает позже, чем кажется рынку"
        score = 0.82
    elif rain_penalty <= -1.0:
        regime = "rain_limited"
        title = "осадки режут максимум"
        summary = "осадки и мокрая поверхность ограничивают прогрев сильнее обычного"
        trading_note = "в таких днях рынок часто переоценивает дальнейший рост"
        score = 0.7
    elif sea_breeze_penalty <= -1.0:
        regime = "sea_breeze"
        title = "морской бриз"
        summary = "прибрежный приток прохладного воздуха может быстро затормозить нагрев"
        trading_note = "для прибрежных городов это один из самых коварных режимов"
        score = 0.72
    elif boundary_status == "high" or (boundary_status == "medium" and hours_to_peak is not None and hours_to_peak <= 2.0):
        regime = "boundary_day"
        title = "пограничный день"
        summary = "сценарий сидит рядом с границей бакета, и один апдейт ещё может всё перевернуть"
        trading_note = "здесь особенно важен запас по контракту"
        score = 0.58
    elif consensus_status in ("mixed", "local_hotspot", "local_cool_bias"):
        regime = "local_bias"
        title = "локальный station-эффект"
        summary = "основная станция живёт немного по-своему и хуже отражает общий фон вокруг"
        trading_note = "такие дни лучше читать через nearby и осторожнее переносить на рынок"
        score = 0.6
    elif nowcast_status == "high":
        regime = "fast_change_risk"
        title = "риск резкой смены"
        summary = "краткосрочные сигналы говорят, что сценарий может быстро уйти в другую сторону"
        trading_note = "до ставки лучше дождаться ещё одного подтверждения"
        score = 0.45
    elif cloud_penalty <= -1.0:
        regime = "cloud_limited"
        title = "облачность режет прогрев"
        summary = "облака держат нагрев ниже того, что был бы в ясный день"
        trading_note = "в таких режимах движение к следующему бакету часто идёт медленнее рынка"
        score = 0.68

    if station == "RJTT" and nowcast_status in {"medium", "high"} and hours_to_peak is not None and hours_to_peak <= 3.0:
        regime = "tokyo_transition_day"
        title = "tokyo: переходный день"
        summary = "в Токио сценарий ещё жив, но переходный режим может быстро увести день в другую ветку"
        trading_note = "по Токио лучше ждать подтверждение, если nowcast уже нервный"
        score = min(score, 0.58)

    if confidence is not None and float(confidence) < 70:
        score = min(score, 0.58)
        trading_note = "уверенность уже не высокая, поэтому режим лучше читать осторожно"

    if remaining is not None and remaining <= 0.4 and hours_to_peak is not None and hours_to_peak <= 2.0 and regime == "stable_heating":
        regime = "late_small_upside"
        title = "небольшой остаточный рост"
        summary = "основной сценарий ещё жив, но апсайд до конца дня уже не очень большой"
        trading_note = "в таком режиме рынок реже даёт крупный перевес"
        score = 0.74

    return {
        "regime": regime,
        "title": title,
        "summary": summary,
        "trading_note": trading_note,
        "score": round(score, 2),
    }


# ---------------------------------------------------------------------------
# Satellite radiation / heating
# ---------------------------------------------------------------------------


def get_satellite_radiation_hour(satellite_data, utc_offset, local_hour=None, day=0, now_utc=None):
    if not satellite_data:
        return {}
    try:
        hourly = satellite_data.get("hourly") or {}
        times = hourly.get("time") or []
        now_utc = now_utc or datetime.now(timezone.utc)
        local_now = now_utc + timedelta(hours=utc_offset)
        target_date = (local_now + timedelta(days=day)).strftime("%Y-%m-%d")
        target_hour = int(local_now.hour if local_hour is None else local_hour)

        idx = None
        best_distance = 999
        for i, t in enumerate(times):
            if not str(t).startswith(target_date):
                continue
            try:
                hour = int(str(t)[11:13])
            except Exception:
                continue
            distance = abs(hour - target_hour)
            if distance < best_distance:
                best_distance = distance
                idx = i

        if idx is None:
            return {}

        def _safe(key):
            values = hourly.get(key) or []
            return values[idx] if idx < len(values) else None

        return {
            "time": times[idx],
            "shortwave": _safe("shortwave_radiation"),
            "clear_sky": _safe("shortwave_radiation_clear_sky"),
            "direct": _safe("direct_radiation"),
            "diffuse": _safe("diffuse_radiation"),
            "terrestrial": _safe("terrestrial_radiation"),
        }
    except Exception:
        return {}


def summarize_satellite_heating(snapshot, fallback_radiation=None, min_clear_sky=120):
    shortwave = snapshot.get("shortwave") if snapshot else None
    clear_sky = snapshot.get("clear_sky") if snapshot else None
    direct = snapshot.get("direct") if snapshot else None
    diffuse = snapshot.get("diffuse") if snapshot else None
    source = "satellite" if shortwave is not None else "forecast"

    if shortwave is None:
        shortwave = fallback_radiation

    if shortwave is None:
        return {
            "status": "unknown",
            "source": source,
            "shortwave": None,
            "clear_sky": clear_sky,
            "efficiency": None,
            "line": None,
            "expert_line": None,
        }

    efficiency = None
    if clear_sky is not None and clear_sky >= min_clear_sky:
        efficiency = max(0.0, min(1.3, float(shortwave) / float(clear_sky)))

    if efficiency is not None:
        pct = int(round(efficiency * 100))
        if efficiency >= 0.80:
            status = "strong"
            line = f"☀️ Солнце работает сильно: {pct}% от ясного неба — прогрев подтверждён."
        elif efficiency >= 0.55:
            status = "moderate"
            line = f"🌤 Солнце работает умеренно: {pct}% от ясного неба — прогрев есть, но не идеальный."
        elif efficiency >= 0.30:
            status = "weak"
            line = f"☁️ Солнце просело: {pct}% от ясного неба — облака заметно режут прогрев."
        else:
            status = "blocked"
            line = f"🌥 Солнце почти заблокировано: {pct}% от ясного неба — быстрый добор температуры маловероятен."
    else:
        if shortwave >= 650:
            status = "strong"
            line = f"☀️ Солнечный поток высокий: {float(shortwave):.0f} W/m² — прогрев подтверждён."
        elif shortwave >= 400:
            status = "moderate"
            line = f"🌤 Солнечный поток умеренный: {float(shortwave):.0f} W/m² — прогрев рабочий."
        elif shortwave >= 180:
            status = "weak"
            line = f"☁️ Солнечный поток слабый: {float(shortwave):.0f} W/m² — добор температуры ограничен."
        else:
            status = "blocked"
            line = f"🌥 Солнечный поток очень слабый: {float(shortwave):.0f} W/m² — сильный прогрев маловероятен."

    expert_line = line
    if direct is not None and diffuse is not None and (direct + diffuse) > 0:
        diffuse_share = float(diffuse) / float(direct + diffuse)
        if diffuse_share >= 0.65 and status in ("weak", "blocked", "moderate"):
            expert_line = f"{line} Много рассеянного света — признак облаков/дымки над районом аэропорта."

    return {
        "status": status,
        "source": source,
        "shortwave": shortwave,
        "clear_sky": clear_sky,
        "efficiency": efficiency,
        "line": line,
        "expert_line": expert_line,
    }


# ---------------------------------------------------------------------------
# Temperature trajectory
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Upstream METAR analysis
# ---------------------------------------------------------------------------


def _to_float(value) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def angular_distance_deg(a: float, b: float) -> float:
    raw = abs((float(a) % 360.0) - (float(b) % 360.0))
    return min(raw, 360.0 - raw)


def estimate_arrival_minutes(dist_km: float, wind_kt: Optional[float]) -> Optional[int]:
    wind_kt = _to_float(wind_kt)
    if wind_kt is None or wind_kt < 3:
        return None
    speed_kmh = wind_kt * 1.852
    return int(round((float(dist_km) / speed_kmh) * 60))


def _has_bad_weather(row: Dict) -> bool:
    weather = " ".join(str(row.get(key) or "") for key in ("raw", "name", "weather", "wx", "phenomena"))
    weather = weather.upper()
    return any(token in weather for token in (" RA", "-RA", "+RA", "SHRA", "TS", "FG", "BR", "OVC", "BKN"))


def analyze_upstream_metar(
    *,
    airport_lat: float,
    airport_lon: float,
    airport_temp: Optional[float],
    wind_dir,
    wind_kt: Optional[float],
    nearby: Optional[List[Dict]],
    sector_degrees: float = 75.0,
    max_distance_km: float = 120.0,
) -> Dict[str, object]:
    try:
        wind_from = None if wind_dir in (None, "", "VRB") else float(wind_dir) % 360.0
    except (TypeError, ValueError):
        wind_from = None

    if wind_from is None:
        return {
            "status": "unknown",
            "signal": "no_wind_vector",
            "summary": "направление ветра переменное или недоступно, upstream-зону определить нельзя",
            "upstream_count": 0,
            "lead_minutes": None,
            "score": 0.0,
            "lines": ["🔭 Что идёт к аэропорту: направление ветра неясно, upstream-сигнал недоступен."],
        }

    airport_temp = _to_float(airport_temp)
    upstream_rows = []
    for row in nearby or []:
        lat = _to_float(row.get("lat"))
        lon = _to_float(row.get("lon"))
        temp = _to_float(row.get("temp"))
        dist_km = _to_float(row.get("dist_km"))
        if lat is None or lon is None or temp is None or dist_km is None:
            continue
        if dist_km > max_distance_km:
            continue

        bearing = bearing_deg(airport_lat, airport_lon, lat, lon)
        angle = angular_distance_deg(bearing, wind_from)
        if angle > sector_degrees:
            continue

        upstream_rows.append({
            **row,
            "temp": temp,
            "dist_km": dist_km,
            "bearing": bearing,
            "angle": angle,
            "arrival_min": estimate_arrival_minutes(dist_km, wind_kt),
        })

    if not upstream_rows:
        return {
            "status": "insufficient_data",
            "signal": "no_upstream_stations",
            "summary": "в наветренном секторе нет свежих METAR-станций",
            "upstream_count": 0,
            "lead_minutes": None,
            "score": 0.35,
            "lines": ["🔭 Что идёт к аэропорту: в наветренном секторе мало METAR-данных."],
        }

    upstream_rows = sorted(upstream_rows, key=lambda item: (item["arrival_min"] is None, item["arrival_min"] or 999, item["dist_km"]))
    temps = [row["temp"] for row in upstream_rows]
    avg_temp = sum(temps) / len(temps)
    min_arrival = next((row["arrival_min"] for row in upstream_rows if row["arrival_min"] is not None), None)
    temp_delta = None if airport_temp is None else avg_temp - airport_temp
    bad_weather_count = sum(1 for row in upstream_rows if _has_bad_weather(row))

    status = "clear"
    signal = "clean_upstream"
    summary = "upstream по METAR выглядит чистым, явной поломки к аэропорту не идёт"
    score = 0.2

    if bad_weather_count >= 2:
        status = "risk"
        signal = "weather_upstream"
        summary = "в наветренном секторе уже есть облачность/осадки, сценарий прогрева может ослабнуть"
        score = 0.75
    elif temp_delta is not None and temp_delta <= -1.2:
        status = "risk"
        signal = "cooler_upstream"
        summary = f"наветренные METAR-станции холоднее аэропорта на {abs(temp_delta):.1f}°C, добор может ослабнуть"
        score = 0.7
    elif temp_delta is not None and temp_delta >= 1.2:
        status = "supportive"
        signal = "warmer_upstream"
        summary = f"наветренный сектор теплее аэропорта на {temp_delta:.1f}°C, добор ещё может быть жив"
        score = 0.65
    elif bad_weather_count == 1:
        status = "watch"
        signal = "some_weather_upstream"
        summary = "одна наветренная станция уже показывает ухудшение, нужен следующий апдейт"
        score = 0.55

    lead_text = ""
    if min_arrival is not None:
        lead_text = f" Потенциальный подход: ~{min_arrival} мин."

    if status == "clear":
        line = f"🔭 Что идёт к аэропорту: upstream чистый, явной поломки не видно.{lead_text}"
    else:
        line = f"🔭 Что идёт к аэропорту: {summary}.{lead_text}"

    return {
        "status": status,
        "signal": signal,
        "summary": summary,
        "upstream_count": len(upstream_rows),
        "avg_temp": round(avg_temp, 1),
        "temp_delta": round(temp_delta, 1) if temp_delta is not None else None,
        "lead_minutes": min_arrival,
        "score": round(score, 2),
        "rows": upstream_rows[:5],
        "lines": [line],
    }
