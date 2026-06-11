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
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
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
    predicted_peak_stage,
)
from scripts.ltac_signal_enrichment_helpers import (
    add_checkpoint_enrichment_features,
    add_rolling_enrichment_features,
    append_analog_features,
    apply_analog_blend,
    checkpoint_group_definitions,
    current_anchor_predict,
    evaluate_stage_interactions,
    fit_predict_ridge,
    hour_anchor_predict,
    interval_summary,
    metric_block,
    rolling_group_definitions,
    scenario_frame,
)
from scripts.ltac_today_nowcast import (
    TARGET,
    feature_sets,
    load_history,
)
from scripts.ltac_signal_enrichment_reports import (
    keep_drop_table,
    subgroup_before_after,
    write_markdown,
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
        candidates_report=CANDIDATES_REPORT,
        interaction_report=INTERACTION_REPORT,
        ablation_report=ABLATION_REPORT,
        before_after_report=BEFORE_AFTER_REPORT,
        keep_drop_report=KEEP_DROP_REPORT,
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
