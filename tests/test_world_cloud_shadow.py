from __future__ import annotations

from datetime import datetime, timezone

from scripts.world_cloud_shadow import (
    GOES_PLATFORMS,
    METEOSAT_RSS_BBOX,
    _eumetsat_layer_time,
    _goes_latest_url,
    classify_change,
    carry_forward_missing_rows,
    eumetsat_pixel,
    goes_pixel,
    goes_view_score,
    meteosat_pixel,
    safe_analyze_patch,
)


def test_goes_latest_url_uses_timestamped_filename() -> None:
    page = (
        "https://cdn.star.nesdis.noaa.gov/GOES19/ABI/FD/02/"
        "20262081330_GOES19-ABI-FD-02-1808x1808.jpg "
        "https://cdn.star.nesdis.noaa.gov/GOES19/ABI/FD/02/"
        "20262081340_GOES19-ABI-FD-02-1808x1808.jpg"
    )
    url, observed = _goes_latest_url(page, GOES_PLATFORMS[0], "02")
    assert "20262081340" in url
    assert url.endswith("678x678.jpg")
    assert observed == datetime(2026, 7, 27, 13, 40, tzinfo=timezone.utc)


def test_meteosat_time_comes_from_layer_dimension() -> None:
    capabilities = b"""<?xml version="1.0"?>
    <WMS_Capabilities xmlns="http://www.opengis.net/wms">
      <Capability><Layer><Layer>
        <Name>mtg_fd:vis06_hrfi</Name>
        <Dimension name="time" default="2026-07-27T13:40:00Z">
          2026-07-27T13:00:00Z/2026-07-27T13:40:00Z/PT10M
        </Dimension>
      </Layer></Layer></Capability>
    </WMS_Capabilities>"""
    observed = _eumetsat_layer_time(capabilities, "mtg_fd:vis06_hrfi")
    assert observed == datetime(2026, 7, 27, 13, 40, tzinfo=timezone.utc)


def test_goes_projection_covers_american_control_cities() -> None:
    east = GOES_PLATFORMS[0]
    for lat, lon in (
        (40.7769, -73.8740),  # New York
        (30.1945, -97.6699),  # Austin
        (-23.4356, -46.4731),  # Sao Paulo
    ):
        projected = goes_pixel(
            east,
            width=678,
            height=678,
            lat=lat,
            lon=lon,
        )
        assert projected is not None
        x, y, margin = projected
        assert 0 <= x < 678
        assert 0 <= y < 678
        assert margin > 0


def test_goes_projection_rejects_far_side() -> None:
    east = GOES_PLATFORMS[0]
    assert goes_pixel(
        east,
        width=678,
        height=678,
        lat=35.5494,
        lon=139.7798,
    ) is None


def test_goes_platform_selection_prefers_nearest_subpoint() -> None:
    east, west = GOES_PLATFORMS
    assert goes_view_score(east, -79.6248) > goes_view_score(west, -79.6248)
    assert goes_view_score(west, -122.3088) > goes_view_score(east, -122.3088)


def test_meteosat_projection_is_linear_crs84() -> None:
    assert meteosat_pixel(
        width=1200,
        height=1200,
        lat=0.0,
        lon=0.0,
    ) == (600, 600, 1.0)
    assert meteosat_pixel(
        width=1200,
        height=1200,
        lat=48.9694,
        lon=2.4414,
    ) is not None
    assert meteosat_pixel(
        width=1200,
        height=1200,
        lat=1.3644,
        lon=103.9915,
    ) is None


def test_meteosat_rapid_scan_covers_europe_not_africa() -> None:
    assert eumetsat_pixel(
        width=1200,
        height=700,
        lat=48.9694,
        lon=2.4414,
        bbox=METEOSAT_RSS_BBOX,
    ) is not None
    assert eumetsat_pixel(
        width=1200,
        height=700,
        lat=-33.9648,
        lon=18.6017,
        bbox=METEOSAT_RSS_BBOX,
    ) is None


def test_visible_and_infrared_signals_are_not_confused() -> None:
    visible, visible_change = classify_change(
        15.0,
        48.0,
        channel="visible",
        solar_elevation=40.0,
        source_age_minutes=8.0,
    )
    infrared, infrared_change = classify_change(
        15.0,
        48.0,
        channel="infrared",
        solar_elevation=-20.0,
        source_age_minutes=8.0,
    )
    assert visible == "RAPID_CLEARING"
    assert infrared == "IR_PROXY_DECREASING"
    assert visible_change == infrared_change == -33.0


def test_unusable_station_patch_does_not_abort_world_cycle(monkeypatch) -> None:
    def reject_patch(*args, **kwargs):
        raise ValueError("station patch contains no usable satellite pixels")

    monkeypatch.setattr(
        "scripts.world_cloud_shadow.analyze_patch",
        reject_patch,
    )
    metrics, error = safe_analyze_patch(
        object(),
        center_x=10,
        center_y=20,
        radius=5,
    )
    assert metrics is None
    assert error == "ValueError: station patch contains no usable satellite pixels"


def test_recent_row_is_carried_but_marked_stale_after_source_error() -> None:
    now = datetime(2026, 7, 27, 14, 42, tzinfo=timezone.utc)
    rows: dict[str, dict] = {}
    unsupported = ["FACT"]
    carried = carry_forward_missing_rows(
        rows,
        unsupported,
        {
            "FACT": {
                "icao": "FACT",
                "observed_at_utc": "2026-07-27T14:10:00+00:00",
                "cloud_change_signal": "STABLE_OR_MIXED",
            }
        },
        now=now,
    )
    assert carried == ["FACT"]
    assert unsupported == []
    assert rows["FACT"]["cloud_change_signal"] == "STALE_CONTEXT_ONLY"
    assert rows["FACT"]["source_age_minutes"] == 32.0
    assert rows["FACT"]["carried_forward_after_source_error"] is True
