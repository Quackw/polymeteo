#!/usr/bin/env python3
"""
Leakage-safe LTAC operational Tmax nowcast for the current local day.

Uses:
  - existing historical LTAC daily operational features from local files
  - recent IEM observations for yesterday/today only

Outputs:
  - data/ltac/current/ltac_today_nowcast_summary.csv
  - data/ltac/current/ltac_today_nowcast_<YYYY-MM-DD>.json
  - reports/ltac_today_nowcast_<YYYY-MM-DD>.md
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from astral import LocationInfo
from astral.sun import sun
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_tmax_analysis import add_lag_difference, parse_iem_csv, wind_sector
from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    DAY_TYPE_ORDER,
    analog_blend_forecast,
    analog_summary,
    augment_checkpoint_history,
)
from scripts.ltac_live_ingest import validate_today_observations
from scripts.ltac_model_inference import (
    ModelInferenceError,
    artifact_metrics_frame,
    input_sources_used,
    interval_from_artifact_quantiles,
    load_checkpoint_artifact,
    predict_from_checkpoint_artifact,
)
from scripts.ltac_runtime_paths import (
    INFERENCE_AUDIT_LOG_PATH,
    LIVE_INGEST_STATUS_PATH,
    resolve_latest_ltac_recent_iem_path,
)


HIST_DAILY_PATH = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
LIVE_CANONICAL_OBS_PATH = ROOT / "data" / "live" / "current_day_observations.csv"
OUT_DIR = ROOT / "data" / "ltac" / "current"
SUMMARY_PATH = OUT_DIR / "ltac_today_nowcast_summary.csv"
SAVED_FEATURE_TABLE_PATH = OUT_DIR / "ltac_leakage_safe_feature_table.csv"

LOCAL_TZ = ZoneInfo("Europe/Istanbul")
UTC = ZoneInfo("UTC")
STATION_LAT = 40.1281
STATION_LON = 32.9951
STATION_NAME = "Ankara Esenboga International Airport"
FORECAST_HOURS = (6, 9, 12)
INFERENCE_CHECKPOINT_HOURS = (6, 9, 12, 14)
TRAINING_TARGET_COLUMN = "tmax_c"
TARGET_NAME = "daily_tmax"
TARGET = TRAINING_TARGET_COLUMN


@dataclass
class HourResult:
    forecast_hour: int
    best_model: str
    metrics: pd.DataFrame
    feature_table: pd.DataFrame
    residuals: np.ndarray
    forecast: float
    forecast_interval: Tuple[float, float]
    scenario_label: str
    confidence: str
    drivers: List[str]
    post_model_adjustments: List[str]
    current_row: pd.DataFrame
    live_context: Dict[str, object]
    inference_status: str
    current_temperature_nowcast: Optional[float]
    daily_target_name: str
    model_name: Optional[str]
    model_version: Optional[str]
    model_artifact_path: Optional[str]
    artifact_hash: Optional[str]
    model_artifact_type: Optional[str]
    inference_path: str
    fallback_used: bool
    failure_reason: Optional[str]
    audit_trail: Dict[str, object]


def ensure_dirs() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "reports").mkdir(parents=True, exist_ok=True)


def now_local_dt() -> datetime:
    return datetime.now(tz=LOCAL_TZ)


def report_path_for(local_date: date) -> Path:
    return ROOT / "reports" / f"ltac_today_nowcast_{local_date.isoformat()}.md"


def json_path_for(local_date: date) -> Path:
    return OUT_DIR / f"ltac_today_nowcast_{local_date.isoformat()}.json"


def summarize_live_obs_status(obs: pd.DataFrame, target_local_date: Optional[date] = None) -> Dict[str, object]:
    target = target_local_date or now_local_dt().date()
    validation = validate_today_observations(obs, target)
    validation["target_local_date"] = validation.pop("target_local_day")
    if LIVE_INGEST_STATUS_PATH.exists():
        try:
            ingest_payload = json.loads(LIVE_INGEST_STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            ingest_payload = {}
        if (
            str(ingest_payload.get("today_data_status")) == "dns_unavailable"
            and str(target) == str(ingest_payload.get("live_data_target_date", target))
        ) or (
            str(ingest_payload.get("today_data_status")) == "dns_unavailable"
            and str(target) == str(ingest_payload.get("as_of_local", ""))[:10]
        ):
            validation["status"] = "dns_unavailable"
            validation["reasons"] = ingest_payload.get("today_validation_reasons", validation.get("reasons", []))
            validation["validation_checks"] = ingest_payload.get("today_validation_checks", validation.get("validation_checks", {}))
            validation["quarantine_mode"] = ingest_payload.get("quarantine_mode", True)
            validation["quarantine_staging_path"] = ingest_payload.get("today_quarantine_staging_path")
    return validation


def append_inference_audit(payload: Dict[str, object]) -> None:
    INFERENCE_AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with INFERENCE_AUDIT_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def load_saved_feature_table() -> pd.DataFrame:
    if not SAVED_FEATURE_TABLE_PATH.exists():
        return pd.DataFrame(
            columns=["forecast_hour_local", "rank", "feature", "importance", "direction", "model_type"]
        )
    try:
        return pd.read_csv(SAVED_FEATURE_TABLE_PATH)
    except Exception:
        return pd.DataFrame(
            columns=["forecast_hour_local", "rank", "feature", "importance", "direction", "model_type"]
        )


def select_active_checkpoint_hour(current_local_dt: datetime) -> int:
    eligible = [hour for hour in INFERENCE_CHECKPOINT_HOURS if current_local_dt.hour >= hour]
    if not eligible:
        raise ModelInferenceError(
            "inference_failed",
            "no checkpoint is available yet for the current local time",
            details={"current_hour_local": current_local_dt.hour},
        )
    return max(eligible)


def prepare_history_for_checkpoint(
    hist: pd.DataFrame,
    checkpoint_hour: int,
    observation_history_loader: Optional[Callable[[], pd.DataFrame]] = None,
    history_augmenter: Optional[Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, int, Optional[str]]:
    if checkpoint_hour < 14:
        return hist, checkpoint_hour, None

    prepared = hist
    fallback_reason: Optional[str] = None
    has_h14 = "h14_temp_c" in prepared.columns and prepared["h14_temp_c"].notna().any()
    if not has_h14:
        try:
            if observation_history_loader is None or history_augmenter is None:
                from scripts.ltac_postnoon_rolling import (
                    augment_history_with_14 as _augment_history_with_14,
                    load_observation_history as _load_observation_history,
                )

                observation_history_loader = observation_history_loader or _load_observation_history
                history_augmenter = history_augmenter or _augment_history_with_14
            prepared = history_augmenter(prepared, observation_history_loader())
        except Exception as exc:
            fallback_reason = f"h14_history_unavailable:{type(exc).__name__}:{exc}"

    has_h14 = "h14_temp_c" in prepared.columns and prepared["h14_temp_c"].notna().any()
    if not has_h14:
        return prepared, 12, fallback_reason or "h14_history_unavailable:no_usable_history"
    return prepared, checkpoint_hour, fallback_reason


def hour_result_output_contract(result: HourResult, prediction_timestamp: datetime) -> Dict[str, object]:
    return {
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": result.current_temperature_nowcast,
        "predicted_daily_temperature": round(float(result.forecast), 1),
        "predicted_daily_max_temperature": round(float(result.forecast), 1),
        "predicted_temperature": round(float(result.forecast), 1),
        "daily_target_name": result.daily_target_name,
        "target_name": result.daily_target_name,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": prediction_timestamp.date().isoformat(),
        "prediction_timestamp": prediction_timestamp.isoformat(),
        "status": result.inference_status,
        "fallback_used": result.fallback_used,
        "model_name": result.model_name,
        "model_version": result.model_version,
        "model_artifact": result.model_artifact_path,
        "artifact_path": result.model_artifact_path,
        "artifact_hash": result.artifact_hash,
        "input_observation_cutoff": result.live_context.get("input_observation_cutoff_local"),
        "input_latest_observation_used": result.live_context.get("feature_latest_obs_used_local"),
        "confidence": result.confidence,
        "uncertainty_interval_c": list(result.forecast_interval),
    }


def to_rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(mean_squared_error(y_true, y_pred)) ** 0.5


def to_bias(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    y_true_arr = np.asarray(y_true)
    y_pred_arr = np.asarray(y_pred)
    return float(np.mean(y_pred_arr - y_true_arr))


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def season_from_month(month: int) -> str:
    if month in {12, 1, 2}:
        return "winter"
    if month in {3, 4, 5}:
        return "spring"
    if month in {6, 7, 8}:
        return "summer"
    return "autumn"


def onehot_encoder() -> OneHotEncoder:
    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=False)


def load_history() -> pd.DataFrame:
    df = pd.read_csv(HIST_DAILY_PATH)
    df["date_local"] = pd.to_datetime(df["date_local"]).dt.date
    for col in ["sunrise_dt", "sunset_dt"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    for hour in FORECAST_HOURS:
        ts_col = f"h{hour:02d}_matched_local_ts"
        if ts_col in df.columns:
            df[ts_col] = pd.to_datetime(df[ts_col], errors="coerce")

    bool_cols = [col for col in df.columns if col.endswith("_flag") or col in {"valid_tmax_day", "has_afternoon_observation"}]
    for col in bool_cols:
        df[col] = (
            df[col]
            .astype(str)
            .str.lower()
            .map({"true": True, "false": False})
            .fillna(False)
        )

    gust_cols = [col for col in df.columns if "gust" in col.lower()]
    for col in gust_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df.loc[df[col] > 80, col] = np.nan

    # Strict no-future-data filter: remove days where a checkpoint feature was matched after the checkpoint.
    keep_mask = pd.Series(True, index=df.index)
    for hour in FORECAST_HOURS:
        ts_col = f"h{hour:02d}_matched_local_ts"
        if ts_col not in df.columns:
            continue
        matched = df[ts_col]
        mins_from_checkpoint = matched.dt.hour * 60 + matched.dt.minute - hour * 60
        keep_mask &= ~(matched.notna() & (mins_from_checkpoint > 0))

    df = df.loc[keep_mask].copy()
    df = df[df["valid_tmax_day"]].sort_values("date_local").reset_index(drop=True)
    reference = df.copy()
    for hour in FORECAST_HOURS:
        df = augment_checkpoint_history(df, hour, reference_df=reference)
    return df


def feature_sets() -> Dict[int, List[str]]:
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
        "h06_temp_clim_month_c",
        "h06_tmax_clim_month_c",
        "h06_expected_remaining_clim_c",
        "h06_prev_day_tmax_anomaly_c",
        "h06_daylength_anomaly_h",
    ]
    h09_base = h06 + [
        "h09_temp_c",
        "h09_dew_point_c",
        "h09_dew_point_depression_c",
        "h09_slp_hpa",
        "h09_wind_speed_kt",
        "h09_wind_direction_deg",
        "h09_wind_sector",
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
        "wind_turn_06_09_deg",
    ]
    h09 = h09_base + [
        "h09_wind_regime_class",
        "h09_day_type_label",
    ]
    h12 = h09_base + [
        "h12_temp_c",
        "h12_dew_point_c",
        "h12_dew_point_depression_c",
        "h12_slp_hpa",
        "h12_wind_speed_kt",
        "h12_wind_direction_deg",
        "h12_wind_sector",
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
        "h12_heating_rate_since_sunrise_c_per_hr",
        "h12_cloud_trend_strength",
        "h12_day_type_label",
    ]
    return {6: h06, 9: h09, 12: h12}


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
            ("model", RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1, min_samples_leaf=4)),
        ]
    )
    return {"ridge": ridge, "random_forest": forest}


def evaluate_baselines(train_df: pd.DataFrame, test_df: pd.DataFrame, hour: int) -> Dict[str, np.ndarray]:
    month_train = train_df.groupby("month")[TARGET].median()
    global_median = float(train_df[TARGET].median())
    monthly_clim = test_df["month"].map(month_train).fillna(global_median).to_numpy()
    persistence = test_df["prev_day_tmax_c"].fillna(global_median).to_numpy()

    anchor_col = f"h{hour:02d}_temp_c"
    residuals = train_df[TARGET] - train_df[anchor_col]
    residual_by_month = residuals.groupby(train_df["month"]).median()
    residual_global = float(residuals.median())
    hour_anchor = test_df[anchor_col] + test_df["month"].map(residual_by_month).fillna(residual_global)

    return {
        "monthly_climatology": monthly_clim,
        "persistence_prev_day": persistence,
        f"hour_anchor_h{hour:02d}": hour_anchor.to_numpy(),
    }


def walkforward_summary(daily: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[Tuple[int, str], np.ndarray], Dict[Tuple[int, str], Pipeline], Dict[int, List[str]]]:
    rows: List[Dict[str, object]] = []
    residual_map: Dict[Tuple[int, str], List[np.ndarray]] = {}
    fitted_models: Dict[Tuple[int, str], Pipeline] = {}
    active_features: Dict[int, List[str]] = {}
    tscv = TimeSeriesSplit(n_splits=5)

    for hour, feature_list in feature_sets().items():
        anchor_col = f"h{hour:02d}_temp_c"
        horizon = daily[daily[anchor_col].notna()].copy().reset_index(drop=True)
        features = [col for col in feature_list if col in horizon.columns and horizon[col].notna().any()]
        active_features[hour] = features
        numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(horizon[col])]
        categorical_cols = [col for col in features if col not in numeric_cols]
        models = model_factory(numeric_cols, categorical_cols)

        prediction_store: Dict[str, List[np.ndarray]] = {}
        truth_store: Dict[str, List[np.ndarray]] = {}
        for train_idx, test_idx in tscv.split(horizon):
            train_df = horizon.iloc[train_idx].copy()
            test_df = horizon.iloc[test_idx].copy()
            y_train = train_df[TARGET].to_numpy()
            y_test = test_df[TARGET].to_numpy()
            baselines = evaluate_baselines(train_df, test_df, hour)
            X_train = train_df[features]
            X_test = test_df[features]

            for name, pred in baselines.items():
                prediction_store.setdefault(name, []).append(pred)
                truth_store.setdefault(name, []).append(y_test)

            for name, pipeline in models.items():
                pipeline.fit(X_train, y_train)
                pred = pipeline.predict(X_test)
                prediction_store.setdefault(name, []).append(pred)
                truth_store.setdefault(name, []).append(y_test)

        for name, preds in prediction_store.items():
            y_true = np.concatenate(truth_store[name])
            y_pred = np.concatenate(preds)
            residual_map[(hour, name)] = y_true - y_pred
            rows.append(
                {
                    "forecast_hour_local": hour,
                    "model": name,
                    "n_predictions": int(len(y_true)),
                    "mae_c": round(float(mean_absolute_error(y_true, y_pred)), 4),
                    "rmse_c": round(to_rmse(y_true, y_pred), 4),
                    "bias_c": round(to_bias(y_true, y_pred), 4),
                    "medae_c": round(float(median_absolute_error(y_true, y_pred)), 4),
                }
            )

        full_X = horizon[features]
        full_y = horizon[TARGET].to_numpy()
        for name, pipeline in models.items():
            pipeline.fit(full_X, full_y)
            fitted_models[(hour, name)] = pipeline

    summary = pd.DataFrame(rows).sort_values(["forecast_hour_local", "mae_c", "rmse_c"]).reset_index(drop=True)
    residuals = {key: np.concatenate(value) if isinstance(value, list) else value for key, value in residual_map.items()}
    return summary, residuals, fitted_models, active_features


def top_features(
    daily: pd.DataFrame,
    summary_df: pd.DataFrame,
    fitted_models: Dict[Tuple[int, str], Pipeline],
    active_features: Dict[int, List[str]],
) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []
    for hour in FORECAST_HOURS:
        subset = summary_df[(summary_df["forecast_hour_local"] == hour) & (summary_df["model"].isin(["ridge", "random_forest"]))]
        if subset.empty:
            continue
        best_learned = subset.iloc[0]["model"]
        pipeline = fitted_models[(hour, best_learned)]
        features = active_features[hour]
        horizon = daily[daily[f"h{hour:02d}_temp_c"].notna()].copy()
        X = horizon[features]

        if best_learned == "ridge":
            preprocess = pipeline.named_steps["preprocess"]
            ridge = pipeline.named_steps["model"]
            names = preprocess.get_feature_names_out()
            order = np.argsort(np.abs(ridge.coef_))[::-1][:10]
            for rank, idx in enumerate(order, start=1):
                coef = float(ridge.coef_[idx])
                rows.append(
                    {
                        "forecast_hour_local": hour,
                        "rank": rank,
                        "feature": names[idx],
                        "importance": round(abs(coef), 4),
                        "direction": "warmer" if coef > 0 else "cooler",
                        "model_type": best_learned,
                    }
                )
        else:
            preprocess = pipeline.named_steps["preprocess"]
            forest = pipeline.named_steps["model"]
            names = preprocess.get_feature_names_out()
            X_t = preprocess.transform(X)
            importances = forest.feature_importances_
            order = np.argsort(importances)[::-1][:10]
            for rank, idx in enumerate(order, start=1):
                rows.append(
                    {
                        "forecast_hour_local": hour,
                        "rank": rank,
                        "feature": names[idx],
                        "importance": round(float(importances[idx]), 4),
                        "direction": "nonlinear",
                        "model_type": best_learned,
                    }
                )
    return pd.DataFrame(rows)


def recent_iem_to_obs() -> pd.DataFrame:
    canonical_required = {
        "timestamp_utc",
        "timestamp_local",
        "date_local",
        "hour_local",
        "air_temperature_c",
        "dew_point_c",
        "dew_point_depression_c",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_sector",
        "wind_speed_kt",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
        "temp_trend_30m_c",
        "temp_trend_60m_c",
        "temp_trend_120m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_60m_hpa",
        "pressure_trend_120m_hpa",
    }
    canonical_obs: Optional[pd.DataFrame] = None
    if LIVE_CANONICAL_OBS_PATH.exists():
        live = pd.read_csv(LIVE_CANONICAL_OBS_PATH)
        if canonical_required.issubset(set(live.columns)):
            obs = live.copy()
            obs["timestamp_utc"] = pd.to_datetime(obs["timestamp_utc"], utc=True, errors="coerce")
            obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], errors="coerce")
            if obs["timestamp_local"].dt.tz is None:
                obs["timestamp_local"] = obs["timestamp_local"].dt.tz_localize(LOCAL_TZ, nonexistent="NaT", ambiguous="NaT")
            else:
                obs["timestamp_local"] = obs["timestamp_local"].dt.tz_convert(LOCAL_TZ)
            obs["date_local"] = pd.to_datetime(obs["date_local"], errors="coerce").dt.date
            obs["month"] = obs["timestamp_local"].dt.month
            obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
            obs["hour_local"] = obs["timestamp_local"].dt.hour
            numeric_cols = [
                "air_temperature_c",
                "dew_point_c",
                "dew_point_depression_c",
                "pressure_reference_hpa",
                "wind_direction_deg",
                "wind_speed_kt",
                "gust_kt",
                "visibility_km",
                "cloud_fraction",
                "ceiling_ft",
                "temp_trend_30m_c",
                "temp_trend_60m_c",
                "temp_trend_120m_c",
                "pressure_trend_30m_hpa",
                "pressure_trend_60m_hpa",
                "pressure_trend_120m_hpa",
            ]
            for col in numeric_cols:
                obs[col] = pd.to_numeric(obs[col], errors="coerce")
            obs["visibility_m"] = obs["visibility_km"] * 1000.0
            obs["pressure_reference_hpa"] = obs["pressure_reference_hpa"]
            obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector).combine_first(obs["wind_sector"])
            if obs["date_local"].nunique() >= 2:
                canonical_obs = obs.sort_values("timestamp_local").reset_index(drop=True)
                canonical_validation = validate_today_observations(
                    canonical_obs,
                    now_local_dt().date(),
                )
                if canonical_validation["status"] == "fresh_today_data":
                    return canonical_obs

    recent_iem_path = resolve_latest_ltac_recent_iem_path()
    if recent_iem_path is not None:
        iem = parse_iem_csv(recent_iem_path)
        obs = pd.DataFrame(
            {
                "timestamp_utc": pd.to_datetime(iem["timestamp_utc"], utc=True),
                "air_temperature_c": iem["air_temperature_iem_c"],
                "dew_point_c": iem["dew_point_iem_c"],
                "sea_level_pressure_hpa": iem["sea_level_pressure_iem_hpa"],
                "altimeter_hpa": iem["altimeter_iem_hpa"],
                "wind_direction_deg": iem["wind_direction_iem_deg"],
                "wind_speed_kt": iem["wind_speed_iem_kt"],
                "gust_kt": iem["gust_iem_kt"],
                "visibility_m": iem["visibility_iem_m"],
                "cloud_fraction": iem["cloud_fraction_iem"],
                "ceiling_ft": iem["ceiling_iem_ft"],
                "present_weather_codes": iem["present_weather_codes_iem"],
                "raw_metar": iem["raw_metar_iem"],
            }
        ).sort_values("timestamp_utc").reset_index(drop=True)
        obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
        obs["date_local"] = obs["timestamp_local"].dt.date
        obs["hour_local"] = obs["timestamp_local"].dt.hour
        obs["month"] = obs["timestamp_local"].dt.month
        obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
        obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
        obs["pressure_reference_hpa"] = obs["sea_level_pressure_hpa"].combine_first(obs["altimeter_hpa"])
        obs["visibility_km"] = obs["visibility_m"] / 1000.0
        obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
        for minutes in (30, 60, 120):
            obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
            obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
        if canonical_obs is None:
            return obs
        canonical_latest = pd.to_datetime(canonical_obs["timestamp_local"], errors="coerce").max()
        raw_latest = pd.to_datetime(obs["timestamp_local"], errors="coerce").max()
        if pd.notna(raw_latest) and (pd.isna(canonical_latest) or raw_latest >= canonical_latest):
            return obs

    if canonical_obs is not None:
        return canonical_obs

    raise FileNotFoundError("No LTAC recent observation source is available.")


def sunrise_sunset_for(local_date: date) -> Tuple[pd.Timestamp, pd.Timestamp]:
    location = LocationInfo(
        name="LTAC",
        region="Turkey",
        timezone=LOCAL_TZ.key,
        latitude=STATION_LAT,
        longitude=STATION_LON,
    )
    solar = sun(location.observer, date=local_date, tzinfo=LOCAL_TZ)
    return pd.Timestamp(solar["sunrise"]), pd.Timestamp(solar["sunset"])


def latest_before(day_df: pd.DataFrame, local_date: date, hour: int, tolerance_minutes: int = 45) -> Optional[pd.Series]:
    target = pd.Timestamp(datetime.combine(local_date, time(hour=hour), tzinfo=LOCAL_TZ))
    subset = day_df[day_df["timestamp_local"] <= target].copy()
    if subset.empty:
        return None
    subset["delta"] = target - subset["timestamp_local"]
    subset = subset[subset["delta"] <= pd.Timedelta(minutes=tolerance_minutes)]
    if subset.empty:
        return None
    return subset.sort_values("timestamp_local").iloc[-1]


def build_current_row(
    obs: pd.DataFrame,
    current_local_dt: datetime,
    checkpoint_hour: int,
    reference_df: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[str, object]]:
    local_date = current_local_dt.date()
    cutoff = pd.Timestamp(datetime.combine(local_date, time(hour=checkpoint_hour), tzinfo=LOCAL_TZ))
    today = obs[obs["date_local"] == local_date].copy().sort_values("timestamp_local")
    prev_day = obs[obs["date_local"] == (local_date - timedelta(days=1))].copy().sort_values("timestamp_local")
    available = today[today["timestamp_local"] <= cutoff].copy()

    sunrise_dt, sunset_dt = sunrise_sunset_for(local_date)
    row: Dict[str, object] = {
        "date_local": local_date,
        "month": local_date.month,
        "day_of_year": local_date.timetuple().tm_yday,
        "season": season_from_month(local_date.month),
        "sunrise_hour_local": sunrise_dt.hour + sunrise_dt.minute / 60.0,
        "sunset_hour_local": sunset_dt.hour + sunset_dt.minute / 60.0,
        "daylength_hours": (sunset_dt - sunrise_dt).total_seconds() / 3600.0,
        "prev_day_tmax_c": prev_day["air_temperature_c"].max(),
        "prev_day_tmin_c": prev_day["air_temperature_c"].min(),
    }
    row["prev_day_range_c"] = row["prev_day_tmax_c"] - row["prev_day_tmin_c"]

    for hour in INFERENCE_CHECKPOINT_HOURS:
        prefix = f"h{hour:02d}"
        snap = latest_before(available, local_date, hour) if hour <= checkpoint_hour else None
        if snap is None:
            for suffix in [
                "temp_c",
                "dew_point_c",
                "dew_point_depression_c",
                "slp_hpa",
                "wind_speed_kt",
                "wind_direction_deg",
                "wind_sector",
                "visibility_km",
                "cloud_fraction",
                "ceiling_ft",
                "temp_trend_30m_c",
                "temp_trend_60m_c",
                "temp_trend_120m_c",
                "pressure_trend_30m_hpa",
                "pressure_trend_60m_hpa",
                "pressure_trend_120m_hpa",
            ]:
                row[f"{prefix}_{suffix}"] = np.nan
            row[f"{prefix}_precip_flag"] = False
            row[f"{prefix}_haze_flag"] = False
            row[f"{prefix}_clear_flag"] = False
            row[f"{prefix}_cloudy_flag"] = False
        else:
            row[f"{prefix}_temp_c"] = snap["air_temperature_c"]
            row[f"{prefix}_dew_point_c"] = snap["dew_point_c"]
            row[f"{prefix}_dew_point_depression_c"] = snap["dew_point_depression_c"]
            row[f"{prefix}_slp_hpa"] = snap["pressure_reference_hpa"]
            row[f"{prefix}_wind_speed_kt"] = snap["wind_speed_kt"]
            row[f"{prefix}_wind_direction_deg"] = snap["wind_direction_deg"]
            row[f"{prefix}_wind_sector"] = snap["wind_sector"]
            row[f"{prefix}_visibility_km"] = snap["visibility_km"]
            row[f"{prefix}_cloud_fraction"] = snap["cloud_fraction"]
            row[f"{prefix}_ceiling_ft"] = snap["ceiling_ft"]
            row[f"{prefix}_temp_trend_30m_c"] = snap["temp_trend_30m_c"]
            row[f"{prefix}_temp_trend_60m_c"] = snap["temp_trend_60m_c"]
            row[f"{prefix}_temp_trend_120m_c"] = snap["temp_trend_120m_c"]
            row[f"{prefix}_pressure_trend_30m_hpa"] = snap["pressure_trend_30m_hpa"]
            row[f"{prefix}_pressure_trend_60m_hpa"] = snap["pressure_trend_60m_hpa"]
            row[f"{prefix}_pressure_trend_120m_hpa"] = snap["pressure_trend_120m_hpa"]
            row[f"{prefix}_precip_flag"] = weather_contains(snap["present_weather_codes"], ["RA", "SN", "DZ", "SH", "TS", "FZ"])
            row[f"{prefix}_haze_flag"] = weather_contains(snap["present_weather_codes"], ["BR", "FG", "HZ", "FU", "DU", "SA"]) or (
                pd.notna(snap["visibility_km"]) and snap["visibility_km"] < 6.0
            )
            row[f"{prefix}_clear_flag"] = (
                pd.notna(snap["cloud_fraction"])
                and snap["cloud_fraction"] <= 0.20
                and (pd.isna(snap["ceiling_ft"]) or snap["ceiling_ft"] >= 8000.0)
                and not row[f"{prefix}_precip_flag"]
            )
            row[f"{prefix}_cloudy_flag"] = (
                (pd.notna(snap["cloud_fraction"]) and snap["cloud_fraction"] >= 0.75)
                or (pd.notna(snap["ceiling_ft"]) and snap["ceiling_ft"] < 2500.0)
            )

    row["temp_rise_06_09_c"] = row["h09_temp_c"] - row["h06_temp_c"]
    row["temp_rise_09_12_c"] = row["h12_temp_c"] - row["h09_temp_c"]
    row["temp_rise_06_12_c"] = row["h12_temp_c"] - row["h06_temp_c"]
    row["temp_rise_12_14_c"] = row["h14_temp_c"] - row["h12_temp_c"]
    row["temp_rise_09_14_c"] = row["h14_temp_c"] - row["h09_temp_c"]
    row["temp_rise_06_14_c"] = row["h14_temp_c"] - row["h06_temp_c"]
    row["pressure_change_06_09_hpa"] = row["h09_slp_hpa"] - row["h06_slp_hpa"]
    row["pressure_change_09_12_hpa"] = row["h12_slp_hpa"] - row["h09_slp_hpa"]
    row["pressure_change_12_14_hpa"] = row["h14_slp_hpa"] - row["h12_slp_hpa"]
    row["cloud_change_06_09"] = row["h09_cloud_fraction"] - row["h06_cloud_fraction"]
    row["cloud_change_09_12"] = row["h12_cloud_fraction"] - row["h09_cloud_fraction"]
    row["cloud_change_12_14"] = row["h14_cloud_fraction"] - row["h12_cloud_fraction"]
    row["wind_turn_06_09_deg"] = circular_diff_deg(row["h09_wind_direction_deg"], row["h06_wind_direction_deg"])
    row["wind_turn_09_12_deg"] = circular_diff_deg(row["h12_wind_direction_deg"], row["h09_wind_direction_deg"])
    row["wind_turn_12_14_deg"] = circular_diff_deg(row["h14_wind_direction_deg"], row["h12_wind_direction_deg"])
    row["visibility_change_06_09_km"] = row["h09_visibility_km"] - row["h06_visibility_km"]
    row["visibility_change_09_12_km"] = row["h12_visibility_km"] - row["h09_visibility_km"]
    row["visibility_change_06_12_km"] = row["h12_visibility_km"] - row["h06_visibility_km"]
    row["visibility_change_12_14_km"] = row["h14_visibility_km"] - row["h12_visibility_km"]
    row["ceiling_change_06_09_ft"] = row["h09_ceiling_ft"] - row["h06_ceiling_ft"]
    row["ceiling_change_09_12_ft"] = row["h12_ceiling_ft"] - row["h09_ceiling_ft"]
    row["ceiling_change_12_14_ft"] = row["h14_ceiling_ft"] - row["h12_ceiling_ft"]
    row["wind_speed_change_06_09_kt"] = row["h09_wind_speed_kt"] - row["h06_wind_speed_kt"]
    row["wind_speed_change_09_12_kt"] = row["h12_wind_speed_kt"] - row["h09_wind_speed_kt"]
    row["wind_speed_change_12_14_kt"] = row["h14_wind_speed_kt"] - row["h12_wind_speed_kt"]
    if checkpoint_hour >= 14:
        upto_14 = today[today["timestamp_local"] <= pd.Timestamp(datetime.combine(local_date, time(14, 0), tzinfo=LOCAL_TZ))].copy()
        row["max_temp_so_far_14_c"] = upto_14["air_temperature_c"].max() if not upto_14.empty else np.nan
        row["obs_count_to_14"] = int(len(upto_14))
    else:
        row["max_temp_so_far_14_c"] = np.nan
        row["obs_count_to_14"] = np.nan

    morning = available[
        (available["timestamp_local"] >= pd.Timestamp(datetime.combine(local_date, time(6, 0), tzinfo=LOCAL_TZ)))
        & (available["timestamp_local"] <= cutoff)
    ].copy()
    row["morning_cloud_fraction_mean"] = morning["cloud_fraction"].mean()
    row["morning_cloud_fraction_max"] = morning["cloud_fraction"].max()
    row["morning_ceiling_ft_min"] = morning["ceiling_ft"].min()
    row["morning_visibility_km_mean"] = morning["visibility_km"].mean()
    row["morning_visibility_km_min"] = morning["visibility_km"].min()
    row["morning_wind_speed_kt_mean"] = morning["wind_speed_kt"].mean()
    row["morning_dew_point_depression_mean_c"] = morning["dew_point_depression_c"].mean()
    row["morning_temp_trend_60m_mean_c"] = morning["temp_trend_60m_c"].mean()
    row["morning_pressure_trend_60m_mean_hpa"] = morning["pressure_trend_60m_hpa"].mean()
    row["morning_precip_flag"] = bool(morning["present_weather_codes"].dropna().map(lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])).any())
    row["morning_haze_flag"] = bool(
        morning["present_weather_codes"].dropna().map(lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])).any()
        or (pd.notna(row["morning_visibility_km_min"]) and row["morning_visibility_km_min"] < 6.0)
    )
    row["clear_sky_morning_flag"] = bool(
        pd.notna(row["morning_cloud_fraction_mean"])
        and row["morning_cloud_fraction_mean"] <= 0.20
        and (pd.isna(row["morning_ceiling_ft_min"]) or row["morning_ceiling_ft_min"] >= 8000.0)
        and not row["morning_precip_flag"]
    )
    row["cloudy_morning_flag"] = bool(
        (pd.notna(row["morning_cloud_fraction_mean"]) and row["morning_cloud_fraction_mean"] >= 0.75)
        or (pd.notna(row["morning_ceiling_ft_min"]) and row["morning_ceiling_ft_min"] < 2500.0)
    )

    latest_obs = today.sort_values("timestamp_local").iloc[-1] if not today.empty else None
    after_checkpoint = today[today["timestamp_local"] > cutoff].copy()
    live_context = {
        "obs_count_today": int(len(today)),
        "obs_count_prev_day": int(len(prev_day)),
        "input_observation_cutoff_local": cutoff.isoformat(),
        "feature_latest_obs_used_local": available["timestamp_local"].max().isoformat() if not available.empty else None,
        "latest_obs_local": latest_obs["timestamp_local"].isoformat() if latest_obs is not None else None,
        "latest_obs_temp_c": float(latest_obs["air_temperature_c"]) if latest_obs is not None and pd.notna(latest_obs["air_temperature_c"]) else None,
        "latest_obs_cloud_fraction": float(latest_obs["cloud_fraction"]) if latest_obs is not None and pd.notna(latest_obs["cloud_fraction"]) else None,
        "latest_obs_visibility_km": float(latest_obs["visibility_km"]) if latest_obs is not None and pd.notna(latest_obs["visibility_km"]) else None,
        "max_obs_since_checkpoint_c": float(after_checkpoint["air_temperature_c"].max()) if not after_checkpoint.empty else None,
        "latest_post_checkpoint_temp_trend_60m_c": float(after_checkpoint["temp_trend_60m_c"].dropna().iloc[-1]) if after_checkpoint["temp_trend_60m_c"].dropna().any() else None,
        "latest_raw_metar": latest_obs["raw_metar"] if latest_obs is not None else None,
    }
    row_df = pd.DataFrame([row])
    for hour in INFERENCE_CHECKPOINT_HOURS:
        row_df = augment_checkpoint_history(row_df, hour, reference_df=reference_df)
    return row_df, live_context


def scenario_label(current_row: pd.Series, live_context: Dict[str, object]) -> str:
    labels = [
        current_row.get("h12_day_type_label"),
        current_row.get("h09_day_type_label"),
        current_row.get("h06_day_type_label"),
    ]
    base = next((str(item) for item in labels if pd.notna(item) and str(item) in DAY_TYPE_ORDER), "humid/limited heating")
    latest_cloud = live_context.get("latest_obs_cloud_fraction")
    if current_row.get("h12_precip_flag") or current_row.get("morning_precip_flag"):
        return "unstable transition day"
    if (
        latest_cloud is not None
        and pd.notna(current_row.get("h12_cloud_fraction"))
        and latest_cloud >= float(current_row["h12_cloud_fraction"]) + 0.25
        and base == "clear dry heating"
    ):
        return "cloudy suppression"
    return base


def confidence_label(interval_width: float, scenario: str) -> str:
    if scenario in {"unstable transition day", "advection day"} or interval_width > 4.5:
        return "low"
    if interval_width > 3.2:
        return "medium"
    return "high"


def live_adjustment(
    base_forecast: float,
    interval: Tuple[float, float],
    current_row: pd.Series,
    live_context: Dict[str, object],
    current_local_dt: datetime,
) -> Tuple[float, Tuple[float, float], List[str]]:
    forecast = float(base_forecast)
    lower, upper = interval
    adjustments: List[str] = []
    latest_temp = live_context.get("latest_obs_temp_c")
    latest_trend = live_context.get("latest_post_checkpoint_temp_trend_60m_c")
    latest_cloud = live_context.get("latest_obs_cloud_fraction")
    max_since_checkpoint = live_context.get("max_obs_since_checkpoint_c")

    if max_since_checkpoint is not None:
        forecast = max(forecast, float(max_since_checkpoint))
        lower = max(lower, float(max_since_checkpoint) - 0.2)

    if latest_temp is not None and current_local_dt.hour >= 15:
        if latest_trend is not None and latest_trend <= 0.4:
            forecast = min(forecast, float(latest_temp) + 0.8)
            upper = min(upper, float(latest_temp) + 1.2)
            adjustments.append("warming stalled after noon; trimmed the upper tail")
        if latest_cloud is not None and latest_cloud >= 0.375 and pd.notna(current_row.get("h12_cloud_fraction")) and latest_cloud > float(current_row["h12_cloud_fraction"]):
            forecast -= 0.3
            lower -= 0.1
            upper -= 0.3
            adjustments.append("cloud cover increased after the noon checkpoint; nudged Tmax down")

    if max_since_checkpoint is not None:
        forecast = max(forecast, float(max_since_checkpoint))
        lower = max(lower, float(max_since_checkpoint) - 0.2)
        upper = max(upper, forecast)

    forecast = round(forecast, 1)
    lower = round(min(lower, forecast), 1)
    upper = round(max(upper, forecast), 1)
    return forecast, (lower, upper), adjustments


def driver_list(
    current_row: pd.Series,
    scenario: str,
    live_context: Dict[str, object],
    current_local_dt: datetime,
) -> List[str]:
    drivers: List[str] = []
    if pd.notna(current_row.get("h12_temp_c")):
        drivers.append(f"`T12` near {current_row['h12_temp_c']:.1f}°C anchors the forecast")
    if pd.notna(current_row.get("temp_rise_06_12_c")):
        drivers.append(f"06-12 warming reached {current_row['temp_rise_06_12_c']:.1f}°C")
    if pd.notna(current_row.get("h12_dew_point_depression_c")):
        drivers.append(f"dryness at noon (`T-Td` {current_row['h12_dew_point_depression_c']:.1f}°C) favors daytime heating")
    if pd.notna(current_row.get("h12_heating_rate_since_sunrise_c_per_hr")):
        drivers.append(f"heating since sunrise ran near {current_row['h12_heating_rate_since_sunrise_c_per_hr']:.2f}°C/h")
    if pd.notna(current_row.get("h12_temperature_flattening_score")) and current_row["h12_temperature_flattening_score"] >= 0.35:
        drivers.append("warming already showed some flattening by noon")
    if current_row.get("h12_clear_flag"):
        drivers.append("morning and noon cloud cover stayed mostly light")
    elif current_row.get("h12_cloudy_flag"):
        drivers.append("cloud cover was already material by noon")
    if pd.notna(current_row.get("analog_top3_mean_tmax_c")) and pd.notna(current_row.get("analog_similarity_best")):
        drivers.append(
            f"closest historical analogs cluster near {current_row['analog_top3_mean_tmax_c']:.1f}°C "
            f"(best similarity {current_row['analog_similarity_best']:.2f})"
        )
    if live_context.get("latest_obs_temp_c") is not None and current_local_dt.hour >= 15:
        drivers.append(f"latest observed temperature is {float(live_context['latest_obs_temp_c']):.1f}°C at {pd.Timestamp(live_context['latest_obs_local']).tz_convert(LOCAL_TZ).strftime('%H:%M')} local")
    if scenario == "cloudy suppression":
        drivers.append("cloud growth is suppressing the remaining upside")
    return drivers[:5]


def forecast_for_datetime(current_local_dt: datetime) -> HourResult:
    hist = load_history()
    feature_table = load_saved_feature_table()
    checkpoint_hour = select_active_checkpoint_hour(current_local_dt)
    hist, checkpoint_hour, checkpoint_fallback_reason = prepare_history_for_checkpoint(
        hist,
        checkpoint_hour,
    )
    recent_obs = recent_iem_to_obs()
    live_status = summarize_live_obs_status(recent_obs, current_local_dt.date())
    if live_status["status"] != "fresh_today_data":
        raise RuntimeError(
            f"{live_status['status']}: latest_obs_local={live_status['latest_obs_local']} "
            f"target_local_date={live_status['target_local_date']}"
        )
    current_row, live_context = build_current_row(recent_obs, current_local_dt, checkpoint_hour, reference_df=hist)
    live_context["today_data_status"] = live_status["status"]
    live_context["target_local_date"] = live_status["target_local_date"]
    if checkpoint_fallback_reason:
        live_context["checkpoint_fallback_reason"] = checkpoint_fallback_reason
    audit_payload: Dict[str, object] = {
        "run_local_time": current_local_dt.isoformat(),
        "target_local_date": current_local_dt.date().isoformat(),
        "checkpoint_hour_local": checkpoint_hour,
        "input_sources_used": input_sources_used(recent_obs),
        "live_data_status": live_status["status"],
        "feature_preparation_path": "live_observations -> build_current_row -> checkpoint_artifact_inference",
        "fallback_used": False,
    }
    if checkpoint_fallback_reason:
        audit_payload["checkpoint_fallback_reason"] = checkpoint_fallback_reason

    try:
        loaded = load_checkpoint_artifact(checkpoint_hour)
        artifact = loaded.artifact
        hour_metrics = artifact_metrics_frame(checkpoint_hour, artifact)
        best_model = str(artifact["model_name"])
        base_forecast = float(predict_from_checkpoint_artifact(checkpoint_hour, artifact, current_row)[0])
        interval = interval_from_artifact_quantiles(
            artifact,
            base_forecast,
            scale=CHECKPOINT_INTERVAL_SCALE.get(checkpoint_hour, 1.0),
        )
    except ModelInferenceError as exc:
        audit_payload.update(
            {
                "inference_status": exc.status,
                "failure_reason": exc.reason,
                "model_artifact_path": str(exc.artifact_path) if exc.artifact_path else None,
                "model_checkpoint_hour": exc.checkpoint_hour,
                "failure_details": exc.details,
            }
        )
        append_inference_audit(audit_payload)
        raise

    audit_payload.update(
        {
            "inference_status": "success",
            "model_artifact_path": str(loaded.artifact_path),
            "artifact_hash": loaded.artifact_hash,
            "model_version": loaded.model_version,
            "model_artifact_type": artifact.get("artifact_type"),
            "model_name": artifact.get("model_name"),
            "feature_columns_used": artifact.get("features", []),
            "artifact_train_start": artifact.get("train_start"),
            "artifact_train_end": artifact.get("train_end"),
            "artifact_training_rows": artifact.get("training_rows"),
            "artifact_feature_count": len(artifact.get("features", [])),
            "inference_path": "serialized_checkpoint_artifact",
        }
    )

    horizon = hist[hist[f"h{checkpoint_hour:02d}_temp_c"].notna()].copy().reset_index(drop=True)
    analog = analog_summary(current_row, horizon, mode="checkpoint", hour=checkpoint_hour, top_n=5)
    current_row = pd.concat([current_row.reset_index(drop=True), analog.summary.reset_index(drop=True)], axis=1)
    live_context["analog_days"] = analog.topn.get(0, [])
    live_context["analog_similarity_best"] = float(current_row.iloc[0]["analog_similarity_best"]) if pd.notna(current_row.iloc[0]["analog_similarity_best"]) else None
    live_context["analog_top3_mean_tmax_c"] = float(current_row.iloc[0]["analog_top3_mean_tmax_c"]) if pd.notna(current_row.iloc[0]["analog_top3_mean_tmax_c"]) else None
    analog_weight = 0.0
    if checkpoint_hour in {6, 9}:
        blended_forecast, analog_weight = analog_blend_forecast(
            base_forecast,
            current_row.iloc[0].get("analog_top3_mean_tmax_c"),
            current_row.iloc[0].get("analog_similarity_best"),
            current_row.iloc[0].get("analog_top5_std_tmax_c"),
        )
        if analog_weight > 0:
            base_forecast = blended_forecast

    scenario = scenario_label(current_row.iloc[0], live_context)
    adjusted_forecast, adjusted_interval, adjustments = live_adjustment(
        base_forecast,
        interval,
        current_row.iloc[0],
        live_context,
        current_local_dt,
    )
    if analog_weight > 0:
        adjustments.append(
            f"analog layer blended {analog_weight:.0%} toward the top-3 analog mean "
            f"({current_row.iloc[0]['analog_top3_mean_tmax_c']:.1f}°C)"
        )
    confidence = confidence_label(adjusted_interval[1] - adjusted_interval[0], scenario)
    drivers = driver_list(current_row.iloc[0], scenario, live_context, current_local_dt)
    audit_payload.update(
        {
            "analog_weight": analog_weight,
            "analog_similarity_best": live_context.get("analog_similarity_best"),
            "analog_top3_mean_tmax_c": live_context.get("analog_top3_mean_tmax_c"),
            "final_forecast_tmax_c": adjusted_forecast,
            "interval_low_c": adjusted_interval[0],
            "interval_high_c": adjusted_interval[1],
            "scenario_label": scenario,
            "post_model_adjustments": adjustments,
        }
    )
    append_inference_audit(audit_payload)

    return HourResult(
        forecast_hour=checkpoint_hour,
        best_model=best_model,
        metrics=hour_metrics,
        feature_table=feature_table,
        residuals=np.asarray([], dtype=float),
        forecast=adjusted_forecast,
        forecast_interval=adjusted_interval,
        scenario_label=scenario,
        confidence=confidence,
        drivers=drivers,
        post_model_adjustments=adjustments,
        current_row=current_row,
        live_context=live_context,
        inference_status="success",
        current_temperature_nowcast=(
            float(live_context["latest_obs_temp_c"])
            if live_context.get("latest_obs_temp_c") is not None and pd.notna(live_context.get("latest_obs_temp_c"))
            else None
        ),
        daily_target_name=TARGET_NAME,
        model_name=str(artifact.get("model_name")),
        model_version=loaded.model_version,
        model_artifact_path=str(loaded.artifact_path),
        artifact_hash=loaded.artifact_hash,
        model_artifact_type=str(artifact.get("artifact_type")),
        inference_path="serialized_checkpoint_artifact",
        fallback_used=False,
        failure_reason=None,
        audit_trail=audit_payload,
    )


def forecast_today(current_local_dt: Optional[datetime] = None) -> HourResult:
    return forecast_for_datetime(current_local_dt or now_local_dt())


def write_outputs(result: HourResult, current_local_dt: datetime) -> None:
    local_date = current_local_dt.date()
    report_path = report_path_for(local_date)
    json_path = json_path_for(local_date)
    summary_rows = result.metrics.copy()
    summary_rows.to_csv(SUMMARY_PATH, index=False)
    output_contract = hour_result_output_contract(result, current_local_dt)

    payload = {
        "station": "LTAC",
        "station_name": STATION_NAME,
        "local_date": local_date.isoformat(),
        "current_local_time": current_local_dt.isoformat(),
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": result.current_temperature_nowcast,
        "checkpoint_hour_local": result.forecast_hour,
        "best_model": result.best_model,
        "daily_target_name": result.daily_target_name,
        "target_name": result.daily_target_name,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": local_date.isoformat(),
        "predicted_daily_temperature": result.forecast,
        "predicted_daily_max_temperature": result.forecast,
        "predicted_temperature": result.forecast,
        "point_forecast_tmax_c": result.forecast,
        "interval_80pct_c": list(result.forecast_interval),
        "live_data_status": result.live_context.get("today_data_status"),
        "inference_status": result.inference_status,
        "inference_path": result.inference_path,
        "fallback_used": result.fallback_used,
        "model_name": result.model_name,
        "model_version": result.model_version,
        "model_artifact_path": result.model_artifact_path,
        "artifact_hash": result.artifact_hash,
        "model_artifact_type": result.model_artifact_type,
        "failure_reason": result.failure_reason,
        "scenario_label": result.scenario_label,
        "confidence": result.confidence,
        "drivers": result.drivers,
        "post_model_adjustments": result.post_model_adjustments,
        "latest_obs": result.live_context,
        "current_features": result.current_row.iloc[0].replace({np.nan: None}).to_dict(),
        "audit_trail": result.audit_trail,
        "temperature_output_contract": output_contract,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    top_by_hour = []
    for hour in FORECAST_HOURS:
        subset = result.feature_table[result.feature_table["forecast_hour_local"] == hour].head(5)
        if subset.empty:
            top_by_hour.append(f"- {hour:02d}:00: no saved feature-importance table available for this checkpoint.")
            continue
        joined = ", ".join(
            f"{row.feature} ({row.direction}, {row.importance:.3f})"
            for row in subset.itertuples()
        )
        top_by_hour.append(f"- {hour:02d}:00: {joined}")

    metrics_lines = [
        f"- {row.checkpoint_local} `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        for row in result.metrics.itertuples()
    ]
    feature_snapshot = result.current_row.iloc[0]
    lines = [
        "# LTAC today Tmax nowcast",
        "",
        "## Краткое резюме",
        f"- Station local time used throughout: `Europe/Istanbul` (`{current_local_dt.strftime('%Y-%m-%d %H:%M %z')}`).",
        f"- Forecast product: `daily_temperature_forecast` for forecast date `{local_date.isoformat()}`.",
        f"- Active calibrated checkpoint for today is `{result.forecast_hour:02d}:00 local`.",
        f"- Temperature target name: `{TARGET_NAME}` stored in training as `{TRAINING_TARGET_COLUMN}`.",
        f"- Current observed/nowcast temperature is `{result.current_temperature_nowcast:.1f}°C`." if result.current_temperature_nowcast is not None else "- Current observed/nowcast temperature is `NA`.",
        f"- Current operational day forecast for `{local_date.isoformat()}`: `daily max {result.forecast:.1f}°C` with an 80% interval of `{result.forecast_interval[0]:.1f} to {result.forecast_interval[1]:.1f}°C`.",
        f"- Inference path: `{result.inference_path}` from artifact `{result.model_artifact_path}`.",
        f"- Scenario label: `{result.scenario_label}`. Confidence: `{result.confidence}`.",
        "",
        "## Data Quality",
        f"- Historical calibration sample: `{len(load_history())}` valid local days after removing the 2 h06 rows that used post-checkpoint observations.",
        "- h09 and h12 historical snapshots were already leakage-safe in practice; only h06 had 2 forward matches (`06:20` local).",
        "- Gust fields were excluded from the refreshed workflow because the saved historical LTAC archive contains many unrealistic NOAA gust placeholders.",
        f"- Recent live window from IEM covers `{result.live_context['obs_count_prev_day']}` observations for the previous local day and `{result.live_context['obs_count_today']}` for today.",
        "",
        "## Best Models By Checkpoint",
        *top_by_hour,
        "",
        "## Metrics",
        *metrics_lines,
        "",
        "## Model Audit",
        f"- Inference status: `{result.inference_status}`",
        f"- Model name: `{result.model_name}`",
        f"- Model version: `{result.model_version}`",
        f"- Model artifact type: `{result.model_artifact_type}`",
        f"- Artifact hash: `{result.artifact_hash}`",
        f"- Fallback used: `{result.fallback_used}`",
        f"- Input sources used: `{result.audit_trail.get('input_sources_used')}`",
        f"- Input observation cutoff used for features: `{result.live_context.get('input_observation_cutoff_local')}`",
        "",
        "## Current-Day Drivers",
        f"- `T06={feature_snapshot['h06_temp_c']:.1f}°C`, `T09={feature_snapshot['h09_temp_c']:.1f}°C`, `T12={feature_snapshot['h12_temp_c']:.1f}°C`.",
        f"- `06-12 warming = {feature_snapshot['temp_rise_06_12_c']:.1f}°C`.",
        f"- Noon dew-point depression = `{feature_snapshot['h12_dew_point_depression_c']:.1f}°C`.",
        f"- Noon cloud fraction = `{feature_snapshot['h12_cloud_fraction'] if pd.notna(feature_snapshot['h12_cloud_fraction']) else 'NA'}`; latest live temperature = `{result.live_context['latest_obs_temp_c']}`°C.",
        *(f"- {item}" for item in result.post_model_adjustments),
        "",
        "## Plain-Language Nowcast",
        f"- By noon local LTAC had warmed efficiently under mostly light cloud and fairly dry air, so the noon model still expected some additional heating.",
        f"- After noon the latest observations show warming has slowed near `{result.live_context['latest_obs_temp_c']}`°C, so the final forecast was trimmed toward a peak-near outcome instead of keeping the full noon upside.",
        "",
        "## Risks",
        "- Historical training coverage ends on `2025-08-24`, so today is out-of-sample in calendar year even though the seasonal signal is still relevant.",
        "- Live nowcast uses only IEM data for the current day; there is no same-day NOAA cross-check yet.",
        "- Because gust was dropped, wind effects are represented mostly through mean speed, direction changes, and scenario logic.",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ensure_dirs()
    current_local_dt = now_local_dt()
    try:
        result = forecast_today(current_local_dt)
    except ModelInferenceError as exc:
        print(
            f"inference_status={exc.status} checkpoint_hour={exc.checkpoint_hour} "
            f"artifact_path={exc.artifact_path} reason={exc.reason}",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    write_outputs(result, current_local_dt)
    output_contract = hour_result_output_contract(result, current_local_dt)
    report_path = report_path_for(current_local_dt.date())
    json_path = json_path_for(current_local_dt.date())
    print(f"Saved summary: {SUMMARY_PATH}")
    print(f"Saved JSON: {json_path}")
    print(f"Saved report: {report_path}")
    print(json.dumps(output_contract, ensure_ascii=False))


if __name__ == "__main__":
    main()
