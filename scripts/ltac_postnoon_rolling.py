#!/usr/bin/env python3
"""
LTAC 14:00 checkpoint and post-noon rolling updater.

This module keeps the existing 06/09/12 workflow intact and adds:
  - a dedicated 14:00 local checkpoint
  - one universal post-noon updater for hourly refreshes after 12:00
  - a simple peak-detection layer for late-day operational trimming
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit

from scripts.ltac_today_nowcast import (
    LOCAL_TZ,
    TARGET,
    build_current_row,
    confidence_label,
    feature_sets as checkpoint_feature_sets_12,
    forecast_for_datetime,
    load_history,
    model_factory,
    recent_iem_to_obs,
    sunrise_sunset_for,
    to_bias,
    to_rmse,
)
from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    ROLLING_INTERVAL_SCALE,
    analog_summary,
    augment_checkpoint_history,
    augment_rolling_frame,
    predicted_peak_stage,
    scaled_interval_from_residuals,
)


ROOT = Path(__file__).resolve().parents[1]
OBS_HISTORY_PATH = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"
POSTNOON_UPDATE_HOURS = (13, 14, 15, 16, 17)


@dataclass
class OperationalForecast:
    as_of_local: datetime
    mode: str
    base_checkpoint_hour: int
    checkpoint_model: str
    checkpoint_forecast_c: float
    rolling_model: Optional[str]
    rolling_forecast_c: Optional[float]
    final_forecast_c: float
    interval_low_c: float
    interval_high_c: float
    scenario_label: str
    confidence: str
    peak_state: str
    peak_near: bool
    peak_reasons: List[str]
    drivers: List[str]
    adjustments: List[str]
    checkpoint_row: pd.DataFrame
    rolling_row: Optional[pd.DataFrame]
    live_context: Dict[str, object]


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def load_observation_history() -> pd.DataFrame:
    obs = pd.read_csv(
        OBS_HISTORY_PATH,
        parse_dates=["timestamp_utc", "timestamp_local"],
    )
    obs["date_local"] = pd.to_datetime(obs["date_local"]).dt.date
    obs = obs.sort_values("timestamp_local").reset_index(drop=True)
    return obs


def latest_before_timestamp(
    day_df: pd.DataFrame,
    target_ts: pd.Timestamp,
    tolerance_minutes: int = 45,
) -> Optional[pd.Series]:
    subset = day_df[day_df["timestamp_local"] <= target_ts].copy()
    if subset.empty:
        return None
    subset["delta"] = target_ts - subset["timestamp_local"]
    subset = subset[subset["delta"] <= pd.Timedelta(minutes=tolerance_minutes)]
    if subset.empty:
        return None
    return subset.sort_values("timestamp_local").iloc[-1]


def _empty_snapshot(prefix: str) -> Dict[str, object]:
    payload: Dict[str, object] = {
        f"{prefix}_matched_local_ts": pd.NaT,
        f"{prefix}_temp_c": np.nan,
        f"{prefix}_dew_point_c": np.nan,
        f"{prefix}_dew_point_depression_c": np.nan,
        f"{prefix}_slp_hpa": np.nan,
        f"{prefix}_wind_speed_kt": np.nan,
        f"{prefix}_wind_direction_deg": np.nan,
        f"{prefix}_wind_sector": np.nan,
        f"{prefix}_visibility_km": np.nan,
        f"{prefix}_cloud_fraction": np.nan,
        f"{prefix}_ceiling_ft": np.nan,
        f"{prefix}_temp_trend_30m_c": np.nan,
        f"{prefix}_temp_trend_60m_c": np.nan,
        f"{prefix}_temp_trend_120m_c": np.nan,
        f"{prefix}_pressure_trend_30m_hpa": np.nan,
        f"{prefix}_pressure_trend_60m_hpa": np.nan,
        f"{prefix}_pressure_trend_120m_hpa": np.nan,
        f"{prefix}_precip_flag": False,
        f"{prefix}_haze_flag": False,
        f"{prefix}_clear_flag": False,
        f"{prefix}_cloudy_flag": False,
    }
    return payload


def snapshot_payload(prefix: str, snap: Optional[pd.Series]) -> Dict[str, object]:
    if snap is None:
        return _empty_snapshot(prefix)

    precip_flag = weather_contains(snap["present_weather_codes"], ["RA", "SN", "DZ", "SH", "TS", "FZ"])
    haze_flag = weather_contains(snap["present_weather_codes"], ["BR", "FG", "HZ", "FU", "DU", "SA"]) or (
        pd.notna(snap["visibility_km"]) and snap["visibility_km"] < 6.0
    )
    clear_flag = (
        pd.notna(snap["cloud_fraction"])
        and snap["cloud_fraction"] <= 0.20
        and (pd.isna(snap["ceiling_ft"]) or snap["ceiling_ft"] >= 8000.0)
        and not precip_flag
    )
    cloudy_flag = (
        (pd.notna(snap["cloud_fraction"]) and snap["cloud_fraction"] >= 0.75)
        or (pd.notna(snap["ceiling_ft"]) and snap["ceiling_ft"] < 2500.0)
    )

    return {
        f"{prefix}_matched_local_ts": snap["timestamp_local"],
        f"{prefix}_temp_c": snap["air_temperature_c"],
        f"{prefix}_dew_point_c": snap["dew_point_c"],
        f"{prefix}_dew_point_depression_c": snap["dew_point_depression_c"],
        f"{prefix}_slp_hpa": snap["pressure_reference_hpa"],
        f"{prefix}_wind_speed_kt": snap["wind_speed_kt"],
        f"{prefix}_wind_direction_deg": snap["wind_direction_deg"],
        f"{prefix}_wind_sector": snap["wind_sector"],
        f"{prefix}_visibility_km": snap["visibility_km"],
        f"{prefix}_cloud_fraction": snap["cloud_fraction"],
        f"{prefix}_ceiling_ft": snap["ceiling_ft"],
        f"{prefix}_temp_trend_30m_c": snap["temp_trend_30m_c"],
        f"{prefix}_temp_trend_60m_c": snap["temp_trend_60m_c"],
        f"{prefix}_temp_trend_120m_c": snap["temp_trend_120m_c"],
        f"{prefix}_pressure_trend_30m_hpa": snap["pressure_trend_30m_hpa"],
        f"{prefix}_pressure_trend_60m_hpa": snap["pressure_trend_60m_hpa"],
        f"{prefix}_pressure_trend_120m_hpa": snap["pressure_trend_120m_hpa"],
        f"{prefix}_precip_flag": precip_flag,
        f"{prefix}_haze_flag": haze_flag,
        f"{prefix}_clear_flag": clear_flag,
        f"{prefix}_cloudy_flag": cloudy_flag,
    }


def augment_history_with_14(hist: pd.DataFrame, obs: pd.DataFrame) -> pd.DataFrame:
    hist = hist.copy()
    if "h14_temp_c" in hist.columns:
        return hist

    records: List[Dict[str, object]] = []
    for local_date in hist["date_local"]:
        day = obs[obs["date_local"] == local_date].copy().sort_values("timestamp_local")
        cutoff = pd.Timestamp(datetime.combine(local_date, time(14, 0), tzinfo=LOCAL_TZ))
        snap = latest_before_timestamp(day, cutoff, tolerance_minutes=45)
        upto = day[day["timestamp_local"] <= cutoff].copy()

        record = {"date_local": local_date}
        record.update(snapshot_payload("h14", snap))
        record["max_temp_so_far_14_c"] = upto["air_temperature_c"].max() if not upto.empty else np.nan
        record["obs_count_to_14"] = int(len(upto))
        records.append(record)

    add = pd.DataFrame(records)
    hist = hist.merge(add, on="date_local", how="left")

    hist["temp_rise_12_14_c"] = hist["h14_temp_c"] - hist["h12_temp_c"]
    hist["temp_rise_09_14_c"] = hist["h14_temp_c"] - hist["h09_temp_c"]
    hist["temp_rise_06_14_c"] = hist["h14_temp_c"] - hist["h06_temp_c"]
    hist["pressure_change_12_14_hpa"] = hist["h14_slp_hpa"] - hist["h12_slp_hpa"]
    hist["cloud_change_12_14"] = hist["h14_cloud_fraction"] - hist["h12_cloud_fraction"]
    hist["visibility_change_12_14_km"] = hist["h14_visibility_km"] - hist["h12_visibility_km"]
    hist["ceiling_change_12_14_ft"] = hist["h14_ceiling_ft"] - hist["h12_ceiling_ft"]
    hist["wind_speed_change_12_14_kt"] = hist["h14_wind_speed_kt"] - hist["h12_wind_speed_kt"]
    hist["wind_turn_12_14_deg"] = [
        circular_diff_deg(a, b)
        for a, b in zip(hist["h14_wind_direction_deg"], hist["h12_wind_direction_deg"])
    ]
    hist["tmax_residual_from_h14"] = hist["tmax_c"] - hist["h14_temp_c"]
    hist = augment_checkpoint_history(hist, 14, reference_df=hist)
    return hist


def feature_set_14(hist14: pd.DataFrame) -> List[str]:
    base = checkpoint_feature_sets_12()[12]
    extra = [
        "h14_temp_c",
        "h14_dew_point_c",
        "h14_dew_point_depression_c",
        "h14_slp_hpa",
        "h14_wind_speed_kt",
        "h14_wind_direction_deg",
        "h14_wind_sector",
        "h14_visibility_km",
        "h14_cloud_fraction",
        "h14_ceiling_ft",
        "h14_temp_trend_30m_c",
        "h14_temp_trend_60m_c",
        "h14_temp_trend_120m_c",
        "h14_pressure_trend_30m_hpa",
        "h14_pressure_trend_60m_hpa",
        "h14_pressure_trend_120m_hpa",
        "h14_precip_flag",
        "h14_haze_flag",
        "h14_clear_flag",
        "h14_cloudy_flag",
        "temp_rise_12_14_c",
        "temp_rise_09_14_c",
        "temp_rise_06_14_c",
        "pressure_change_12_14_hpa",
        "cloud_change_12_14",
        "visibility_change_12_14_km",
        "ceiling_change_12_14_ft",
        "wind_speed_change_12_14_kt",
        "wind_turn_12_14_deg",
        "max_temp_so_far_14_c",
        "obs_count_to_14",
        "h14_heating_rate_since_sunrise_c_per_hr",
        "h14_temperature_flattening_score",
        "h14_cloud_trend_strength",
        "h14_wind_regime_class",
        "h14_pressure_tendency_class",
        "h14_day_type_label",
    ]
    return [
        col
        for col in base + extra
        if col in hist14.columns and hist14[col].notna().any()
    ]


def fit_checkpoint_artifact(
    train_df: pd.DataFrame,
    hour: int,
    model_name: str,
    feature_cols: List[str],
) -> Dict[str, object]:
    horizon = train_df[train_df[f"h{hour:02d}_temp_c"].notna()].copy().reset_index(drop=True)
    global_median = float(horizon[TARGET].median())
    artifact: Dict[str, object] = {
        "hour": hour,
        "model_name": model_name,
        "feature_cols": feature_cols,
        "global_median": global_median,
    }

    if model_name == "monthly_climatology":
        artifact["artifact_type"] = "monthly_climatology"
        artifact["monthly_medians"] = horizon.groupby("month")[TARGET].median().to_dict()
        return artifact

    if model_name == "persistence_prev_day":
        artifact["artifact_type"] = "persistence_prev_day"
        return artifact

    if model_name.startswith("hour_anchor_"):
        anchor_col = f"h{hour:02d}_temp_c"
        residual_by_month = (horizon[TARGET] - horizon[anchor_col]).groupby(horizon["month"]).median()
        artifact["artifact_type"] = "hour_anchor"
        artifact["anchor_col"] = anchor_col
        artifact["residual_by_month"] = residual_by_month.to_dict()
        artifact["residual_global"] = float((horizon[TARGET] - horizon[anchor_col]).median())
        return artifact

    numeric_cols = [col for col in feature_cols if pd.api.types.is_numeric_dtype(horizon[col])]
    categorical_cols = [col for col in feature_cols if col not in numeric_cols]
    pipeline = model_factory(numeric_cols, categorical_cols)[model_name]
    pipeline.fit(horizon[feature_cols], horizon[TARGET].to_numpy())
    artifact["artifact_type"] = "sklearn_pipeline"
    artifact["numeric_cols"] = numeric_cols
    artifact["categorical_cols"] = categorical_cols
    artifact["pipeline"] = pipeline
    return artifact


def predict_checkpoint_artifact(artifact: Dict[str, object], frame: pd.DataFrame) -> np.ndarray:
    model_name = str(artifact["model_name"])
    global_median = float(artifact["global_median"])
    if model_name == "monthly_climatology":
        monthly = artifact["monthly_medians"]
        return frame["month"].map(monthly).fillna(global_median).to_numpy()
    if model_name == "persistence_prev_day":
        return frame["prev_day_tmax_c"].fillna(global_median).to_numpy()
    if model_name.startswith("hour_anchor_"):
        anchor_col = str(artifact["anchor_col"])
        residual_by_month = artifact["residual_by_month"]
        residual_global = float(artifact["residual_global"])
        return (
            frame[anchor_col]
            + frame["month"].map(residual_by_month).fillna(residual_global)
        ).to_numpy()
    pipeline = artifact["pipeline"]
    return pipeline.predict(frame[artifact["feature_cols"]])


def evaluate_hour_14(
    hist14: pd.DataFrame,
) -> Tuple[pd.DataFrame, Dict[str, np.ndarray], Dict[str, object], List[str]]:
    horizon = hist14[hist14["h14_temp_c"].notna()].copy().reset_index(drop=True)
    feature_cols = feature_set_14(horizon)
    rows: List[Dict[str, object]] = []
    residual_store: Dict[str, List[np.ndarray]] = {}
    tscv = TimeSeriesSplit(n_splits=5)

    for train_idx, test_idx in tscv.split(horizon):
        train_df = horizon.iloc[train_idx].copy()
        test_df = horizon.iloc[test_idx].copy()
        y_true = test_df[TARGET].to_numpy()

        for model_name in ["monthly_climatology", "persistence_prev_day", "hour_anchor_h14", "ridge", "random_forest"]:
            artifact = fit_checkpoint_artifact(train_df, 14, model_name, feature_cols)
            pred = predict_checkpoint_artifact(artifact, test_df)
            residual_store.setdefault(model_name, []).append(y_true - pred)
            rows.append(
                {
                    "forecast_hour_local": 14,
                    "model": model_name,
                    "n_predictions": int(len(y_true)),
                    "mae_c": float(mean_absolute_error(y_true, pred)),
                    "rmse_c": float(to_rmse(y_true, pred)),
                    "bias_c": float(to_bias(y_true, pred)),
                    "medae_c": float(median_absolute_error(y_true, pred)),
                }
            )

    summary = (
        pd.DataFrame(rows)
        .groupby(["forecast_hour_local", "model"], as_index=False)[["n_predictions", "mae_c", "rmse_c", "bias_c", "medae_c"]]
        .mean()
        .sort_values(["forecast_hour_local", "mae_c", "rmse_c"])
        .reset_index(drop=True)
    )
    residuals = {
        model_name: np.concatenate(chunks)
        for model_name, chunks in residual_store.items()
    }
    best_model = str(summary.iloc[0]["model"])
    fitted_best = fit_checkpoint_artifact(horizon, 14, best_model, feature_cols)
    return summary, residuals, fitted_best, feature_cols


def learned_feature_ranking(
    artifact: Dict[str, object],
    frame: pd.DataFrame,
    model_type: str,
    limit: int = 10,
) -> pd.DataFrame:
    if artifact.get("artifact_type") != "sklearn_pipeline":
        return pd.DataFrame()
    pipeline = artifact["pipeline"]
    features = artifact["feature_cols"]
    X = frame[features]
    preprocess = pipeline.named_steps["preprocess"]
    names = preprocess.get_feature_names_out()

    if model_type == "ridge":
        ridge = pipeline.named_steps["model"]
        order = np.argsort(np.abs(ridge.coef_))[::-1][:limit]
        return pd.DataFrame(
            {
                "rank": np.arange(1, len(order) + 1),
                "feature": [names[idx] for idx in order],
                "importance": [float(abs(ridge.coef_[idx])) for idx in order],
                "direction": ["warmer" if ridge.coef_[idx] > 0 else "cooler" for idx in order],
            }
        )

    forest = pipeline.named_steps["model"]
    order = np.argsort(forest.feature_importances_)[::-1][:limit]
    return pd.DataFrame(
        {
            "rank": np.arange(1, len(order) + 1),
            "feature": [names[idx] for idx in order],
            "importance": [float(forest.feature_importances_[idx]) for idx in order],
            "direction": ["nonlinear"] * len(order),
        }
    )


def build_intraday_rolling_dataset(hist14: pd.DataFrame, obs: pd.DataFrame) -> pd.DataFrame:
    records: List[Dict[str, object]] = []
    for row in hist14.itertuples():
        day = obs[obs["date_local"] == row.date_local].copy().sort_values("timestamp_local")
        if day.empty:
            continue
        sunrise_dt, sunset_dt = sunrise_sunset_for(row.date_local)
        for update_hour in POSTNOON_UPDATE_HOURS:
            target_ts = pd.Timestamp(datetime.combine(row.date_local, time(update_hour, 0), tzinfo=LOCAL_TZ))
            snap = latest_before_timestamp(day, target_ts, tolerance_minutes=45)
            if snap is None:
                continue

            upto = day[day["timestamp_local"] <= snap["timestamp_local"]].copy()
            obs_age_minutes = float((target_ts - snap["timestamp_local"]).total_seconds() / 60.0)
            time_since_sunrise_hours = float((snap["timestamp_local"] - sunrise_dt).total_seconds() / 3600.0)
            hours_to_sunset = float((sunset_dt - snap["timestamp_local"]).total_seconds() / 3600.0)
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

            records.append(
                {
                    "date_local": row.date_local,
                    "update_hour_local": update_hour,
                    "current_obs_local": snap["timestamp_local"],
                    "minutes_since_noon": float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(row.date_local, time(12, 0), tzinfo=LOCAL_TZ))).total_seconds() / 60.0),
                    "obs_age_minutes": obs_age_minutes,
                    "time_since_sunrise_hours": time_since_sunrise_hours,
                    "hours_to_sunset": hours_to_sunset,
                    "month": row.month,
                    "day_of_year": row.day_of_year,
                    "season": row.season,
                    "daylength_hours": row.daylength_hours,
                    "prev_day_tmax_c": row.prev_day_tmax_c,
                    "prev_day_tmin_c": row.prev_day_tmin_c,
                    "prev_day_range_c": row.prev_day_range_c,
                    "h06_temp_c": row.h06_temp_c,
                    "h09_temp_c": row.h09_temp_c,
                    "h12_temp_c": row.h12_temp_c,
                    "h12_dew_point_depression_c": row.h12_dew_point_depression_c,
                    "h14_temp_c": row.h14_temp_c,
                    "morning_cloud_fraction_mean": row.morning_cloud_fraction_mean,
                    "morning_visibility_km_min": row.morning_visibility_km_min,
                    "morning_temp_trend_60m_mean_c": row.morning_temp_trend_60m_mean_c,
                    "clear_sky_morning_flag": row.clear_sky_morning_flag,
                    "cloudy_morning_flag": row.cloudy_morning_flag,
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
                    "remaining_to_tmax_from_current_c": row.tmax_c - snap["air_temperature_c"],
                    "remaining_to_tmax_from_max_so_far_c": row.tmax_c - max_temp_so_far,
                    "obs_count_so_far": int(len(upto)),
                    "temp_rise_12_now_c": snap["air_temperature_c"] - row.h12_temp_c,
                    "temp_rise_09_now_c": snap["air_temperature_c"] - row.h09_temp_c,
                    "temp_rise_since_12_rate_c_per_hr": (snap["air_temperature_c"] - row.h12_temp_c)
                    / max(float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(row.date_local, time(12, 0), tzinfo=LOCAL_TZ))).total_seconds() / 3600.0), 1e-6),
                    "pressure_change_12_now_hpa": snap["pressure_reference_hpa"] - row.h12_slp_hpa if pd.notna(row.h12_slp_hpa) else np.nan,
                    "cloud_change_12_now": snap["cloud_fraction"] - row.h12_cloud_fraction if pd.notna(row.h12_cloud_fraction) and pd.notna(snap["cloud_fraction"]) else np.nan,
                    "visibility_change_12_now_km": snap["visibility_km"] - row.h12_visibility_km if pd.notna(row.h12_visibility_km) and pd.notna(snap["visibility_km"]) else np.nan,
                    "ceiling_change_12_now_ft": snap["ceiling_ft"] - row.h12_ceiling_ft if pd.notna(row.h12_ceiling_ft) and pd.notna(snap["ceiling_ft"]) else np.nan,
                    "wind_speed_change_12_now_kt": snap["wind_speed_kt"] - row.h12_wind_speed_kt if pd.notna(row.h12_wind_speed_kt) and pd.notna(snap["wind_speed_kt"]) else np.nan,
                    "wind_turn_12_now_deg": circular_diff_deg(snap["wind_direction_deg"], row.h12_wind_direction_deg),
                    "tmax_c": row.tmax_c,
                }
            )

    rolling_df = pd.DataFrame(records).sort_values(["date_local", "update_hour_local", "current_obs_local"]).reset_index(drop=True)
    rolling_df = augment_rolling_frame(rolling_df)
    return rolling_df


def rolling_feature_columns(rolling_df: pd.DataFrame) -> List[str]:
    candidate_cols = [
        "month",
        "day_of_year",
        "season",
        "daylength_hours",
        "prev_day_tmax_c",
        "prev_day_tmin_c",
        "prev_day_range_c",
        "h09_temp_c",
        "h12_temp_c",
        "h12_dew_point_depression_c",
        "h06_temp_c",
        "morning_cloud_fraction_mean",
        "morning_visibility_km_min",
        "morning_temp_trend_60m_mean_c",
        "clear_sky_morning_flag",
        "cloudy_morning_flag",
        "update_hour_local",
        "minutes_since_noon",
        "obs_age_minutes",
        "time_since_sunrise_hours",
        "hours_to_sunset",
        "current_temp_c",
        "current_dew_point_c",
        "current_dew_point_depression_c",
        "current_slp_hpa",
        "current_wind_speed_kt",
        "current_wind_direction_deg",
        "current_wind_sector",
        "current_visibility_km",
        "current_cloud_fraction",
        "current_ceiling_ft",
        "current_temp_trend_30m_c",
        "current_temp_trend_60m_c",
        "current_temp_trend_120m_c",
        "current_pressure_trend_30m_hpa",
        "current_pressure_trend_60m_hpa",
        "current_pressure_trend_120m_hpa",
        "current_precip_flag",
        "current_haze_flag",
        "current_clear_flag",
        "current_cloudy_flag",
        "max_temp_so_far_c",
        "obs_count_so_far",
        "temp_rise_12_now_c",
        "temp_rise_09_now_c",
        "temp_rise_since_12_rate_c_per_hr",
        "pressure_change_12_now_hpa",
        "cloud_change_12_now",
        "visibility_change_12_now_km",
        "ceiling_change_12_now_ft",
        "wind_speed_change_12_now_kt",
        "wind_turn_12_now_deg",
        "heating_rate_since_sunrise_c_per_hr",
        "temperature_flattening_score",
        "cloud_trend_strength",
        "wind_regime_class",
        "pressure_tendency_class",
        "day_type_label",
    ]
    return [
        col
        for col in candidate_cols
        if col in rolling_df.columns and rolling_df[col].notna().any()
    ]


def fit_rolling_artifact(rolling_df: pd.DataFrame, model_name: str, feature_cols: List[str]) -> Dict[str, object]:
    artifact: Dict[str, object] = {
        "model_name": model_name,
        "feature_cols": feature_cols,
        "global_median": float(rolling_df[TARGET].median()),
    }
    if model_name == "current_anchor":
        residual = rolling_df[TARGET] - rolling_df["current_temp_c"]
        artifact["artifact_type"] = "current_anchor"
        artifact["residual_global"] = float(residual.median())
        artifact["residual_by_update_hour"] = residual.groupby(rolling_df["update_hour_local"]).median().to_dict()
        artifact["residual_by_update_month"] = residual.groupby([rolling_df["update_hour_local"], rolling_df["month"]]).median().to_dict()
        return artifact

    numeric_cols = [col for col in feature_cols if pd.api.types.is_numeric_dtype(rolling_df[col])]
    categorical_cols = [col for col in feature_cols if col not in numeric_cols]
    sklearn_name = "ridge" if model_name == "rolling_ridge" else "random_forest"
    pipeline = model_factory(numeric_cols, categorical_cols)[sklearn_name]
    pipeline.fit(rolling_df[feature_cols], rolling_df[TARGET].to_numpy())
    artifact["artifact_type"] = "sklearn_pipeline"
    artifact["pipeline"] = pipeline
    artifact["numeric_cols"] = numeric_cols
    artifact["categorical_cols"] = categorical_cols
    return artifact


def predict_rolling_artifact(artifact: Dict[str, object], frame: pd.DataFrame) -> np.ndarray:
    if artifact["model_name"] == "current_anchor":
        residual_global = float(artifact["residual_global"])
        residual_by_update = artifact["residual_by_update_hour"]
        residual_by_update_month = artifact["residual_by_update_month"]
        pred = []
        for row in frame.itertuples():
            residual = residual_by_update_month.get(
                (row.update_hour_local, row.month),
                residual_by_update.get(row.update_hour_local, residual_global),
            )
            pred.append(row.current_temp_c + residual)
        return np.asarray(pred, dtype=float)
    pipeline = artifact["pipeline"]
    return pipeline.predict(frame[artifact["feature_cols"]])


def evaluate_intraday_rolling(
    hist: pd.DataFrame,
    hist14: pd.DataFrame,
    summary12: pd.DataFrame,
    active_features12: Dict[int, List[str]],
    summary14: pd.DataFrame,
    feature_cols14: List[str],
    rolling_df: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, np.ndarray], Dict[str, object], List[str]]:
    best_model_12 = str(summary12[summary12["forecast_hour_local"] == 12].iloc[0]["model"])
    best_model_14 = str(summary14.iloc[0]["model"])
    roll_features = rolling_feature_columns(rolling_df)

    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)
    overall_rows: List[Dict[str, object]] = []
    hourly_rows: List[Dict[str, object]] = []
    residual_store: Dict[str, List[np.ndarray]] = {}

    for train_idx, test_idx in tscv.split(unique_dates):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])

        train_hist = hist[hist["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_hist = hist[hist["date_local"].isin(test_dates)].copy().reset_index(drop=True)
        train_hist14 = hist14[hist14["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_hist14 = hist14[hist14["date_local"].isin(test_dates)].copy().reset_index(drop=True)
        train_roll = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_roll = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)

        artifact12 = fit_checkpoint_artifact(train_hist, 12, best_model_12, active_features12[12])
        pred12 = predict_checkpoint_artifact(artifact12, test_hist)
        pred12_map = dict(zip(test_hist["date_local"], pred12))
        test_roll["pred_frozen_12"] = test_roll["date_local"].map(pred12_map)

        artifact14 = fit_checkpoint_artifact(train_hist14, 14, best_model_14, feature_cols14)
        pred14 = predict_checkpoint_artifact(artifact14, test_hist14)
        pred14_map = dict(zip(test_hist14["date_local"], pred14))
        test_roll["pred_checkpoint_14"] = np.where(
            test_roll["update_hour_local"] >= 14,
            test_roll["date_local"].map(pred14_map),
            np.nan,
        )

        anchor_artifact = fit_rolling_artifact(train_roll, "current_anchor", roll_features)
        test_roll["pred_current_anchor"] = predict_rolling_artifact(anchor_artifact, test_roll)

        for learned_name in ["rolling_ridge", "rolling_random_forest"]:
            learned_artifact = fit_rolling_artifact(train_roll, learned_name, roll_features)
            test_roll[f"pred_{learned_name}"] = predict_rolling_artifact(learned_artifact, test_roll)

        for model_name, pred_col in [
            ("frozen_12", "pred_frozen_12"),
            ("checkpoint_14", "pred_checkpoint_14"),
            ("current_anchor", "pred_current_anchor"),
            ("rolling_ridge", "pred_rolling_ridge"),
            ("rolling_random_forest", "pred_rolling_random_forest"),
        ]:
            subset = test_roll[test_roll[pred_col].notna()].copy()
            if subset.empty:
                continue
            y_true = subset[TARGET].to_numpy()
            y_pred = subset[pred_col].to_numpy()
            residual_store.setdefault(model_name, []).append(y_true - y_pred)
            overall_rows.append(
                {
                    "model": model_name,
                    "n_predictions": int(len(y_true)),
                    "mae_c": float(mean_absolute_error(y_true, y_pred)),
                    "rmse_c": float(to_rmse(y_true, y_pred)),
                    "bias_c": float(to_bias(y_true, y_pred)),
                    "medae_c": float(median_absolute_error(y_true, y_pred)),
                }
            )
            for update_hour in sorted(subset["update_hour_local"].unique()):
                hourly = subset[subset["update_hour_local"] == update_hour].copy()
                y_hour = hourly[TARGET].to_numpy()
                pred_hour = hourly[pred_col].to_numpy()
                hourly_rows.append(
                    {
                        "update_hour_local": int(update_hour),
                        "model": model_name,
                        "n_predictions": int(len(y_hour)),
                        "mae_c": float(mean_absolute_error(y_hour, pred_hour)),
                        "rmse_c": float(to_rmse(y_hour, pred_hour)),
                        "bias_c": float(to_bias(y_hour, pred_hour)),
                        "medae_c": float(median_absolute_error(y_hour, pred_hour)),
                    }
                )

    overall_df = (
        pd.DataFrame(overall_rows)
        .groupby("model", as_index=False)[["n_predictions", "mae_c", "rmse_c", "bias_c", "medae_c"]]
        .mean()
        .sort_values(["mae_c", "rmse_c"])
        .reset_index(drop=True)
    )
    hourly_df = (
        pd.DataFrame(hourly_rows)
        .groupby(["update_hour_local", "model"], as_index=False)[["n_predictions", "mae_c", "rmse_c", "bias_c", "medae_c"]]
        .mean()
        .sort_values(["update_hour_local", "mae_c", "rmse_c"])
        .reset_index(drop=True)
    )
    residuals = {
        model_name: np.concatenate(chunks)
        for model_name, chunks in residual_store.items()
    }

    best_rolling_model = str(overall_df[overall_df["model"].isin(["current_anchor", "rolling_ridge", "rolling_random_forest"])].iloc[0]["model"])
    fitted_rolling = fit_rolling_artifact(rolling_df, best_rolling_model, roll_features)
    return overall_df, hourly_df, residuals, fitted_rolling, roll_features


def build_current_14_row(
    recent_obs: pd.DataFrame,
    current_local_dt: datetime,
    current_row_12: pd.DataFrame,
) -> pd.DataFrame:
    row = current_row_12.copy()
    local_date = current_local_dt.date()
    today = recent_obs[recent_obs["date_local"] == local_date].copy().sort_values("timestamp_local")
    target_ts = pd.Timestamp(datetime.combine(local_date, time(14, 0), tzinfo=LOCAL_TZ))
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
                "minutes_since_noon": float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(local_date, time(12, 0), tzinfo=LOCAL_TZ))).total_seconds() / 60.0),
                "obs_age_minutes": float((pd.Timestamp(datetime.combine(local_date, time(target_hour, 0), tzinfo=LOCAL_TZ)) - snap["timestamp_local"]).total_seconds() / 60.0),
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
                / max(float((snap["timestamp_local"] - pd.Timestamp(datetime.combine(local_date, time(12, 0), tzinfo=LOCAL_TZ))).total_seconds() / 3600.0), 1e-6),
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


def operational_forecast(
    current_local_dt: datetime,
    hist14: pd.DataFrame,
    summary12: pd.DataFrame,
    residuals12: Dict[Tuple[int, str], np.ndarray],
    fitted_models12: Dict[Tuple[int, str], object],
    active_features12: Dict[int, List[str]],
    summary14: pd.DataFrame,
    residuals14: Dict[str, np.ndarray],
    artifact14: Dict[str, object],
    rolling_summary: pd.DataFrame,
    rolling_hourly: pd.DataFrame,
    rolling_residuals: Dict[str, np.ndarray],
    rolling_artifact: Dict[str, object],
    rolling_feature_cols: List[str],
    rolling_df: pd.DataFrame,
) -> OperationalForecast:
    base_result = forecast_for_datetime(current_local_dt)
    recent_obs = recent_iem_to_obs()
    live_context: Dict[str, object] = dict(base_result.live_context)
    checkpoint_row_14 = build_current_14_row(recent_obs, current_local_dt, base_result.current_row)

    checkpoint_row = checkpoint_row_14.iloc[0]
    checkpoint_model = str(summary14.iloc[0]["model"]) if current_local_dt.hour >= 14 else base_result.best_model
    checkpoint_forecast_c = base_result.forecast
    checkpoint_interval = base_result.forecast_interval

    if current_local_dt.hour >= 14 and pd.notna(checkpoint_row.get("h14_temp_c")):
        checkpoint_row_14 = checkpoint_row_14.drop(
            columns=[col for col in checkpoint_row_14.columns if str(col).startswith("analog_")],
            errors="ignore",
        )
        checkpoint_forecast_c = float(predict_checkpoint_artifact(artifact14, checkpoint_row_14)[0])
        checkpoint_interval = interval_from_residuals(
            residuals14[checkpoint_model],
            checkpoint_forecast_c,
            scale=CHECKPOINT_INTERVAL_SCALE.get(14, 1.0),
        )
        checkpoint_analog = analog_summary(
            checkpoint_row_14,
            hist14[hist14["h14_temp_c"].notna()].copy().reset_index(drop=True),
            mode="checkpoint",
            hour=14,
            top_n=5,
        )
        checkpoint_row_14 = pd.concat([checkpoint_row_14.reset_index(drop=True), checkpoint_analog.summary.reset_index(drop=True)], axis=1)
        checkpoint_row = checkpoint_row_14.iloc[0]
        live_context["checkpoint_analog_days"] = checkpoint_analog.topn.get(0, [])

    rolling_row, rolling_live_context = build_current_rolling_row(recent_obs, current_local_dt, checkpoint_row_14)
    live_context.update(rolling_live_context)
    rolling_forecast_c: Optional[float] = None
    rolling_interval = checkpoint_interval
    rolling_model_name = str(rolling_artifact["model_name"])

    if rolling_row is not None and current_local_dt.hour >= 13:
        rolling_row = rolling_row.drop(
            columns=[col for col in rolling_row.columns if str(col).startswith("analog_")],
            errors="ignore",
        )
        rolling_row = augment_rolling_frame(rolling_row, reference_df=rolling_df)
        rolling_analog = analog_summary(
            rolling_row,
            rolling_df.copy().reset_index(drop=True),
            mode="rolling",
            top_n=5,
        )
        rolling_row = pd.concat([rolling_row.reset_index(drop=True), rolling_analog.summary.reset_index(drop=True)], axis=1)
        rolling_forecast_c = float(predict_rolling_artifact(rolling_artifact, rolling_row[rolling_feature_cols])[0])
        residual_key = rolling_model_name
        hour_subset = rolling_hourly[
            (rolling_hourly["model"] == rolling_model_name)
            & (rolling_hourly["update_hour_local"] == int(rolling_row.iloc[0]["update_hour_local"]))
        ]
        if hour_subset.empty:
            rolling_interval = interval_from_residuals(
                rolling_residuals[residual_key],
                rolling_forecast_c,
                scale=ROLLING_INTERVAL_SCALE,
            )
        else:
            rolling_interval = interval_from_residuals(
                rolling_residuals[residual_key],
                rolling_forecast_c,
                scale=ROLLING_INTERVAL_SCALE,
            )
        live_context["rolling_analog_days"] = rolling_analog.topn.get(0, [])

    mode = "checkpoint_only"
    base_forecast = checkpoint_forecast_c
    interval = checkpoint_interval
    if rolling_row is not None and rolling_forecast_c is not None and current_local_dt.hour >= 13:
        mode = "rolling_updater"
        base_forecast = rolling_forecast_c
        interval = rolling_interval

    rolling_series = rolling_row.iloc[0] if rolling_row is not None else None
    scenario = postnoon_scenario_label(rolling_series, checkpoint_row) if rolling_series is not None else base_result.scenario_label
    peak_state, peak_near, peak_reasons = peak_detection(rolling_series, current_local_dt, base_forecast) if rolling_series is not None else ("uncertain", False, [])
    final_forecast, final_interval, adjustments = apply_postnoon_adjustments(
        base_forecast,
        interval,
        rolling_series if rolling_series is not None else checkpoint_row,
        current_local_dt,
        peak_state,
        peak_near,
        peak_reasons,
    )
    drivers = build_driver_list(
        checkpoint_forecast_c,
        rolling_forecast_c,
        checkpoint_row,
        rolling_series,
        scenario,
    )
    confidence = confidence_label(final_interval[1] - final_interval[0], scenario)

    return OperationalForecast(
        as_of_local=current_local_dt,
        mode=mode,
        base_checkpoint_hour=14 if current_local_dt.hour >= 14 and pd.notna(checkpoint_row.get("h14_temp_c")) else base_result.forecast_hour,
        checkpoint_model=checkpoint_model,
        checkpoint_forecast_c=round(checkpoint_forecast_c, 1),
        rolling_model=rolling_model_name if rolling_forecast_c is not None else None,
        rolling_forecast_c=round(rolling_forecast_c, 1) if rolling_forecast_c is not None else None,
        final_forecast_c=final_forecast,
        interval_low_c=final_interval[0],
        interval_high_c=final_interval[1],
        scenario_label=scenario,
        confidence=confidence,
        peak_state=peak_state,
        peak_near=peak_near,
        peak_reasons=peak_reasons,
        drivers=drivers,
        adjustments=adjustments,
        checkpoint_row=checkpoint_row_14,
        rolling_row=rolling_row,
        live_context=live_context,
    )
