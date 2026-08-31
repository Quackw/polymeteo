import datetime as dt

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")

from scripts.ltac_postnoon_modeling import (
    augment_history_with_14,
    feature_set_14,
    fit_checkpoint_artifact,
    fit_rolling_artifact,
    learned_feature_ranking,
    predict_checkpoint_artifact,
    predict_rolling_artifact,
    rolling_feature_columns,
)
from scripts.ltac_today_nowcast import LOCAL_TZ


def test_checkpoint_feature_export_is_the_canonical_function():
    from scripts.ltac_today_nowcast import feature_sets
    from scripts.ltac_today_nowcast_features import feature_sets as canonical

    assert feature_sets is canonical


def test_augment_history_with_14_adds_checkpoint_columns():
    hist = pd.DataFrame(
        [
            {
                "date_local": dt.date(2026, 6, 1),
                "month": 6,
                "day_of_year": 152,
                "season": "summer",
                "daylength_hours": 15.0,
                "prev_day_tmax_c": 26.0,
                "prev_day_tmin_c": 17.0,
                "prev_day_range_c": 9.0,
                "h06_temp_c": 18.0,
                "h09_temp_c": 21.0,
                "h12_temp_c": 24.0,
                # Existing upstream daily-feature builder supplies this field
                # before the post-noon augmentation (24 - 21 degrees).
                "temp_rise_09_12_c": 3.0,
                "sunrise_hour_local": 6.0,
                "h12_slp_hpa": 1010.0,
                "h12_cloud_fraction": 0.2,
                "h12_visibility_km": 10.0,
                "h12_ceiling_ft": 9000.0,
                "h12_wind_speed_kt": 8.0,
                "h12_wind_direction_deg": 180.0,
                "tmax_c": 28.0,
            }
        ]
    )
    obs = pd.DataFrame(
        [
            {
                "date_local": dt.date(2026, 6, 1),
                "timestamp_local": pd.Timestamp(dt.datetime(2026, 6, 1, 13, 55, tzinfo=LOCAL_TZ)),
                "air_temperature_c": 26.0,
                "dew_point_c": 16.0,
                "dew_point_depression_c": 10.0,
                "pressure_reference_hpa": 1009.0,
                "wind_speed_kt": 9.0,
                "wind_direction_deg": 190.0,
                "wind_sector": "S",
                "visibility_km": 12.0,
                "cloud_fraction": 0.1,
                "ceiling_ft": 10000.0,
                "temp_trend_30m_c": 0.3,
                "temp_trend_60m_c": 0.7,
                "temp_trend_120m_c": 1.4,
                "pressure_trend_30m_hpa": -0.1,
                "pressure_trend_60m_hpa": -0.2,
                "pressure_trend_120m_hpa": -0.4,
                "present_weather_codes": "",
            }
        ]
    )

    out = augment_history_with_14(hist, obs)

    assert "h14_temp_c" in out.columns
    assert out.loc[0, "h14_temp_c"] == 26.0
    assert out.loc[0, "max_temp_so_far_14_c"] == 26.0
    assert out.loc[0, "temp_rise_12_14_c"] == 2.0
    assert out.loc[0, "tmax_residual_from_h14"] == 2.0
    assert out.loc[0, "h14_temperature_flattening_score"] == pytest.approx(1 / 3)
    assert out.loc[0, "h14_heating_rate_since_sunrise_c_per_hr"] == 1.0


def test_checkpoint_artifacts_cover_monthly_persistence_and_hour_anchor():
    train = pd.DataFrame(
        [
            {"month": 6, "prev_day_tmax_c": 25.0, "h14_temp_c": 24.0, "tmax_c": 28.0},
            {"month": 6, "prev_day_tmax_c": 27.0, "h14_temp_c": 26.0, "tmax_c": 30.0},
            {"month": 7, "prev_day_tmax_c": 29.0, "h14_temp_c": 28.0, "tmax_c": 32.0},
        ]
    )
    frame = pd.DataFrame(
        [{"month": 6, "prev_day_tmax_c": 26.0, "h14_temp_c": 25.0}]
    )

    monthly = fit_checkpoint_artifact(train, 14, "monthly_climatology", [])
    persistence = fit_checkpoint_artifact(train, 14, "persistence_prev_day", [])
    hour_anchor = fit_checkpoint_artifact(train, 14, "hour_anchor_h14", [])

    assert predict_checkpoint_artifact(monthly, frame).tolist() == [29.0]
    assert predict_checkpoint_artifact(persistence, frame).tolist() == [26.0]
    assert predict_checkpoint_artifact(hour_anchor, frame).tolist() == [29.0]


def test_feature_and_rolling_helpers_return_only_available_columns():
    hist14 = pd.DataFrame(
        [
            {
                "month": 6,
                "h12_temp_c": 24.0,
                "h14_temp_c": 26.0,
                "h14_temp_trend_30m_c": 0.3,
                "temp_rise_12_14_c": 2.0,
                "max_temp_so_far_14_c": 26.0,
                "obs_count_to_14": 4,
                "h14_heating_rate_since_sunrise_c_per_hr": 1.0,
                "h14_temperature_flattening_score": 0.2,
                "h14_day_type_label": "clear",
            }
        ]
    )
    rolling = pd.DataFrame(
        [
            {
                "month": 6,
                "day_of_year": 152,
                "season": "summer",
                "daylength_hours": 15.0,
                "prev_day_tmax_c": 25.0,
                "prev_day_tmin_c": 17.0,
                "prev_day_range_c": 8.0,
                "h09_temp_c": 21.0,
                "h12_temp_c": 24.0,
                "h12_dew_point_depression_c": 8.0,
                "h06_temp_c": 18.0,
                "update_hour_local": 14,
                "minutes_since_noon": 120.0,
                "obs_age_minutes": 5.0,
                "time_since_sunrise_hours": 7.0,
                "hours_to_sunset": 4.0,
                "current_temp_c": 26.0,
                "current_dew_point_c": 16.0,
                "current_dew_point_depression_c": 10.0,
                "current_slp_hpa": 1009.0,
                "current_wind_speed_kt": 9.0,
                "current_wind_direction_deg": 190.0,
                "current_wind_sector": "S",
                "current_visibility_km": 12.0,
                "current_cloud_fraction": 0.1,
                "current_ceiling_ft": 10000.0,
                "current_temp_trend_30m_c": 0.3,
                "current_temp_trend_60m_c": 0.7,
                "current_temp_trend_120m_c": 1.4,
                "current_pressure_trend_30m_hpa": -0.1,
                "current_pressure_trend_60m_hpa": -0.2,
                "current_pressure_trend_120m_hpa": -0.4,
                "current_precip_flag": False,
                "current_haze_flag": False,
                "current_clear_flag": True,
                "current_cloudy_flag": False,
                "max_temp_so_far_c": 26.0,
                "obs_count_so_far": 5,
                "temp_rise_12_now_c": 2.0,
                "temp_rise_09_now_c": 5.0,
                "temp_rise_since_12_rate_c_per_hr": 1.0,
                "pressure_change_12_now_hpa": -1.0,
                "cloud_change_12_now": -0.1,
                "visibility_change_12_now_km": 2.0,
                "ceiling_change_12_now_ft": 1000.0,
                "wind_speed_change_12_now_kt": 1.0,
                "wind_turn_12_now_deg": 10.0,
                "heating_rate_since_sunrise_c_per_hr": 1.1,
                "temperature_flattening_score": 0.2,
                "cloud_trend_strength": -0.1,
                "wind_regime_class": "steady",
                "pressure_tendency_class": "falling",
                "day_type_label": "clear",
                "tmax_c": 29.0,
            }
        ]
    )

    features14 = feature_set_14(hist14)
    roll_features = rolling_feature_columns(rolling)

    assert "h14_temp_c" in features14
    assert "temp_rise_12_14_c" in features14
    assert "current_temp_c" in roll_features
    assert "temperature_flattening_score" in roll_features


def test_current_anchor_rolling_artifact_and_non_sklearn_ranking():
    rolling = pd.DataFrame(
        [
            {"update_hour_local": 13, "month": 6, "current_temp_c": 24.0, "tmax_c": 27.0},
            {"update_hour_local": 13, "month": 6, "current_temp_c": 25.0, "tmax_c": 28.0},
            {"update_hour_local": 14, "month": 6, "current_temp_c": 26.0, "tmax_c": 29.0},
        ]
    )
    artifact = fit_rolling_artifact(rolling, "current_anchor", [])
    frame = pd.DataFrame([{"update_hour_local": 13, "month": 6, "current_temp_c": 27.0}])

    preds = predict_rolling_artifact(artifact, frame)
    ranking = learned_feature_ranking(artifact, rolling, "current_anchor")

    assert np.allclose(preds, np.array([30.0]))
    assert ranking.empty
