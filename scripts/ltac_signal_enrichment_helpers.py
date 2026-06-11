#!/usr/bin/env python3
"""
Pure LTAC signal-enrichment feature/model helpers.

This module contains reusable feature engineering, baseline predictor, and
evaluation helpers for the LTAC signal-enrichment study. It intentionally keeps
report writing and orchestration in the main study script.
"""

from __future__ import annotations

from itertools import combinations
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit

from scripts.ltac_quality_layers import (
    analog_blend_forecast,
    analog_summary,
    scenario_class_from_label,
)
from scripts.ltac_today_nowcast import TARGET, model_factory, to_bias, to_rmse


def metric_block(y_true: Sequence[float], y_pred: Sequence[float]) -> Dict[str, float]:
    y_true_arr = np.asarray(y_true, dtype=float)
    y_pred_arr = np.asarray(y_pred, dtype=float)
    return {
        "mae_c": float(mean_absolute_error(y_true_arr, y_pred_arr)),
        "rmse_c": float(to_rmse(y_true_arr, y_pred_arr)),
        "bias_c": float(to_bias(y_true_arr, y_pred_arr)),
        "medae_c": float(median_absolute_error(y_true_arr, y_pred_arr)),
    }


def safe_speed_dir(speed: pd.Series, direction: pd.Series) -> Tuple[np.ndarray, np.ndarray]:
    speed_arr = pd.to_numeric(speed, errors="coerce").to_numpy(dtype=float)
    direction_arr = np.deg2rad(pd.to_numeric(direction, errors="coerce").to_numpy(dtype=float))
    eastness = speed_arr * np.sin(direction_arr)
    northness = speed_arr * np.cos(direction_arr)
    eastness[~np.isfinite(direction_arr)] = np.nan
    northness[~np.isfinite(direction_arr)] = np.nan
    return eastness, northness


def clip01(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").clip(lower=0.0, upper=1.0)


def add_checkpoint_enrichment_features(
    df: pd.DataFrame,
    *,
    reference_df: pd.DataFrame,
    hour: int,
) -> pd.DataFrame:
    out = df.copy()
    prefix = f"h{hour:02d}"
    temp_col = f"{prefix}_temp_c"
    cloud_col = f"{prefix}_cloud_fraction"
    vis_col = f"{prefix}_visibility_km"
    ceil_col = f"{prefix}_ceiling_ft"
    speed_col = f"{prefix}_wind_speed_kt"
    dir_col = f"{prefix}_wind_direction_deg"
    haze_col = f"{prefix}_haze_flag"
    cloudy_col = f"{prefix}_cloudy_flag"
    trend_col = f"{prefix}_cloud_trend_strength"

    month_temp = reference_df.groupby("month")[temp_col].median()
    month_tmax = reference_df.groupby("month")[TARGET].median()
    month_remaining = (reference_df[TARGET] - reference_df[temp_col]).groupby(reference_df["month"]).median()
    month_peak = reference_df.groupby("month")["tmax_hour_local"].median()
    month_daylength = reference_df.groupby("month")["daylength_hours"].median()

    out[f"{prefix}_temp_clim_month_c"] = out["month"].map(month_temp)
    out[f"{prefix}_tmax_clim_month_c"] = out["month"].map(month_tmax)
    out[f"{prefix}_expected_remaining_clim_c"] = out["month"].map(month_remaining)
    out[f"{prefix}_prev_day_tmax_anomaly_c"] = out["prev_day_tmax_c"] - out[f"{prefix}_tmax_clim_month_c"]
    out[f"{prefix}_daylength_anomaly_h"] = out["daylength_hours"] - out["month"].map(month_daylength)

    hours_since_sunrise = float(hour) - pd.to_numeric(out["sunrise_hour_local"], errors="coerce")
    out[f"{prefix}_hours_since_sunrise"] = hours_since_sunrise
    peak_minus_sunrise = out["month"].map(month_peak) - pd.to_numeric(out["sunrise_hour_local"], errors="coerce")
    out[f"{prefix}_phase_progress_to_peak"] = (
        hours_since_sunrise / peak_minus_sunrise.clip(lower=1.0)
    ).clip(lower=-1.0, upper=2.0)

    deviation_col = f"{prefix}_deviation_from_typical_curve_c"
    if deviation_col in out.columns:
        out[f"{prefix}_normalized_diurnal_deviation"] = pd.to_numeric(
            out[deviation_col], errors="coerce"
        ) / pd.to_numeric(out[f"{prefix}_expected_remaining_clim_c"], errors="coerce").abs().clip(lower=1.0)

    cloud_frac = clip01(out.get(cloud_col, pd.Series(np.nan, index=out.index)))
    vis_penalty = (
        (8.0 - pd.to_numeric(out.get(vis_col, pd.Series(np.nan, index=out.index)), errors="coerce")) / 8.0
    ).clip(lower=0.0, upper=1.0)
    ceil_penalty = (
        (8000.0 - pd.to_numeric(out.get(ceil_col, pd.Series(np.nan, index=out.index)), errors="coerce")) / 8000.0
    ).clip(lower=0.0, upper=1.0)
    haze_flag = pd.Series(out.get(haze_col, False)).astype(bool).astype(float)
    cloudy_flag = pd.Series(out.get(cloudy_col, False)).astype(bool).astype(float)
    cloud_trend = pd.to_numeric(out.get(trend_col, pd.Series(np.nan, index=out.index)), errors="coerce").fillna(0.0).clip(lower=0.0)
    out[f"{prefix}_cloud_suppression_index"] = (
        0.55 * cloud_frac
        + 0.20 * vis_penalty
        + 0.20 * ceil_penalty
        + 0.30 * haze_flag
        + 0.30 * cloudy_flag
        + 0.35 * cloud_trend
    )

    eastness, northness = safe_speed_dir(
        out.get(speed_col, pd.Series(np.nan, index=out.index)),
        out.get(dir_col, pd.Series(np.nan, index=out.index)),
    )
    out[f"{prefix}_wind_eastness_kt"] = eastness
    out[f"{prefix}_wind_northness_kt"] = northness
    return out


def add_rolling_enrichment_features(
    df: pd.DataFrame,
    *,
    reference_df: pd.DataFrame,
) -> pd.DataFrame:
    out = df.copy()
    month_tmax = reference_df.groupby("month")[TARGET].median()
    month_daylength = reference_df.groupby("month")["daylength_hours"].median()
    if "tmax_hour_local" in reference_df.columns:
        month_peak = reference_df.groupby("month")["tmax_hour_local"].median()
    else:
        month_peak = reference_df.groupby("month")["update_hour_local"].median() + 1.5
    temp_clim = reference_df.groupby(["update_hour_local", "month"])["current_temp_c"].median()
    remaining_clim = (reference_df[TARGET] - reference_df["current_temp_c"]).groupby(
        [reference_df["update_hour_local"], reference_df["month"]]
    ).median()

    out["tmax_clim_month_c"] = out["month"].map(month_tmax)
    out["temp_clim_update_month_c"] = [
        temp_clim.get((row.update_hour_local, row.month), np.nan) for row in out.itertuples()
    ]
    out["expected_remaining_clim_c"] = [
        remaining_clim.get((row.update_hour_local, row.month), np.nan) for row in out.itertuples()
    ]
    out["prev_day_tmax_anomaly_c"] = out["prev_day_tmax_c"] - out["tmax_clim_month_c"]
    out["daylength_anomaly_h"] = out["daylength_hours"] - out["month"].map(month_daylength)
    out["phase_progress_to_peak"] = (
        pd.to_numeric(out["time_since_sunrise_hours"], errors="coerce")
        / (out["month"].map(month_peak) - (out["update_hour_local"] - out["time_since_sunrise_hours"])).clip(lower=1.0)
    ).clip(lower=-1.0, upper=2.0)
    if "deviation_from_typical_curve_c" in out.columns:
        out["normalized_diurnal_deviation"] = pd.to_numeric(
            out["deviation_from_typical_curve_c"], errors="coerce"
        ) / pd.to_numeric(out["expected_remaining_clim_c"], errors="coerce").abs().clip(lower=1.0)

    cloud_frac = clip01(out.get("current_cloud_fraction", pd.Series(np.nan, index=out.index)))
    vis_penalty = (
        (8.0 - pd.to_numeric(out.get("current_visibility_km", pd.Series(np.nan, index=out.index)), errors="coerce")) / 8.0
    ).clip(lower=0.0, upper=1.0)
    ceil_penalty = (
        (8000.0 - pd.to_numeric(out.get("current_ceiling_ft", pd.Series(np.nan, index=out.index)), errors="coerce")) / 8000.0
    ).clip(lower=0.0, upper=1.0)
    haze_flag = pd.Series(out.get("current_haze_flag", False)).astype(bool).astype(float)
    cloudy_flag = pd.Series(out.get("current_cloudy_flag", False)).astype(bool).astype(float)
    cloud_trend = pd.to_numeric(out.get("cloud_trend_strength", pd.Series(np.nan, index=out.index)), errors="coerce").fillna(0.0).clip(lower=0.0)
    out["cloud_suppression_index"] = (
        0.55 * cloud_frac
        + 0.20 * vis_penalty
        + 0.20 * ceil_penalty
        + 0.30 * haze_flag
        + 0.30 * cloudy_flag
        + 0.35 * cloud_trend
    )

    eastness, northness = safe_speed_dir(
        out.get("current_wind_speed_kt", pd.Series(np.nan, index=out.index)),
        out.get("current_wind_direction_deg", pd.Series(np.nan, index=out.index)),
    )
    out["wind_eastness_kt"] = eastness
    out["wind_northness_kt"] = northness
    return out


def append_analog_features(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    mode: str,
    hour: Optional[int] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    train_analog = analog_summary(train_df, train_df, mode=mode, hour=hour, top_n=5, exclude_same_date=True).summary
    test_analog = analog_summary(test_df, train_df, mode=mode, hour=hour, top_n=5, exclude_same_date=True).summary
    return (
        pd.concat([train_df.reset_index(drop=True), train_analog.reset_index(drop=True)], axis=1),
        pd.concat([test_df.reset_index(drop=True), test_analog.reset_index(drop=True)], axis=1),
    )


def fit_predict_ridge(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    feature_cols: Sequence[str],
) -> Tuple[np.ndarray, np.ndarray]:
    features = [
        col for col in feature_cols
        if col in train_df.columns and col in test_df.columns and (train_df[col].notna().any() or train_df[col].dtype == object)
    ]
    numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(train_df[col])]
    categorical_cols = [col for col in features if col not in numeric_cols]
    pipeline = model_factory(numeric_cols, categorical_cols)["ridge"]
    pipeline.fit(train_df[features], train_df[TARGET].to_numpy())
    return pipeline.predict(train_df[features]), pipeline.predict(test_df[features])


def hour_anchor_predict(train_df: pd.DataFrame, test_df: pd.DataFrame, *, hour: int) -> Tuple[np.ndarray, np.ndarray]:
    anchor_col = f"h{hour:02d}_temp_c"
    residual = train_df[TARGET] - train_df[anchor_col]
    residual_by_month = residual.groupby(train_df["month"]).median()
    residual_global = float(residual.median())
    train_pred = (
        train_df[anchor_col] + train_df["month"].map(residual_by_month).fillna(residual_global)
    ).to_numpy(dtype=float)
    test_pred = (
        test_df[anchor_col] + test_df["month"].map(residual_by_month).fillna(residual_global)
    ).to_numpy(dtype=float)
    return train_pred, test_pred


def current_anchor_predict(train_df: pd.DataFrame, test_df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    residual = train_df[TARGET] - train_df["current_temp_c"]
    global_residual = float(residual.median())
    by_update = residual.groupby(train_df["update_hour_local"]).median()
    by_hour_month = residual.groupby([train_df["update_hour_local"], train_df["month"]]).median()

    def _predict(frame: pd.DataFrame) -> np.ndarray:
        pred: List[float] = []
        for row in frame.itertuples():
            adj = by_hour_month.get((row.update_hour_local, row.month), by_update.get(row.update_hour_local, global_residual))
            pred.append(float(row.current_temp_c) + float(adj))
        return np.asarray(pred, dtype=float)

    return _predict(train_df), _predict(test_df)


def apply_analog_blend(
    base_pred: np.ndarray,
    frame: pd.DataFrame,
) -> np.ndarray:
    return np.asarray(
        [
            analog_blend_forecast(base, analog_mean, analog_similarity, analog_spread)[0]
            for base, analog_mean, analog_similarity, analog_spread in zip(
                base_pred,
                frame["analog_top3_mean_tmax_c"].to_numpy(dtype=float),
                frame["analog_similarity_best"].to_numpy(dtype=float),
                frame["analog_top5_std_tmax_c"].to_numpy(dtype=float),
            )
        ],
        dtype=float,
    )


def interval_summary(
    y_true: Sequence[float],
    point_pred: Sequence[float],
    train_residuals_by_fold: Sequence[np.ndarray],
    fold_sizes: Sequence[int],
) -> Dict[str, float]:
    hits: List[float] = []
    widths: List[float] = []
    start = 0
    for residuals, fold_size in zip(train_residuals_by_fold, fold_sizes):
        end = start + fold_size
        fold_true = np.asarray(y_true[start:end], dtype=float)
        fold_pred = np.asarray(point_pred[start:end], dtype=float)
        for truth, pred in zip(fold_true, fold_pred):
            low = pred + float(np.quantile(residuals, 0.10))
            high = pred + float(np.quantile(residuals, 0.90))
            if low > high:
                low, high = high, low
            hits.append(float(low <= truth <= high))
            widths.append(float(high - low))
        start = end
    return {
        "interval_80_coverage": float(np.mean(hits)) if hits else np.nan,
        "interval_mean_width_c": float(np.mean(widths)) if widths else np.nan,
    }


def scenario_frame(frame: pd.DataFrame, *, label_col: str) -> pd.DataFrame:
    out = frame[["date_local", TARGET]].copy()
    out["day_type_label"] = frame[label_col].astype(str)
    out["scenario_class"] = out["day_type_label"].map(scenario_class_from_label)
    return out


def checkpoint_group_definitions(hour: int, base_features: Sequence[str]) -> Dict[str, List[str]]:
    prefix = f"h{hour:02d}"
    existing = set(base_features)
    defs: Dict[str, List[str]] = {
        "seasonal_climo": [
            f"{prefix}_temp_clim_month_c",
            f"{prefix}_tmax_clim_month_c",
            f"{prefix}_expected_remaining_clim_c",
            f"{prefix}_prev_day_tmax_anomaly_c",
            f"{prefix}_daylength_anomaly_h",
        ],
        "sunrise_phase": [
            f"{prefix}_hours_since_sunrise",
            f"{prefix}_phase_progress_to_peak",
            f"{prefix}_heating_rate_since_sunrise_c_per_hr",
        ],
        "diurnal_deviation": [
            f"{prefix}_deviation_from_typical_curve_c",
            f"{prefix}_distance_to_expected_peak_time_h",
            f"{prefix}_normalized_diurnal_deviation",
        ],
        "wind_enrichment": [
            f"{prefix}_wind_regime_class",
            f"{prefix}_pressure_tendency_class",
            f"{prefix}_wind_eastness_kt",
            f"{prefix}_wind_northness_kt",
        ],
        "cloud_suppression": [
            f"{prefix}_temperature_flattening_score",
            f"{prefix}_cloud_trend_strength",
            f"{prefix}_cloud_suppression_index",
        ],
        "day_type": [f"{prefix}_day_type_label"],
        "analog_signals": [
            "analog_top3_mean_tmax_c",
            "analog_similarity_best",
            "analog_top5_std_tmax_c",
            "analog_day_type_mode",
        ],
    }
    filtered: Dict[str, List[str]] = {}
    for name, cols in defs.items():
        keep = [col for col in cols if col not in existing]
        if keep:
            filtered[name] = keep
    return filtered


def rolling_group_definitions(base_features: Sequence[str]) -> Dict[str, List[str]]:
    existing = set(base_features)
    defs: Dict[str, List[str]] = {
        "seasonal_climo": [
            "tmax_clim_month_c",
            "temp_clim_update_month_c",
            "expected_remaining_clim_c",
            "prev_day_tmax_anomaly_c",
            "daylength_anomaly_h",
        ],
        "sunrise_phase": ["phase_progress_to_peak"],
        "diurnal_deviation": [
            "deviation_from_typical_curve_c",
            "distance_to_expected_peak_time_h",
            "normalized_diurnal_deviation",
        ],
        "wind_enrichment": [
            "wind_eastness_kt",
            "wind_northness_kt",
        ],
        "cloud_suppression": ["cloud_suppression_index"],
    }
    return {
        name: [col for col in cols if col not in existing]
        for name, cols in defs.items()
        if any(col not in existing for col in cols)
    }


def evaluate_stage_interactions(
    frame: pd.DataFrame,
    *,
    mode: str,
    base_features: Sequence[str],
    groups: Mapping[str, List[str]],
    fit_kind: str,
    hour: Optional[int] = None,
) -> pd.DataFrame:
    interaction_groups = {name: cols for name, cols in groups.items() if name != "analog_signals"}
    if len(interaction_groups) < 2:
        return pd.DataFrame()
    rows: List[Dict[str, object]] = []
    tscv = TimeSeriesSplit(n_splits=4)

    fold_cache: List[Tuple[pd.DataFrame, pd.DataFrame]] = []
    for train_idx, test_idx in tscv.split(frame):
        train_df = frame.iloc[train_idx].copy().reset_index(drop=True)
        test_df = frame.iloc[test_idx].copy().reset_index(drop=True)
        if fit_kind == "checkpoint":
            train_df = add_checkpoint_enrichment_features(train_df, reference_df=train_df, hour=int(hour))
            test_df = add_checkpoint_enrichment_features(test_df, reference_df=train_df, hour=int(hour))
            train_df, test_df = append_analog_features(train_df, test_df, mode="checkpoint", hour=int(hour))
        else:
            train_df = add_rolling_enrichment_features(train_df, reference_df=train_df)
            test_df = add_rolling_enrichment_features(test_df, reference_df=train_df)
        fold_cache.append((train_df, test_df))

    group_metrics: Dict[str, float] = {}
    for name, cols in interaction_groups.items():
        maes: List[float] = []
        for train_df, test_df in fold_cache:
            _, pred = fit_predict_ridge(train_df, test_df, feature_cols=list(base_features) + cols)
            maes.append(float(mean_absolute_error(test_df[TARGET], pred)))
        group_metrics[name] = float(np.mean(maes))

    top_groups = [name for name, _ in sorted(group_metrics.items(), key=lambda item: item[1])[:3]]
    candidate_pairs = list(combinations(top_groups, 2))
    for left, right in candidate_pairs:
        maes: List[float] = []
        for train_df, test_df in fold_cache:
            _, pred = fit_predict_ridge(
                train_df,
                test_df,
                feature_cols=list(base_features) + interaction_groups[left] + interaction_groups[right],
            )
            maes.append(float(mean_absolute_error(test_df[TARGET], pred)))
        pair_mae = float(np.mean(maes))
        best_single = min(group_metrics[left], group_metrics[right])
        rows.append(
            {
                "stage": mode,
                "pair": f"{left} + {right}",
                "pair_mae_c": pair_mae,
                "best_single_mae_c": best_single,
                "interaction_gain_c": best_single - pair_mae,
            }
        )
    return pd.DataFrame(rows).sort_values(["stage", "pair_mae_c"]).reset_index(drop=True)
