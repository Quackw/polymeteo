from __future__ import annotations

import pytest

pd = pytest.importorskip("pandas")

from scripts.ltac_contract_support import (
    build_coverage_audit,
    checkpoint_group_masks,
    classify_coverage,
    coverage_for_dates,
    periodize_dates,
)


def test_coverage_for_dates_handles_empty_and_range() -> None:
    assert coverage_for_dates(pd.Series([], dtype="object")) == (None, None)
    start, end = coverage_for_dates(pd.Series(["2026-01-02", "2026-01-01", None]))
    assert start == "2026-01-01"
    assert end == "2026-01-02"


def test_classify_coverage_distinguishes_required_and_optional_groups() -> None:
    assert classify_coverage("temperature", 0.96) == "valid"
    assert classify_coverage("temperature", 0.81) == "marginal"
    assert classify_coverage("temperature", 0.79) == "invalid"
    assert classify_coverage("gust", 0.61) == "valid"
    assert classify_coverage("gust", 0.31) == "marginal"
    assert classify_coverage("gust", 0.10) == "invalid"


def test_checkpoint_group_masks_use_snapshot_fallback_and_quarantine_gust() -> None:
    hist = pd.DataFrame(
        [
            {
                "h06_temp_c": 20.0,
                "h06_dew_point_c": 10.0,
                "h06_slp_hpa": 1000.0,
                "h06_wind_speed_kt": None,
                "h06_wind_speed_kt_snap": 8.0,
                "h06_cloud_fraction": None,
                "h06_cloud_fraction_snap": 0.4,
                "h06_ceiling_ft": None,
                "h06_visibility_km": 10.0,
            }
        ]
    )
    masks = checkpoint_group_masks(hist, 6)
    assert bool(masks["wind"].iloc[0]) is True
    assert bool(masks["cloud_ceiling"].iloc[0]) is True
    assert bool(masks["gust"].iloc[0]) is False


def test_build_coverage_audit_returns_expected_sections() -> None:
    obs = pd.DataFrame(
        [
            {
                "timestamp_local": "2026-01-01T06:00:00",
                "air_temperature_c": 21.0,
                "dew_point_c": 10.0,
                "pressure_reference_hpa": 1002.0,
                "wind_speed_kt": 6.0,
                "cloud_fraction": 0.5,
                "ceiling_ft": 3000.0,
                "visibility_km": 8.0,
                "gust_kt": 12.0,
            }
        ]
    )
    hist = pd.DataFrame(
        [
            {
                "date_local": "2026-01-01",
                "h06_temp_c": 21.0,
                "h06_dew_point_c": 10.0,
                "h06_slp_hpa": 1001.0,
                "h06_wind_speed_kt": 7.0,
                "h06_cloud_fraction": 0.4,
                "h06_ceiling_ft": 3500.0,
                "h06_visibility_km": 9.0,
                "h09_temp_c": 22.0,
                "h09_dew_point_c": 11.0,
                "h09_slp_hpa": 1000.0,
                "h09_wind_speed_kt": 8.0,
                "h09_cloud_fraction": 0.5,
                "h09_ceiling_ft": 3200.0,
                "h09_visibility_km": 9.0,
                "h12_temp_c": 24.0,
                "h12_dew_point_c": 12.0,
                "h12_slp_hpa": 999.0,
                "h12_wind_speed_kt": 9.0,
                "h12_cloud_fraction": 0.6,
                "h12_ceiling_ft": 3000.0,
                "h12_visibility_km": 10.0,
            }
        ]
    )
    audit = build_coverage_audit(obs, hist)
    assert set(audit) == {
        "obs_yearly",
        "obs_monthly",
        "checkpoint_overall",
        "checkpoint_yearly",
        "checkpoint_monthly",
    }
    assert not audit["checkpoint_overall"].empty


def test_periodize_dates_supports_year_and_month() -> None:
    series = pd.Series(["2026-01-15T06:00:00", "2026-02-20T07:00:00"])
    assert periodize_dates(series, "year").tolist() == ["2026", "2026"]
    assert periodize_dates(series, "month").tolist() == ["2026-01", "2026-02"]
