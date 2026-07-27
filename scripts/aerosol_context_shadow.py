#!/usr/bin/env python3
"""Worldwide CAMS aerosol/dust context for shadow temperature analysis."""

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


SCHEMA = "aerosol_context_shadow_v1"
API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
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


def fetch_air(
    stations: dict[str, dict[str, Any]],
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, dict[str, Any]]:
    keys = list(stations)
    query = urllib.parse.urlencode({
        "latitude": ",".join(str(stations[key]["lat"]) for key in keys),
        "longitude": ",".join(str(stations[key]["lon"]) for key in keys),
        "current": "pm10,pm2_5,dust,aerosol_optical_depth",
        "domains": "auto",
        "timezone": "UTC",
    })
    request = urllib.request.Request(
        f"{API_URL}?{query}",
        headers={"User-Agent": "polymeteo-aerosol-shadow/1.0"},
    )
    with opener(request, timeout=timeout) as response:
        payload = json.load(response)
    rows = payload if isinstance(payload, list) else [payload]
    if len(rows) != len(keys):
        raise ValueError("air-quality batch response count mismatch")
    return dict(zip(keys, rows))


def build_row(
    icao: str,
    station: dict[str, Any],
    source: dict[str, Any],
    *,
    generated_at_utc: str,
) -> dict[str, Any]:
    current = source.get("current") or {}
    pm10 = number(current.get("pm10"))
    pm25 = number(current.get("pm2_5"))
    dust = number(current.get("dust"))
    optical_depth = number(current.get("aerosol_optical_depth"))
    attenuation = bool(
        (optical_depth is not None and optical_depth >= 0.5)
        or (dust is not None and dust >= 50.0)
        or (pm10 is not None and pm10 >= 100.0)
    )
    return {
        "schema_version": SCHEMA,
        "icao": icao,
        "city": station.get("name") or station.get("city") or icao,
        "generated_at_utc": generated_at_utc,
        "observed_at_utc": current.get("time") or generated_at_utc,
        "source_cutoff_utc": generated_at_utc,
        "pm10_ugm3": pm10,
        "pm2_5_ugm3": pm25,
        "dust_ugm3": dust,
        "aerosol_optical_depth_550nm": optical_depth,
        "solar_attenuation_candidate": attenuation,
        "interpretation": (
            "diagnostic_candidate_only"
            if attenuation
            else "aerosol_context_only"
        ),
        "source": "CAMS via Open-Meteo Air Quality",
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
    fetcher: Callable[..., dict[str, dict[str, Any]]] = fetch_air,
) -> dict[str, Any]:
    generated = utc_now()
    stations = load_stations(args.station_source)
    try:
        source_rows = fetcher(stations, timeout=args.timeout)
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
            source_rows.get(icao) or {},
            generated_at_utc=generated,
        )
        for icao, station in stations.items()
    }
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": generated,
        "rows": rows,
        "coverage": {
            "configured_stations": len(stations),
            "aerosol_optical_depth_available": sum(
                row["aerosol_optical_depth_550nm"] is not None
                for row in rows.values()
            ),
            "dust_available": sum(
                row["dust_ugm3"] is not None for row in rows.values()
            ),
            "solar_attenuation_candidates": sum(
                row["solar_attenuation_candidate"]
                for row in rows.values()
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
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
