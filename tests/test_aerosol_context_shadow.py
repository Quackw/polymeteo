import argparse
import json
from pathlib import Path

from scripts.aerosol_context_shadow import build_row, run
from scripts.aviation_weather_shadow import merge_cutoff_safe_aerosol_context


def test_dust_or_high_optical_depth_is_diagnostic_candidate() -> None:
    row = build_row(
        "OEJN",
        {"name": "Jeddah"},
        {
            "current": {
                "time": "2026-07-27T15:00",
                "pm10": 85,
                "pm2_5": 42,
                "dust": 72,
                "aerosol_optical_depth": 0.62,
            }
        },
        generated_at_utc="2026-07-27T15:10:00Z",
    )
    assert row["solar_attenuation_candidate"] is True
    assert row["interpretation"] == "diagnostic_candidate_only"


def test_run_is_shadow_only(tmp_path: Path) -> None:
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        "STATIONS = {'KLAX': {'lat': 33.94, 'lon': -118.40}}\n",
        encoding="utf-8",
    )
    args = argparse.Namespace(
        station_source=station_source,
        output=tmp_path / "latest.json",
        journal=tmp_path / "journal.jsonl",
        timeout=1,
    )

    def fake(stations, *, timeout):
        return {
            "KLAX": {
                "current": {
                    "time": "2026-07-27T15:00",
                    "pm10": 20,
                    "pm2_5": 10,
                    "dust": 1,
                    "aerosol_optical_depth": 0.1,
                }
            }
        }

    result = run(args, fetcher=fake)
    assert result["coverage"]["aerosol_optical_depth_available"] == 1
    assert result["safety"]["orders_sent"] is False
    assert result["safety"]["telegram_sent"] is False


def test_aerosol_merge_is_cutoff_safe_and_non_blocking() -> None:
    book = {
        "icao": "OEJN",
        "captured_at_utc": "2026-07-27T15:35:00Z",
        "model_features": {},
    }
    context = {
        "observed_at_utc": "2026-07-27T15:00:00Z",
        "source_cutoff_utc": "2026-07-27T15:10:00Z",
        "dust_ugm3": 72,
        "solar_attenuation_candidate": True,
        "source": "test",
    }
    merged = merge_cutoff_safe_aerosol_context(book, context)
    physics = merged["model_features"]["aviation_weather"]
    assert physics["dust_ugm3"] == 72
    assert physics["solar_attenuation_candidate"] is True
    assert "hard_block" not in physics

    future = dict(context, source_cutoff_utc="2026-07-27T15:36:00Z")
    assert merge_cutoff_safe_aerosol_context(book, future) == book
