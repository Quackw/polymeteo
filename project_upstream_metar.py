import math
from typing import Dict, List, Optional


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
