#!/usr/bin/env python3
"""Build cutoff-safe aviation-weather enrichment without touching trade paths."""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from core.open_meteo_shared_cache import fetch_json as fetch_shared_json
except ModuleNotFoundError:  # pragma: no cover - server-safe flat deployment
    from open_meteo_shared_cache import fetch_json as fetch_shared_json


SAFETY = {
    "shadow_only": True, "paper_only": True, "orders_sent": False,
    "telegram_sent": False, "risk_limits_changed": False,
    "live_flags_changed": False,
}
CURRENT_FIELDS = (
    "temperature_2m", "relative_humidity_2m", "dew_point_2m",
    "precipitation", "cloud_cover", "surface_pressure",
    "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
)
HOURLY_FIELDS = (
    "shortwave_radiation", "shortwave_radiation_instant",
    "temperature_925hPa", "temperature_850hPa", "cape", "lifted_index",
    "cloud_cover_low", "visibility", "precipitation_probability",
    "soil_moisture_0_to_1cm", "snow_depth", "boundary_layer_height",
)

# Panama has two different airports. They are deliberately separate records:
# MPTO (Tocumen, east of the city) and MPMG (Albrook, city side). Never alias
# one to the other because their daily maximum can differ.
SHADOW_STATION_SUPPLEMENTS = {
    "MPTO": {
        "name": "Panama City — Tocumen",
        "city": "Panama City",
        "lat": 9.0714,
        "lon": -79.3835,
        "station_role": "tocumen_airport",
        "not_interchangeable_with": "MPMG",
    },
    "MPMG": {
        "name": "Panama City — Albrook",
        "city": "Panama City",
        "lat": 8.9733,
        "lon": -79.5556,
        "station_role": "albrook_city_airport",
        "not_interchangeable_with": "MPTO",
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def age_minutes(older: str, newer: str) -> float | None:
    try:
        before = datetime.fromisoformat(str(older).replace("Z", "+00:00"))
        after = datetime.fromisoformat(str(newer).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if before.tzinfo is None:
        before = before.replace(tzinfo=timezone.utc)
    if after.tzinfo is None:
        after = after.replace(tzinfo=timezone.utc)
    return max(0.0, round((after - before).total_seconds() / 60.0, 3))


def annotate_preserved_staleness(
    previous: dict[str, Any],
    *,
    attempted_at_utc: str,
    error: Exception,
) -> dict[str, Any]:
    payload = dict(previous)
    rows = {}
    for icao, old_row in (previous.get("rows") or {}).items():
        row = dict(old_row)
        fields = dict(row.get("fields") or {})
        fields["observation_observed_at_utc"] = row.get(
            "metar_observed_at_utc"
        )
        fields["physics_observed_at_utc"] = row.get(
            "forecast_observed_at_utc"
        )
        fields["observation_age_minutes"] = age_minutes(
            str(row.get("metar_observed_at_utc") or ""),
            attempted_at_utc,
        )
        fields["physics_age_minutes"] = age_minutes(
            str(row.get("forecast_observed_at_utc") or ""),
            attempted_at_utc,
        )
        present = sum(
            value not in (None, "", [])
            for value in fields.values()
        )
        observation_source = (row.get("sources") or {}).get("observation")
        preserved_metar = {
            "temp_c": fields.get("current_temp_c")
        } if observation_source else {}
        grade, observation_status, quality_reasons = assess_quality(
            present_fields=present,
            metar=preserved_metar,
            metar_at=str(row.get("metar_observed_at_utc") or ""),
            observation_age_minutes=fields["observation_age_minutes"],
        )
        quality_reasons.append("refresh_failed_last_good_preserved")
        row["quality_grade"] = grade
        row["observation_status"] = observation_status
        row["quality_reasons"] = quality_reasons
        row["present_fields"] = present
        row["fields"] = fields
        rows[icao] = row
    payload["rows"] = rows
    payload["refresh_attempted_at_utc"] = attempted_at_utc
    payload["refresh_status"] = "last_good_preserved"
    payload["refresh_error"] = f"{type(error).__name__}: {error}"
    return payload


def load_stations(source: Path) -> dict[str, dict[str, Any]]:
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "STATIONS" for t in targets):
                if not isinstance(node.value, ast.Dict):
                    break
                output: dict[str, dict[str, Any]] = {}
                for key_node, value_node in zip(node.value.keys, node.value.values):
                    if not isinstance(value_node, ast.Dict):
                        continue
                    try:
                        icao = str(ast.literal_eval(key_node))
                    except (ValueError, TypeError):
                        continue
                    row: dict[str, Any] = {}
                    for field_node, item_node in zip(value_node.keys, value_node.values):
                        try:
                            field = str(ast.literal_eval(field_node))
                        except (ValueError, TypeError):
                            continue
                        if field not in {
                            "lat", "lon", "name", "city", "station_role",
                            "not_interchangeable_with",
                        }:
                            continue
                        try:
                            row[field] = ast.literal_eval(item_node)
                        except (ValueError, TypeError):
                            continue
                    if row.get("lat") is not None and row.get("lon") is not None:
                        output[icao] = row
                for icao, supplement in SHADOW_STATION_SUPPLEMENTS.items():
                    output.setdefault(icao, dict(supplement))
                return output
    raise ValueError("STATIONS literal not found")


def fetch_open_meteo(
    stations: dict[str, dict[str, Any]],
    *,
    timeout: float = 30.0,
    opener: Callable[..., Any] = urllib.request.urlopen,
    retries: int = 2,
    shared_cache_dir: Path | None = None,
    cache_ttl_seconds: float = 900.0,
    stale_if_error_seconds: float = 2700.0,
    min_request_interval_seconds: float = 3.0,
    cache_status: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    keys = list(stations)
    params = urllib.parse.urlencode({
        "latitude": ",".join(str(stations[k]["lat"]) for k in keys),
        "longitude": ",".join(str(stations[k]["lon"]) for k in keys),
        "current": ",".join(CURRENT_FIELDS),
        "hourly": ",".join(HOURLY_FIELDS),
        "forecast_days": 1,
        "timezone": "UTC",
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    if shared_cache_dir is not None:
        try:
            payload, metadata = fetch_shared_json(
                url,
                cache_dir=shared_cache_dir,
                timeout=timeout,
                ttl_seconds=cache_ttl_seconds,
                stale_if_error_seconds=stale_if_error_seconds,
                min_interval_seconds=min_request_interval_seconds,
                opener=opener,
            )
        except Exception as exc:
            metadata = getattr(exc, "open_meteo_metadata", None)
            if cache_status is not None and isinstance(metadata, dict):
                cache_status.update(metadata)
            raise
        if cache_status is not None:
            cache_status.update(metadata)
    else:
        for attempt in range(retries + 1):
            try:
                with opener(url, timeout=timeout) as response:
                    payload = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                retryable = exc.code == 429 or 500 <= exc.code < 600
                if not retryable or attempt >= retries:
                    raise
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = float(retry_after)
                except (TypeError, ValueError):
                    delay = 2.0 * (attempt + 1)
                time.sleep(max(1.0, min(delay, 20.0)))
    responses = payload if isinstance(payload, list) else [payload]
    if len(responses) != len(keys):
        raise ValueError("Open-Meteo batch response count mismatch")
    return dict(zip(keys, responses))


def nearest_hour(row: dict[str, Any], observed_at: str) -> dict[str, Any]:
    hourly = row.get("hourly") or {}
    times = hourly.get("time") or []
    if not times:
        return {}
    target = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    parsed = [datetime.fromisoformat(str(value).replace("Z", "+00:00")) for value in times]
    index = min(range(len(parsed)), key=lambda i: abs((parsed[i] - target).total_seconds()))
    return {
        key: values[index]
        for key, values in hourly.items()
        if key != "time" and isinstance(values, list) and index < len(values)
    }


def assess_quality(
    *,
    present_fields: int,
    metar: dict[str, Any],
    metar_at: str,
    observation_age_minutes: float | None,
) -> tuple[str, str, list[str]]:
    """Grade completeness without mistaking forecast fields for an observation."""
    grade = (
        "A" if present_fields >= 13
        else "B" if present_fields >= 10
        else "C" if present_fields >= 7
        else "D"
    )
    reasons: list[str] = []
    observed_values = (
        metar.get("temp_c"),
        metar.get("dewpoint_c"),
        metar.get("wind_kt"),
        metar.get("cloud_cover_category"),
        metar.get("qnh_hpa"),
    )
    has_observation = bool(
        metar_at
        and any(value not in (None, "", []) for value in observed_values)
    )
    grade_rank = {"A": 0, "B": 1, "C": 2, "D": 3}

    def cap(maximum_grade: str) -> None:
        nonlocal grade
        if grade_rank[grade] < grade_rank[maximum_grade]:
            grade = maximum_grade

    if not has_observation:
        cap("D")
        status = "missing"
        reasons.append("missing_metar_observation")
    elif observation_age_minutes is None:
        cap("C")
        status = "age_unknown"
        reasons.append("unknown_metar_observation_age")
    elif observation_age_minutes > 60:
        cap("D")
        status = "stale"
        reasons.append("stale_metar_observation_over_60m")
    elif observation_age_minutes > 35:
        cap("C")
        status = "delayed"
        reasons.append("delayed_metar_observation_over_35m")
    elif observation_age_minutes > 20:
        cap("B")
        status = "aging"
        reasons.append("aging_metar_observation_over_20m")
    else:
        status = "fresh"

    if present_fields < 13:
        reasons.append(f"incomplete_variable_set_{present_fields}_fields")
    return grade, status, reasons


def build_enrichment(
    stations: dict[str, dict[str, Any]],
    day_state: dict[str, Any],
    forecast_rows: dict[str, dict[str, Any]],
    *,
    generated_at_utc: str,
    hko_official: dict[str, Any] | None = None,
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for icao, config in stations.items():
        state = day_state.get(icao) or {}
        metar = state.get("last_good_metar") or {}
        forecast = forecast_rows.get(icao) or {}
        current = forecast.get("current") or {}
        observed_at = str(current.get("time") or generated_at_utc)
        hourly = nearest_hour(forecast, observed_at)
        metar_at = str(metar.get("obs_dt") or state.get("last_good_metar_at") or "")
        pressure = metar.get("qnh_hpa")
        try:
            pressure = float(pressure)
        except (TypeError, ValueError):
            pressure = None
        if pressure is None or not 850 <= pressure <= 1100:
            pressure = current.get("surface_pressure")
        cloud_category = metar.get("cloud_cover_category")
        if not cloud_category and current.get("cloud_cover") is not None:
            cover = float(current["cloud_cover"])
            cloud_category = "OVC" if cover >= 88 else "BKN" if cover >= 63 else "SCT" if cover >= 38 else "FEW" if cover >= 13 else "CLR"
        wind_speed_kt = metar.get("wind_kt")
        if wind_speed_kt is None and current.get("wind_speed_10m") is not None:
            wind_speed_kt = float(current["wind_speed_10m"]) / 1.852
        wind_gust_kt = metar.get("wind_gust")
        if wind_gust_kt is None and current.get("wind_gusts_10m") is not None:
            wind_gust_kt = float(current["wind_gusts_10m"]) / 1.852
        observation_age = age_minutes(metar_at, generated_at_utc)
        fields = {
            "current_temp_c": metar.get("temp_c")
            if metar.get("temp_c") is not None else current.get("temperature_2m"),
            "dew_point_c": metar.get("dewpoint_c")
            if metar.get("dewpoint_c") is not None else current.get("dew_point_2m"),
            "wind_speed_kt": wind_speed_kt,
            "wind_gust_kt": wind_gust_kt,
            "wind_direction_deg": metar.get("wind_dir")
            if metar.get("wind_dir") is not None else current.get("wind_direction_10m"),
            "cloud_cover_category": cloud_category,
            "phenomena": metar.get("phenomena") or [],
            "pressure_hpa": pressure,
            "humidity_pct": current.get("relative_humidity_2m"),
            "precip_mm_h": current.get("precipitation"),
            "cloud_cover_pct": current.get("cloud_cover"),
            "shortwave_wm2": hourly.get("shortwave_radiation_instant")
            if hourly.get("shortwave_radiation_instant") is not None
            else hourly.get("shortwave_radiation"),
            "low_cloud_pct": hourly.get("cloud_cover_low"),
            "forecast_visibility_m": hourly.get("visibility"),
            "precip_probability_pct": hourly.get(
                "precipitation_probability"
            ),
            "surface_soil_moisture_m3m3": hourly.get(
                "soil_moisture_0_to_1cm"
            ),
            "forecast_snow_depth_m": hourly.get("snow_depth"),
            "boundary_layer_height_m": hourly.get(
                "boundary_layer_height"
            ),
            "t925_c": hourly.get("temperature_925hPa"),
            "t850_c": hourly.get("temperature_850hPa"),
            "cape_jkg": hourly.get("cape"),
            "lifted_index": hourly.get("lifted_index"),
            "observation_observed_at_utc": metar_at,
            "physics_observed_at_utc": observed_at,
            "observation_age_minutes": observation_age,
            "physics_age_minutes": age_minutes(observed_at, generated_at_utc),
        }
        hko_aligned = bool(
            icao == "HKO"
            and isinstance(hko_official, dict)
            and str(hko_official.get("station") or "").upper() == "HKO"
            and str(hko_official.get("actual_observation_station") or "").upper()
            == "HKO"
            and str(hko_official.get("date") or "")
            == str(state.get("date") or "")
        )
        if icao == "HKO":
            # VHHH is still valuable for cloud, wind, visibility and aviation
            # phenomena, but only the Observatory may set HKO temperature.
            fields["current_temp_c"] = (
                hko_official.get("current_temp_c") if hko_aligned else None
            )
            fields["observed_max_c"] = (
                hko_official.get("daily_max_c") if hko_aligned else None
            )
            fields["observation_observed_at_utc"] = (
                hko_official.get("observed_at_utc") if hko_aligned else None
            )
            observation_age = (
                age_minutes(
                    str(hko_official.get("observed_at_utc") or ""),
                    generated_at_utc,
                )
                if hko_aligned
                else None
            )
            fields["observation_age_minutes"] = observation_age
        present = sum(value not in (None, "", []) for value in fields.values())
        quality_observation = metar
        quality_observed_at = metar_at
        if icao == "HKO" and hko_aligned:
            quality_observation = {
                "temp_c": hko_official.get("current_temp_c"),
            }
            quality_observed_at = str(
                hko_official.get("observed_at_utc") or ""
            )
        grade, observation_status, quality_reasons = assess_quality(
            present_fields=present,
            metar=quality_observation,
            metar_at=quality_observed_at,
            observation_age_minutes=observation_age,
        )
        if icao == "HKO":
            quality_reasons.append(
                "hko_official_temperature_vhhh_aviation_context_only"
                if hko_aligned
                else "hko_official_temperature_missing_or_date_mismatch"
            )
            if not hko_aligned:
                grade = "D"
                observation_status = "missing_official_temperature"
        output[icao] = {
            "schema_version": "aviation_weather_enrichment_v1",
            "icao": icao,
            "city": config.get("name") or config.get("city") or icao,
            "generated_at_utc": generated_at_utc,
            "source_cutoff_utc": generated_at_utc,
            "metar_observed_at_utc": (
                hko_official.get("observed_at_utc") if hko_aligned else metar_at
            ),
            "forecast_observed_at_utc": observed_at,
            "quality_grade": grade,
            "observation_status": observation_status,
            "quality_reasons": quality_reasons,
            "present_fields": present,
            "station_identity": {
                "icao": icao,
                "role": (
                    "official_hko_temperature_and_settlement"
                    if icao == "HKO"
                    else config.get("station_role") or "configured_station"
                ),
                "not_interchangeable_with": (
                    "VHHH"
                    if icao == "HKO"
                    else config.get("not_interchangeable_with")
                ),
                "aviation_context_station": "VHHH" if icao == "HKO" else None,
                "aviation_context_can_set_temperature": (
                    False if icao == "HKO" else None
                ),
            },
            "fields": fields,
            "sources": {
                "observation": (
                    hko_official.get("live_source")
                    if hko_aligned
                    else state.get("last_good_metar_source")
                ),
                "aviation_context": (
                    "VHHH NOAA Aviation Weather global METAR"
                    if icao == "HKO"
                    else None
                ),
                "physics": "open-meteo forecast current/hourly",
            },
            "safety": SAFETY,
        }
    return output


def run(args: argparse.Namespace, *, fetcher=fetch_open_meteo) -> dict[str, Any]:
    generated = utc_now()
    stations = load_stations(args.station_source)
    day_state = json.loads(args.day_state.read_text(encoding="utf-8"))
    hko_path = args.output.parent.parent / "hko_official_temperature_latest.json"
    try:
        hko_official = json.loads(hko_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        hko_official = {}
    cache_status: dict[str, Any] = {}
    try:
        shared_cache_dir = getattr(args, "shared_cache_dir", None)
        if shared_cache_dir is None:
            forecast = fetcher(stations, timeout=args.timeout)
        else:
            forecast = fetcher(
                stations,
                timeout=args.timeout,
                shared_cache_dir=shared_cache_dir,
                cache_ttl_seconds=getattr(args, "cache_ttl_seconds", 900.0),
                stale_if_error_seconds=getattr(
                    args, "stale_if_error_seconds", 2700.0
                ),
                min_request_interval_seconds=getattr(
                    args, "min_request_interval_seconds", 3.0
                ),
                cache_status=cache_status,
            )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        if not args.output.exists():
            raise
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        payload = annotate_preserved_staleness(
            previous,
            attempted_at_utc=generated,
            error=exc,
        )
        payload["safety"] = SAFETY
        if cache_status:
            payload["source_cache"] = cache_status
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, args.output)
        return payload
    rows = build_enrichment(
        stations,
        day_state,
        forecast,
        generated_at_utc=generated,
        hko_official=hko_official,
    )
    payload = {
        "schema_version": "aviation_weather_enrichment_v1",
        "generated_at_utc": generated,
        "rows": rows,
        "coverage": {
            "stations": len(rows),
            "grade_counts": {
                grade: sum(row["quality_grade"] == grade for row in rows.values())
                for grade in "ABCD"
            },
        },
        "source_cache": cache_status,
        "safety": SAFETY,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, args.output)
    args.journal.parent.mkdir(parents=True, exist_ok=True)
    with args.journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--day-state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--shared-cache-dir", type=Path)
    parser.add_argument("--cache-ttl-seconds", type=float, default=900.0)
    parser.add_argument("--stale-if-error-seconds", type=float, default=2700.0)
    parser.add_argument(
        "--min-request-interval-seconds",
        type=float,
        default=3.0,
    )
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
