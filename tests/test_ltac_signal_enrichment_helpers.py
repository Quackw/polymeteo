import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")

from scripts.ltac_signal_enrichment_helpers import (
    add_checkpoint_enrichment_features,
    add_rolling_enrichment_features,
    apply_analog_blend,
    checkpoint_group_definitions,
    current_anchor_predict,
    hour_anchor_predict,
    interval_summary,
    metric_block,
    rolling_group_definitions,
    safe_speed_dir,
    scenario_frame,
)


def test_metric_block_and_interval_summary():
    block = metric_block([1.0, 2.0], [1.5, 2.5])
    assert block["mae_c"] == 0.5
    assert block["medae_c"] == 0.5

    summary = interval_summary(
        y_true=[1.0, 2.0],
        point_pred=[1.0, 2.0],
        train_residuals_by_fold=[np.array([-0.5, 0.5]), np.array([-0.25, 0.25])],
        fold_sizes=[1, 1],
    )
    assert 0.0 <= summary["interval_80_coverage"] <= 1.0
    assert summary["interval_mean_width_c"] > 0.0


def test_speed_dir_and_anchor_predictors():
    east, north = safe_speed_dir(
        pd.Series([10.0, 10.0]),
        pd.Series([90.0, 0.0]),
    )
    assert np.allclose(east, np.array([10.0, 0.0]), atol=1e-6)
    assert np.allclose(north, np.array([0.0, 10.0]), atol=1e-6)

    train = pd.DataFrame(
        [
            {"month": 6, "h12_temp_c": 24.0, "current_temp_c": 24.0, "update_hour_local": 13, "tmax_c": 27.0},
            {"month": 6, "h12_temp_c": 25.0, "current_temp_c": 25.0, "update_hour_local": 13, "tmax_c": 28.0},
            {"month": 7, "h12_temp_c": 28.0, "current_temp_c": 28.0, "update_hour_local": 14, "tmax_c": 31.0},
        ]
    )
    test = pd.DataFrame(
        [{"month": 6, "h12_temp_c": 26.0, "current_temp_c": 26.0, "update_hour_local": 13, "tmax_c": 29.0}]
    )

    _, hour_pred = hour_anchor_predict(train, test, hour=12)
    _, current_pred = current_anchor_predict(train, test)
    assert np.allclose(hour_pred, np.array([29.0]))
    assert np.allclose(current_pred, np.array([29.0]))


def test_checkpoint_and_rolling_enrichment_features():
    checkpoint = pd.DataFrame(
        [
            {
                "month": 6,
                "daylength_hours": 15.0,
                "sunrise_hour_local": 5.0,
                "prev_day_tmax_c": 26.0,
                "tmax_hour_local": 15.0,
                "h12_temp_c": 24.0,
                "h12_cloud_fraction": 0.2,
                "h12_visibility_km": 10.0,
                "h12_ceiling_ft": 9000.0,
                "h12_wind_speed_kt": 10.0,
                "h12_wind_direction_deg": 90.0,
                "h12_haze_flag": False,
                "h12_cloudy_flag": False,
                "h12_cloud_trend_strength": 0.1,
                "h12_deviation_from_typical_curve_c": 1.0,
                "h12_heating_rate_since_sunrise_c_per_hr": 1.2,
                "h12_temperature_flattening_score": 0.2,
                "h12_wind_regime_class": "steady",
                "h12_pressure_tendency_class": "falling",
                "tmax_c": 29.0,
            }
        ]
    )
    out = add_checkpoint_enrichment_features(checkpoint, reference_df=checkpoint, hour=12)
    assert "h12_cloud_suppression_index" in out.columns
    assert "h12_wind_eastness_kt" in out.columns
    assert out.loc[0, "h12_phase_progress_to_peak"] >= 0.0

    rolling = pd.DataFrame(
        [
            {
                "date_local": "2026-06-01",
                "month": 6,
                "daylength_hours": 15.0,
                "prev_day_tmax_c": 26.0,
                "update_hour_local": 14,
                "time_since_sunrise_hours": 8.0,
                "current_temp_c": 27.0,
                "current_cloud_fraction": 0.1,
                "current_visibility_km": 12.0,
                "current_ceiling_ft": 10000.0,
                "current_haze_flag": False,
                "current_cloudy_flag": False,
                "cloud_trend_strength": 0.0,
                "current_wind_speed_kt": 8.0,
                "current_wind_direction_deg": 180.0,
                "deviation_from_typical_curve_c": 0.5,
                "tmax_c": 30.0,
            }
        ]
    )
    rolling_out = add_rolling_enrichment_features(rolling, reference_df=rolling)
    assert "cloud_suppression_index" in rolling_out.columns
    assert "wind_northness_kt" in rolling_out.columns
    assert "phase_progress_to_peak" in rolling_out.columns


def test_group_definitions_scenario_frame_and_analog_blend():
    checkpoint_groups = checkpoint_group_definitions(12, ["month", "h12_temp_c"])
    rolling_groups = rolling_group_definitions(["month", "current_temp_c"])
    assert "seasonal_climo" in checkpoint_groups
    assert "cloud_suppression" in rolling_groups

    frame = pd.DataFrame(
        [
            {
                "date_local": "2026-06-01",
                "tmax_c": 30.0,
                "day_type": "clear_rebound",
                "analog_top3_mean_tmax_c": 29.5,
                "analog_similarity_best": 0.9,
                "analog_top5_std_tmax_c": 0.8,
            }
        ]
    )
    scenario = scenario_frame(frame.rename(columns={"day_type": "label"}), label_col="label")
    assert "scenario_class" in scenario.columns

    blended = apply_analog_blend(np.array([30.0]), frame)
    assert blended.shape == (1,)
