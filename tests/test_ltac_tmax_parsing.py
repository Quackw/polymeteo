from __future__ import annotations

import math

import pytest

try:
    import pandas as pd
    from scripts import ltac_tmax_parsing as parsing

    HAS_ANALYTICS_DEPS = True
except ModuleNotFoundError:
    pd = None
    parsing = None
    HAS_ANALYTICS_DEPS = False

pytestmark = pytest.mark.skipif(
    not HAS_ANALYTICS_DEPS,
    reason="LTAC Tmax parsing tests require optional pandas analytics dependency",
)


def test_noaa_encoded_temperature_pressure_and_visibility_parsing() -> None:
    assert parsing.parse_noaa_temperature("+0234,1") == 23.4
    assert parsing.parse_noaa_temperature("234") == 23.4
    assert pd.isna(parsing.parse_noaa_temperature("9999,1"))

    assert parsing.parse_noaa_pressure("10132,1") == 1013.2
    assert parsing.parse_noaa_pressure("10132") == 1013.2
    assert pd.isna(parsing.parse_noaa_pressure("99999,1"))

    assert parsing.parse_noaa_visibility("016000,1") == 16000.0
    assert pd.isna(parsing.parse_noaa_visibility("999999,1"))


def test_noaa_compound_fields_parse_or_return_nan() -> None:
    altimeter, station_pressure = parsing.parse_noaa_ma1("10132,1,09987,1")
    assert altimeter == 1013.2
    assert station_pressure == 998.7

    wind_dir, wind_speed = parsing.parse_noaa_wnd("270,1,N,0060,1")
    assert wind_dir == 270.0
    assert wind_speed == 6.0

    assert parsing.parse_noaa_gust("9999,0240") == 24.0
    assert all(math.isnan(value) for value in parsing.parse_noaa_ma1("99999,1,99999,1"))


def test_iem_html_metadata_and_weather_code_helpers(tmp_path) -> None:
    page = tmp_path / "iem_site.html"
    page.write_text(
        """
        <html><body>
        <b>Station Identifier</b> LTAC
        <b>Station Name</b> Ankara Esenboga
        <b>Network</b> TR__ASOS
        <b>Latitude</b> 40.12
        <b>Longitude</b> 32.99
        <b>Elevation [m]</b> 949
        <b>Time Zone</b> Europe/Istanbul
        <b>Archive Begin</b> 2005-01-01
        <b>Archive End</b> 2026-01-01
        </body></html>
        """,
        encoding="utf-8",
    )

    metadata = parsing.parse_iem_metadata(page)

    assert metadata["station_identifier"] == "LTAC"
    assert metadata["network"] == "TR__ASOS"
    assert metadata["time_zone"] == "Europe/Istanbul"
    assert parsing.normalize_weather_codes(" M ") is None
    assert parsing.cloud_code_to_fraction("BKN") == 0.75


def test_units_wind_sector_and_circular_difference() -> None:
    assert round(parsing.inhg_to_hpa(29.92), 1) == 1013.2
    assert round(parsing.miles_to_meters(10), 1) == 16093.4
    assert round(parsing.knots_to_ms(10), 3) == 5.144

    assert parsing.wind_sector(0) == "N"
    assert parsing.wind_sector(225) == "SW"
    assert parsing.circular_diff_deg(10, 350) == 20.0
    assert parsing.circular_diff_deg(350, 10) == -20.0
