import argparse
import json

from scripts.aviation_weather_enrichment import build_enrichment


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
    assert row["safety"]["orders_sent"] is False
    assert row["safety"]["telegram_sent"] is False
