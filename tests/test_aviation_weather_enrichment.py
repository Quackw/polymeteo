import argparse
import json

from scripts.aviation_weather_enrichment import (
    build_enrichment,
    load_stations,
    run,
)


def test_build_enrichment_combines_metar_and_physics_without_trade_flags():
    stations = {"UUWW": {"name": "Moscow", "lat": 55.5, "lon": 37.2}}
    day_state = {"UUWW": {
        "last_good_metar_source": "metar_noaa",
        "last_good_metar": {
            "obs_dt": "2026-07-24T10:00:00+00:00", "temp_c": 22,
            "dewpoint_c": 11, "wind_kt": 7, "wind_dir": 250,
            "cloud_cover_category": "FEW", "phenomena": [], "qnh_hpa": 1014,
        },
    }}
    forecast = {"UUWW": {
        "current": {"time": "2026-07-24T10:00:00Z", "relative_humidity_2m": 43,
                    "precipitation": 0, "cloud_cover": 18},
        "hourly": {
            "time": ["2026-07-24T10:00:00Z"],
            "shortwave_radiation_instant": [710], "cloud_cover_low": [5],
            "temperature_850hPa": [13], "cape": [80], "lifted_index": [2],
        },
    }}
    rows = build_enrichment(
        stations, day_state, forecast,
        generated_at_utc="2026-07-24T10:01:00+00:00",
    )
    row = rows["UUWW"]
    assert row["quality_grade"] == "A"
    assert row["fields"]["shortwave_wm2"] == 710
    assert row["fields"]["humidity_pct"] == 43
    assert row["fields"]["pressure_hpa"] == 1014
    assert row["fields"]["physics_age_minutes"] == 1
    assert row["fields"]["observation_age_minutes"] == 1
    assert row["safety"]["orders_sent"] is False
    assert row["safety"]["telegram_sent"] is False


def test_run_preserves_last_good_output_on_transient_fetch_failure(tmp_path):
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        'STATIONS = {"UUWW": {"name": "Moscow", "lat": 55.5, "lon": 37.2}}\n',
        encoding="utf-8",
    )
    day_state = tmp_path / "day.json"
    day_state.write_text('{"UUWW": {}}\n', encoding="utf-8")
    output = tmp_path / "latest.json"
    output.write_text(
        json.dumps(
            {
                "schema_version": "aviation_weather_enrichment_v1",
                "generated_at_utc": "2026-07-24T10:00:00+00:00",
                "rows": {
                    "UUWW": {
                        "quality_grade": "B",
                        "metar_observed_at_utc": "2026-07-24T09:55:00+00:00",
                        "forecast_observed_at_utc": "2026-07-24T10:00:00",
                        "fields": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    args = argparse.Namespace(
        station_source=station_source,
        day_state=day_state,
        output=output,
        journal=tmp_path / "journal.jsonl",
        timeout=1,
    )

    def failed_fetcher(*_args, **_kwargs):
        raise OSError("rate limited")

    payload = run(args, fetcher=failed_fetcher)
    assert payload["refresh_status"] == "last_good_preserved"
    assert payload["rows"]["UUWW"]["quality_grade"] == "B"
    assert json.loads(output.read_text(encoding="utf-8"))["generated_at_utc"] == (
        "2026-07-24T10:00:00+00:00"
    )
    preserved = json.loads(output.read_text(encoding="utf-8"))
    assert preserved["refresh_status"] == "last_good_preserved"
    assert (
        preserved["rows"]["UUWW"]["fields"]["physics_age_minutes"]
        is not None
    )
    assert not args.journal.exists()


def test_panama_airports_are_distinct_shadow_stations(tmp_path):
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        'STATIONS = {"UUWW": {"name": "Moscow", "lat": 55.5, "lon": 37.2}}\n',
        encoding="utf-8",
    )
    stations = load_stations(station_source)
    assert stations["MPTO"]["station_role"] == "tocumen_airport"
    assert stations["MPMG"]["station_role"] == "albrook_city_airport"
    assert stations["MPTO"]["not_interchangeable_with"] == "MPMG"
    assert stations["MPTO"]["lat"] != stations["MPMG"]["lat"]
