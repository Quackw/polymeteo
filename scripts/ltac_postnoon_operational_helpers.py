from __future__ import annotations

from datetime import date, datetime, time
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def build_current_14_row(
    recent_obs: pd.DataFrame,
    current_local_dt: datetime,
    current_row_12: pd.DataFrame,
    *,
    local_tz,
    latest_before_timestamp: Callable[..., Optional[pd.Series]],
    snapshot_payload: Callable[[str, Optional[pd.Series]], Dict[str, object]],
    circular_diff_deg: Callable[[object, object], float],
    augment_checkpoint_history: Callable[..., pd.DataFrame],
) -> pd.DataFrame:
    row = current_row_12.copy()
    local_date = current_local_dt.date()
    today = recent_obs[recent_obs["date_local"] == local_date].copy().sort_values("timestamp_local")
    target_ts = pd.Timestamp(datetime.combine(local_date, time(14, 0), tzinfo=local_tz))
    snap = latest_before_timestamp(today, target_ts, tolerance_minutes=45) if current_local_dt.hour >= 14 else None
    for key, value in snapshot_payload("h14", snap).items():
        row.loc[row.index[0], key] = value

    upto_14 = today[today["timestamp_local"] <= target_ts].copy()
    row.loc[row.index[0], "max_temp_so_far_14_c"] = upto_14["air_temperature_c"].max() if not upto_14.empty else np.nan
    row.loc[row.index[0], "obs_count_to_14"] = int(len(upto_14))
    row.loc[row.index[0], "temp_rise_12_14_c"] = row.iloc[0]["h14_temp_c"] - row.iloc[0]["h12_temp_c"]
    row.loc[row.index[0], "temp_rise_09_14_c"] = row.iloc[0]["h14_temp_c"] - row.iloc[0]["h09_temp_c"]
    row.loc[row.index[0], "temp_rise_06_14_c"] = row.iloc[0]["h14_temp_c"] - row.iloc[0]["h06_temp_c"]
    row.loc[row.index[0], "pressure_change_12_14_hpa"] = row.iloc[0]["h14_slp_hpa"] - row.iloc[0]["h12_slp_hpa"]
    row.loc[row.index[0], "cloud_change_12_14"] = row.iloc[0]["h14_cloud_fraction"] - row.iloc[0]["h12_cloud_fraction"]
    row.loc[row.index[0], "visibility_change_12_14_km"] = row.iloc[0]["h14_visibility_km"] - row.iloc[0]["h12_visibility_km"]
    row.loc[row.index[0], "ceiling_change_12_14_ft"] = row.iloc[0]["h14_ceiling_ft"] - row.iloc[0]["h12_ceiling_ft"]
    row.loc[row.index[0], "wind_speed_change_12_14_kt"] = row.iloc[0]["h14_wind_speed_kt"] - row.iloc[0]["h12_wind_speed_kt"]
    row.loc[row.index[0], "wind_turn_12_14_deg"] = circular_diff_deg(row.iloc[0]["h14_wind_direction_deg"], row.iloc[0]["h12_wind_direction_deg"])
    row = augment_checkpoint_history(row, 14)
    return row


def build_current_rolling_row(
    recent_obs: pd.DataFrame,
    current_local_dt: datetime,
    checkpoint_row_14: pd.DataFrame,
    *,
    local_tz,
    sunrise_sunset_for: Callable[[date], tuple[pd.Timestamp, pd.Timestamp]],
    weather_contains: Callable[[object, List[str]], bool],
    circular_diff_deg: Callable[[object, object], float],
    augment_rolling_frame: Callable[..., pd.DataFrame],
) -> Tuple[Optional[pd.DataFrame], Dict[str, object]]:
    local_date = current_local_dt.date()
    today = recent_obs[recent_obs["date_local"] == local_date].copy().sort_values("timestamp_local")
    if today.empty:
        return None, {}

    latest = today[today["timestamp_local"] <= pd.Timestamp(current_local_dt)].copy()
    if latest.empty:
        return None, {}
    snap = latest.iloc[-1]
    sunrise_dt, sunset_dt = sunrise_sunset_for(local_date)
    upto = today[today["timestamp_local"] <= snap["timestamp_local"]].copy()
    row = checkpoint_row_14.iloc[0]

    current_precip_flag = weather_contains(snap["present_weather_codes"], ["RA", "SN", "DZ", "SH", "TS", "FZ"])
    current_haze_flag = weather_contains(snap["present_weather_codes"], ["BR", "FG", "HZ", "FU", "DU", "SA"]) or (
        pd.notna(snap["visibility_km"]) and snap["visibility_km"] < 6.0
    )
    current_clear_flag = (
        pd.notna(snap["cloud_fraction"])
        and snap["cloud_fraction"] <= 0.20
        and (pd.isna(snap["ceiling_ft"]) or snap["ceiling_ft"] >= 8000.0)
        and not current_precip_flag
    )
    current_cloudy_flag = (
        (pd.notna(snap["cloud_fraction"]) and snap["cloud_fraction"] >= 0.75)
        or (pd.notna(snap["ceiling_ft"]) and snap["ceiling_ft"] < 2500.0)
    )
    max_temp_so_far = upto["air_temperature_c"].max()
    target_hour = current_local_dt.hour

    rolling_row = pd.DataFrame(
        [
            {
                "date_local": local_date,
                "update_hour_local": target_hour,
                "current_obs_local": snap["timestamp_local"],
                "minutes_since_noon": float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(local_date, time(12, 0), tzinfo=local_tz))).total_seconds() / 60.0),
                "obs_age_minutes": float((pd.Timestamp(datetime.combine(local_date, time(target_hour, 0), tzinfo=local_tz)) - snap["timestamp_local"]).total_seconds() / 60.0),
                "time_since_sunrise_hours": float((snap["timestamp_local"] - sunrise_dt).total_seconds() / 3600.0),
                "hours_to_sunset": float((sunset_dt - snap["timestamp_local"]).total_seconds() / 3600.0),
                "month": row["month"],
                "day_of_year": row["day_of_year"],
                "season": row["season"],
                "daylength_hours": row["daylength_hours"],
                "prev_day_tmax_c": row["prev_day_tmax_c"],
                "prev_day_tmin_c": row["prev_day_tmin_c"],
                "prev_day_range_c": row["prev_day_range_c"],
                "h06_temp_c": row["h06_temp_c"],
                "h09_temp_c": row["h09_temp_c"],
                "h12_temp_c": row["h12_temp_c"],
                "h12_dew_point_depression_c": row["h12_dew_point_depression_c"],
                "h14_temp_c": row.get("h14_temp_c", np.nan),
                "morning_cloud_fraction_mean": row["morning_cloud_fraction_mean"],
                "morning_visibility_km_min": row["morning_visibility_km_min"],
                "morning_temp_trend_60m_mean_c": row["morning_temp_trend_60m_mean_c"],
                "clear_sky_morning_flag": row["clear_sky_morning_flag"],
                "cloudy_morning_flag": row["cloudy_morning_flag"],
                "current_temp_c": snap["air_temperature_c"],
                "current_dew_point_c": snap["dew_point_c"],
                "current_dew_point_depression_c": snap["dew_point_depression_c"],
                "current_slp_hpa": snap["pressure_reference_hpa"],
                "current_wind_speed_kt": snap["wind_speed_kt"],
                "current_wind_direction_deg": snap["wind_direction_deg"],
                "current_wind_sector": snap["wind_sector"],
                "current_visibility_km": snap["visibility_km"],
                "current_cloud_fraction": snap["cloud_fraction"],
                "current_ceiling_ft": snap["ceiling_ft"],
                "current_temp_trend_30m_c": snap["temp_trend_30m_c"],
                "current_temp_trend_60m_c": snap["temp_trend_60m_c"],
                "current_temp_trend_120m_c": snap["temp_trend_120m_c"],
                "current_pressure_trend_30m_hpa": snap["pressure_trend_30m_hpa"],
                "current_pressure_trend_60m_hpa": snap["pressure_trend_60m_hpa"],
                "current_pressure_trend_120m_hpa": snap["pressure_trend_120m_hpa"],
                "current_precip_flag": current_precip_flag,
                "current_haze_flag": current_haze_flag,
                "current_clear_flag": current_clear_flag,
                "current_cloudy_flag": current_cloudy_flag,
                "max_temp_so_far_c": max_temp_so_far,
                "obs_count_so_far": int(len(upto)),
                "temp_rise_12_now_c": snap["air_temperature_c"] - row["h12_temp_c"],
                "temp_rise_09_now_c": snap["air_temperature_c"] - row["h09_temp_c"],
                "temp_rise_since_12_rate_c_per_hr": (snap["air_temperature_c"] - row["h12_temp_c"])
                / max(float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(local_date, time(12, 0), tzinfo=local_tz))).total_seconds() / 3600.0), 1e-6),
                "pressure_change_12_now_hpa": snap["pressure_reference_hpa"] - row["h12_slp_hpa"] if pd.notna(row["h12_slp_hpa"]) else np.nan,
                "cloud_change_12_now": snap["cloud_fraction"] - row["h12_cloud_fraction"] if pd.notna(row["h12_cloud_fraction"]) and pd.notna(snap["cloud_fraction"]) else np.nan,
                "visibility_change_12_now_km": snap["visibility_km"] - row["h12_visibility_km"] if pd.notna(row["h12_visibility_km"]) and pd.notna(snap["visibility_km"]) else np.nan,
                "ceiling_change_12_now_ft": snap["ceiling_ft"] - row["h12_ceiling_ft"] if pd.notna(row["h12_ceiling_ft"]) and pd.notna(snap["ceiling_ft"]) else np.nan,
                "wind_speed_change_12_now_kt": snap["wind_speed_kt"] - row["h12_wind_speed_kt"] if pd.notna(row["h12_wind_speed_kt"]) and pd.notna(snap["wind_speed_kt"]) else np.nan,
                "wind_turn_12_now_deg": circular_diff_deg(snap["wind_direction_deg"], row["h12_wind_direction_deg"]),
            }
        ]
    )
    live_context = {
        "latest_obs_local": snap["timestamp_local"].isoformat(),
        "latest_obs_temp_c": float(snap["air_temperature_c"]) if pd.notna(snap["air_temperature_c"]) else None,
        "latest_obs_cloud_fraction": float(snap["cloud_fraction"]) if pd.notna(snap["cloud_fraction"]) else None,
        "latest_obs_visibility_km": float(snap["visibility_km"]) if pd.notna(snap["visibility_km"]) else None,
        "latest_obs_temp_trend_60m_c": float(snap["temp_trend_60m_c"]) if pd.notna(snap["temp_trend_60m_c"]) else None,
        "latest_obs_temp_trend_30m_c": float(snap["temp_trend_30m_c"]) if pd.notna(snap["temp_trend_30m_c"]) else None,
        "max_temp_so_far_c": float(max_temp_so_far) if pd.notna(max_temp_so_far) else None,
        "latest_raw_metar": snap["raw_metar"],
    }
    rolling_row = augment_rolling_frame(rolling_row)
    return rolling_row, live_context


def interval_from_residuals(
    residuals: np.ndarray,
    base_forecast: float,
    *,
    scale: float = 1.0,
    scaled_interval_from_residuals: Callable[..., Tuple[float, float]],
) -> Tuple[float, float]:
    return scaled_interval_from_residuals(
        base_forecast,
        residuals,
        scale=scale,
    )


def postnoon_scenario_label(rolling_row: pd.Series, checkpoint_row: pd.Series) -> str:
    if rolling_row.get("current_precip_flag") or checkpoint_row.get("morning_precip_flag"):
        return "unstable transition day"
    if pd.notna(rolling_row.get("day_type_label")):
        return str(rolling_row["day_type_label"])
    if pd.notna(checkpoint_row.get("h14_day_type_label")):
        return str(checkpoint_row["h14_day_type_label"])
    return "humid/limited heating"


def peak_detection(
    rolling_row: pd.Series,
    current_local_dt: datetime,
    forecast_c: float,
    *,
    predicted_peak_stage: Callable[[pd.Series, float], Tuple[str, List[str]]],
) -> Tuple[str, bool, List[str]]:
    stage, reasons = predicted_peak_stage(rolling_row, forecast_c)
    peak_near = stage in {"peak_near", "peak_reached"}
    if stage == "peak_reached" and current_local_dt.hour >= 15 and "forecast is already met" not in reasons:
        reasons.append("observations suggest the day has already topped out")
    return stage, peak_near, reasons


def apply_postnoon_adjustments(
    forecast_c: float,
    interval: Tuple[float, float],
    rolling_row: pd.Series,
    current_local_dt: datetime,
    peak_state: str,
    peak_near: bool,
    peak_reasons: List[str],
) -> Tuple[float, Tuple[float, float], List[str]]:
    lower, upper = interval
    adjustments: List[str] = []
    latest_temp = rolling_row.get("current_temp_c")
    max_so_far = rolling_row.get("max_temp_so_far_c")
    trend60 = rolling_row.get("current_temp_trend_60m_c")
    cloud_change = rolling_row.get("cloud_change_12_now")

    if pd.notna(max_so_far):
        forecast_c = max(forecast_c, float(max_so_far))
        lower = max(lower, float(max_so_far) - 0.2)

    if peak_state == "peak_reached" and pd.notna(max_so_far):
        forecast_c = min(forecast_c, float(max_so_far) + 0.1)
        upper = min(upper, float(max_so_far) + 0.2)
        adjustments.append("peak-state layer marked the daily peak as already reached")
    elif peak_near and pd.notna(max_so_far):
        forecast_c = min(forecast_c, float(max_so_far) + 0.3)
        upper = min(upper, float(max_so_far) + 0.5)
        adjustments.append("peak-state layer trimmed the remaining upside")

    if pd.notna(trend60) and trend60 <= 0.3 and current_local_dt.hour >= 15 and pd.notna(latest_temp):
        forecast_c = min(forecast_c, float(latest_temp) + 0.6)
        upper = min(upper, float(latest_temp) + 0.9)
        adjustments.append("warming stalled after 15:00 local")

    if pd.notna(cloud_change) and cloud_change >= 0.25:
        forecast_c -= 0.2
        lower -= 0.1
        upper -= 0.2
        adjustments.append("growing post-noon cloudiness reduced the late-day upside")

    if pd.notna(max_so_far):
        forecast_c = max(forecast_c, float(max_so_far))
        lower = max(lower, float(max_so_far) - 0.2)
        upper = max(upper, forecast_c)

    forecast_c = round(float(forecast_c), 1)
    lower = round(min(lower, forecast_c), 1)
    upper = round(max(upper, forecast_c), 1)
    return forecast_c, (lower, upper), adjustments


def build_driver_list(
    checkpoint_forecast_c: float,
    rolling_forecast_c: Optional[float],
    checkpoint_row: pd.Series,
    rolling_row: Optional[pd.Series],
    scenario: str,
) -> List[str]:
    drivers: List[str] = []
    if pd.notna(checkpoint_row.get("h14_temp_c")):
        drivers.append(f"`T14` near {checkpoint_row['h14_temp_c']:.1f}°C strengthens the post-noon anchor")
    else:
        drivers.append(f"`T12` near {checkpoint_row['h12_temp_c']:.1f}°C remains the last formal checkpoint anchor")

    if pd.notna(checkpoint_row.get("temp_rise_12_14_c")):
        drivers.append(f"`12-14` warming reached {checkpoint_row['temp_rise_12_14_c']:.1f}°C")
    elif pd.notna(checkpoint_row.get("temp_rise_06_12_c")):
        drivers.append(f"`06-12` warming reached {checkpoint_row['temp_rise_06_12_c']:.1f}°C")

    if rolling_row is not None and pd.notna(rolling_row.get("current_temp_c")):
        drivers.append(f"latest live temperature is {rolling_row['current_temp_c']:.1f}°C at the post-noon update")
    if rolling_row is not None and pd.notna(rolling_row.get("current_dew_point_depression_c")):
        drivers.append(f"current dryness (`T-Td`) is {rolling_row['current_dew_point_depression_c']:.1f}°C")
    if rolling_row is not None and pd.notna(rolling_row.get("heating_rate_since_sunrise_c_per_hr")):
        drivers.append(f"heating since sunrise is running near {rolling_row['heating_rate_since_sunrise_c_per_hr']:.2f}°C/h")
    if rolling_forecast_c is not None:
        drivers.append(f"universal rolling updater points to about {rolling_forecast_c:.1f}°C")
    if rolling_row is not None and pd.notna(rolling_row.get("analog_top3_mean_tmax_c")) and pd.notna(rolling_row.get("analog_similarity_best")):
        drivers.append(
            f"closest post-noon analogs cluster near {rolling_row['analog_top3_mean_tmax_c']:.1f}°C "
            f"(best similarity {rolling_row['analog_similarity_best']:.2f})"
        )
    if scenario == "cloudy suppression":
        drivers.append("post-noon cloud growth is limiting the remaining upside")
    return drivers[:5]
