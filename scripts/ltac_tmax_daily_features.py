"""Daily LTAC Tmax feature aggregation helpers.

These helpers operate on already-loaded observation/dataframe inputs. They do
not download data, fit models, or write files.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from scripts.ltac_tmax_parsing import circular_diff_deg


def nearest_observation(
    day_df: pd.DataFrame, local_date: date, hour: int, local_tz, tolerance_minutes: int = 45
) -> Optional[pd.Series]:
    if day_df.empty:
        return None
    target = pd.Timestamp(
        datetime.combine(local_date, datetime.min.time(), tzinfo=local_tz)
    ) + pd.Timedelta(hours=hour)
    deltas = (day_df["timestamp_local"] - target).abs()
    idx = deltas.idxmin()
    if pd.isna(deltas.loc[idx]) or deltas.loc[idx] > pd.Timedelta(minutes=tolerance_minutes):
        return None
    return day_df.loc[idx]


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string) or code_string is None:
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def aggregate_daily_features(observations: pd.DataFrame, local_tz) -> pd.DataFrame:
    obs = observations.copy()
    obs["timestamp_utc"] = pd.to_datetime(obs["timestamp_utc"], utc=True)
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], utc=True).dt.tz_convert(local_tz)
    obs["date_local"] = pd.to_datetime(obs["date_local"]).dt.date

    records: List[Dict[str, object]] = []
    grouped = obs.groupby("date_local", sort=True)
    for local_date, group in grouped:
        group = group.sort_values("timestamp_local").copy()
        morning = group[(group["hour_local"] >= 6) & (group["hour_local"] <= 12)]
        afternoon = group[(group["hour_local"] >= 12) & (group["hour_local"] <= 18)]

        target_obs = group.loc[group["air_temperature_c"].idxmax()] if group["air_temperature_c"].notna().any() else None
        tmin_obs = group.loc[group["air_temperature_c"].idxmin()] if group["air_temperature_c"].notna().any() else None
        row: Dict[str, object] = {
            "date_local": local_date.isoformat(),
            "month": local_date.month,
            "day_of_year": local_date.timetuple().tm_yday,
            "obs_count": int(len(group)),
            "obs_count_morning": int(len(morning)),
            "obs_count_afternoon": int(len(afternoon)),
            "tmax_c": target_obs["air_temperature_c"] if target_obs is not None else np.nan,
            "tmax_time_local": (
                target_obs["timestamp_local"].strftime("%H:%M") if target_obs is not None else None
            ),
            "tmin_c": tmin_obs["air_temperature_c"] if tmin_obs is not None else np.nan,
            "tmin_time_local": (
                tmin_obs["timestamp_local"].strftime("%H:%M") if tmin_obs is not None else None
            ),
            "has_afternoon_observation": bool(len(afternoon) > 0),
            "valid_tmax_day": bool(len(group) >= 18 and len(afternoon) > 0),
            "sunrise_local": morning["sunrise_local_str"].dropna().iloc[0]
            if morning["sunrise_local_str"].notna().any()
            else group["sunrise_local_str"].dropna().iloc[0],
            "sunset_local": morning["sunset_local_str"].dropna().iloc[0]
            if morning["sunset_local_str"].notna().any()
            else group["sunset_local_str"].dropna().iloc[0],
        }
        sunrise_dt = pd.to_datetime(row["sunrise_local"])
        sunset_dt = pd.to_datetime(row["sunset_local"])
        row["daylength_hours"] = (sunset_dt - sunrise_dt).total_seconds() / 3600.0

        for hour in (6, 9, 12):
            nearest = nearest_observation(group, local_date, hour, local_tz=local_tz)
            prefix = f"h{hour:02d}"
            if nearest is None:
                row[f"{prefix}_obs_time_local"] = None
                row[f"{prefix}_temp_c"] = np.nan
                row[f"{prefix}_dew_point_c"] = np.nan
                row[f"{prefix}_dew_point_depression_c"] = np.nan
                row[f"{prefix}_slp_hpa"] = np.nan
                row[f"{prefix}_wind_speed_kt"] = np.nan
                row[f"{prefix}_wind_sector"] = None
                row[f"{prefix}_wind_direction_deg"] = np.nan
                row[f"{prefix}_visibility_km"] = np.nan
                row[f"{prefix}_cloud_fraction"] = np.nan
                row[f"{prefix}_ceiling_ft"] = np.nan
                row[f"{prefix}_temp_trend_60m_c"] = np.nan
                row[f"{prefix}_temp_trend_120m_c"] = np.nan
                row[f"{prefix}_pressure_trend_60m_hpa"] = np.nan
                row[f"{prefix}_present_weather_codes"] = None
            else:
                row[f"{prefix}_obs_time_local"] = nearest["timestamp_local"].strftime("%H:%M")
                row[f"{prefix}_temp_c"] = nearest["air_temperature_c"]
                row[f"{prefix}_dew_point_c"] = nearest["dew_point_c"]
                row[f"{prefix}_dew_point_depression_c"] = nearest["dew_point_depression_c"]
                row[f"{prefix}_slp_hpa"] = nearest["pressure_reference_hpa"]
                row[f"{prefix}_wind_speed_kt"] = nearest["wind_speed_kt"]
                row[f"{prefix}_wind_sector"] = nearest["wind_sector"]
                row[f"{prefix}_wind_direction_deg"] = nearest["wind_direction_deg"]
                row[f"{prefix}_visibility_km"] = nearest["visibility_km"]
                row[f"{prefix}_cloud_fraction"] = nearest["cloud_fraction"]
                row[f"{prefix}_ceiling_ft"] = nearest["ceiling_ft"]
                row[f"{prefix}_temp_trend_60m_c"] = nearest["temp_trend_60m_c"]
                row[f"{prefix}_temp_trend_120m_c"] = nearest["temp_trend_120m_c"]
                row[f"{prefix}_pressure_trend_60m_hpa"] = nearest["pressure_trend_60m_hpa"]
                row[f"{prefix}_present_weather_codes"] = nearest["present_weather_codes"]

        row["temp_rise_06_09_c"] = row["h09_temp_c"] - row["h06_temp_c"]
        row["temp_rise_09_12_c"] = row["h12_temp_c"] - row["h09_temp_c"]
        row["temp_rise_06_12_c"] = row["h12_temp_c"] - row["h06_temp_c"]
        row["pressure_change_06_09_hpa"] = row["h09_slp_hpa"] - row["h06_slp_hpa"]
        row["pressure_change_09_12_hpa"] = row["h12_slp_hpa"] - row["h09_slp_hpa"]
        row["cloud_change_06_09"] = row["h09_cloud_fraction"] - row["h06_cloud_fraction"]
        row["cloud_change_09_12"] = row["h12_cloud_fraction"] - row["h09_cloud_fraction"]
        row["wind_turn_06_12_deg"] = circular_diff_deg(
            row["h12_wind_direction_deg"], row["h06_wind_direction_deg"]
        )

        row["morning_cloud_fraction_mean"] = morning["cloud_fraction"].mean()
        row["morning_cloud_fraction_max"] = morning["cloud_fraction"].max()
        row["morning_ceiling_ft_min"] = morning["ceiling_ft"].min()
        row["morning_visibility_km_mean"] = morning["visibility_km"].mean()
        row["morning_visibility_km_min"] = morning["visibility_km"].min()
        row["morning_wind_speed_kt_mean"] = morning["wind_speed_kt"].mean()
        row["morning_dew_point_depression_mean_c"] = morning["dew_point_depression_c"].mean()
        row["morning_temp_trend_60m_mean_c"] = morning["temp_trend_60m_c"].mean()
        row["morning_pressure_trend_60m_mean_hpa"] = morning["pressure_trend_60m_hpa"].mean()

        wx_series = morning["present_weather_codes"].dropna()
        row["morning_precip_flag"] = bool(
            wx_series.map(lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])).any()
        )
        row["morning_haze_flag"] = bool(
            wx_series.map(lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])).any()
            or (pd.notna(row["morning_visibility_km_min"]) and row["morning_visibility_km_min"] < 6.0)
        )
        row["clear_sky_morning_flag"] = bool(
            pd.notna(row["morning_cloud_fraction_mean"])
            and row["morning_cloud_fraction_mean"] <= 0.20
            and (
                pd.isna(row["morning_ceiling_ft_min"]) or row["morning_ceiling_ft_min"] >= 8000.0
            )
            and not row["morning_precip_flag"]
        )
        row["cloudy_morning_flag"] = bool(
            (
                pd.notna(row["morning_cloud_fraction_mean"])
                and row["morning_cloud_fraction_mean"] >= 0.75
            )
            or (
                pd.notna(row["morning_ceiling_ft_min"]) and row["morning_ceiling_ft_min"] < 2500.0
            )
        )

        records.append(row)

    daily = pd.DataFrame(records).sort_values("date_local").reset_index(drop=True)
    daily["date_local"] = pd.to_datetime(daily["date_local"]).dt.date
    daily["prev_day_tmax_c"] = daily["tmax_c"].shift(1)
    daily["prev_day_tmin_c"] = daily["tmin_c"].shift(1)
    daily["prev_day_range_c"] = daily["prev_day_tmax_c"] - daily["prev_day_tmin_c"]
    daily["tmax_residual_from_h09"] = daily["tmax_c"] - daily["h09_temp_c"]
    daily["tmax_residual_from_h12"] = daily["tmax_c"] - daily["h12_temp_c"]
    return daily


def compute_correlation_table(daily: pd.DataFrame) -> pd.DataFrame:
    valid = daily[daily["valid_tmax_day"]].copy()
    numeric = valid.select_dtypes(include=[np.number]).copy()
    if "tmax_c" not in numeric:
        return pd.DataFrame(columns=["feature", "pearson_r", "non_null_count"])

    min_count = max(30, int(len(valid) * 0.2))
    rows: List[Dict[str, object]] = []
    for feature in numeric.columns:
        if feature == "tmax_c":
            continue
        subset = numeric[[feature, "tmax_c"]].dropna()
        if len(subset) < min_count:
            continue
        pearson_r = subset[feature].corr(subset["tmax_c"])
        if pd.isna(pearson_r):
            continue
        rows.append(
            {
                "feature": feature,
                "abs_pearson_r": abs(float(pearson_r)),
                "pearson_r": float(pearson_r),
                "non_null_count": int(len(subset)),
            }
        )
    return pd.DataFrame(rows).sort_values("abs_pearson_r", ascending=False).reset_index(drop=True)


def quality_summary(observations: pd.DataFrame, daily: pd.DataFrame) -> Dict[str, object]:
    first_obs = str(pd.to_datetime(observations["timestamp_utc"], utc=True).min())
    last_obs = str(pd.to_datetime(observations["timestamp_utc"], utc=True).max())
    valid_days = daily[daily["valid_tmax_day"]].copy()

    yearly_obs = (
        observations.assign(year=pd.to_datetime(observations["timestamp_local"]).dt.year)
        .groupby("year")
        .size()
        .to_dict()
    )
    yearly_days = (
        daily.assign(year=pd.to_datetime(daily["date_local"]).dt.year)
        .groupby("year")["valid_tmax_day"]
        .sum()
        .to_dict()
    )
    missing_share = {}
    for column in [
        "air_temperature_c",
        "dew_point_c",
        "sea_level_pressure_hpa",
        "wind_direction_deg",
        "wind_speed_kt",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
    ]:
        missing_share[column] = round(float(observations[column].isna().mean()), 4)

    return {
        "observation_rows": int(len(observations)),
        "daily_rows": int(len(daily)),
        "valid_tmax_days": int(daily["valid_tmax_day"].sum()),
        "first_observation_utc": first_obs,
        "last_observation_utc": last_obs,
        "first_valid_day": str(valid_days["date_local"].min()),
        "last_valid_day": str(valid_days["date_local"].max()),
        "obs_per_year": {str(k): int(v) for k, v in yearly_obs.items()},
        "valid_days_per_year": {str(k): int(v) for k, v in yearly_days.items()},
        "missing_share": missing_share,
        "iem_metar_coverage": round(float(observations["raw_metar"].notna().mean()), 4),
    }


def build_top_features(
    corr_df: pd.DataFrame,
    forest_importance_df: pd.DataFrame,
    linear_importance_df: pd.DataFrame,
) -> pd.DataFrame:
    corr_top = corr_df.head(15).copy()
    corr_top["source_metric"] = "correlation"
    corr_top["score"] = corr_top["abs_pearson_r"]

    forest_top = forest_importance_df.head(15).copy()
    forest_top = forest_top.rename(columns={"importance_mae_drop": "score"})
    forest_top["source_metric"] = "random_forest_permutation"

    linear_top = linear_importance_df.head(15).copy()
    linear_top = linear_top.rename(columns={"abs_coefficient": "score"})
    linear_top["source_metric"] = "linear_abs_coefficient"

    unified = pd.concat(
        [
            corr_top[["feature", "source_metric", "score"]],
            forest_top[["feature", "source_metric", "score"]],
            linear_top[["feature", "source_metric", "score"]],
        ],
        ignore_index=True,
    )
    return unified.sort_values(["source_metric", "score"], ascending=[True, False]).reset_index(drop=True)


def seasonality_table(daily: pd.DataFrame) -> pd.DataFrame:
    valid = daily[daily["valid_tmax_day"]].copy()
    monthly = valid.groupby("month").agg(
        days=("tmax_c", "size"),
        tmax_mean_c=("tmax_c", "mean"),
        tmax_median_c=("tmax_c", "median"),
        tmax_p90_c=("tmax_c", lambda s: s.quantile(0.9)),
    )
    return monthly.reset_index()
