#!/usr/bin/env python3
"""Build an honest per-city weather-variable coverage matrix."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from scripts.weather_event_shadow import load_stations
except ModuleNotFoundError:  # pragma: no cover - flat server deployment
    from weather_event_shadow import load_stations


SCHEMA = "weather_city_variable_coverage_v1"


def load(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def present(row: dict[str, Any], *names: str) -> bool:
    fields = row.get("fields") or {}
    return any(
        row.get(name) not in (None, "")
        or fields.get(name) not in (None, "")
        for name in names
    )


def newest_cloud_rows(paths: list[Path]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for path in paths:
        for icao, row in (load(path).get("rows") or {}).items():
            current = rows.get(icao)
            if current is None or str(row.get("observed_at_utc") or "") > str(
                current.get("observed_at_utc") or ""
            ):
                rows[icao] = row
    return rows


def marker(value: bool) -> str:
    return "да" if value else "нет"


def limitation_text(value: str) -> str:
    return {
        "no_open_mapper_for_region": (
            "нет открытого координатного детектора молний для региона"
        ),
        "goes_glm": "NOAA GOES — координаты разрядов",
        "mtg_lightning_imager": "EUMETSAT MTG — карта разрядов",
    }.get(value, value or "нет открытого координатного источника")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def run(args: argparse.Namespace) -> dict[str, Any]:
    stations = load_stations(args.station_source)
    event_rows = load(args.weather_events).get("rows") or {}
    enrichment_rows = load(args.enrichment).get("rows") or {}
    marine_rows = load(args.marine).get("rows") or {}
    aerosol_rows = load(args.aerosol).get("rows") or {}
    storm_rows = load(args.storm).get("rows") or {}
    cloud_rows = newest_cloud_rows(args.cloud or [])
    rows: list[dict[str, Any]] = []
    for icao, station in sorted(
        stations.items(),
        key=lambda item: (
            str(item[1].get("city") or item[1].get("name") or item[0]),
            item[0],
        ),
    ):
        event = event_rows.get(icao) or {}
        enrichment = enrichment_rows.get(icao) or {}
        marine = marine_rows.get(icao) or {}
        aerosol = aerosol_rows.get(icao) or {}
        storm = storm_rows.get(icao) or {}
        cloud = cloud_rows.get(icao) or {}
        row = {
            "city": station.get("city") or station.get("name") or icao,
            "icao": icao,
            "temperature_dewpoint_wind_pressure": all(
                (
                    present(event, "temp_c"),
                    present(event, "dew_point_c"),
                    present(event, "wind_speed_kt"),
                    present(event, "pressure_hpa"),
                )
            ),
            "visibility_and_weather_codes": present(
                event, "visibility_sm"
            )
            and present(event, "phenomena"),
            "rain_snow_recent_events": bool(event),
            "cloud_satellite": bool(cloud),
            "radiation_humidity_cape_precip": all(
                (
                    present(
                        enrichment,
                        "shortwave_radiation_wm2",
                        "shortwave_wm2",
                    ),
                    present(enrichment, "relative_humidity_pct", "humidity_pct"),
                    present(enrichment, "cape_jkg"),
                    present(enrichment, "precipitation_mm", "precip_mm_h"),
                )
            ),
            "levels_925_850_and_mixing": all(
                (
                    present(enrichment, "t925_c"),
                    present(enrichment, "t850_c"),
                    present(enrichment, "boundary_layer_height_m"),
                )
            ),
            "soil_and_snow": present(
                enrichment, "surface_soil_moisture_m3m3"
            )
            and present(enrichment, "forecast_snow_depth_m"),
            "marine_and_tide": bool(
                marine.get("coastal_context_available")
            ),
            "aerosol_smoke_dust": bool(aerosol),
            "radar": bool(storm.get("radar_coverage_available")),
            "lightning_coordinates": bool(
                storm.get("lightning_coordinates_available")
            ),
            "lightning_source": storm.get("lightning_source") or "",
            "lightning_limitation": (
                ""
                if storm.get("lightning_coordinates_available")
                else limitation_text(
                    str(storm.get("lightning_coverage_reason") or "")
                )
            ),
        }
        row["working_groups"] = sum(
            bool(row[key])
            for key in (
                "temperature_dewpoint_wind_pressure",
                "visibility_and_weather_codes",
                "rain_snow_recent_events",
                "cloud_satellite",
                "radiation_humidity_cape_precip",
                "levels_925_850_and_mixing",
                "soil_and_snow",
                "marine_and_tide",
                "aerosol_smoke_dust",
                "radar",
                "lightning_coordinates",
            )
        )
        rows.append(row)
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "cities": rows,
        "summary": {
            key: sum(bool(row[key]) for row in rows)
            for key in (
                "temperature_dewpoint_wind_pressure",
                "visibility_and_weather_codes",
                "rain_snow_recent_events",
                "cloud_satellite",
                "radiation_humidity_cape_precip",
                "levels_925_850_and_mixing",
                "soil_and_snow",
                "marine_and_tide",
                "aerosol_smoke_dust",
                "radar",
                "lightning_coordinates",
            )
        },
    }
    atomic_write(
        args.output_json,
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
    )
    headers = [
        "Город",
        "Станция",
        "Поверхность",
        "Явления",
        "Облака",
        "Энергия/гроза",
        "925/850/перемешивание",
        "Почва/снег",
        "Море/прилив",
        "Дым/пыль",
        "Радар",
        "Молнии",
        "Источник молний или ограничение",
    ]
    lines = [
        "# Покрытие погодных переменных по городам",
        "",
        f"Сформировано: {payload['generated_at_utc']}",
        "",
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    for row in rows:
        source = row["lightning_source"] or row["lightning_limitation"]
        lines.append(
            "| "
            + " | ".join(
                (
                    str(row["city"]),
                    str(row["icao"]),
                    marker(row["temperature_dewpoint_wind_pressure"]),
                    marker(row["visibility_and_weather_codes"]),
                    marker(row["cloud_satellite"]),
                    marker(row["radiation_humidity_cape_precip"]),
                    marker(row["levels_925_850_and_mixing"]),
                    marker(row["soil_and_snow"]),
                    marker(row["marine_and_tide"]),
                    marker(row["aerosol_smoke_dust"]),
                    marker(row["radar"]),
                    marker(row["lightning_coordinates"]),
                    str(source).replace("|", "/"),
                )
            )
            + " |"
        )
    atomic_write(args.output_markdown, "\n".join(lines) + "\n")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--weather-events", type=Path, required=True)
    parser.add_argument("--enrichment", type=Path, required=True)
    parser.add_argument("--cloud", type=Path, action="append", default=[])
    parser.add_argument("--marine", type=Path, required=True)
    parser.add_argument("--aerosol", type=Path, required=True)
    parser.add_argument("--storm", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-markdown", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    result = run(parse_args())
    print(
        json.dumps(
            {
                "schema_version": result["schema_version"],
                "generated_at_utc": result["generated_at_utc"],
                "cities": len(result["cities"]),
                "summary": result["summary"],
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
