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
from scripts.ltac_operational_nowcast_helpers import (
    add_operational_features,
    circular_diff_deg,
    descriptive_tables,
    factor_summary,
    safe_bool,
    save_outputs,
    season_from_month,
    weather_contains,
    write_report,
)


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


def to_rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(mean_squared_error(y_true, y_pred)) ** 0.5


def to_bias(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(np.mean(np.asarray(y_pred) - np.asarray(y_true)))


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


def main() -> None:
    ensure_dirs()
    obs = load_observations()
    daily = load_daily()
    daily = add_operational_features(daily, obs)
    source_df = source_consistency_table()
    quality_df = data_quality_table(obs, daily, source_df)
    descriptive = descriptive_tables(daily, TARGET)
    artifacts = evaluate_models(daily)
    save_outputs(
        out_dir=OUT_DIR,
        daily=daily,
        quality_df=quality_df,
        source_df=source_df,
        descriptive=descriptive,
        metrics_df=artifacts.metrics_df,
        summary_df=artifacts.summary_df,
        importance_df=artifacts.importance_df,
        pdp_df=artifacts.pdp_df,
    )
    write_report(
        report_path=REPORT_PATH,
        obs_path=OBS_PATH,
        quality_df=quality_df,
        source_df=source_df,
        descriptive=descriptive,
        daily=daily,
        summary_df=artifacts.summary_df,
        importance_df=artifacts.importance_df,
        pdp_df=artifacts.pdp_df,
    )
    log(f"Done. Daily operational CSV: {OUT_DIR / 'ltac_daily_operational_features.csv'}")
    log(f"Done. Report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
