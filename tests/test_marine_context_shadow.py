import argparse
import json
from pathlib import Path

from scripts.marine_context_shadow import build_row, run
from scripts.aviation_weather_shadow import merge_cutoff_safe_marine_context


def test_sea_breeze_candidate_uses_sst_onshore_wind_and_cooling() -> None:
    row = build_row(
        "WSSS",
        {"lat": 1.36, "lon": 103.99, "name": "Singapore"},
        {
            "latitude": 1.375,
            "longitude": 103.958,
            "current": {
                "time": "2026-07-27T15:30",
                "sea_surface_temperature": 29,
                "sea_level_height_msl": 0.9,
            },
        },
        {
            "temp_c": 33,
            "wind_direction_deg": 290,
            "wind_speed_kt": 10,
            "deltas": {
                "30m": {"temperature_c": -0.5, "dew_point_c": 0.8}
            },
        },
        generated_at_utc="2026-07-27T15:31:00Z",
        coastal_distance_km=80,
    )
    assert row["coastal_context_available"] is True
    assert row["land_sea_temperature_contrast_c"] == 4
    assert row["sea_breeze_candidate"] is True
    assert row["interpretation"] == "diagnostic_candidate_only"


def test_inland_or_missing_sst_cannot_make_candidate() -> None:
    row = build_row(
        "EDDM",
        {"lat": 48.35, "lon": 11.79},
        {
            "latitude": 48.35,
            "longitude": 11.79,
            "current": {"time": "2026-07-27T15:30"},
        },
        {"temp_c": 30, "wind_direction_deg": 180, "wind_speed_kt": 10},
        generated_at_utc="2026-07-27T15:31:00Z",
        coastal_distance_km=80,
    )
    assert row["coastal_context_available"] is False
    assert row["sea_breeze_candidate"] is False


def test_run_is_shadow_only(tmp_path: Path) -> None:
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        "STATIONS = {'WSSS': {'lat': 1.36, 'lon': 103.99}}\n",
        encoding="utf-8",
    )
    weather = tmp_path / "weather.json"
    weather.write_text(json.dumps({"rows": {}}), encoding="utf-8")
    args = argparse.Namespace(
        station_source=station_source,
        weather_events=weather,
        output=tmp_path / "latest.json",
        journal=tmp_path / "journal.jsonl",
        timeout=1,
        coastal_distance_km=80,
    )

    def fake(stations, *, timeout):
        return {
            "WSSS": {
                "latitude": 1.375,
                "longitude": 103.958,
                "current": {
                    "time": "2026-07-27T15:30",
                    "sea_surface_temperature": 29,
                },
            }
        }

    result = run(args, fetcher=fake)
    assert result["coverage"]["sst_available"] == 1
    assert result["safety"]["orders_sent"] is False
    assert result["safety"]["telegram_sent"] is False


def test_marine_merge_is_cutoff_safe_and_diagnostic_only() -> None:
    book = {
        "icao": "WSSS",
        "captured_at_utc": "2026-07-27T15:35:00Z",
        "model_features": {},
    }
    context = {
        # The marine API returns UTC without an explicit trailing zone.
        "observed_at_utc": "2026-07-27T15:30:00",
        "source_cutoff_utc": "2026-07-27T15:31:00Z",
        "sea_surface_temperature_c": 29,
        "sea_breeze_candidate": True,
        "source": "test",
    }
    merged = merge_cutoff_safe_marine_context(book, context)
    physics = merged["model_features"]["aviation_weather"]
    assert physics["sea_surface_temperature_c"] == 29
    assert physics["sea_breeze_candidate"] is True
    assert "sea_breeze_arrived" not in physics

    future = dict(context, source_cutoff_utc="2026-07-27T15:36:00Z")
    assert merge_cutoff_safe_marine_context(book, future) == book
