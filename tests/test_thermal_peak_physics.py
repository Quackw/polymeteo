from datetime import datetime, timezone

from analysis.thermal_peak_physics import seasonal_summer_factor, thermal_lag_prior


def test_northern_lag_is_longer_in_local_summer() -> None:
    summer = thermal_lag_prior(
        latitude=40.0,
        local_datetime=datetime(2026, 6, 21, tzinfo=timezone.utc),
    )
    winter = thermal_lag_prior(
        latitude=40.0,
        local_datetime=datetime(2026, 12, 21, tzinfo=timezone.utc),
    )
    assert summer.hemisphere == "north"
    assert summer.thermal_lag_h > winter.thermal_lag_h
    assert summer.decision_influence is False


def test_southern_lag_is_longer_in_local_summer() -> None:
    january = thermal_lag_prior(
        latitude=-34.8,
        local_datetime=datetime(2026, 1, 15, tzinfo=timezone.utc),
    )
    july = thermal_lag_prior(
        latitude=-34.8,
        local_datetime=datetime(2026, 7, 15, tzinfo=timezone.utc),
    )
    assert january.hemisphere == "south"
    assert january.thermal_lag_h > july.thermal_lag_h


def test_seasons_are_opposite_between_hemispheres() -> None:
    assert seasonal_summer_factor(172, 45.0) > 0.99
    assert seasonal_summer_factor(172, -34.0) < 0.01
