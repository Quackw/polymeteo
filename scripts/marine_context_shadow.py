#!/usr/bin/env python3
"""Worldwide SST/tide context and conservative sea-breeze diagnostics."""

from __future__ import annotations

import argparse
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:
    from scripts.weather_event_shadow import load_stations
except ModuleNotFoundError:  # pragma: no cover - flat server deployment
    from weather_event_shadow import load_stations


SCHEMA = "marine_context_shadow_v1"
API_URL = "https://marine-api.open-meteo.com/v1/marine"
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2.0) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    )
    return radius * 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = (
        math.cos(p1) * math.sin(p2)
        - math.sin(p1) * math.cos(p2) * math.cos(dl)
    )
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def angular_difference(first: float, second: float) -> float:
    return abs((first - second + 180.0) % 360.0 - 180.0)


def fetch_marine(
    stations: dict[str, dict[str, Any]],
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, dict[str, Any]]:
    keys = list(stations)
    query = urllib.parse.urlencode({
        "latitude": ",".join(str(stations[key]["lat"]) for key in keys),
        "longitude": ",".join(str(stations[key]["lon"]) for key in keys),
        "current": (
            "sea_surface_temperature,sea_level_height_msl,"
            "ocean_current_velocity,ocean_current_direction"
        ),
        "cell_selection": "sea",
        "timezone": "UTC",
    })
    request = urllib.request.Request(
        f"{API_URL}?{query}",
        headers={"User-Agent": "polymeteo-marine-shadow/1.0"},
    )
    with opener(request, timeout=timeout) as response:
        payload = json.load(response)
    rows = payload if isinstance(payload, list) else [payload]
    if len(rows) != len(keys):
        raise ValueError("marine batch response count mismatch")
    return dict(zip(keys, rows))


def build_row(
    icao: str,
    station: dict[str, Any],
    marine: dict[str, Any],
    weather_event: dict[str, Any],
    *,
    generated_at_utc: str,
    coastal_distance_km: float,
) -> dict[str, Any]:
    current = marine.get("current") or {}
    sea_lat = number(marine.get("latitude"))
    sea_lon = number(marine.get("longitude"))
    station_lat = float(station["lat"])
    station_lon = float(station["lon"])
    sst = number(current.get("sea_surface_temperature"))
    distance = (
        haversine_km(station_lat, station_lon, sea_lat, sea_lon)
        if sea_lat is not None and sea_lon is not None
        else None
    )
    sea_direction = (
        bearing_deg(station_lat, station_lon, sea_lat, sea_lon)
        if sea_lat is not None
        and sea_lon is not None
        and distance is not None
        and distance >= 0.2
        else None
    )
    wind_direction = number(weather_event.get("wind_direction_deg"))
    wind_speed = number(weather_event.get("wind_speed_kt"))
    land_temp = number(weather_event.get("temp_c"))
    alignment = (
        angular_difference(wind_direction, sea_direction)
        if wind_direction is not None and sea_direction is not None
        else None
    )
    contrast = (
        land_temp - sst
        if land_temp is not None and sst is not None
        else None
    )
    deltas = weather_event.get("deltas") or {}
    d30 = deltas.get("30m") or {}
    temp_change = number(d30.get("temperature_c"))
    dew_change = number(d30.get("dew_point_c"))
    coastal = bool(
        sst is not None
        and distance is not None
        and distance <= coastal_distance_km
    )
    sea_breeze_candidate = bool(
        coastal
        and alignment is not None
        and alignment <= 50.0
        and contrast is not None
        and contrast >= 2.0
        and wind_speed is not None
        and 3.0 <= wind_speed <= 22.0
        and (
            (temp_change is not None and temp_change <= 0.3)
            or (dew_change is not None and dew_change >= 0.5)
        )
    )
    return {
        "schema_version": SCHEMA,
        "icao": icao,
        "city": station.get("name") or station.get("city") or icao,
        "generated_at_utc": generated_at_utc,
        "observed_at_utc": current.get("time") or generated_at_utc,
        "source_cutoff_utc": generated_at_utc,
        "sea_surface_temperature_c": sst,
        "sea_level_height_msl_m": number(
            current.get("sea_level_height_msl")
        ),
        "ocean_current_velocity_kmh": number(
            current.get("ocean_current_velocity")
        ),
        "ocean_current_direction_deg": number(
            current.get("ocean_current_direction")
        ),
        "marine_grid_lat": sea_lat,
        "marine_grid_lon": sea_lon,
        "marine_grid_distance_km": (
            round(distance, 3) if distance is not None else None
        ),
        "coastal_context_available": coastal,
        "direction_to_sea_deg": (
            round(sea_direction, 2) if sea_direction is not None else None
        ),
        "onshore_wind_alignment_deg": (
            round(alignment, 2) if alignment is not None else None
        ),
        "land_sea_temperature_contrast_c": (
            round(contrast, 2) if contrast is not None else None
        ),
        "sea_breeze_candidate": sea_breeze_candidate,
        "sea_breeze_evidence": {
            "land_temp_change_30m_c": temp_change,
            "dew_point_change_30m_c": dew_change,
            "wind_direction_deg": wind_direction,
            "wind_speed_kt": wind_speed,
        },
        "source": "Open-Meteo Marine best-match model",
        "interpretation": (
            "diagnostic_candidate_only"
            if sea_breeze_candidate
            else "marine_context_only"
        ),
        "safety": SAFETY,
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def run(
    args: argparse.Namespace,
    *,
    fetcher: Callable[..., dict[str, dict[str, Any]]] = fetch_marine,
) -> dict[str, Any]:
    generated = utc_now()
    stations = load_stations(args.station_source)
    weather_payload = (
        json.loads(args.weather_events.read_text(encoding="utf-8"))
        if args.weather_events.exists()
        else {}
    )
    weather_rows = weather_payload.get("rows") or {}
    try:
        marine_rows = fetcher(stations, timeout=args.timeout)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        if not args.output.exists():
            raise
        preserved = json.loads(args.output.read_text(encoding="utf-8"))
        preserved["refresh_attempted_at_utc"] = generated
        preserved["refresh_status"] = "last_good_preserved"
        preserved["refresh_error"] = f"{type(exc).__name__}: {exc}"
        preserved["safety"] = SAFETY
        atomic_json(args.output, preserved)
        return preserved
    rows = {
        icao: build_row(
            icao,
            station,
            marine_rows.get(icao) or {},
            weather_rows.get(icao) or {},
            generated_at_utc=generated,
            coastal_distance_km=args.coastal_distance_km,
        )
        for icao, station in stations.items()
    }
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": generated,
        "rows": rows,
        "coverage": {
            "configured_stations": len(stations),
            "sst_available": sum(
                row["sea_surface_temperature_c"] is not None
                for row in rows.values()
            ),
            "coastal_context_available": sum(
                row["coastal_context_available"] for row in rows.values()
            ),
            "sea_breeze_candidates": sum(
                row["sea_breeze_candidate"] for row in rows.values()
            ),
        },
        "safety": SAFETY,
    }
    atomic_json(args.output, payload)
    args.journal.parent.mkdir(parents=True, exist_ok=True)
    with args.journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--weather-events", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--coastal-distance-km", type=float, default=80.0)
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
