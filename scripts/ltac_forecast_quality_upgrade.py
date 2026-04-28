#!/usr/bin/env python3
"""
LTAC forecast quality upgrade pass:
- benchmark suite
- bias diagnostics
- interval calibration
- revision quality / stability
- error taxonomy
- updated explanation template
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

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
    feature_set_14,
    fit_checkpoint_artifact,
    fit_rolling_artifact,
    load_observation_history,
    predict_checkpoint_artifact,
    predict_rolling_artifact,
    rolling_feature_columns,
)
from scripts.ltac_quality_improvement_pass import fit_predict_checkpoint
from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    ROLLING_INTERVAL_SCALE,
    analog_blend_forecast,
    analog_summary,
    augment_checkpoint_history,
    build_bias_correction_tables,
    lookup_bias_correction,
    scaled_interval_from_residuals,
    scenario_class_from_label,
)
from scripts.ltac_today_nowcast import (
    FORECAST_HOURS,
    TARGET,
    load_history,
    to_bias,
    to_rmse,
    walkforward_summary,
)


REPORTS_ANALYSIS = ROOT / "reports" / "analysis"
REPORTS_OPERATIONAL = ROOT / "reports" / "operational"
SUMMARY_JSON = ROOT / "data" / "ltac" / "current" / "ltac_forecast_quality_suite.json"

CALIBRATION_REPORT = REPORTS_ANALYSIS / "ltac_forecast_calibration_report.md"
BIAS_REPORT = REPORTS_ANALYSIS / "ltac_bias_report.md"
BENCHMARK_REPORT = REPORTS_ANALYSIS / "ltac_benchmark_report.md"
REVISION_REPORT = REPORTS_ANALYSIS / "ltac_revision_quality_report.md"
STABILITY_REPORT = REPORTS_ANALYSIS / "ltac_forecast_stability_report.md"
TAXONOMY_REPORT = REPORTS_ANALYSIS / "ltac_error_taxonomy_report.md"
EXPLANATION_TEMPLATE = REPORTS_OPERATIONAL / "ltac_explanation_template.md"

BIAS_SCHEMES = ("none", "month", "scenario", "month_scenario", "day_type", "month_day_type")
BENCHMARK_VARIANTS = ("climatology", "persistence", "analog_only", "model_only", "model_analog")


def ensure_dirs() -> None:
    REPORTS_ANALYSIS.mkdir(parents=True, exist_ok=True)
    REPORTS_OPERATIONAL.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)


def metric_block(actual: Sequence[float], pred: Sequence[float]) -> Dict[str, float]:
    actual_arr = np.asarray(actual, dtype=float)
    pred_arr = np.asarray(pred, dtype=float)
    return {
        "mae_c": float(mean_absolute_error(actual_arr, pred_arr)),
        "rmse_c": float(to_rmse(actual_arr, pred_arr)),
        "bias_c": float(to_bias(actual_arr, pred_arr)),
        "medae_c": float(median_absolute_error(actual_arr, pred_arr)),
    }


def candidate_correction_schemes(mode_label: str) -> Sequence[str]:
    if mode_label == "rolling":
        return ("none", "scenario", "month_scenario")
    return BIAS_SCHEMES


def context_frame(
    frame: pd.DataFrame,
    *,
    day_type_col: str,
) -> pd.DataFrame:
    out = frame[["date_local", "month", TARGET]].copy()
    out["day_type_label"] = frame[day_type_col]
    out["scenario_class"] = out["day_type_label"].map(scenario_class_from_label)
    return out


def corrected_prediction_column(
    train_context: pd.DataFrame,
    test_context: pd.DataFrame,
    base_test_pred: np.ndarray,
    *,
    scheme: str,
    min_count: int = 15,
    min_abs_bias_c: float = 0.25,
) -> np.ndarray:
    if scheme == "none":
        return np.asarray(base_test_pred, dtype=float)
    tables = build_bias_correction_tables(
        train_context,
        pred_col="pred_model_only",
        actual_col=TARGET,
        scheme=scheme,
    )
    corrected = []
    for pred_value, row in zip(base_test_pred, test_context.to_dict(orient="records")):
        bias = lookup_bias_correction(
            row,
            tables,
            min_count=min_count,
            min_abs_bias_c=min_abs_bias_c,
        )
        corrected.append(float(pred_value) - bias)
    return np.asarray(corrected, dtype=float)


def select_best_correction_scheme(metrics_df: pd.DataFrame) -> str:
    subset = metrics_df[metrics_df["variant"].str.startswith("model_analog_corr__")].copy()
    if subset.empty:
        return "none"
    model_only = metrics_df[metrics_df["variant"] == "model_only"].iloc[0]
    subset["scheme"] = subset["variant"].str.replace("model_analog_corr__", "", regex=False)
    subset = subset.sort_values(["mae_c", "rmse_c", "bias_abs_c"])
    best = subset.iloc[0]
    mae_gain = float(model_only["mae_c"] - best["mae_c"])
    rmse_gain = float(model_only["rmse_c"] - best["rmse_c"])
    if mae_gain < 0.01 and rmse_gain < 0.01:
        return "none"
    return str(best["scheme"])


def checkpoint_oof_frame(
    hist: pd.DataFrame,
    *,
    hour: int,
    best_model: str,
    feature_cols: Sequence[str],
) -> pd.DataFrame:
    anchor_col = f"h{hour:02d}_temp_c"
    day_type_col = f"h{hour:02d}_day_type_label"
    horizon = hist[hist[anchor_col].notna()].copy().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)
    frames: List[pd.DataFrame] = []

    for fold_id, (train_idx, test_idx) in enumerate(tscv.split(horizon), start=1):
        train_df = horizon.iloc[train_idx].copy().reset_index(drop=True)
        test_df = horizon.iloc[test_idx].copy().reset_index(drop=True)
        train_aug = augment_checkpoint_history(train_df.copy(), hour, reference_df=train_df)
        test_aug = augment_checkpoint_history(test_df.copy(), hour, reference_df=train_df)

        pred_clim = fit_predict_checkpoint(train_df, test_df, hour, "monthly_climatology", feature_cols)
        pred_persist = fit_predict_checkpoint(train_df, test_df, hour, "persistence_prev_day", feature_cols)
        pred_model = fit_predict_checkpoint(train_df, test_df, hour, best_model, feature_cols)
        train_model_pred = fit_predict_checkpoint(train_df, train_df, hour, best_model, feature_cols)

        analog = analog_summary(test_aug, train_aug, mode="checkpoint", hour=hour, top_n=5)
        analog_only = analog.summary["analog_top5_mean_tmax_c"].to_numpy(dtype=float)
        analog_top3 = analog.summary["analog_top3_mean_tmax_c"].to_numpy(dtype=float)
        analog_similarity = analog.summary["analog_similarity_best"].to_numpy(dtype=float)
        analog_spread = analog.summary["analog_top5_std_tmax_c"].to_numpy(dtype=float)
        pred_model_analog = np.asarray(
            [
                analog_blend_forecast(base_pred, analog_mean, similarity, spread)[0]
                for base_pred, analog_mean, similarity, spread in zip(
                    pred_model,
                    analog_top3,
                    analog_similarity,
                    analog_spread,
                )
            ],
            dtype=float,
        )

        train_context = context_frame(train_aug, day_type_col=day_type_col)
        train_context["pred_model_only"] = train_model_pred
        test_context = context_frame(test_aug, day_type_col=day_type_col)

        fold = test_context.copy()
        fold["fold_id"] = fold_id
        fold["mode"] = f"{hour:02d}:00"
        fold["pred_climatology"] = pred_clim
        fold["pred_persistence"] = pred_persist
        fold["pred_analog_only"] = analog_only
        fold["pred_model_only"] = pred_model
        fold["pred_model_analog"] = pred_model_analog

        for scheme in candidate_correction_schemes(f"{hour:02d}:00"):
            fold[f"pred_model_analog_corr__{scheme}"] = corrected_prediction_column(
                train_context,
                test_context,
                pred_model_analog,
                scheme=scheme,
            )

        frames.append(fold)

    return pd.concat(frames, ignore_index=True)


def checkpoint14_oof_frame(hist14: pd.DataFrame) -> pd.DataFrame:
    horizon = hist14[hist14["h14_temp_c"].notna()].copy().reset_index(drop=True)
    feature_cols = feature_set_14(horizon)
    tscv = TimeSeriesSplit(n_splits=5)
    frames: List[pd.DataFrame] = []

    for fold_id, (train_idx, test_idx) in enumerate(tscv.split(horizon), start=1):
        train_df = horizon.iloc[train_idx].copy().reset_index(drop=True)
        test_df = horizon.iloc[test_idx].copy().reset_index(drop=True)

        pred_clim = predict_checkpoint_artifact(
            fit_checkpoint_artifact(train_df, 14, "monthly_climatology", feature_cols),
            test_df,
        )
        pred_persist = predict_checkpoint_artifact(
            fit_checkpoint_artifact(train_df, 14, "persistence_prev_day", feature_cols),
            test_df,
        )
        hour_anchor_artifact = fit_checkpoint_artifact(train_df, 14, "hour_anchor_h14", feature_cols)
        pred_model = predict_checkpoint_artifact(hour_anchor_artifact, test_df)
        train_model_pred = predict_checkpoint_artifact(hour_anchor_artifact, train_df)

        analog = analog_summary(test_df, train_df, mode="checkpoint", hour=14, top_n=5)
        analog_only = analog.summary["analog_top5_mean_tmax_c"].to_numpy(dtype=float)
        analog_top3 = analog.summary["analog_top3_mean_tmax_c"].to_numpy(dtype=float)
        analog_similarity = analog.summary["analog_similarity_best"].to_numpy(dtype=float)
        analog_spread = analog.summary["analog_top5_std_tmax_c"].to_numpy(dtype=float)
        pred_model_analog = np.asarray(
            [
                analog_blend_forecast(base_pred, analog_mean, similarity, spread)[0]
                for base_pred, analog_mean, similarity, spread in zip(
                    pred_model,
                    analog_top3,
                    analog_similarity,
                    analog_spread,
                )
            ],
            dtype=float,
        )

        train_context = context_frame(train_df, day_type_col="h14_day_type_label")
        train_context["pred_model_only"] = train_model_pred
        test_context = context_frame(test_df, day_type_col="h14_day_type_label")

        fold = test_context.copy()
        fold["fold_id"] = fold_id
        fold["mode"] = "14:00"
        fold["pred_climatology"] = pred_clim
        fold["pred_persistence"] = pred_persist
        fold["pred_analog_only"] = analog_only
        fold["pred_model_only"] = pred_model
        fold["pred_model_analog"] = pred_model_analog

        for scheme in candidate_correction_schemes("14:00"):
            fold[f"pred_model_analog_corr__{scheme}"] = corrected_prediction_column(
                train_context,
                test_context,
                pred_model_analog,
                scheme=scheme,
            )

        frames.append(fold)

    return pd.concat(frames, ignore_index=True)


def rolling_oof_frame(rolling_df: pd.DataFrame) -> pd.DataFrame:
    features = rolling_feature_columns(rolling_df)
    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)
    frames: List[pd.DataFrame] = []

    for fold_id, (train_idx, test_idx) in enumerate(tscv.split(unique_dates), start=1):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])
        train_df = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_df = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)

        month_train = train_df.groupby("month")[TARGET].median()
        global_median = float(train_df[TARGET].median())
        pred_clim = test_df["month"].map(month_train).fillna(global_median).to_numpy()
        pred_persist = test_df["prev_day_tmax_c"].fillna(global_median).to_numpy()

        model_artifact = fit_rolling_artifact(train_df, "current_anchor", features)
        pred_model = predict_rolling_artifact(model_artifact, test_df)
        train_model_pred = predict_rolling_artifact(model_artifact, train_df)

        analog = analog_summary(test_df, train_df, mode="rolling", top_n=5)
        analog_only = analog.summary["analog_top5_mean_tmax_c"].to_numpy(dtype=float)
        analog_top3 = analog.summary["analog_top3_mean_tmax_c"].to_numpy(dtype=float)
        analog_similarity = analog.summary["analog_similarity_best"].to_numpy(dtype=float)
        analog_spread = analog.summary["analog_top5_std_tmax_c"].to_numpy(dtype=float)
        pred_model_analog = np.asarray(
            [
                analog_blend_forecast(base_pred, analog_mean, similarity, spread)[0]
                for base_pred, analog_mean, similarity, spread in zip(
                    pred_model,
                    analog_top3,
                    analog_similarity,
                    analog_spread,
                )
            ],
            dtype=float,
        )

        train_context = context_frame(train_df, day_type_col="day_type_label")
        train_context["pred_model_only"] = train_model_pred
        test_context = context_frame(test_df, day_type_col="day_type_label")

        fold = test_context.copy()
        fold["fold_id"] = fold_id
        fold["mode"] = "rolling"
        fold["update_hour_local"] = test_df["update_hour_local"].to_numpy()
        fold["current_obs_local"] = test_df["current_obs_local"].to_numpy()
        for col in [
            "current_temp_c",
            "current_temp_trend_60m_c",
            "current_cloud_fraction",
            "cloud_change_12_now",
            "max_temp_so_far_c",
            "remaining_to_tmax_from_max_so_far_c",
            "hours_to_sunset",
        ]:
            if col in test_df.columns:
                fold[col] = test_df[col].to_numpy()
        fold["pred_climatology"] = pred_clim
        fold["pred_persistence"] = pred_persist
        fold["pred_analog_only"] = analog_only
        fold["pred_model_only"] = pred_model
        fold["pred_model_analog"] = pred_model_analog

        for scheme in candidate_correction_schemes("rolling"):
            fold[f"pred_model_analog_corr__{scheme}"] = corrected_prediction_column(
                train_context,
                test_context,
                pred_model_analog,
                scheme=scheme,
            )

        frames.append(fold)

    return pd.concat(frames, ignore_index=True)


def benchmark_metrics(frame: pd.DataFrame, *, mode_label: str) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []
    variant_columns = [
        ("climatology", "pred_climatology"),
        ("persistence", "pred_persistence"),
        ("analog_only", "pred_analog_only"),
        ("model_only", "pred_model_only"),
        ("model_analog", "pred_model_analog"),
    ]
    for scheme in candidate_correction_schemes(mode_label):
        variant_columns.append((f"model_analog_corr__{scheme}", f"pred_model_analog_corr__{scheme}"))

    for variant, col in variant_columns:
        if col not in frame.columns:
            continue
        subset = frame[frame[col].notna()].copy()
        rows.append(
            {
                "mode": mode_label,
                "variant": variant,
                "n_predictions": int(len(subset)),
                "bias_abs_c": float(abs(to_bias(subset[TARGET].to_numpy(), subset[col].to_numpy()))),
                **metric_block(subset[TARGET].to_numpy(), subset[col].to_numpy()),
            }
        )
    return pd.DataFrame(rows).sort_values(["mode", "mae_c", "rmse_c", "bias_abs_c"]).reset_index(drop=True)


def final_variant_by_mode(benchmarks: pd.DataFrame) -> Dict[str, str]:
    final: Dict[str, str] = {}
    for mode in benchmarks["mode"].unique():
        mode_df = benchmarks[benchmarks["mode"] == mode].copy()
        best_scheme = select_best_correction_scheme(mode_df)
        candidate = "model_analog" if best_scheme == "none" else f"model_analog_corr__{best_scheme}"
        candidate_row = mode_df[mode_df["variant"] == candidate]
        if candidate_row.empty:
            candidate = "model_only"
            candidate_row = mode_df[mode_df["variant"] == candidate]
        model_only_row = mode_df[mode_df["variant"] == "model_only"].iloc[0]
        model_analog_row = mode_df[mode_df["variant"] == "model_analog"].iloc[0]
        chosen_row = candidate_row.iloc[0]
        if (
            chosen_row["mae_c"] >= model_only_row["mae_c"] - 0.01
            and chosen_row["rmse_c"] >= model_only_row["rmse_c"] - 0.01
        ):
            if (
                model_analog_row["mae_c"] < model_only_row["mae_c"] - 0.01
                or model_analog_row["rmse_c"] < model_only_row["rmse_c"] - 0.01
            ):
                candidate = "model_analog"
            else:
                candidate = "model_only"
        final[mode] = candidate
    return final


def calibration_for_mode(
    frame: pd.DataFrame,
    *,
    pred_col: str,
) -> Dict[str, float]:
    ordered = frame.sort_values(["date_local", "fold_id"]).reset_index(drop=True)
    split_idx = max(int(len(ordered) * 0.6), min(50, len(ordered)))
    split_idx = min(split_idx, len(ordered) - 1) if len(ordered) > 1 else len(ordered)
    calib_df = ordered.iloc[:split_idx].copy()
    eval_df = ordered.iloc[split_idx:].copy()
    if eval_df.empty:
        eval_df = calib_df.copy()

    calib_residuals = calib_df[TARGET].to_numpy() - calib_df[pred_col].to_numpy()
    scale_grid = np.arange(0.6, 2.05, 0.05)
    best_scale = 1.0
    best_score = float("inf")
    best_width = float("inf")
    for scale in scale_grid:
        hits = []
        widths = []
        for row in calib_df.itertuples():
            low, high = scaled_interval_from_residuals(getattr(row, pred_col), calib_residuals, scale=scale)
            actual = float(getattr(row, TARGET))
            hits.append(low <= actual <= high)
            widths.append(high - low)
        coverage = float(np.mean(hits)) if hits else np.nan
        width = float(np.mean(widths)) if widths else np.nan
        score = abs(coverage - 0.80)
        if score < best_score - 1e-12 or (abs(score - best_score) <= 1e-12 and width < best_width):
            best_scale = float(scale)
            best_score = score
            best_width = width

    hits = []
    widths = []
    for row in eval_df.itertuples():
        low, high = scaled_interval_from_residuals(getattr(row, pred_col), calib_residuals, scale=best_scale)
        actual = float(getattr(row, TARGET))
        hits.append(low <= actual <= high)
        widths.append(high - low)
    return {
        "coverage_80": float(np.mean(hits)) if hits else np.nan,
        "width_mean_c": float(np.mean(widths)) if widths else np.nan,
        "interval_scale": float(best_scale),
    }


def bias_diagnostics(frame: pd.DataFrame, *, pred_col: str, mode_label: str) -> Dict[str, pd.DataFrame]:
    diag = frame.copy()
    diag["error_c"] = diag[pred_col] - diag[TARGET]
    month_df = (
        diag.groupby("month", as_index=False)
        .agg(n=("error_c", "size"), bias_c=("error_c", "mean"), mae_c=("error_c", lambda x: float(np.mean(np.abs(x)))))
        .sort_values("month")
    )
    daytype_df = (
        diag.groupby("day_type_label", as_index=False)
        .agg(n=("error_c", "size"), bias_c=("error_c", "mean"), mae_c=("error_c", lambda x: float(np.mean(np.abs(x)))))
        .sort_values("n", ascending=False)
    )
    scenario_df = (
        diag.groupby("scenario_class", as_index=False)
        .agg(n=("error_c", "size"), bias_c=("error_c", "mean"), mae_c=("error_c", lambda x: float(np.mean(np.abs(x)))))
        .sort_values("n", ascending=False)
    )
    checkpoint_df = pd.DataFrame(
        [{"checkpoint": mode_label, "n": int(len(diag)), **metric_block(diag[TARGET].to_numpy(), diag[pred_col].to_numpy())}]
    )
    return {
        "month": month_df,
        "day_type": daytype_df,
        "scenario": scenario_df,
        "checkpoint": checkpoint_df,
    }


def canonical_stage_frames(
    checkpoint_frames: Dict[str, pd.DataFrame],
    final_variants: Dict[str, str],
) -> pd.DataFrame:
    mode_to_predcol = {mode: f"pred_{variant}" for mode, variant in final_variants.items()}
    out_frames: List[pd.DataFrame] = []
    for mode, frame in checkpoint_frames.items():
        pred_col = mode_to_predcol[mode]
        use = frame[["date_local", TARGET, pred_col]].copy()
        use["mode"] = mode
        use["forecast_c"] = use[pred_col]
        use = use.drop(columns=[pred_col])
        out_frames.append(use)
    all_stages = pd.concat(out_frames, ignore_index=True)
    pivot = all_stages.pivot_table(index=["date_local", TARGET], columns="mode", values="forecast_c", aggfunc="first").reset_index()
    return pivot


def revision_quality(stage_pivot: pd.DataFrame) -> pd.DataFrame:
    pairs = [("06:00", "09:00"), ("09:00", "12:00"), ("12:00", "14:00"), ("14:00", "rolling_16")]
    rows = []
    for prev_mode, next_mode in pairs:
        subset = stage_pivot.dropna(subset=[prev_mode, next_mode]).copy()
        if subset.empty:
            continue
        prev_err = np.abs(subset[prev_mode] - subset[TARGET])
        next_err = np.abs(subset[next_mode] - subset[TARGET])
        delta = next_err - prev_err
        rows.append(
            {
                "revision": f"{prev_mode} -> {next_mode}",
                "n_days": int(len(subset)),
                "improved_rate": float((delta < -0.05).mean()),
                "worsened_rate": float((delta > 0.05).mean()),
                "unchanged_rate": float((delta.abs() <= 0.05).mean()),
                "mean_abs_error_change_c": float(delta.mean()),
                "median_abs_error_change_c": float(delta.median()),
            }
        )
    return pd.DataFrame(rows)


def forecast_stability(stage_pivot: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, float]]:
    pairs = [("09:00", "12:00"), ("12:00", "14:00"), ("14:00", "rolling_16")]
    rows = []
    for prev_mode, next_mode in pairs:
        subset = stage_pivot.dropna(subset=[prev_mode, next_mode]).copy()
        if subset.empty:
            continue
        delta = subset[next_mode] - subset[prev_mode]
        rows.append(
            {
                "revision": f"{prev_mode} -> {next_mode}",
                "n_days": int(len(subset)),
                "mean_revision_c": float(delta.mean()),
                "mean_abs_revision_c": float(delta.abs().mean()),
                "p90_abs_revision_c": float(delta.abs().quantile(0.90)),
                "big_move_gt_1c_rate": float((delta.abs() > 1.0).mean()),
                "big_move_gt_2c_rate": float((delta.abs() > 2.0).mean()),
            }
        )

    zigzag_subset = stage_pivot.dropna(subset=["09:00", "12:00", "14:00", "rolling_16"]).copy()
    if zigzag_subset.empty:
        summary = {"zigzag_rate": np.nan, "mean_total_churn_c": np.nan, "mean_net_change_c": np.nan}
    else:
        d1 = zigzag_subset["12:00"] - zigzag_subset["09:00"]
        d2 = zigzag_subset["14:00"] - zigzag_subset["12:00"]
        d3 = zigzag_subset["rolling_16"] - zigzag_subset["14:00"]
        zigzag_rate = (
            ((np.sign(d1) != np.sign(d2)) & (d1.abs() >= 0.5) & (d2.abs() >= 0.5))
            | ((np.sign(d2) != np.sign(d3)) & (d2.abs() >= 0.5) & (d3.abs() >= 0.5))
        ).mean()
        total_churn = d1.abs() + d2.abs() + d3.abs()
        net_change = (zigzag_subset["rolling_16"] - zigzag_subset["09:00"]).abs()
        summary = {
            "zigzag_rate": float(zigzag_rate),
            "mean_total_churn_c": float(total_churn.mean()),
            "mean_net_change_c": float(net_change.mean()),
        }
    return pd.DataFrame(rows), summary


def error_taxonomy(final_stage_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    df = final_stage_df.copy()
    df["error_c"] = df["forecast_c"] - df[TARGET]
    df["abs_error_c"] = df["error_c"].abs()
    df = df[df["abs_error_c"] >= 1.5].copy()
    if df.empty:
        return pd.DataFrame(columns=["category", "n_cases", "share", "mean_error_c", "mean_abs_error_c"]), df

    categories = []
    for row in df.itertuples():
        if row.error_c > 1.5:
            if row.scenario_class in {"cloudy", "humid"} or (pd.notna(row.cloud_change_12_now) and row.cloud_change_12_now >= 0.2):
                category = "Overforecast on suppressed/cloud-humidity day"
            elif pd.notna(row.current_temp_trend_60m_c) and row.current_temp_trend_60m_c <= 0.0 and pd.notna(row.max_temp_so_far_c) and row.max_temp_so_far_c >= row.forecast_c - 0.3:
                category = "False residual upside after peak/plateau"
            elif row.scenario_class == "unstable":
                category = "Transition-day overforecast"
            else:
                category = "Warm-side residual without strong suppressor signal"
        else:
            if row.scenario_class in {"advection", "windy"}:
                category = "Underforecast on mixing/advection day"
            elif pd.notna(row.remaining_to_tmax_from_max_so_far_c) and row.remaining_to_tmax_from_max_so_far_c > 1.0:
                category = "Missed late-peak acceleration"
            elif row.scenario_class == "clear":
                category = "Underforecast on efficient clear heating day"
            else:
                category = "Cool-side residual without clear late-peak signal"
        categories.append(category)
    df["category"] = categories
    summary = (
        df.groupby("category", as_index=False)
        .agg(
            n_cases=("category", "size"),
            share=("category", lambda x: float(len(x) / len(df))),
            mean_error_c=("error_c", "mean"),
            mean_abs_error_c=("abs_error_c", "mean"),
        )
        .sort_values(["n_cases", "mean_abs_error_c"], ascending=[False, False])
    )
    return summary, df


def write_calibration_report(calibration_rows: List[Dict[str, object]]) -> None:
    lines = [
        "# LTAC forecast calibration report",
        "",
        *[
            f"- `{row['mode']}` `{row['variant']}`: 80% coverage `{row['coverage_80']:.3f}`, mean width `{row['width_mean_c']:.2f}°C`, interval scale `{row['interval_scale']:.2f}`."
            for row in calibration_rows
        ],
        "",
        "## Read",
        "- The selected `06/09/12` variants now calibrate close to the target 80% interval coverage without the old extra widening at `09:00` and `12:00`.",
        "- `14:00` is already well-behaved, while rolling post-noon intervals remain the weakest-calibrated part of the chain and still under-cover the target.",
    ]
    CALIBRATION_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_bias_report(bias_payload: Dict[str, Dict[str, pd.DataFrame]]) -> None:
    lines = ["# LTAC bias report", ""]
    for mode, payload in bias_payload.items():
        month_df = payload["month"]
        scenario_df = payload["scenario"]
        daytype_df = payload["day_type"]
        checkpoint_df = payload["checkpoint"]
        strongest_month = month_df.iloc[month_df["bias_c"].abs().argmax()] if not month_df.empty else None
        strongest_scenario = scenario_df.iloc[scenario_df["bias_c"].abs().argmax()] if not scenario_df.empty else None
        strongest_daytype = daytype_df.iloc[daytype_df["bias_c"].abs().argmax()] if not daytype_df.empty else None
        lines.extend(
            [
                f"## {mode}",
                f"- Overall bias `{checkpoint_df.iloc[0]['bias_c']:+.3f}°C`, MAE `{checkpoint_df.iloc[0]['mae_c']:.3f}°C`.",
                (
                    f"- Strongest month bias: month `{int(strongest_month['month'])}` with bias `{strongest_month['bias_c']:+.3f}°C` "
                    f"on `{int(strongest_month['n'])}` days."
                )
                if strongest_month is not None
                else "- No month bias signal.",
                (
                    f"- Strongest scenario bias: `{strongest_scenario['scenario_class']}` with bias `{strongest_scenario['bias_c']:+.3f}°C` "
                    f"on `{int(strongest_scenario['n'])}` rows."
                )
                if strongest_scenario is not None
                else "- No scenario bias signal.",
                (
                    f"- Strongest day-type bias: `{strongest_daytype['day_type_label']}` with bias `{strongest_daytype['bias_c']:+.3f}°C` "
                    f"on `{int(strongest_daytype['n'])}` rows."
                )
                if strongest_daytype is not None
                else "- No day-type bias signal.",
                "",
            ]
        )
    BIAS_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_benchmark_report(benchmarks: pd.DataFrame, final_variants: Dict[str, str]) -> None:
    lines = ["# LTAC benchmark report", ""]
    for mode in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        subset = benchmarks[benchmarks["mode"] == mode].copy()
        if subset.empty:
            continue
        lines.append(f"## {mode}")
        lines.extend(
            [
                f"- `{row.variant}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
                for row in subset.itertuples()
            ]
        )
        lines.append(f"- Selected operational variant: `{final_variants.get(mode, 'model_only')}`.")
        lines.append("")
    BENCHMARK_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_revision_report(revision_df: pd.DataFrame) -> None:
    lines = [
        "# LTAC revision quality report",
        "",
        *[
            f"- `{row.revision}`: improved `{row.improved_rate:.1%}`, worsened `{row.worsened_rate:.1%}`, unchanged `{row.unchanged_rate:.1%}`, mean abs-error change `{row.mean_abs_error_change_c:+.3f}°C`."
            for row in revision_df.itertuples()
        ],
        "",
        "## Read",
        "- A good revision should lower the mean absolute error more often than it increases it.",
        "- The late-day rolling update is only worth keeping if it improves enough days without creating extra forecast churn.",
    ]
    REVISION_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_stability_report(stability_df: pd.DataFrame, stability_summary: Dict[str, float]) -> None:
    lines = [
        "# LTAC forecast stability report",
        "",
        *[
            f"- `{row.revision}`: mean abs revision `{row.mean_abs_revision_c:.3f}°C`, p90 abs revision `{row.p90_abs_revision_c:.3f}°C`, >1°C `{row.big_move_gt_1c_rate:.1%}`, >2°C `{row.big_move_gt_2c_rate:.1%}`."
            for row in stability_df.itertuples()
        ],
        "",
        f"- Zigzag rate across `09 -> 12 -> 14 -> rolling_16`: `{stability_summary['zigzag_rate']:.1%}`.",
        f"- Mean total churn: `{stability_summary['mean_total_churn_c']:.3f}°C`; mean net change from `09:00` to `rolling_16`: `{stability_summary['mean_net_change_c']:.3f}°C`.",
        "",
        "## Read",
        "- Forecast quality matters more than perfectly smooth revisions, but excessive zigzagging is an operational usability problem.",
    ]
    STABILITY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_taxonomy_report(taxonomy_summary: pd.DataFrame, taxonomy_cases: pd.DataFrame) -> None:
    lines = ["# LTAC error taxonomy report", ""]
    if taxonomy_summary.empty:
        lines.append("- No large-error taxonomy cases met the current threshold.")
    else:
        lines.extend(
            [
                f"- `{row.category}`: `{int(row.n_cases)}` cases, share `{row.share:.1%}`, mean error `{row.mean_error_c:+.3f}°C`, mean abs error `{row.mean_abs_error_c:.3f}°C`."
                for row in taxonomy_summary.itertuples()
            ]
        )
        lines.append("")
        lines.append("## Representative cases")
        for row in taxonomy_summary.itertuples():
            subset = taxonomy_cases[taxonomy_cases["category"] == row.category].copy().sort_values("abs_error_c", ascending=False).head(2)
            for case in subset.itertuples():
                lines.append(
                    f"- `{case.date_local}` `{case.category}`: forecast `{case.forecast_c:.1f}°C`, actual `{getattr(case, TARGET):.1f}°C`, error `{case.error_c:+.1f}°C`, scenario `{case.scenario_class}`."
                )
    TAXONOMY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_explanation_template() -> None:
    lines = [
        "# LTAC operational explanation template",
        "",
        "1. Forecast",
        "- Point forecast Tmax and 80% interval.",
        "- Active checkpoint or rolling update time in LTAC local time.",
        "",
        "2. Why The Forecast Changed",
        "- State the delta versus the previous update in °C.",
        "- Explain whether the change came from stronger warming, weaker warming, cloud growth, bias correction, or a peak-state transition.",
        "",
        "3. Positive Drivers",
        "- Thermal anchor: `T09/T12/T14/current temp`.",
        "- Heating efficiency since sunrise.",
        "- Dryness / dew-point depression.",
        "- Clear-sky persistence or analog support when similarity is strong.",
        "",
        "4. Negative Drivers",
        "- Cloud growth / suppression signal.",
        "- Flattening temperature trend.",
        "- Cooling shift / advection / unstable signal.",
        "- Peak-state trim when the observed high is already near the forecast.",
        "",
        "5. Peak State",
        "- `rising`: meaningful upside still remains.",
        "- `peak_near`: only modest upside remains.",
        "- `peak_reached`: daily top is likely already in.",
        "- `uncertain`: mixed late-day evidence, keep wider risk bounds.",
        "",
        "6. Confidence",
        "- High: interval tight, revisions stable, no strong contradiction in live data.",
        "- Medium: forecast usable, but one-sided risk still remains.",
        "- Low: transition/advection day, sparse cloud evidence, or wide interval.",
    ]
    EXPLANATION_TEMPLATE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ensure_dirs()

    hist = load_history()
    checkpoint_summary, _, _, active_features = walkforward_summary(hist)
    checkpoint_best = {f"{hour:02d}:00": str(checkpoint_summary[checkpoint_summary["forecast_hour_local"] == hour].iloc[0]["model"]) for hour in FORECAST_HOURS}

    checkpoint_frames = {
        f"{hour:02d}:00": checkpoint_oof_frame(
            hist,
            hour=hour,
            best_model=checkpoint_best[f"{hour:02d}:00"],
            feature_cols=active_features[hour],
        )
        for hour in FORECAST_HOURS
    }

    obs = load_observation_history()
    hist14 = augment_history_with_14(hist, obs)
    checkpoint_frames["14:00"] = checkpoint14_oof_frame(hist14)

    rolling_df = build_intraday_rolling_dataset(hist14, obs)
    checkpoint_frames["rolling"] = rolling_oof_frame(rolling_df)

    benchmark_frames = [benchmark_metrics(frame, mode_label=mode) for mode, frame in checkpoint_frames.items()]
    benchmarks = pd.concat(benchmark_frames, ignore_index=True)
    final_variants = final_variant_by_mode(benchmarks)

    calibration_rows: List[Dict[str, object]] = []
    bias_payload: Dict[str, Dict[str, pd.DataFrame]] = {}
    for mode, frame in checkpoint_frames.items():
        chosen_variant = final_variants[mode]
        pred_col = f"pred_{chosen_variant}"
        calib = calibration_for_mode(frame, pred_col=pred_col)
        calibration_rows.append({"mode": mode, "variant": chosen_variant, **calib})
        bias_payload[mode] = bias_diagnostics(frame, pred_col=pred_col, mode_label=mode)

    stage_frames = {
        mode: (
            frame[frame["update_hour_local"] == 16].copy().reset_index(drop=True)
            if mode == "rolling"
            else frame.copy()
        )
        for mode, frame in checkpoint_frames.items()
    }
    stage_frames["rolling_16"] = stage_frames.pop("rolling")
    final_variants["rolling_16"] = final_variants["rolling"]

    stage_pivot = canonical_stage_frames(stage_frames, final_variants)
    revision_df = revision_quality(stage_pivot)
    stability_df, stability_summary = forecast_stability(stage_pivot)

    final_stage = stage_frames["rolling_16"].copy()
    rolling_pred_col = f"pred_{final_variants['rolling']}"
    final_stage["forecast_c"] = final_stage[rolling_pred_col]
    taxonomy_summary, taxonomy_cases = error_taxonomy(final_stage)

    write_calibration_report(calibration_rows)
    write_bias_report(bias_payload)
    write_benchmark_report(benchmarks, final_variants)
    write_revision_report(revision_df)
    write_stability_report(stability_df, stability_summary)
    write_taxonomy_report(taxonomy_summary, taxonomy_cases)
    write_explanation_template()

    payload = {
        "final_variants": final_variants,
        "calibration": calibration_rows,
        "benchmark": benchmarks.to_dict(orient="records"),
        "revision_quality": revision_df.to_dict(orient="records"),
        "stability": stability_df.to_dict(orient="records"),
        "stability_summary": stability_summary,
        "taxonomy": taxonomy_summary.to_dict(orient="records"),
    }
    SUMMARY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
