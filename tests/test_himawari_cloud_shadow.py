from datetime import datetime, timezone
from email.message import Message

from scripts.himawari_cloud_shadow import (
    REGIONS,
    SHADOW_CONTROL_STATIONS,
    analyze_patch,
    classify_change,
    fetch_latest_region,
    observed_time_from_headers,
    select_region,
    solar_elevation_deg,
    station_pixel,
)


class FakeCrop:
    def __init__(self, pixels):
        self._pixels = pixels

    def convert(self, _mode):
        return self

    def getdata(self):
        return self._pixels


class FakeImage:
    width = 21
    height = 21

    def __init__(self, pixels):
        self._pixels = pixels

    def crop(self, bounds):
        left, top, right, bottom = bounds
        count = (right - left) * (bottom - top)
        return FakeCrop(self._pixels[:count])


class FakeResponse:
    def __init__(self, data: bytes, modified: str):
        self._data = data
        self.headers = Message()
        self.headers["Last-Modified"] = modified

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return self._data


def test_regions_cover_priority_asian_control_stations():
    assert select_region(14.5086, 121.0198).code == "se2"  # Manila
    assert select_region(1.3644, 103.9915).code == "se3"  # Singapore
    assert select_region(22.6393, 113.8107).code == "se2"  # Shenzhen
    assert select_region(35.5494, 139.7798).code == "jpn"  # Tokyo
    assert select_region(30.5785, 103.9471).code == "ca1"  # Chengdu
    assert select_region(23.3924, 113.2990).code == "se2"  # Guangzhou
    assert SHADOW_CONTROL_STATIONS["ZGGG"]["lat"] == 23.3924


def test_station_pixel_uses_region_bounds_without_crossing_image():
    region = next(item for item in REGIONS if item.code == "se2")
    x, y = station_pixel(
        region,
        width=701,
        height=601,
        lat=15.0,
        lon=122.5,
    )
    assert (x, y) == (350, 300)


def test_patch_masks_green_map_overlay_and_measures_bright_cloud_proxy():
    pixels = (
        [(200, 200, 200)] * 5
        + [(40, 40, 40)] * 2
        + [(0, 255, 0)] * 2
    )
    result = analyze_patch(
        FakeImage(pixels),
        center_x=10,
        center_y=10,
        radius=1,
    )
    assert result["valid_pixels"] == 7
    assert result["masked_overlay_pixels"] == 2
    assert result["bright_cloud_proxy_pct"] == 71.429


def test_change_classifier_is_advisory_and_requires_daylight_freshness():
    assert classify_change(
        30,
        60,
        solar_elevation=55,
        source_age_minutes=8,
    ) == ("RAPID_CLEARING", -30)
    assert classify_change(
        30,
        60,
        solar_elevation=5,
        source_age_minutes=8,
    ) == ("LOW_SUN_CONTEXT_ONLY", -30)
    assert classify_change(
        30,
        60,
        solar_elevation=55,
        source_age_minutes=18,
    ) == ("STALE_CONTEXT_ONLY", -30)


def test_jma_slot_maps_to_scan_end_and_fetch_rejects_old_recycled_slots():
    modified = datetime(2026, 7, 27, 4, 13, tzinfo=timezone.utc)
    assert observed_time_from_headers("0350", modified) == datetime(
        2026,
        7,
        27,
        4,
        0,
        tzinfo=timezone.utc,
    )

    calls = []

    def opener(request, timeout):
        calls.append((request.full_url, timeout))
        return FakeResponse(
            b"jpeg",
            "Mon, 27 Jul 2026 04:13:25 GMT",
        )

    region = next(item for item in REGIONS if item.code == "se2")
    row = fetch_latest_region(
        region,
        now=datetime(2026, 7, 27, 4, 14, tzinfo=timezone.utc),
        timeout=3,
        opener=opener,
    )
    assert row["slot"] == "0400"
    assert row["observed_at_utc"] == "2026-07-27T04:10:00+00:00"
    assert row["source_age_minutes"] == 4.0
    assert len(calls) == 2


def test_solar_elevation_is_high_near_manila_local_noon():
    elevation = solar_elevation_deg(
        datetime(2026, 7, 27, 4, 0, tzinfo=timezone.utc),
        14.5086,
        121.0198,
    )
    assert elevation > 65
