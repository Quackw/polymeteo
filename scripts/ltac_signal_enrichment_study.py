#!/usr/bin/env python3
"""
LTAC multi-signal enrichment study without changing the existing architecture.

Focus:
  - stronger local climatology / anomaly proxies
  - sunrise-relative heating phase signals
  - stronger wind encoding
  - cloud-suppression indicators
  - diurnal curve deviation features
  - analog signals as lightweight context features

Outputs:
  - reports/analysis/ltac_enrichment_candidates_report.md
  - reports/analysis/ltac_feature_interaction_report.md
  - reports/analysis/ltac_ablation_study.md
  - reports/analysis/ltac_enrichment_before_after.md
  - reports/analysis/ltac_enrichment_keep_drop.md
  - data/ltac/current/ltac_enrichment_summary.json
"""

from __future__ import annotations

import json
import warnings
from itertools import combinations
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_postnoon_rolling import (
    augment_history_with_14,
    build_intraday_rolling_dataset,
    load_observation_history,
)
from scripts.ltac_quality_layers import (
    actual_peak_stage,
    analog_blend_forecast,
    analog_summary,
    augment_rolling_frame,
    predicted_peak_stage,
    scenario_class_from_label,
)
from scripts.ltac_today_nowcast import (
    TARGET,
    feature_sets,
    load_history,
    model_factory,
    to_bias,
    to_rmse,
)


warnings.filterwarnings("ignore", category=UserWarning)

REPORTS_ANALYSIS = ROOT / "reports" / "analysis"
SUMMARY_JSON = ROOT / "data" / "ltac" / "current" / "ltac_enrichment_summary.json"

CANDIDATES_REPORT = REPORTS_ANALYSIS / "ltac_enrichment_candidates_report.md"
INTERACTION_REPORT = REPORTS_ANALYSIS / "ltac_feature_interaction_report.md"
ABLATION_REPORT = REPORTS_ANALYSIS / "ltac_ablation_study.md"
BEFORE_AFTER_REPORT = REPORTS_ANALYSIS / "ltac_enrichment_before_after.md"
KEEP_DROP_REPORT = REPORTS_ANALYSIS / "ltac_enrichment_keep_drop.md"

CHECKPOINT_HOURS = (6, 9, 12)


def ensure_dirs() -> None:
    REPORTS_ANALYSIS.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)


def metric_block(y_true: Sequence[float], y_pred: Sequence[float]) -> Dict[str, float]:
    y_true_arr = np.asarray(y_true, dtype=float)
    y_pred_arr = np.asarray(y_pred, dtype=float)
    return {
        "mae_c": float(mean_absolute_error(y_true_arr, y_pred_arr)),
        "rmse_c": float(to_rmse(y_true_arr, y_pred_arr)),
        "bias_c": float(to_bias(y_true_arr, y_pred_arr)),
        "medae_c": float(median_absolute_error(y_true_arr, y_pred_arr)),
    }


def _safe_speed_dir(speed: pd.Series, direction: pd.Series) -> Tuple[np.ndarray, np.ndarray]:
    speed_arr = pd.to_numeric(speed, errors="coerce").to_numpy(dtype=float)
    direction_arr = np.deg2rad(pd.to_numeric(direction, errors="coerce").to_numpy(dtype=float))
    eastness = speed_arr * np.sin(direction_arr)
    northness = speed_arr * np.cos(direction_arr)
    eastness[~np.isfinite(direction_arr)] = np.nan
    northness[~np.isfinite(direction_arr)] = np.nan
    return eastness, northness


def _clip01(series: pd.Series) -> pd.Series:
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

    cloud_frac = _clip01(out.get(cloud_col, pd.Series(np.nan, index=out.index)))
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

    eastness, northness = _safe_speed_dir(out.get(speed_col, pd.Series(np.nan, index=out.index)), out.get(dir_col, pd.Series(np.nan, index=out.index)))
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

    cloud_frac = _clip01(out.get("current_cloud_fraction", pd.Series(np.nan, index=out.index)))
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

    eastness, northness = _safe_speed_dir(out.get("current_wind_speed_kt", pd.Series(np.nan, index=out.index)), out.get("current_wind_direction_deg", pd.Series(np.nan, index=out.index)))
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
        "day_type": [
            f"{prefix}_day_type_label",
        ],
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
        "sunrise_phase": [
            "phase_progress_to_peak",
        ],
        "diurnal_deviation": [
            "deviation_from_typical_curve_c",
            "distance_to_expected_peak_time_h",
            "normalized_diurnal_deviation",
        ],
        "wind_enrichment": [
            "wind_eastness_kt",
            "wind_northness_kt",
        ],
        "cloud_suppression": [
            "cloud_suppression_index",
        ],
    }
    return {name: [col for col in cols if col not in existing] for name, cols in defs.items() if any(col not in existing for col in cols)}


def evaluate_checkpoint_stage(
    hist: pd.DataFrame,
    *,
    hour: int,
    base_features: Sequence[str],
    baseline_name: str,
    baseline_kind: str,
    analog_blend_enabled: bool,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    anchor = f"h{hour:02d}_temp_c"
    horizon = hist[hist[anchor].notna()].copy().reset_index(drop=True)
    groups = checkpoint_group_definitions(hour, base_features)
    full_enriched = sorted(set(base_features).union(*(groups.values() or [])))
    tscv = TimeSeriesSplit(n_splits=5)

    pred_store: Dict[str, List[np.ndarray]] = {}
    truth_store: Dict[str, List[np.ndarray]] = {}
    train_residual_store: Dict[str, List[np.ndarray]] = {}
    subgroup_rows: List[Dict[str, object]] = []

    for fold_id, (train_idx, test_idx) in enumerate(tscv.split(horizon), start=1):
        train_df = horizon.iloc[train_idx].copy().reset_index(drop=True)
        test_df = horizon.iloc[test_idx].copy().reset_index(drop=True)
        train_df = add_checkpoint_enrichment_features(train_df, reference_df=train_df, hour=hour)
        test_df = add_checkpoint_enrichment_features(test_df, reference_df=train_df, hour=hour)
        train_df, test_df = append_analog_features(train_df, test_df, mode="checkpoint", hour=hour)

        variants: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        if baseline_kind == "hour_anchor":
            variants[baseline_name] = hour_anchor_predict(train_df, test_df, hour=hour)
        else:
            variants[baseline_name] = fit_predict_ridge(train_df, test_df, feature_cols=base_features)

        variants["model_only_base"] = fit_predict_ridge(train_df, test_df, feature_cols=base_features)
        for group_name, group_cols in groups.items():
            variants[f"plus__{group_name}"] = fit_predict_ridge(
                train_df,
                test_df,
                feature_cols=list(base_features) + group_cols,
            )
        variants["full_enriched"] = fit_predict_ridge(train_df, test_df, feature_cols=full_enriched)

        if analog_blend_enabled:
            for source_name in ["model_only_base", "full_enriched"]:
                train_pred, test_pred = variants[source_name]
                variants[f"{source_name}__analog_blend"] = (
                    apply_analog_blend(train_pred, train_df),
                    apply_analog_blend(test_pred, test_df),
                )

        scenario_test = scenario_frame(test_df, label_col=f"{anchor.replace('_temp_c', '')}_day_type_label")
        for variant_name, (train_pred, test_pred) in variants.items():
            pred_store.setdefault(variant_name, []).append(test_pred)
            truth_store.setdefault(variant_name, []).append(test_df[TARGET].to_numpy())
            train_residual_store.setdefault(variant_name, []).append(train_df[TARGET].to_numpy() - train_pred)

            fold_context = scenario_test.copy()
            fold_context["stage"] = f"{hour:02d}:00"
            fold_context["variant"] = variant_name
            fold_context["fold_id"] = fold_id
            fold_context["pred_c"] = test_pred
            fold_context["abs_error_c"] = np.abs(fold_context["pred_c"] - fold_context[TARGET])
            subgroup_rows.extend(fold_context.to_dict(orient="records"))

    summary_rows: List[Dict[str, object]] = []
    for variant_name, chunks in pred_store.items():
        y_true = np.concatenate(truth_store[variant_name])
        y_pred = np.concatenate(chunks)
        fold_sizes = [len(chunk) for chunk in chunks]
        block = metric_block(y_true, y_pred)
        block.update(interval_summary(y_true, y_pred, train_residual_store[variant_name], fold_sizes))
        block["stage"] = f"{hour:02d}:00"
        block["variant"] = variant_name
        summary_rows.append(block)

    summary_df = pd.DataFrame(summary_rows).sort_values(["stage", "mae_c", "rmse_c"]).reset_index(drop=True)
    subgroup_df = pd.DataFrame(subgroup_rows)
    if not subgroup_df.empty:
        subgroup_df["scenario_class"] = subgroup_df["scenario_class"].fillna("unknown")
    interaction_df = pd.DataFrame()
    if hour in {9, 12, 14}:
        interaction_df = evaluate_stage_interactions(
            horizon,
            mode=f"{hour:02d}:00",
            base_features=base_features,
            groups=groups,
            fit_kind="checkpoint",
            hour=hour,
        )
    return summary_df, subgroup_df, interaction_df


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


def evaluate_rolling_stage(
    rolling_df: pd.DataFrame,
    *,
    base_features: Sequence[str],
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    groups = rolling_group_definitions(base_features)
    full_enriched = sorted(set(base_features).union(*(groups.values() or [])))
    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)

    pred_store: Dict[str, List[np.ndarray]] = {}
    truth_store: Dict[str, List[np.ndarray]] = {}
    train_residual_store: Dict[str, List[np.ndarray]] = {}
    subgroup_rows: List[Dict[str, object]] = []
    peak_rows: List[Dict[str, object]] = []

    for fold_id, (train_idx, test_idx) in enumerate(tscv.split(unique_dates), start=1):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])
        train_df = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_df = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)

        train_df = add_rolling_enrichment_features(train_df, reference_df=train_df)
        test_df = add_rolling_enrichment_features(test_df, reference_df=train_df)

        variants: Dict[str, Tuple[np.ndarray, np.ndarray]] = {
            "current_anchor": current_anchor_predict(train_df, test_df),
            "rolling_ridge_base": fit_predict_ridge(train_df, test_df, feature_cols=base_features),
            "full_enriched": fit_predict_ridge(train_df, test_df, feature_cols=full_enriched),
        }
        for group_name, group_cols in groups.items():
            variants[f"plus__{group_name}"] = fit_predict_ridge(
                train_df,
                test_df,
                feature_cols=list(base_features) + group_cols,
            )

        scenario_test = scenario_frame(test_df, label_col="day_type_label")
        for variant_name, (train_pred, test_pred) in variants.items():
            pred_store.setdefault(variant_name, []).append(test_pred)
            truth_store.setdefault(variant_name, []).append(test_df[TARGET].to_numpy())
            train_residual_store.setdefault(variant_name, []).append(train_df[TARGET].to_numpy() - train_pred)

            fold_context = scenario_test.copy()
            fold_context["stage"] = "rolling"
            fold_context["variant"] = variant_name
            fold_context["fold_id"] = fold_id
            fold_context["pred_c"] = test_pred
            fold_context["abs_error_c"] = np.abs(fold_context["pred_c"] - fold_context[TARGET])
            subgroup_rows.extend(fold_context.to_dict(orient="records"))

            if variant_name in {"current_anchor", "full_enriched"}:
                for pred, (_, row) in zip(test_pred, test_df.iterrows()):
                    actual_state = actual_peak_stage(row)
                    pred_state, _ = predicted_peak_stage(row, float(pred))
                    peak_rows.append(
                        {
                            "variant": variant_name,
                            "fold_id": fold_id,
                            "date_local": row["date_local"],
                            "update_hour_local": int(row["update_hour_local"]),
                            "actual_state": actual_state,
                            "pred_state": pred_state,
                        }
                    )

    summary_rows: List[Dict[str, object]] = []
    for variant_name, chunks in pred_store.items():
        y_true = np.concatenate(truth_store[variant_name])
        y_pred = np.concatenate(chunks)
        fold_sizes = [len(chunk) for chunk in chunks]
        block = metric_block(y_true, y_pred)
        block.update(interval_summary(y_true, y_pred, train_residual_store[variant_name], fold_sizes))
        block["stage"] = "rolling"
        block["variant"] = variant_name
        summary_rows.append(block)
    summary_df = pd.DataFrame(summary_rows).sort_values(["stage", "mae_c", "rmse_c"]).reset_index(drop=True)
    subgroup_df = pd.DataFrame(subgroup_rows)
    if not subgroup_df.empty:
        subgroup_df["scenario_class"] = subgroup_df["scenario_class"].fillna("unknown")
    interaction_df = evaluate_stage_interactions(
        rolling_df,
        mode="rolling",
        base_features=base_features,
        groups=groups,
        fit_kind="rolling",
        hour=None,
    )

    peak_df = pd.DataFrame(peak_rows)
    peak_summary_rows: List[Dict[str, object]] = []
    if not peak_df.empty:
        for variant_name, group in peak_df.groupby("variant"):
            pred_peak = group["pred_state"].isin(["peak_near", "peak_reached"])
            actual_peak = group["actual_state"].isin(["peak_near", "peak_reached"])
            peak_summary_rows.append(
                {
                    "variant": variant_name,
                    "false_peak_rate": float((pred_peak & ~actual_peak).mean()),
                    "missed_late_peak_rate": float((~pred_peak & actual_peak).mean()),
                    "peak_hit_rate": float((pred_peak & actual_peak).mean()),
                }
            )
    peak_summary_df = pd.DataFrame(peak_summary_rows).sort_values("false_peak_rate").reset_index(drop=True)
    return summary_df, subgroup_df, interaction_df, peak_summary_df


def keep_drop_table(
    all_summary: pd.DataFrame,
    all_subgroups: pd.DataFrame,
) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []
    for stage in sorted(all_summary["stage"].unique()):
        stage_summary = all_summary[all_summary["stage"] == stage].copy()
        baseline_variant = {
            "06:00": "model_only_base__analog_blend",
            "09:00": "model_only_base__analog_blend",
            "12:00": "model_only_base",
            "14:00": "hour_anchor_h14",
            "rolling": "current_anchor",
        }.get(stage, "model_only_base")
        if baseline_variant not in set(stage_summary["variant"]):
            baseline_variant = str(stage_summary.iloc[0]["variant"])
        baseline_row = stage_summary[stage_summary["variant"] == baseline_variant].iloc[0]
        best_row = stage_summary.iloc[0]
        rows.append(
            {
                "stage": stage,
                "baseline_variant": baseline_variant,
                "baseline_mae_c": float(baseline_row["mae_c"]),
                "best_variant": str(best_row["variant"]),
                "best_mae_c": float(best_row["mae_c"]),
                "mae_gain_c": float(baseline_row["mae_c"] - best_row["mae_c"]),
                "keep_for_candidate_set": bool((baseline_row["mae_c"] - best_row["mae_c"]) >= 0.01),
            }
        )

    return pd.DataFrame(rows)


def write_markdown(
    checkpoint_summary: pd.DataFrame,
    rolling_summary: pd.DataFrame,
    subgroup_summary: pd.DataFrame,
    interaction_df: pd.DataFrame,
    keep_df: pd.DataFrame,
    peak_df: pd.DataFrame,
) -> None:
    summary_all = pd.concat([checkpoint_summary, rolling_summary], ignore_index=True)

    candidate_lines = [
        "# LTAC enrichment candidates report",
        "",
        "Evaluated signal groups:",
        "- `seasonal_climo`: month-based temperature/Tmax climatology proxies and seasonal anomalies.",
        "- `sunrise_phase`: phase of heating relative to sunrise and expected peak time.",
        "- `diurnal_deviation`: deviation from typical LTAC diurnal curve and distance to expected peak.",
        "- `wind_enrichment`: directional wind components and stronger regime encoding.",
        "- `cloud_suppression`: combined cloud/visibility/ceiling suppression index.",
        "- `analog_signals`: top-analog Tmax and similarity/spread context.",
        "",
        "External lightweight guidance:",
        "- No usable LTAC historical model-guidance time series was available locally, so no external guidance feature was retained in this pass.",
        "",
    ]
    for stage in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        subset = summary_all[summary_all["stage"] == stage].copy()
        if subset.empty:
            continue
        candidate_lines.append(f"## {stage}")
        for row in subset.head(5).itertuples():
            candidate_lines.append(
                f"- `{row.variant}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, "
                f"80% coverage `{row.interval_80_coverage:.3f}`, width `{row.interval_mean_width_c:.2f}°C`."
            )
        candidate_lines.append("")
    CANDIDATES_REPORT.write_text("\n".join(candidate_lines) + "\n", encoding="utf-8")

    ablation_lines = [
        "# LTAC enrichment ablation study",
        "",
        "Ablation compares the current operational baseline for each stage with added signal groups and the full enriched set.",
        "",
    ]
    for stage in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        subset = summary_all[summary_all["stage"] == stage].copy()
        if subset.empty:
            continue
        ablation_lines.append(f"## {stage}")
        best = subset.iloc[0]
        baseline_variant = {
            "06:00": "model_only_base__analog_blend",
            "09:00": "model_only_base__analog_blend",
            "12:00": "model_only_base",
            "14:00": "hour_anchor_h14",
            "rolling": "current_anchor",
        }.get(stage, "model_only_base")
        if baseline_variant not in set(subset["variant"]):
            baseline_variant = str(subset.iloc[-1]["variant"])
        baseline = subset[subset["variant"] == baseline_variant].iloc[0]
        ablation_lines.append(
            f"- Baseline `{baseline_variant}`: MAE `{baseline.mae_c:.3f}°C`, RMSE `{baseline.rmse_c:.3f}°C`, coverage `{baseline.interval_80_coverage:.3f}`."
        )
        ablation_lines.append(
            f"- Best enriched `{best.variant}`: MAE `{best.mae_c:.3f}°C`, RMSE `{best.rmse_c:.3f}°C`, coverage `{best.interval_80_coverage:.3f}`."
        )
        ablation_lines.append(
            f"- Absolute MAE gain: `{baseline.mae_c - best.mae_c:+.3f}°C`."
        )
        ablation_lines.append("")
    ABLATION_REPORT.write_text("\n".join(ablation_lines) + "\n", encoding="utf-8")

    interaction_lines = [
        "# LTAC feature interaction report",
        "",
        "Interaction gain is the extra MAE improvement from combining two signal groups beyond the best single group alone.",
        "",
    ]
    if interaction_df.empty:
        interaction_lines.append("- No stable pair interactions survived filtering.")
    else:
        for stage in interaction_df["stage"].drop_duplicates():
            subset = interaction_df[interaction_df["stage"] == stage].copy().sort_values("interaction_gain_c", ascending=False)
            interaction_lines.append(f"## {stage}")
            for row in subset.head(5).itertuples():
                interaction_lines.append(
                    f"- `{row.pair}`: pair MAE `{row.pair_mae_c:.3f}°C`, best-single MAE `{row.best_single_mae_c:.3f}°C`, "
                    f"interaction gain `{row.interaction_gain_c:+.3f}°C`."
                )
            interaction_lines.append("")
    INTERACTION_REPORT.write_text("\n".join(interaction_lines) + "\n", encoding="utf-8")

    subgroup_lines = [
        "# LTAC enrichment before/after comparison",
        "",
    ]
    for stage in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        stage_keep = keep_df[keep_df["stage"] == stage]
        if stage_keep.empty:
            continue
        stage_best = stage_keep.iloc[0]
        subgroup_lines.append(f"## {stage}")
        subgroup_lines.append(
            f"- Baseline `{stage_best.baseline_variant}` -> best `{stage_best.best_variant}` with MAE gain `{stage_best.mae_gain_c:+.3f}°C`."
        )
        stage_rows = subgroup_summary[subgroup_summary["stage"] == stage].copy()
        if not stage_rows.empty:
            for row in stage_rows.sort_values("mae_gain_c", ascending=False).head(6).itertuples():
                subgroup_lines.append(
                    f"- `{row.scenario_class}`: baseline MAE `{row.baseline_mae_c:.3f}°C`, best MAE `{row.best_mae_c:.3f}°C`, "
                    f"gain `{row.mae_gain_c:+.3f}°C` over `{int(row.n_cases)}` cases."
                )
        subgroup_lines.append("")
    if not peak_df.empty:
        subgroup_lines.append("## Late-day peak detection")
        for row in peak_df.itertuples():
            subgroup_lines.append(
                f"- `{row.variant}`: false peak `{row.false_peak_rate:.3f}`, missed late peak `{row.missed_late_peak_rate:.3f}`, "
                f"peak hit `{row.peak_hit_rate:.3f}`."
            )
    BEFORE_AFTER_REPORT.write_text("\n".join(subgroup_lines) + "\n", encoding="utf-8")

    keep_lines = [
        "# LTAC enrichment keep/drop list",
        "",
    ]
    for row in keep_df.itertuples():
        status = "KEEP" if row.keep_for_candidate_set else "DROP"
        keep_lines.append(
            f"- `{row.stage}` `{status}`: baseline `{row.baseline_variant}` -> best `{row.best_variant}`, "
            f"MAE `{row.baseline_mae_c:.3f} -> {row.best_mae_c:.3f}°C`."
        )
    KEEP_DROP_REPORT.write_text("\n".join(keep_lines) + "\n", encoding="utf-8")


def subgroup_before_after(
    checkpoint_subgroups: pd.DataFrame,
    rolling_subgroups: pd.DataFrame,
    keep_df: pd.DataFrame,
) -> pd.DataFrame:
    all_groups = pd.concat([checkpoint_subgroups, rolling_subgroups], ignore_index=True)
    rows: List[Dict[str, object]] = []
    baseline_map = {
        "06:00": "model_only_base__analog_blend",
        "09:00": "model_only_base__analog_blend",
        "12:00": "model_only_base",
        "14:00": "hour_anchor_h14",
        "rolling": "current_anchor",
    }
    for stage in keep_df["stage"]:
        best_variant = str(keep_df.loc[keep_df["stage"] == stage, "best_variant"].iloc[0])
        baseline_variant = baseline_map.get(stage, "model_only_base")
        stage_rows = all_groups[all_groups["stage"] == stage].copy()
        if stage_rows.empty:
            continue
        if baseline_variant not in set(stage_rows["variant"]):
            baseline_variant = str(stage_rows["variant"].iloc[0])
        base = (
            stage_rows[stage_rows["variant"] == baseline_variant]
            .groupby("scenario_class", as_index=False)
            .agg(
                baseline_mae_c=("abs_error_c", "mean"),
                n_cases=("abs_error_c", "size"),
            )
        )
        best = (
            stage_rows[stage_rows["variant"] == best_variant]
            .groupby("scenario_class", as_index=False)
            .agg(
                best_mae_c=("abs_error_c", "mean"),
                n_cases_best=("abs_error_c", "size"),
            )
        )
        merged = base.merge(best, on="scenario_class", how="inner")
        for row in merged.itertuples():
            rows.append(
                {
                    "stage": stage,
                    "scenario_class": row.scenario_class,
                    "baseline_mae_c": float(row.baseline_mae_c),
                    "best_mae_c": float(row.best_mae_c),
                    "mae_gain_c": float(row.baseline_mae_c - row.best_mae_c),
                    "n_cases": int(min(row.n_cases, row.n_cases_best)),
                }
            )
    return pd.DataFrame(rows).sort_values(["stage", "mae_gain_c"], ascending=[True, False]).reset_index(drop=True)


def main() -> None:
    ensure_dirs()
    print("Loading LTAC history...", flush=True)
    hist = load_history()
    obs = load_observation_history()
    hist14 = augment_history_with_14(hist, obs)
    rolling_df = build_intraday_rolling_dataset(hist14, obs)
    if "tmax_hour_local" not in rolling_df.columns and "tmax_hour_local" in hist14.columns:
        rolling_df = rolling_df.merge(
            hist14[["date_local", "tmax_hour_local"]],
            on="date_local",
            how="left",
        )
    print(f"History ready: hist={hist.shape}, hist14={hist14.shape}, rolling={rolling_df.shape}", flush=True)

    checkpoint_results: List[pd.DataFrame] = []
    checkpoint_subgroups: List[pd.DataFrame] = []
    interaction_results: List[pd.DataFrame] = []

    base_fs = feature_sets()
    for hour in CHECKPOINT_HOURS:
        print(f"Evaluating checkpoint {hour:02d}:00...", flush=True)
        summary_df, subgroup_df, interaction_df = evaluate_checkpoint_stage(
            hist,
            hour=hour,
            base_features=base_fs[hour],
            baseline_name="model_only_base" if hour == 12 else "model_only_base",
            baseline_kind="ridge",
            analog_blend_enabled=hour in {6, 9},
        )
        checkpoint_results.append(summary_df)
        if not subgroup_df.empty:
            checkpoint_subgroups.append(subgroup_df)
        if not interaction_df.empty:
            interaction_results.append(interaction_df)

    # Dedicated 14:00 comparison against current operational hour-anchor baseline.
    print("Evaluating checkpoint 14:00...", flush=True)
    summary_14, subgroup_14, interaction_14 = evaluate_checkpoint_stage(
        hist14,
        hour=14,
        base_features=[col for col in hist14.columns if col in {
            *base_fs[12],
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
        }],
        baseline_name="hour_anchor_h14",
        baseline_kind="hour_anchor",
        analog_blend_enabled=False,
    )
    checkpoint_results.append(summary_14)
    if not subgroup_14.empty:
        checkpoint_subgroups.append(subgroup_14)
    if not interaction_14.empty:
        interaction_results.append(interaction_14)

    print("Evaluating rolling stage...", flush=True)
    rolling_summary, rolling_subgroups, rolling_interactions, peak_df = evaluate_rolling_stage(
        rolling_df,
        base_features=[col for col in rolling_df.columns if col in {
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
        }],
    )

    checkpoint_summary = pd.concat(checkpoint_results, ignore_index=True)
    interaction_df = pd.concat(interaction_results, ignore_index=True) if interaction_results else pd.DataFrame()
    checkpoint_subgroup_df = pd.concat(checkpoint_subgroups, ignore_index=True) if checkpoint_subgroups else pd.DataFrame()

    all_summary = pd.concat([checkpoint_summary, rolling_summary], ignore_index=True).copy()
    all_summary["stage"] = all_summary["stage"].replace({"6:00": "06:00", "9:00": "09:00", "12:00": "12:00", "14:00": "14:00"})
    checkpoint_subgroup_df["stage"] = checkpoint_subgroup_df["stage"].replace({"6:00": "06:00", "9:00": "09:00", "12:00": "12:00", "14:00": "14:00"})
    if not interaction_df.empty:
        interaction_df["stage"] = interaction_df["stage"].replace({"6:00": "06:00", "9:00": "09:00", "12:00": "12:00", "14:00": "14:00"})

    keep_df = keep_drop_table(all_summary, pd.concat([checkpoint_subgroup_df, rolling_subgroups], ignore_index=True))
    subgroup_df = subgroup_before_after(checkpoint_subgroup_df, rolling_subgroups, keep_df)

    write_markdown(
        checkpoint_summary=all_summary[all_summary["stage"] != "rolling"],
        rolling_summary=all_summary[all_summary["stage"] == "rolling"],
        subgroup_summary=subgroup_df,
        interaction_df=interaction_df,
        keep_df=keep_df,
        peak_df=peak_df,
    )

    payload = {
        "summary": all_summary.to_dict(orient="records"),
        "subgroup_before_after": subgroup_df.to_dict(orient="records"),
        "peak_summary": peak_df.to_dict(orient="records"),
        "keep_drop": keep_df.to_dict(orient="records"),
        "interaction_summary": interaction_df.to_dict(orient="records"),
        "external_guidance": {
            "status": "not_available_locally",
            "note": "No historical LTAC model-guidance time series was found in the local project, so no external bias-feature was retained.",
        },
    }
    SUMMARY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("LTAC enrichment study completed.", flush=True)


if __name__ == "__main__":
    main()
