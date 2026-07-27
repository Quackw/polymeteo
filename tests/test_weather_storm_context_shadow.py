from __future__ import annotations

from datetime import datetime, timezone

import pytest

from scripts.aviation_weather_shadow import (
    merge_cutoff_safe_storm_context,
    without_new_weather_context,
)
from scripts.weather_storm_context_pull import validate
from scripts.weather_storm_context_shadow import (
    _center_echo_metrics,
    _center_opaque_fraction,
    haversine_km,
    radar_radius_px,
    satellite_precipitation_change_signal,
)
from core.aviation_weather_decision import AviationWeatherSnapshot


class FakeImage:
    def __init__(self, width: int, height: int, opaque: set[tuple[int, int]]):
        self.size = (width, height)
        self.opaque = opaque

    def getpixel(self, point: tuple[int, int]):
        return (255, 20, 5, 255) if point in self.opaque else (0, 0, 0, 0)


def test_echo_metrics_only_count_pixels_inside_radius():
    image = FakeImage(11, 11, {(5, 5), (6, 5), (10, 10)})
    metrics = _center_echo_metrics(image, radius_px=2)
    assert metrics["echo_pixels"] == 2
    assert metrics["echo_present"] is True
    assert metrics["echo_fraction"] > 0


def test_coverage_mask_treats_opaque_as_unavailable():
    image = FakeImage(9, 9, {(4, 4)})
    fraction = _center_opaque_fraction(image, radius_px=2)
    assert 0 < fraction < 0.5


def test_geographic_helpers_are_bounded():
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.2, abs=0.3)
    assert 2 <= radar_radius_px(50, zoom=7, radius_km=30) <= 100


def test_satellite_precipitation_change_is_descriptive_only():
    assert satellite_precipitation_change_signal(
        rate_mm_h=3.0,
        current_fraction=0.40,
        previous_fraction=0.20,
    ) == "precipitation_at_station_intensifying"
    assert satellite_precipitation_change_signal(
        rate_mm_h=0.0,
        current_fraction=0.15,
        previous_fraction=0.03,
    ) == "nearby_precipitation_growing_or_approaching"
    assert satellite_precipitation_change_signal(
        rate_mm_h=0.0,
        current_fraction=0.0,
        previous_fraction=0.0,
    ) == "dry_near_station"


def test_storm_context_is_attached_only_before_book_cutoff():
    row = {
        "captured_at_utc": "2026-07-27T16:20:00+00:00",
        "model_features": {"aviation_weather": {}},
    }
    context = {
        "source_cutoff_utc": "2026-07-27T16:19:00+00:00",
        "radar_observed_at_utc": "2026-07-27T16:10:00+00:00",
        "radar_coverage_available": True,
        "radar_echo_fraction": 0.2,
        "radar_echo_present": True,
        "radar_source": "radar",
        "satellite_precipitation_observed_at_utc": (
            "2026-07-27T16:10:00+00:00"
        ),
        "satellite_precipitation_coverage_available": True,
        "satellite_precipitation_rate_mm_h": 1.5,
        "satellite_precipitation_quality_index": 91,
        "satellite_precipitation_nearby_fraction": 0.3,
        "satellite_precipitation_nearby_present": True,
        "satellite_precipitation_change_signal": (
            "precipitation_at_station_intensifying"
        ),
        "satellite_precipitation_source": "satellite",
        "lightning_observed_at_utc": "2026-07-27T16:15:00+00:00",
        "lightning_activity_nearby": True,
        "lightning_flashes_nearby": 3,
        "lightning_coordinates_available": True,
        "lightning_coverage_reason": "goes_glm",
        "lightning_source": "glm",
    }
    merged = merge_cutoff_safe_storm_context(row, context)
    physics = merged["model_features"]["aviation_weather"]
    assert physics["radar_echo_present"] is True
    assert physics["satellite_precipitation_rate_mm_h"] == 1.5
    assert physics["satellite_precipitation_age_minutes"] == 10
    assert physics["lightning_flashes_nearby"] == 3
    assert physics["lightning_age_minutes"] == 5

    future = dict(context, source_cutoff_utc="2026-07-27T16:21:00+00:00")
    assert merge_cutoff_safe_storm_context(row, future) == row


def test_baseline_removes_storm_diagnostics():
    snapshot = AviationWeatherSnapshot(
        city="Miami",
        icao="KMIA",
        local_date="2026-07-27",
        observed_at_utc="2026-07-27T16:00:00+00:00",
        source_cutoff_utc="2026-07-27T16:05:00+00:00",
        radar_coverage_available=True,
        radar_echo_present=True,
        radar_echo_fraction=0.4,
        satellite_precipitation_coverage_available=True,
        satellite_precipitation_rate_mm_h=2.0,
        satellite_precipitation_nearby_present=True,
        lightning_coordinates_available=True,
        lightning_activity_nearby=True,
        lightning_flashes_nearby=8,
    )
    baseline = without_new_weather_context(snapshot)
    assert baseline.radar_echo_present is False
    assert baseline.satellite_precipitation_rate_mm_h is None
    assert baseline.satellite_precipitation_nearby_present is False
    assert baseline.lightning_activity_nearby is False
    assert baseline.lightning_flashes_nearby is None


def test_pull_contract_rejects_non_shadow_payload():
    valid = {
        "schema_version": "weather_storm_context_shadow_v1",
        "rows": {},
        "safety": {
            "shadow_only": True,
            "paper_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_limits_changed": False,
            "live_flags_changed": False,
        },
    }
    validate(valid)
    invalid = {**valid, "safety": {**valid["safety"], "orders_sent": True}}
    with pytest.raises(ValueError):
        validate(invalid)
