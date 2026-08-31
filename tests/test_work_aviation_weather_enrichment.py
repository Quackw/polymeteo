import subprocess
import sys
from pathlib import Path

from work.aviation_weather_enrichment import (
    SHADOW_STATION_SUPPLEMENTS,
    assess_quality,
    build_enrichment,
)


def test_direct_entrypoint_resolves_project_core_from_foreign_working_directory(tmp_path):
    entrypoint = (
        Path(__file__).resolve().parents[1] / "work" / "aviation_weather_enrichment.py"
    )
    completed = subprocess.run(
        [sys.executable, "-B", str(entrypoint), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "--station-source" in completed.stdout


def _forecast(time="2026-08-05T04:00:00Z", temperature=31.5):
    return {
        "current": {
            "time": time,
            "temperature_2m": temperature,
            "dew_point_2m": 26.0,
            "relative_humidity_2m": 72,
            "precipitation": 0.0,
            "cloud_cover": 50,
            "surface_pressure": 1007,
            "wind_speed_10m": 10,
            "wind_direction_10m": 180,
            "wind_gusts_10m": 16,
        },
        "hourly": {
            "time": [time],
            "shortwave_radiation": [500],
            "temperature_925hPa": [29.0],
            "temperature_850hPa": [24.0],
            "cloud_cover_low": [30],
            "visibility": [10000],
            "precipitation_probability": [10],
            "soil_moisture_0_to_1cm": [0.2],
            "snow_depth": [0.0],
            "boundary_layer_height": [900],
            "cape": [400],
            "lifted_index": [-1],
        },
    }


def test_quality_requires_real_observation_and_caps_stale_rows():
    missing = assess_quality(
        present_fields=20,
        metar={},
        metar_at="",
        observation_age_minutes=None,
    )
    stale = assess_quality(
        present_fields=20,
        metar={"temp_c": 30.0},
        metar_at="2026-08-05T02:00:00Z",
        observation_age_minutes=61.0,
    )
    fresh = assess_quality(
        present_fields=20,
        metar={"temp_c": 30.0},
        metar_at="2026-08-05T03:55:00Z",
        observation_age_minutes=5.0,
    )

    assert missing[0:2] == ("D", "missing")
    assert stale[0:2] == ("D", "stale")
    assert fresh[0:2] == ("A", "fresh")


def test_hko_temperature_and_quality_come_from_date_aligned_official_source():
    rows = build_enrichment(
        {"HKO": {"name": "Hong Kong Observatory"}},
        {
            "HKO": {
                "date": "2026-08-05",
                "last_good_metar": {
                    "temp_c": 35.0,
                    "obs_dt": "2026-08-05T03:55:00Z",
                    "wind_kt": 8,
                },
                "last_good_metar_source": "VHHH context",
            }
        },
        {"HKO": _forecast(temperature=34.0)},
        generated_at_utc="2026-08-05T04:00:00Z",
        hko_official={
            "station": "HKO",
            "actual_observation_station": "HKO",
            "date": "2026-08-05",
            "current_temp_c": 28.9,
            "daily_max_c": 29.2,
            "observed_at_utc": "2026-08-05T03:58:00Z",
            "live_source": "HKO Regional Weather",
        },
    )["HKO"]

    assert rows["fields"]["current_temp_c"] == 28.9
    assert rows["fields"]["observed_max_c"] == 29.2
    assert rows["observation_status"] == "fresh"
    assert rows["quality_grade"] != "D"
    assert rows["sources"]["observation"] == "HKO Regional Weather"
    assert rows["station_identity"]["aviation_context_can_set_temperature"] is False


def test_hko_date_mismatch_never_falls_back_to_vhhh_temperature():
    row = build_enrichment(
        {"HKO": {"name": "Hong Kong Observatory"}},
        {
            "HKO": {
                "date": "2026-08-05",
                "last_good_metar": {
                    "temp_c": 35.0,
                    "obs_dt": "2026-08-05T03:55:00Z",
                },
            }
        },
        {"HKO": _forecast(temperature=34.0)},
        generated_at_utc="2026-08-05T04:00:00Z",
        hko_official={
            "station": "HKO",
            "actual_observation_station": "HKO",
            "date": "2026-08-04",
            "current_temp_c": 28.9,
            "daily_max_c": 29.2,
            "observed_at_utc": "2026-08-05T03:58:00Z",
        },
    )["HKO"]

    assert row["fields"]["current_temp_c"] is None
    assert row["fields"]["observed_max_c"] is None
    assert row["observation_status"] == "missing_official_temperature"
    assert row["quality_grade"] == "D"


def test_panama_airports_are_explicitly_not_interchangeable():
    tocumen = SHADOW_STATION_SUPPLEMENTS["MPTO"]
    albrook = SHADOW_STATION_SUPPLEMENTS["MPMG"]

    assert tocumen["not_interchangeable_with"] == "MPMG"
    assert albrook["not_interchangeable_with"] == "MPTO"
    assert (tocumen["lat"], tocumen["lon"]) != (albrook["lat"], albrook["lon"])
