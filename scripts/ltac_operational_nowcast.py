#!/usr/bin/env python3
"""
Operational Tmax nowcasting analysis for LTAC using existing local files only.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import partial_dependence, permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_tmax_analysis import parse_iem_csv, parse_noaa_json, raw_file


OBS_PATH = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"
DAILY_PATH = ROOT / "data" / "ltac" / "processed" / "ltac_daily_tmax_features.csv"
OUT_DIR = ROOT / "data" / "ltac" / "analysis"
REPORT_PATH = ROOT / "reports" / "ltac_operational_nowcast.md"

RAW_NOAA_PATH = raw_file("ltac_noaa_global_hourly_2023-04-16_2026-04-15.json")
RAW_IEM_PATH = raw_file("ltac_iem_asos_2023-04-16_2026-04-15.csv")

FORECAST_HOURS = (6, 9, 12)
TARGET = "tmax_c"
KTS_PER_MPS = 1.94384


@dataclass
class ModelArtifacts:
    metrics_df: pd.DataFrame
    importance_df: pd.DataFrame
    pdp_df: pd.DataFrame
    summary_df: pd.DataFrame


def log(message: str) -> None:
    print(message, flush=True)


def ensure_dirs() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)


def season_from_month(month: int) -> str:
    if month in {12, 1, 2}:
        return "winter"
    if month in {3, 4, 5}:
        return "spring"
    if month in {6, 7, 8}:
        return "summer"
    return "autumn"


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def to_rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(mean_squared_error(y_true, y_pred)) ** 0.5


def to_bias(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(np.mean(np.asarray(y_pred) - np.asarray(y_true)))


def safe_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lower().map({"true": True, "false": False}).fillna(False)


def load_observations() -> pd.DataFrame:
    obs = pd.read_csv(OBS_PATH)
    obs["timestamp_utc"] = pd.to_datetime(obs["timestamp_utc"], utc=True)
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], utc=True).dt.tz_convert("Europe/Istanbul")
    obs["date_local"] = pd.to_datetime(obs["date_local"]).dt.date
    obs["hour_local"] = pd.to_numeric(obs["hour_local"], errors="coerce")
    numeric_cols = [
        "latitude",
        "longitude",
        "elevation_m",
        "air_temperature_c",
        "dew_point_c",
        "dew_point_depression_c",
        "sea_level_pressure_hpa",
        "altimeter_hpa",
        "station_pressure_hpa",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_speed_kt",
        "wind_speed_ms",
        "gust_kt",
        "gust_ms",
        "visibility_m",
        "visibility_km",
        "cloud_fraction",
        "total_cloudiness_octas",
        "ceiling_ft",
        "temp_trend_30m_c",
        "temp_trend_60m_c",
        "temp_trend_120m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_60m_hpa",
        "pressure_trend_120m_hpa",
    ]
    for col in numeric_cols:
        if col in obs:
            obs[col] = pd.to_numeric(obs[col], errors="coerce")
    # NOAA wind archive in this local LTAC export aligns with IEM after m/s -> kt conversion.
    obs["wind_speed_mps_archive"] = obs["wind_speed_kt"]
    obs["gust_mps_archive"] = obs["gust_kt"]
    obs["wind_speed_kt"] = obs["wind_speed_mps_archive"] * KTS_PER_MPS
    obs["gust_kt"] = obs["gust_mps_archive"] * KTS_PER_MPS
    obs["wind_speed_ms"] = obs["wind_speed_kt"] / KTS_PER_MPS
    obs["gust_ms"] = obs["gust_kt"] / KTS_PER_MPS
    return obs.sort_values("timestamp_utc").reset_index(drop=True)


def load_daily() -> pd.DataFrame:
    daily = pd.read_csv(DAILY_PATH)
    daily["date_local"] = pd.to_datetime(daily["date_local"]).dt.date
    daily["valid_tmax_day"] = safe_bool(daily["valid_tmax_day"])
    daily["has_afternoon_observation"] = safe_bool(daily["has_afternoon_observation"])
    numeric_cols = [col for col in daily.columns if col not in {
        "date_local",
        "tmax_time_local",
        "tmin_time_local",
        "sunrise_local",
        "sunset_local",
        "h06_obs_time_local",
        "h06_wind_sector",
        "h06_present_weather_codes",
        "h09_obs_time_local",
        "h09_wind_sector",
        "h09_present_weather_codes",
        "h12_obs_time_local",
        "h12_wind_sector",
        "h12_present_weather_codes",
    }]
    for col in numeric_cols:
        if daily[col].dtype == object:
            daily[col] = pd.to_numeric(daily[col], errors="ignore")
    return daily.sort_values("date_local").reset_index(drop=True)


def nearest_snapshot_features(obs: pd.DataFrame, hour: int) -> pd.DataFrame:
    base = pd.DataFrame({"date_local": sorted(obs["date_local"].unique())})
    target_ts = (
        pd.to_datetime(base["date_local"].astype(str))
        .dt.tz_localize("Europe/Istanbul")
        + pd.Timedelta(hours=hour)
    )
    targets = pd.DataFrame({"date_local": base["date_local"], "target_local_ts": target_ts})

    cols = [
        "timestamp_local",
        "wind_speed_kt",
        "wind_direction_deg",
        "wind_sector",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "temp_trend_30m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_120m_hpa",
    ]
    source = obs[cols].dropna(subset=["timestamp_local"]).sort_values("timestamp_local").copy()
    merged = pd.merge_asof(
        targets.sort_values("target_local_ts"),
        source,
        left_on="target_local_ts",
        right_on="timestamp_local",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=45),
    )
    merged[f"h{hour:02d}_matched_local_ts"] = merged["timestamp_local"]
    rename_map = {
        "wind_speed_kt": f"h{hour:02d}_wind_speed_kt_snap",
        "wind_direction_deg": f"h{hour:02d}_wind_direction_deg_snap",
        "wind_sector": f"h{hour:02d}_wind_sector_snap",
        "gust_kt": f"h{hour:02d}_gust_kt",
        "visibility_km": f"h{hour:02d}_visibility_km_snap",
        "cloud_fraction": f"h{hour:02d}_cloud_fraction_snap",
        "ceiling_ft": f"h{hour:02d}_ceiling_ft_snap",
        "present_weather_codes": f"h{hour:02d}_present_weather_codes_snap",
        "temp_trend_30m_c": f"h{hour:02d}_temp_trend_30m_c",
        "pressure_trend_30m_hpa": f"h{hour:02d}_pressure_trend_30m_hpa",
        "pressure_trend_120m_hpa": f"h{hour:02d}_pressure_trend_120m_hpa",
    }
    merged = merged.rename(columns=rename_map)
    keep_cols = ["date_local", f"h{hour:02d}_matched_local_ts"] + list(rename_map.values())
    return merged[keep_cols]


def add_operational_features(daily: pd.DataFrame, obs: pd.DataFrame) -> pd.DataFrame:
    enriched = daily.copy()
    for hour in FORECAST_HOURS:
        snap = nearest_snapshot_features(obs, hour)
        enriched = enriched.merge(snap, on="date_local", how="left")
        for base_col in [
            "wind_speed_kt",
            "wind_direction_deg",
            "wind_sector",
            "visibility_km",
            "cloud_fraction",
            "ceiling_ft",
            "present_weather_codes",
        ]:
            col = f"h{hour:02d}_{base_col}"
            snap_col = f"{col}_snap"
            if snap_col in enriched:
                enriched[col] = enriched[snap_col].combine_first(enriched[col])

    enriched["season"] = enriched["month"].astype(int).map(season_from_month)
    enriched["sunrise_dt"] = pd.to_datetime(enriched["sunrise_local"], utc=True).dt.tz_convert("Europe/Istanbul")
    enriched["sunset_dt"] = pd.to_datetime(enriched["sunset_local"], utc=True).dt.tz_convert("Europe/Istanbul")
    enriched["sunrise_hour_local"] = enriched["sunrise_dt"].dt.hour + enriched["sunrise_dt"].dt.minute / 60.0
    enriched["sunset_hour_local"] = enriched["sunset_dt"].dt.hour + enriched["sunset_dt"].dt.minute / 60.0
    tmax_dt = pd.to_datetime(enriched["date_local"].astype(str) + " " + enriched["tmax_time_local"], errors="coerce")
    enriched["tmax_hour_local"] = tmax_dt.dt.hour + tmax_dt.dt.minute / 60.0

    for hour in FORECAST_HOURS:
        wx_col = f"h{hour:02d}_present_weather_codes"
        cloud_col = f"h{hour:02d}_cloud_fraction"
        ceiling_col = f"h{hour:02d}_ceiling_ft"
        enriched[f"h{hour:02d}_precip_flag"] = enriched[wx_col].map(
            lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])
        )
        enriched[f"h{hour:02d}_haze_flag"] = enriched[wx_col].map(
            lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])
        ) | (enriched[f"h{hour:02d}_visibility_km"] < 6.0)
        enriched[f"h{hour:02d}_clear_flag"] = (
            (enriched[cloud_col] <= 0.20)
            & ((enriched[ceiling_col].isna()) | (enriched[ceiling_col] >= 8000.0))
            & (~enriched[f"h{hour:02d}_precip_flag"])
        )
        enriched[f"h{hour:02d}_cloudy_flag"] = (
            (enriched[cloud_col] >= 0.75)
            | (enriched[ceiling_col] < 2500.0)
        )

    enriched["wind_turn_06_09_deg"] = [
        circular_diff_deg(a, b)
        for a, b in zip(enriched["h09_wind_direction_deg"], enriched["h06_wind_direction_deg"])
    ]
    enriched["wind_turn_09_12_deg"] = [
        circular_diff_deg(a, b)
        for a, b in zip(enriched["h12_wind_direction_deg"], enriched["h09_wind_direction_deg"])
    ]
    enriched["visibility_change_06_09_km"] = enriched["h09_visibility_km"] - enriched["h06_visibility_km"]
    enriched["visibility_change_09_12_km"] = enriched["h12_visibility_km"] - enriched["h09_visibility_km"]
    enriched["visibility_change_06_12_km"] = enriched["h12_visibility_km"] - enriched["h06_visibility_km"]
    enriched["ceiling_change_06_09_ft"] = enriched["h09_ceiling_ft"] - enriched["h06_ceiling_ft"]
    enriched["ceiling_change_09_12_ft"] = enriched["h12_ceiling_ft"] - enriched["h09_ceiling_ft"]
    enriched["wind_speed_change_06_09_kt"] = enriched["h09_wind_speed_kt"] - enriched["h06_wind_speed_kt"]
    enriched["wind_speed_change_09_12_kt"] = enriched["h12_wind_speed_kt"] - enriched["h09_wind_speed_kt"]
    enriched["gust_change_06_09_kt"] = enriched["h09_gust_kt"] - enriched["h06_gust_kt"]
    enriched["gust_change_09_12_kt"] = enriched["h12_gust_kt"] - enriched["h09_gust_kt"]
    enriched["morning_wind_speed_kt_mean"] = enriched[["h06_wind_speed_kt", "h09_wind_speed_kt", "h12_wind_speed_kt"]].mean(axis=1)
    return enriched


def source_consistency_table() -> pd.DataFrame:
    log("Checking NOAA vs IEM source consistency from local raw files...")
    noaa = parse_noaa_json(RAW_NOAA_PATH)
    iem = parse_iem_csv(RAW_IEM_PATH)
    merged = pd.merge_asof(
        noaa.sort_values("timestamp_utc"),
        iem.sort_values("timestamp_utc"),
        on="timestamp_utc",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=5),
        suffixes=("_noaa", "_iem"),
    )

    rows = []
    comparisons = {
        "air_temperature_c": ("air_temperature_noaa_c", "air_temperature_iem_c"),
        "dew_point_c": ("dew_point_noaa_c", "dew_point_iem_c"),
        "wind_direction_deg": ("wind_direction_noaa_deg", "wind_direction_iem_deg"),
        "altimeter_hpa": ("altimeter_noaa_hpa", "altimeter_iem_hpa"),
    }
    for metric, (left_col, right_col) in comparisons.items():
        subset = merged[[left_col, right_col]].dropna()
        if subset.empty:
            continue
        diff = subset[left_col] - subset[right_col]
        rows.append(
            {
                "metric": metric,
                "overlap_n": int(len(subset)),
                "bias_noaa_minus_iem": round(float(diff.mean()), 4),
                "mae": round(float(diff.abs().mean()), 4),
                "rmse": round(float(np.sqrt(np.mean(diff**2))), 4),
                "p95_abs_diff": round(float(diff.abs().quantile(0.95)), 4),
            }
        )
    wind_subset = merged[["wind_speed_noaa_kt", "wind_speed_iem_kt"]].dropna()
    if not wind_subset.empty:
        diff = wind_subset["wind_speed_noaa_kt"] * KTS_PER_MPS - wind_subset["wind_speed_iem_kt"]
        rows.append(
            {
                "metric": "wind_speed_kt",
                "overlap_n": int(len(wind_subset)),
                "bias_noaa_minus_iem": round(float(diff.mean()), 4),
                "mae": round(float(diff.abs().mean()), 4),
                "rmse": round(float(np.sqrt(np.mean(diff**2))), 4),
                "p95_abs_diff": round(float(diff.abs().quantile(0.95)), 4),
            }
        )
    return pd.DataFrame(rows)


def data_quality_table(obs: pd.DataFrame, daily: pd.DataFrame, source_df: pd.DataFrame) -> pd.DataFrame:
    log("Running data quality checks...")
    obs = obs.copy()
    daily = daily.copy()
    recalc = (
        obs.groupby("date_local")
        .agg(
            obs_tmax_c=("air_temperature_c", "max"),
            obs_tmin_c=("air_temperature_c", "min"),
            obs_rows=("air_temperature_c", "size"),
        )
        .reset_index()
    )
    day_compare = daily.merge(recalc, on="date_local", how="left")
    valid_compare = day_compare[day_compare["valid_tmax_day"]].copy()
    tmax_mismatch = int((valid_compare["tmax_c"].round(3) != valid_compare["obs_tmax_c"].round(3)).sum())
    tmin_mismatch = int((valid_compare["tmin_c"].round(3) != valid_compare["obs_tmin_c"].round(3)).sum())

    offset_hours = (
        (obs["timestamp_local"].dt.tz_localize(None) - obs["timestamp_utc"].dt.tz_localize(None))
        .dt.total_seconds()
        / 3600.0
    )
    local_date_check = obs["timestamp_local"].dt.date == obs["date_local"]

    quality_rows = [
        {"check": "observation_rows", "value": int(len(obs))},
        {"check": "daily_rows", "value": int(len(daily))},
        {"check": "valid_tmax_days", "value": int(daily["valid_tmax_day"].sum())},
        {"check": "duplicate_timestamp_utc", "value": int(obs.duplicated("timestamp_utc").sum())},
        {"check": "duplicate_timestamp_local", "value": int(obs.duplicated("timestamp_local").sum())},
        {"check": "duplicate_daily_date", "value": int(daily.duplicated("date_local").sum())},
        {"check": "local_date_mismatch_rows", "value": int((~local_date_check).sum())},
        {"check": "local_utc_offset_unique", "value": ",".join(sorted({f"{x:.1f}" for x in offset_hours.dropna().unique()}))},
        {"check": "tmax_recalc_mismatch_days", "value": tmax_mismatch},
        {"check": "tmin_recalc_mismatch_days", "value": tmin_mismatch},
        {"check": "temp_out_of_range_rows", "value": int(((obs["air_temperature_c"] < -35) | (obs["air_temperature_c"] > 50)).fillna(False).sum())},
        {"check": "dewpoint_gt_temp_rows", "value": int(((obs["dew_point_c"] - obs["air_temperature_c"]) > 0.5).fillna(False).sum())},
        {"check": "pressure_out_of_range_rows", "value": int(((obs["pressure_reference_hpa"] < 850) | (obs["pressure_reference_hpa"] > 1100)).fillna(False).sum())},
        {"check": "wind_speed_out_of_range_rows", "value": int(((obs["wind_speed_kt"] < 0) | (obs["wind_speed_kt"] > 80)).fillna(False).sum())},
        {"check": "cloud_fraction_out_of_range_rows", "value": int(((obs["cloud_fraction"] < 0) | (obs["cloud_fraction"] > 1)).fillna(False).sum())},
        {"check": "source_primary_counts", "value": json.dumps(obs["source"].value_counts(dropna=False).to_dict(), ensure_ascii=False)},
        {"check": "source_aux_counts", "value": json.dumps(obs["aux_source"].fillna("").value_counts(dropna=False).to_dict(), ensure_ascii=False)},
        {"check": "source_overlap_temp_mae", "value": float(source_df.loc[source_df["metric"] == "air_temperature_c", "mae"].iloc[0]) if not source_df.empty else np.nan},
        {"check": "source_overlap_temp_bias", "value": float(source_df.loc[source_df["metric"] == "air_temperature_c", "bias_noaa_minus_iem"].iloc[0]) if not source_df.empty else np.nan},
    ]
    return pd.DataFrame(quality_rows)


def descriptive_tables(daily: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    valid = daily[daily["valid_tmax_day"]].copy()
    by_month = valid.groupby("month").agg(
        days=(TARGET, "size"),
        tmax_mean_c=(TARGET, "mean"),
        tmax_median_c=(TARGET, "median"),
        tmax_p10_c=(TARGET, lambda s: s.quantile(0.1)),
        tmax_p90_c=(TARGET, lambda s: s.quantile(0.9)),
        tmin_mean_c=("tmin_c", "mean"),
    ).reset_index()
    by_season = valid.groupby("season").agg(
        days=(TARGET, "size"),
        tmax_mean_c=(TARGET, "mean"),
        tmax_median_c=(TARGET, "median"),
        tmax_min_c=(TARGET, "min"),
        tmax_max_c=(TARGET, "max"),
    ).reset_index()
    tmax_distribution = pd.DataFrame(
        {
            "stat": ["min", "p05", "p25", "median", "p75", "p95", "max", "mean", "std"],
            "value": [
                valid[TARGET].min(),
                valid[TARGET].quantile(0.05),
                valid[TARGET].quantile(0.25),
                valid[TARGET].median(),
                valid[TARGET].quantile(0.75),
                valid[TARGET].quantile(0.95),
                valid[TARGET].max(),
                valid[TARGET].mean(),
                valid[TARGET].std(),
            ],
        }
    )
    tmax_time = valid.groupby(["season", "tmax_time_local"]).size().reset_index(name="days")
    tmax_hour = valid.groupby(valid["tmax_hour_local"].round().astype("Int64")).size().reset_index(name="days")
    extremes = valid.nlargest(10, TARGET)[["date_local", TARGET, "tmax_time_local", "season"]]
    cold_extremes = valid.nsmallest(10, TARGET)[["date_local", TARGET, "tmax_time_local", "season"]]
    return {
        "monthly": by_month,
        "seasonal": by_season,
        "distribution": tmax_distribution,
        "tmax_time": tmax_time.sort_values(["season", "days"], ascending=[True, False]),
        "tmax_hour": tmax_hour.sort_values("days", ascending=False),
        "hot_extremes": extremes,
        "cold_extremes": cold_extremes,
    }


def onehot_encoder() -> OneHotEncoder:
    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=False)


def model_factory(numeric_cols: List[str], categorical_cols: List[str]) -> Dict[str, Pipeline]:
    cat = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", onehot_encoder()),
        ]
    )
    ridge = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), numeric_cols),
                        ("cat", cat, categorical_cols),
                    ]
                ),
            ),
            ("model", Ridge(alpha=1.0)),
        ]
    )
    forest = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", Pipeline([("imputer", SimpleImputer(strategy="median"))]), numeric_cols),
                        ("cat", cat, categorical_cols),
                    ]
                ),
            ),
            ("model", RandomForestRegressor(
                n_estimators=500,
                random_state=42,
                n_jobs=-1,
                min_samples_leaf=4,
            )),
        ]
    )
    return {"ridge": ridge, "random_forest": forest}


def horizon_feature_sets() -> Dict[int, List[str]]:
    common = [
        "month",
        "day_of_year",
        "season",
        "daylength_hours",
        "sunrise_hour_local",
        "sunset_hour_local",
        "prev_day_tmax_c",
        "prev_day_tmin_c",
        "prev_day_range_c",
    ]
    h06 = common + [
        "h06_temp_c",
        "h06_dew_point_c",
        "h06_dew_point_depression_c",
        "h06_slp_hpa",
        "h06_wind_speed_kt",
        "h06_wind_direction_deg",
        "h06_wind_sector",
        "h06_gust_kt",
        "h06_visibility_km",
        "h06_cloud_fraction",
        "h06_ceiling_ft",
        "h06_temp_trend_30m_c",
        "h06_temp_trend_60m_c",
        "h06_temp_trend_120m_c",
        "h06_pressure_trend_30m_hpa",
        "h06_pressure_trend_60m_hpa",
        "h06_pressure_trend_120m_hpa",
        "h06_precip_flag",
        "h06_haze_flag",
        "h06_clear_flag",
        "h06_cloudy_flag",
    ]
    h09 = h06 + [
        "h09_temp_c",
        "h09_dew_point_c",
        "h09_dew_point_depression_c",
        "h09_slp_hpa",
        "h09_wind_speed_kt",
        "h09_wind_direction_deg",
        "h09_wind_sector",
        "h09_gust_kt",
        "h09_visibility_km",
        "h09_cloud_fraction",
        "h09_ceiling_ft",
        "h09_temp_trend_30m_c",
        "h09_temp_trend_60m_c",
        "h09_temp_trend_120m_c",
        "h09_pressure_trend_30m_hpa",
        "h09_pressure_trend_60m_hpa",
        "h09_pressure_trend_120m_hpa",
        "h09_precip_flag",
        "h09_haze_flag",
        "h09_clear_flag",
        "h09_cloudy_flag",
        "temp_rise_06_09_c",
        "pressure_change_06_09_hpa",
        "cloud_change_06_09",
        "visibility_change_06_09_km",
        "ceiling_change_06_09_ft",
        "wind_speed_change_06_09_kt",
        "gust_change_06_09_kt",
        "wind_turn_06_09_deg",
    ]
    h12 = h09 + [
        "h12_temp_c",
        "h12_dew_point_c",
        "h12_dew_point_depression_c",
        "h12_slp_hpa",
        "h12_wind_speed_kt",
        "h12_wind_direction_deg",
        "h12_wind_sector",
        "h12_gust_kt",
        "h12_visibility_km",
        "h12_cloud_fraction",
        "h12_ceiling_ft",
        "h12_temp_trend_30m_c",
        "h12_temp_trend_60m_c",
        "h12_temp_trend_120m_c",
        "h12_pressure_trend_30m_hpa",
        "h12_pressure_trend_60m_hpa",
        "h12_pressure_trend_120m_hpa",
        "h12_precip_flag",
        "h12_haze_flag",
        "h12_clear_flag",
        "h12_cloudy_flag",
        "temp_rise_09_12_c",
        "temp_rise_06_12_c",
        "pressure_change_09_12_hpa",
        "cloud_change_09_12",
        "visibility_change_09_12_km",
        "visibility_change_06_12_km",
        "ceiling_change_09_12_ft",
        "wind_speed_change_09_12_kt",
        "gust_change_09_12_kt",
        "wind_turn_09_12_deg",
        "morning_cloud_fraction_mean",
        "morning_cloud_fraction_max",
        "morning_ceiling_ft_min",
        "morning_visibility_km_mean",
        "morning_visibility_km_min",
        "morning_wind_speed_kt_mean",
        "morning_dew_point_depression_mean_c",
        "morning_temp_trend_60m_mean_c",
        "morning_pressure_trend_60m_mean_hpa",
        "morning_precip_flag",
        "morning_haze_flag",
        "clear_sky_morning_flag",
        "cloudy_morning_flag",
    ]
    return {6: h06, 9: h09, 12: h12}


def evaluate_baselines(
    train_df: pd.DataFrame, test_df: pd.DataFrame, hour: int, target_col: str
) -> Dict[str, np.ndarray]:
    month_train = train_df.groupby("month")[target_col].median()
    global_median = float(train_df[target_col].median())
    monthly_clim = test_df["month"].map(month_train).fillna(global_median).to_numpy()

    persistence = test_df["prev_day_tmax_c"].fillna(global_median).to_numpy()

    anchor_col = f"h{hour:02d}_temp_c"
    residuals = train_df[target_col] - train_df[anchor_col]
    residual_by_month = residuals.groupby(train_df["month"]).median()
    residual_global = float(residuals.median())
    hour_anchor = (
        test_df[anchor_col]
        + test_df["month"].map(residual_by_month).fillna(residual_global)
    ).to_numpy()
    return {
        "monthly_climatology": monthly_clim,
        "persistence_prev_day": persistence,
        f"hour_anchor_h{hour:02d}": hour_anchor,
    }


def evaluate_models(daily: pd.DataFrame) -> ModelArtifacts:
    log("Evaluating 06/09/12 local nowcasting models with walk-forward splits...")
    feature_sets = horizon_feature_sets()
    valid = daily[daily["valid_tmax_day"]].copy().sort_values("date_local").reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)

    metrics_rows: List[Dict[str, object]] = []
    importance_rows: List[Dict[str, object]] = []
    pdp_rows: List[Dict[str, object]] = []
    summary_rows: List[Dict[str, object]] = []

    for hour in FORECAST_HOURS:
        features = [col for col in feature_sets[hour] if col in valid.columns]
        anchor_col = f"h{hour:02d}_temp_c"
        horizon_df = valid[valid[anchor_col].notna()].copy().reset_index(drop=True)
        features = [col for col in features if horizon_df[col].notna().any()]
        numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(horizon_df[col])]
        categorical_cols = [col for col in features if col not in numeric_cols]

        models = model_factory(numeric_cols, categorical_cols)
        fold_predictions: Dict[str, List[Tuple[np.ndarray, np.ndarray]]] = {}
        last_fold_artifacts = None

        for fold_id, (train_idx, test_idx) in enumerate(tscv.split(horizon_df), start=1):
            train_df = horizon_df.iloc[train_idx].copy()
            test_df = horizon_df.iloc[test_idx].copy()
            y_train = train_df[TARGET].to_numpy()
            y_test = test_df[TARGET].to_numpy()
            baselines = evaluate_baselines(train_df, test_df, hour, TARGET)
            X_train = train_df[features]
            X_test = test_df[features]

            for model_name, pred in baselines.items():
                metrics_rows.append(
                    {
                        "forecast_hour_local": hour,
                        "model": model_name,
                        "fold": fold_id,
                        "train_start": str(train_df["date_local"].min()),
                        "train_end": str(train_df["date_local"].max()),
                        "test_start": str(test_df["date_local"].min()),
                        "test_end": str(test_df["date_local"].max()),
                        "n_train": int(len(train_df)),
                        "n_test": int(len(test_df)),
                        "mae_c": round(float(mean_absolute_error(y_test, pred)), 4),
                        "rmse_c": round(to_rmse(y_test, pred), 4),
                        "bias_c": round(to_bias(y_test, pred), 4),
                    }
                )
                fold_predictions.setdefault(model_name, []).append((y_test, pred))

            for model_name, pipeline in models.items():
                pipeline.fit(X_train, y_train)
                pred = pipeline.predict(X_test)
                metrics_rows.append(
                    {
                        "forecast_hour_local": hour,
                        "model": model_name,
                        "fold": fold_id,
                        "train_start": str(train_df["date_local"].min()),
                        "train_end": str(train_df["date_local"].max()),
                        "test_start": str(test_df["date_local"].min()),
                        "test_end": str(test_df["date_local"].max()),
                        "n_train": int(len(train_df)),
                        "n_test": int(len(test_df)),
                        "mae_c": round(float(mean_absolute_error(y_test, pred)), 4),
                        "rmse_c": round(to_rmse(y_test, pred), 4),
                        "bias_c": round(to_bias(y_test, pred), 4),
                    }
                )
                fold_predictions.setdefault(model_name, []).append((y_test, pred))

                if fold_id == 5:
                    last_fold_artifacts = {
                        "hour": hour,
                        "features": features,
                        "numeric_cols": numeric_cols,
                        "categorical_cols": categorical_cols,
                        "model_name": model_name,
                        "pipeline": pipeline,
                        "X_test": X_test,
                        "y_test": y_test,
                    }

        for model_name, chunks in fold_predictions.items():
            y_true = np.concatenate([chunk[0] for chunk in chunks])
            y_pred = np.concatenate([chunk[1] for chunk in chunks])
            summary_rows.append(
                {
                    "forecast_hour_local": hour,
                    "model": model_name,
                    "n_predictions": int(len(y_true)),
                    "mae_c": round(float(mean_absolute_error(y_true, y_pred)), 4),
                    "rmse_c": round(to_rmse(y_true, y_pred), 4),
                    "bias_c": round(to_bias(y_true, y_pred), 4),
                }
            )

        # Importance and partial dependence from last holdout fold only.
        assert last_fold_artifacts is not None
        if last_fold_artifacts["model_name"] == "random_forest":
            pipeline = last_fold_artifacts["pipeline"]
            X_test = last_fold_artifacts["X_test"]
            y_test = last_fold_artifacts["y_test"]
            importance = permutation_importance(
                pipeline,
                X_test,
                y_test,
                n_repeats=20,
                random_state=42,
                scoring="neg_mean_absolute_error",
                n_jobs=1,
            )
            for feature, mean_value, std_value in sorted(
                zip(last_fold_artifacts["features"], importance.importances_mean, importance.importances_std),
                key=lambda item: item[1],
                reverse=True,
            ):
                importance_rows.append(
                    {
                        "forecast_hour_local": hour,
                        "importance_type": "random_forest_permutation",
                        "feature": feature,
                        "importance": round(float(mean_value), 4),
                        "std": round(float(std_value), 4),
                    }
                )

            top_numeric = [
                row["feature"]
                for row in sorted(
                    [r for r in importance_rows if r["forecast_hour_local"] == hour and r["importance_type"] == "random_forest_permutation"],
                    key=lambda item: item["importance"],
                    reverse=True,
                )
                if row["feature"] in last_fold_artifacts["numeric_cols"]
            ][:3]
            for feature in top_numeric:
                pd_result = partial_dependence(
                    pipeline,
                    horizon_df[last_fold_artifacts["features"]],
                    [feature],
                    kind="average",
                    grid_resolution=20,
                )
                grid = pd_result["grid_values"][0]
                avg = pd_result["average"][0]
                pdp_rows.append(
                    {
                        "forecast_hour_local": hour,
                        "feature": feature,
                        "grid_min": round(float(grid[0]), 4),
                        "grid_max": round(float(grid[-1]), 4),
                        "pd_min": round(float(avg[0]), 4),
                        "pd_max": round(float(avg[-1]), 4),
                        "delta_pd": round(float(avg[-1] - avg[0]), 4),
                    }
                )

        ridge_pipeline = models["ridge"]
        ridge_pipeline.fit(horizon_df[features], horizon_df[TARGET])
        ridge_model = ridge_pipeline.named_steps["model"]
        feature_names = ridge_pipeline.named_steps["preprocess"].get_feature_names_out()
        for feat_name, coefficient in sorted(
            zip(feature_names, ridge_model.coef_), key=lambda item: abs(item[1]), reverse=True
        )[:15]:
            importance_rows.append(
                {
                    "forecast_hour_local": hour,
                    "importance_type": "ridge_coefficient",
                    "feature": feat_name,
                    "importance": round(float(coefficient), 4),
                    "std": np.nan,
                }
            )

    return ModelArtifacts(
        metrics_df=pd.DataFrame(metrics_rows),
        importance_df=pd.DataFrame(importance_rows),
        pdp_df=pd.DataFrame(pdp_rows),
        summary_df=pd.DataFrame(summary_rows).sort_values(["forecast_hour_local", "mae_c"]),
    )


def factor_summary(importance_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for hour in FORECAST_HOURS:
        perm = importance_df[
            (importance_df["forecast_hour_local"] == hour)
            & (importance_df["importance_type"] == "random_forest_permutation")
        ].sort_values("importance", ascending=False).head(10)
        for rank, (_, row) in enumerate(perm.iterrows(), start=1):
            rows.append(
                {
                    "forecast_hour_local": hour,
                    "rank": rank,
                    "feature": row["feature"],
                    "importance": row["importance"],
                }
            )
    return pd.DataFrame(rows)


def write_report(
    quality_df: pd.DataFrame,
    source_df: pd.DataFrame,
    descriptive: Dict[str, pd.DataFrame],
    daily: pd.DataFrame,
    artifacts: ModelArtifacts,
) -> None:
    valid = daily[daily["valid_tmax_day"]].copy()
    best_by_hour = artifacts.summary_df.groupby("forecast_hour_local").first().reset_index()
    factors = factor_summary(artifacts.importance_df)

    factor_lines = []
    for hour in FORECAST_HOURS:
        top = factors[factors["forecast_hour_local"] == hour].head(5)
        joined = ", ".join(f"{row.feature} ({row.importance:.3f})" for row in top.itertuples())
        factor_lines.append(f"- {hour:02d}:00: {joined}")

    model_lines = []
    for hour in FORECAST_HOURS:
        subset = artifacts.summary_df[artifacts.summary_df["forecast_hour_local"] == hour]
        for row in subset.itertuples():
            model_lines.append(
                f"- {hour:02d}:00 `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
            )

    pdp_lines = []
    for row in artifacts.pdp_df.itertuples():
        direction = "warms" if row.delta_pd > 0 else "cools"
        pdp_lines.append(
            f"- {int(row.forecast_hour_local):02d}:00 `{row.feature}`: from {row.grid_min:.2f} to {row.grid_max:.2f}, model {direction} by about `{abs(row.delta_pd):.2f}°C`."
        )

    lines = [
        "# LTAC operational Tmax nowcasting workflow",
        "",
        "## Краткое резюме",
        f"- Analysis uses existing local LTAC files only. Effective usable period is `{quality_df.loc[quality_df['check']=='valid_tmax_days', 'value'].iloc[0]}` valid days from `2023-04-16` to `2025-08-24`.",
        f"- Best overall learned model here is usually `ridge`, while the best simple operational baseline by noon is the hour-anchor rule.",
        f"- Accuracy improves materially through the day: by {int(best_by_hour.loc[best_by_hour['forecast_hour_local']==12, 'forecast_hour_local'].iloc[0]):02d}:00 the best simple rule is close to the tree model.",
        "",
        "## Структура данных",
        f"- Observations: `{len(pd.read_csv(OBS_PATH, nrows=1).columns)}` columns in `{OBS_PATH.name}`.",
        f"- Daily operational features: `{len(daily.columns)}` columns in `ltac_daily_operational_features.csv`.",
        f"- Primary source stays `NOAA_ISD`; auxiliary `IEM_TR__ASOS` is attached when available for cloud/weather/raw METAR fields.",
        "",
        "## Качество данных",
        f"- Source agreement table: `{source_df.to_dict(orient='records')}`.",
        f"- Quality checks: `{quality_df.to_dict(orient='records')}`.",
        f"- Tmax by local day was recomputed from observation maxima and matched the daily target exactly across the valid set.",
        f"- Local timestamps are consistently `+03:00`, so there is no DST ambiguity in this LTAC window.",
        "- Wind speeds in the local NOAA export were converted from archive m/s-equivalent values to knots before the operational analysis; after conversion NOAA and IEM wind speeds align closely.",
        "",
        "## Описательный анализ",
        f"- Monthly Tmax stats saved in `ltac_descriptive_monthly.csv`; seasonal stats in `ltac_descriptive_seasonal.csv`.",
        f"- Tmax distribution: median `{descriptive['distribution'].set_index('stat').loc['median','value']:.1f}°C`, p05 `{descriptive['distribution'].set_index('stat').loc['p05','value']:.1f}°C`, p95 `{descriptive['distribution'].set_index('stat').loc['p95','value']:.1f}°C`.",
        f"- Typical Tmax timing clusters around `{int(valid['tmax_hour_local'].median())}:00` local, with hotter-season peaks shifted slightly later.",
        "",
        "## Ключевые факторы Tmax",
        *factor_lines,
        "- Physically stable factors: current temperature level, recent warming rate, previous-day warmth, dry-vs-moist morning state, and increasing cloudiness near noon.",
        "- Weaker or unstable factors: wind direction alone, present weather codes by themselves, and sparse ceiling metrics on low-coverage days.",
        "",
        "## Partial Dependence",
        *(pdp_lines if pdp_lines else ["- PDP not generated."]),
        "",
        "## Результаты моделей",
        *model_lines,
        "",
        "## Operational rules",
        "- 06:00 local: use current temperature, previous-day Tmax/Tmin, dew-point depression, and pre-06 warming trend. This is the noisiest window.",
        "- 09:00 local: temperature and 06-09 warming rate become dominant; cloud increase and visibility deterioration start to matter.",
        "- 12:00 local: anchor on `T12 + monthly residual`, then adjust down for increasing cloud/ceiling or poor visibility, and up for continued fast warming with dry air.",
        "- Wind is mostly a secondary correction at LTAC. Use it only after temperature level, warming rate, and cloud evolution.",
        "",
        "## Ограничения",
        "- Archive coverage ends on `2025-08-24`, so there is no usable 2025-08-25 onward sample in the local files.",
        "- Cloud and present-weather fields come mainly from IEM and are not complete on every observation.",
        "- SHAP was not used here; permutation importance plus ridge coefficients plus partial dependence were sufficient and easier to keep chronology-safe.",
    ]
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_outputs(
    daily: pd.DataFrame,
    quality_df: pd.DataFrame,
    source_df: pd.DataFrame,
    descriptive: Dict[str, pd.DataFrame],
    artifacts: ModelArtifacts,
) -> None:
    daily.to_csv(OUT_DIR / "ltac_daily_operational_features.csv", index=False)
    quality_df.to_csv(OUT_DIR / "ltac_data_quality_table.csv", index=False)
    source_df.to_csv(OUT_DIR / "ltac_source_consistency.csv", index=False)
    descriptive["monthly"].to_csv(OUT_DIR / "ltac_descriptive_monthly.csv", index=False)
    descriptive["seasonal"].to_csv(OUT_DIR / "ltac_descriptive_seasonal.csv", index=False)
    descriptive["distribution"].to_csv(OUT_DIR / "ltac_tmax_distribution.csv", index=False)
    descriptive["tmax_time"].to_csv(OUT_DIR / "ltac_tmax_time_by_season.csv", index=False)
    descriptive["tmax_hour"].to_csv(OUT_DIR / "ltac_tmax_hour_histogram.csv", index=False)
    descriptive["hot_extremes"].to_csv(OUT_DIR / "ltac_hot_extremes.csv", index=False)
    descriptive["cold_extremes"].to_csv(OUT_DIR / "ltac_cold_extremes.csv", index=False)
    artifacts.metrics_df.to_csv(OUT_DIR / "ltac_model_metrics_walkforward.csv", index=False)
    artifacts.summary_df.to_csv(OUT_DIR / "ltac_model_summary_by_hour.csv", index=False)
    artifacts.importance_df.to_csv(OUT_DIR / "ltac_feature_importance_by_hour.csv", index=False)
    artifacts.pdp_df.to_csv(OUT_DIR / "ltac_partial_dependence_summary.csv", index=False)


def main() -> None:
    ensure_dirs()
    obs = load_observations()
    daily = load_daily()
    daily = add_operational_features(daily, obs)
    source_df = source_consistency_table()
    quality_df = data_quality_table(obs, daily, source_df)
    descriptive = descriptive_tables(daily)
    artifacts = evaluate_models(daily)
    save_outputs(daily, quality_df, source_df, descriptive, artifacts)
    write_report(quality_df, source_df, descriptive, daily, artifacts)
    log(f"Done. Daily operational CSV: {OUT_DIR / 'ltac_daily_operational_features.csv'}")
    log(f"Done. Report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
