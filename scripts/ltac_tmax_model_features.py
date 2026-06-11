"""Model feature contracts for LTAC historical Tmax analysis.

The lists are intentionally data-only: importing this module must not download
sources, touch runtime files, or train models.
"""

from __future__ import annotations

from typing import List


MODEL_FEATURE_COLUMNS: List[str] = [
    "month",
    "day_of_year",
    "daylength_hours",
    "h06_temp_c",
    "h09_temp_c",
    "h12_temp_c",
    "h06_dew_point_depression_c",
    "h09_dew_point_depression_c",
    "h12_dew_point_depression_c",
    "temp_rise_06_09_c",
    "temp_rise_09_12_c",
    "temp_rise_06_12_c",
    "h09_temp_trend_60m_c",
    "h12_temp_trend_60m_c",
    "h12_temp_trend_120m_c",
    "pressure_change_06_09_hpa",
    "pressure_change_09_12_hpa",
    "h09_pressure_trend_60m_hpa",
    "h12_pressure_trend_60m_hpa",
    "morning_wind_speed_kt_mean",
    "h09_wind_speed_kt",
    "h12_wind_speed_kt",
    "morning_cloud_fraction_mean",
    "morning_cloud_fraction_max",
    "h09_cloud_fraction",
    "h12_cloud_fraction",
    "cloud_change_09_12",
    "morning_visibility_km_mean",
    "morning_visibility_km_min",
    "h09_visibility_km",
    "h12_visibility_km",
    "prev_day_tmax_c",
    "prev_day_tmin_c",
    "prev_day_range_c",
    "obs_count_morning",
    "obs_count_afternoon",
    "morning_haze_flag",
    "morning_precip_flag",
    "clear_sky_morning_flag",
    "cloudy_morning_flag",
    "h09_wind_sector",
    "h12_wind_sector",
]

CATEGORICAL_FEATURE_COLUMNS = ("h09_wind_sector", "h12_wind_sector")
