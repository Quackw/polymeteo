from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")

from scripts.ltac_operational_nowcast_helpers import (
    circular_diff_deg,
    factor_summary,
    safe_bool,
    season_from_month,
    weather_contains,
    write_report,
)


def test_season_from_month_and_weather_helpers():
    assert season_from_month(1) == "winter"
    assert season_from_month(4) == "spring"
    assert season_from_month(7) == "summer"
    assert season_from_month(10) == "autumn"
    assert weather_contains("br ra", ["BR"])
    assert not weather_contains(None, ["BR"])


def test_circular_diff_and_safe_bool():
    assert circular_diff_deg(350, 10) == -20.0
    assert circular_diff_deg(10, 350) == 20.0
    parsed = safe_bool(pd.Series(["true", "false", None, "other"]))
    assert parsed.tolist() == [True, False, False, False]


def test_factor_summary_and_report(tmp_path: Path):
    importance_df = pd.DataFrame(
        [
            {"forecast_hour_local": 6, "importance_type": "random_forest_permutation", "feature": "a", "importance": 0.6},
            {"forecast_hour_local": 6, "importance_type": "random_forest_permutation", "feature": "b", "importance": 0.2},
            {"forecast_hour_local": 12, "importance_type": "random_forest_permutation", "feature": "c", "importance": 0.9},
        ]
    )
    summary = factor_summary(importance_df)
    assert list(summary["feature"]) == ["a", "b", "c"]

    report_path = tmp_path / "ltac_report.md"
    obs_path = tmp_path / "obs.csv"
    pd.DataFrame([{"c1": 1, "c2": 2}]).to_csv(obs_path, index=False)
    quality_df = pd.DataFrame([{"check": "valid_tmax_days", "value": 123}])
    source_df = pd.DataFrame([{"metric": "air_temperature_c", "mae": 0.1}])
    daily = pd.DataFrame(
        [
            {
                "valid_tmax_day": True,
                "tmax_hour_local": 14.0,
                "forecast_hour_local": 12,
                "month": 6,
                "date_local": "2025-06-01",
                "tmax_time_local": "14:00",
                "season": "summer",
                "tmax_c": 31.0,
            }
        ]
    )
    descriptive = {
        "distribution": pd.DataFrame(
            [
                {"stat": "median", "value": 30.0},
                {"stat": "p05", "value": 24.0},
                {"stat": "p95", "value": 36.0},
            ]
        )
    }
    summary_df = pd.DataFrame(
        [
            {"forecast_hour_local": 6, "model": "ridge", "mae_c": 1.5, "rmse_c": 2.0, "bias_c": 0.1},
            {"forecast_hour_local": 12, "model": "ridge", "mae_c": 0.9, "rmse_c": 1.2, "bias_c": -0.1},
        ]
    )
    pdp_df = pd.DataFrame(
        [
            {
                "forecast_hour_local": 12,
                "feature": "temp",
                "grid_min": 20.0,
                "grid_max": 30.0,
                "delta_pd": 1.0,
            }
        ]
    )
    write_report(
        report_path=report_path,
        obs_path=obs_path,
        quality_df=quality_df,
        source_df=source_df,
        descriptive=descriptive,
        daily=daily,
        summary_df=summary_df,
        importance_df=importance_df,
        pdp_df=pdp_df,
    )
    text = report_path.read_text(encoding="utf-8")
    assert "LTAC operational Tmax nowcasting workflow" in text
    assert "06:00 `ridge`" in text
    assert "12:00 `temp`" in text
