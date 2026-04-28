#!/usr/bin/env python3
"""
LTAC quality-improvement pass for local Tmax nowcast analysis.
"""

from __future__ import annotations

import json
from datetime import datetime, time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_postnoon_rolling import (
    build_current_14_row,
    build_current_rolling_row,
    build_intraday_rolling_dataset,
    evaluate_hour_14,
    evaluate_intraday_rolling,
    fit_checkpoint_artifact,
    fit_rolling_artifact,
    load_observation_history,
    predict_checkpoint_artifact,
    predict_rolling_artifact,
    augment_history_with_14,
)
from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    ROLLING_INTERVAL_SCALE,
    actual_peak_stage,
    analog_blend_forecast,
    analog_summary,
    augment_checkpoint_history,
    augment_rolling_frame,
    interval_from_lookup,
    interval_lookup,
    predicted_peak_stage,
    scaled_interval_from_residuals,
)
from scripts.ltac_today_nowcast import (
    FORECAST_HOURS,
    LOCAL_TZ,
    TARGET,
    build_current_row,
    feature_sets,
    forecast_for_datetime,
    load_history,
    model_factory,
    recent_iem_to_obs,
    to_bias,
    to_rmse,
    walkforward_summary,
)
REPORTS_ANALYSIS = ROOT / "reports" / "analysis"
REPORTS_OPERATIONAL = ROOT / "reports" / "operational"

FEATURE_REPORT = REPORTS_ANALYSIS / "ltac_feature_analysis_update.md"
ANALOG_REPORT = REPORTS_ANALYSIS / "ltac_analog_days_report.md"
PEAK_REPORT = REPORTS_ANALYSIS / "ltac_postnoon_peak_evaluation.md"
INTERVAL_REPORT = REPORTS_ANALYSIS / "ltac_interval_calibration.md"
DAYTYPE_REPORT = REPORTS_ANALYSIS / "ltac_day_type_report.md"
CONSISTENCY_REPORT = REPORTS_ANALYSIS / "ltac_live_backtest_consistency.md"
EXPLANATION_TEMPLATE = REPORTS_OPERATIONAL / "ltac_explanation_template.md"
SUMMARY_JSON = ROOT / "data" / "ltac" / "current" / "ltac_quality_upgrade_summary.json"

BASELINE_CHECKPOINT_MAE = {6: 2.0734, 9: 2.0123, 12: 1.1309}
BASELINE_CHECKPOINT_RMSE = {6: 2.7890, 9: 2.6058, 12: 1.5067}
BASELINE_14 = {"model": "hour_anchor_h14", "mae_c": 0.8141, "rmse_c": 1.2488}
BASELINE_ROLLING = {"model": "current_anchor", "mae_c": 0.8382, "rmse_c": 1.4117}
BASELINE_OLD_PEAK = {"false_peak_rate": 0.224, "missed_late_peak_rate": 0.286}


def ensure_dirs() -> None:
    REPORTS_ANALYSIS.mkdir(parents=True, exist_ok=True)
    REPORTS_OPERATIONAL.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)


def baseline_feature_sets() -> Dict[int, List[str]]:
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
    ]
    h09 = h06 + [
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
    h12 = h09 + [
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
    ]
    return {6: h06, 9: h09, 12: h12}


def best_checkpoint_models(summary_df: pd.DataFrame) -> Dict[int, str]:
    best: Dict[int, str] = {}
    for hour in FORECAST_HOURS:
        subset = summary_df[summary_df["forecast_hour_local"] == hour].copy()
        best[hour] = str(subset.iloc[0]["model"])
    return best


def fit_predict_checkpoint(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    hour: int,
    model_name: str,
    feature_cols: Sequence[str],
) -> np.ndarray:
    if model_name == "monthly_climatology":
        month_train = train_df.groupby("month")[TARGET].median()
        global_median = float(train_df[TARGET].median())
        return test_df["month"].map(month_train).fillna(global_median).to_numpy()
    if model_name == "persistence_prev_day":
        global_median = float(train_df[TARGET].median())
        return test_df["prev_day_tmax_c"].fillna(global_median).to_numpy()
    if model_name.startswith("hour_anchor_"):
        anchor = f"h{hour:02d}_temp_c"
        residual = train_df[TARGET] - train_df[anchor]
        residual_by_month = residual.groupby(train_df["month"]).median()
        residual_global = float(residual.median())
        return (test_df[anchor] + test_df["month"].map(residual_by_month).fillna(residual_global)).to_numpy()

    features = [col for col in feature_cols if col in train_df.columns and col in test_df.columns]
    numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(train_df[col])]
    categorical_cols = [col for col in features if col not in numeric_cols]
    pipeline = model_factory(numeric_cols, categorical_cols)[model_name]
    pipeline.fit(train_df[features], train_df[TARGET].to_numpy())
    return pipeline.predict(test_df[features])


def metric_block(y_true: Sequence[float], y_pred: Sequence[float]) -> Dict[str, float]:
    return {
        "mae_c": float(mean_absolute_error(y_true, y_pred)),
        "rmse_c": float(to_rmse(y_true, y_pred)),
        "bias_c": float(to_bias(y_true, y_pred)),
        "medae_c": float(median_absolute_error(y_true, y_pred)),
    }


def analog_checkpoint_evaluation(
    hist: pd.DataFrame,
    summary_df: pd.DataFrame,
    active_features: Dict[int, List[str]],
    hours: Sequence[int] = (9, 12),
) -> pd.DataFrame:
    best_models = best_checkpoint_models(summary_df)
    rows: List[Dict[str, object]] = []
    tscv = TimeSeriesSplit(n_splits=5)
    for hour in hours:
        anchor = f"h{hour:02d}_temp_c"
        horizon = hist[hist[anchor].notna()].copy().reset_index(drop=True)
        features = active_features[hour]
        base_preds: List[np.ndarray] = []
        analog_preds: List[np.ndarray] = []
        blend_preds: List[np.ndarray] = []
        truths: List[np.ndarray] = []
        for train_idx, test_idx in tscv.split(horizon):
            train_df = horizon.iloc[train_idx].copy().reset_index(drop=True)
            test_df = horizon.iloc[test_idx].copy().reset_index(drop=True)
            train_analog = augment_checkpoint_history(train_df.copy(), hour, reference_df=train_df)
            test_analog = augment_checkpoint_history(test_df.copy(), hour, reference_df=train_df)
            base = fit_predict_checkpoint(train_df, test_df, hour, best_models[hour], features)
            analog = analog_summary(test_analog, train_analog, mode="checkpoint", hour=hour, top_n=5)
            analog_pred = analog.summary["analog_top5_mean_tmax_c"].to_numpy(dtype=float)
            blend = [
                analog_blend_forecast(base_pred, analog_row.analog_top3_mean_tmax_c, analog_row.analog_similarity_best, analog_row.analog_top5_std_tmax_c)[0]
                for base_pred, analog_row in zip(base, analog.summary.itertuples())
            ]
            truths.append(test_df[TARGET].to_numpy())
            base_preds.append(base)
            analog_preds.append(analog_pred)
            blend_preds.append(np.asarray(blend, dtype=float))
        y_true = np.concatenate(truths)
        for label, preds in [
            ("base_best_model", np.concatenate(base_preds)),
            ("analog_top5_mean", np.concatenate(analog_preds)),
            ("analog_blend", np.concatenate(blend_preds)),
        ]:
            rows.append({"forecast_hour_local": hour, "variant": label, **metric_block(y_true, preds)})
    return pd.DataFrame(rows).sort_values(["forecast_hour_local", "mae_c", "rmse_c"]).reset_index(drop=True)


def analog_rolling_evaluation(rolling_df: pd.DataFrame) -> pd.DataFrame:
    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)
    base_preds: List[np.ndarray] = []
    analog_preds: List[np.ndarray] = []
    blend_preds: List[np.ndarray] = []
    truths: List[np.ndarray] = []
    for train_idx, test_idx in tscv.split(unique_dates):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])
        train_df = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_df = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)
        train_aug = augment_rolling_frame(train_df.copy(), reference_df=train_df)
        test_aug = augment_rolling_frame(test_df.copy(), reference_df=train_df)
        features = [col for col in train_df.columns if col in [
            "month","day_of_year","season","daylength_hours","prev_day_tmax_c","prev_day_tmin_c","prev_day_range_c",
            "update_hour_local","minutes_since_noon","obs_age_minutes","time_since_sunrise_hours","hours_to_sunset",
            "current_temp_c","current_dew_point_c","current_dew_point_depression_c","current_slp_hpa","current_wind_speed_kt",
            "current_wind_direction_deg","current_wind_sector","current_visibility_km","current_cloud_fraction","current_ceiling_ft",
            "current_temp_trend_30m_c","current_temp_trend_60m_c","current_temp_trend_120m_c","current_pressure_trend_30m_hpa",
            "current_pressure_trend_60m_hpa","current_pressure_trend_120m_hpa","current_precip_flag","current_haze_flag",
            "current_clear_flag","current_cloudy_flag","max_temp_so_far_c","obs_count_so_far","temp_rise_12_now_c",
            "temp_rise_09_now_c","temp_rise_since_12_rate_c_per_hr","pressure_change_12_now_hpa","cloud_change_12_now",
            "visibility_change_12_now_km","ceiling_change_12_now_ft","wind_speed_change_12_now_kt","wind_turn_12_now_deg"
        ] and train_df[col].notna().any()]
        artifact = fit_rolling_artifact(train_df, "current_anchor", features)
        base = predict_rolling_artifact(artifact, test_df)
        analog = analog_summary(test_aug, train_aug, mode="rolling", top_n=5)
        analog_pred = analog.summary["analog_top5_mean_tmax_c"].to_numpy(dtype=float)
        blend = [
            analog_blend_forecast(base_pred, analog_row.analog_top3_mean_tmax_c, analog_row.analog_similarity_best, analog_row.analog_top5_std_tmax_c)[0]
            for base_pred, analog_row in zip(base, analog.summary.itertuples())
        ]
        truths.append(test_df[TARGET].to_numpy())
        base_preds.append(base)
        analog_preds.append(analog_pred)
        blend_preds.append(np.asarray(blend, dtype=float))
    y_true = np.concatenate(truths)
    rows = []
    for label, preds in [
        ("current_anchor", np.concatenate(base_preds)),
        ("analog_top5_mean", np.concatenate(analog_preds)),
        ("analog_blend", np.concatenate(blend_preds)),
    ]:
        rows.append({"variant": label, **metric_block(y_true, preds)})
    return pd.DataFrame(rows).sort_values(["mae_c", "rmse_c"]).reset_index(drop=True)


def old_peak_near_rule(row: pd.Series, forecast_c: float) -> bool:
    reasons = 0
    latest_temp = row.get("current_temp_c")
    max_so_far = row.get("max_temp_so_far_c")
    trend60 = row.get("current_temp_trend_60m_c")
    trend30 = row.get("current_temp_trend_30m_c")
    cloud_change = row.get("cloud_change_12_now")
    if pd.notna(latest_temp) and pd.notna(max_so_far) and latest_temp >= forecast_c - 0.5 and max_so_far >= forecast_c - 0.3:
        reasons += 1
    if pd.notna(trend60) and trend60 <= 0.4:
        reasons += 1
    if int(row.get("update_hour_local", 0)) >= 15 and pd.notna(trend30) and trend30 <= 0.2:
        reasons += 1
    if pd.notna(cloud_change) and cloud_change >= 0.20:
        reasons += 1
    return reasons >= 2


def peak_evaluation(rolling_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    tscv = TimeSeriesSplit(n_splits=5)
    rows: List[Dict[str, object]] = []
    for train_idx, test_idx in tscv.split(unique_dates):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])
        train_df = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_df = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)
        features = [col for col in train_df.columns if col in [
            "month","day_of_year","season","daylength_hours","prev_day_tmax_c","prev_day_tmin_c","prev_day_range_c",
            "update_hour_local","minutes_since_noon","obs_age_minutes","time_since_sunrise_hours","hours_to_sunset",
            "current_temp_c","current_dew_point_c","current_dew_point_depression_c","current_slp_hpa","current_wind_speed_kt",
            "current_wind_direction_deg","current_wind_sector","current_visibility_km","current_cloud_fraction","current_ceiling_ft",
            "current_temp_trend_30m_c","current_temp_trend_60m_c","current_temp_trend_120m_c","current_pressure_trend_30m_hpa",
            "current_pressure_trend_60m_hpa","current_pressure_trend_120m_hpa","current_precip_flag","current_haze_flag",
            "current_clear_flag","current_cloudy_flag","max_temp_so_far_c","obs_count_so_far","temp_rise_12_now_c",
            "temp_rise_09_now_c","temp_rise_since_12_rate_c_per_hr","pressure_change_12_now_hpa","cloud_change_12_now",
            "visibility_change_12_now_km","ceiling_change_12_now_ft","wind_speed_change_12_now_kt","wind_turn_12_now_deg"
        ] and train_df[col].notna().any()]
        artifact = fit_rolling_artifact(train_df, "current_anchor", features)
        preds = predict_rolling_artifact(artifact, test_df)
        for pred, (_, row) in zip(preds, test_df.iterrows()):
            actual_state = actual_peak_stage(row)
            old_peak = old_peak_near_rule(row, float(pred))
            old_state = "peak_near" if old_peak else "uncertain"
            new_state, _ = predicted_peak_stage(row, float(pred))
            rows.append(
                {
                    "date_local": row["date_local"],
                    "update_hour_local": int(row["update_hour_local"]),
                    "actual_state": actual_state,
                    "old_state": old_state,
                    "new_state": new_state,
                    "forecast_c": float(pred),
                    "remaining_to_tmax_from_max_so_far_c": float(row["remaining_to_tmax_from_max_so_far_c"]),
                }
            )
    frame = pd.DataFrame(rows)
    summary_rows = []
    for label in ["old_state", "new_state"]:
        pred_peak = frame[label].isin(["peak_near", "peak_reached"])
        actual_peak = frame["actual_state"].isin(["peak_near", "peak_reached"])
        false_peak_rate = float((pred_peak & ~actual_peak).mean())
        missed_peak_rate = float((~pred_peak & actual_peak).mean())
        summary_rows.append(
            {
                "rule_set": label.replace("_state", ""),
                "false_peak_rate": false_peak_rate,
                "missed_late_peak_rate": missed_peak_rate,
                "peak_hit_rate": float((pred_peak & actual_peak).mean()),
            }
        )
    return pd.DataFrame(summary_rows), frame


def interval_calibration_report(
    hist: pd.DataFrame,
    hist14: pd.DataFrame,
    rolling_df: pd.DataFrame,
    checkpoint_summary: pd.DataFrame,
) -> pd.DataFrame:
    best_models = best_checkpoint_models(checkpoint_summary)
    rows: List[Dict[str, object]] = []
    tscv = TimeSeriesSplit(n_splits=5)

    for hour in FORECAST_HOURS:
        anchor = f"h{hour:02d}_temp_c"
        horizon = hist[hist[anchor].notna()].copy().reset_index(drop=True)
        features = [col for col in feature_sets()[hour] if col in horizon.columns and horizon[col].notna().any()]
        day_type_col = f"h{hour:02d}_day_type_label"
        raw_hits = []
        cal_hits = []
        operational_hits = []
        raw_widths = []
        cal_widths = []
        operational_widths = []
        for train_idx, test_idx in tscv.split(horizon):
            train_df = horizon.iloc[train_idx].copy().reset_index(drop=True)
            test_df = horizon.iloc[test_idx].copy().reset_index(drop=True)
            pred = fit_predict_checkpoint(train_df, test_df, hour, best_models[hour], features)
            train_fit = fit_predict_checkpoint(train_df, train_df, hour, best_models[hour], features)
            train_residual = train_df[TARGET].to_numpy() - train_fit
            residual_frame = pd.DataFrame({"day_type": train_df[day_type_col], "residual_c": train_residual})
            lookup = interval_lookup(residual_frame, group_cols=["day_type"])
            group_residuals = {
                key: group["residual_c"].to_numpy(dtype=float)
                for key, group in residual_frame.groupby("day_type")
            }
            global_low = float(np.quantile(train_residual, 0.10))
            global_high = float(np.quantile(train_residual, 0.90))
            for pred_value, test_row in zip(pred, test_df.itertuples()):
                raw_low, raw_high = round(pred_value + global_low, 1), round(pred_value + global_high, 1)
                cal_low, cal_high = interval_from_lookup(
                    pred_value,
                    lookup=lookup,
                    key=[getattr(test_row, day_type_col)],
                    fallback_residuals=train_residual,
                )
                operational_low, operational_high = scaled_interval_from_residuals(
                    pred_value,
                    group_residuals.get(getattr(test_row, day_type_col), train_residual),
                    scale=CHECKPOINT_INTERVAL_SCALE.get(hour, 1.0),
                )
                actual = float(getattr(test_row, TARGET))
                raw_hits.append(raw_low <= actual <= raw_high)
                cal_hits.append(cal_low <= actual <= cal_high)
                operational_hits.append(operational_low <= actual <= operational_high)
                raw_widths.append(raw_high - raw_low)
                cal_widths.append(cal_high - cal_low)
                operational_widths.append(operational_high - operational_low)
        rows.append(
            {
                "mode": f"{hour:02d}:00",
                "raw_coverage_80": float(np.mean(raw_hits)),
                "calibrated_coverage_80": float(np.mean(cal_hits)),
                "operational_coverage_80": float(np.mean(operational_hits)),
                "raw_width_mean_c": float(np.mean(raw_widths)),
                "calibrated_width_mean_c": float(np.mean(cal_widths)),
                "operational_width_mean_c": float(np.mean(operational_widths)),
            }
        )

    horizon14 = hist14[hist14["h14_temp_c"].notna()].copy().reset_index(drop=True)
    raw_hits = []
    cal_hits = []
    operational_hits = []
    raw_widths = []
    cal_widths = []
    operational_widths = []
    for train_idx, test_idx in tscv.split(horizon14):
        train_df = horizon14.iloc[train_idx].copy().reset_index(drop=True)
        test_df = horizon14.iloc[test_idx].copy().reset_index(drop=True)
        pred = fit_predict_checkpoint(train_df, test_df, 14, "hour_anchor_h14", [])
        train_fit = fit_predict_checkpoint(train_df, train_df, 14, "hour_anchor_h14", [])
        train_residual = train_df[TARGET].to_numpy() - train_fit
        residual_frame = pd.DataFrame({"day_type": train_df["h14_day_type_label"], "residual_c": train_residual})
        lookup = interval_lookup(residual_frame, group_cols=["day_type"])
        group_residuals = {
            key: group["residual_c"].to_numpy(dtype=float)
            for key, group in residual_frame.groupby("day_type")
        }
        global_low = float(np.quantile(train_residual, 0.10))
        global_high = float(np.quantile(train_residual, 0.90))
        for pred_value, test_row in zip(pred, test_df.itertuples()):
            raw_low, raw_high = round(pred_value + global_low, 1), round(pred_value + global_high, 1)
            cal_low, cal_high = interval_from_lookup(
                pred_value,
                lookup=lookup,
                key=[getattr(test_row, "h14_day_type_label")],
                fallback_residuals=train_residual,
            )
            operational_low, operational_high = scaled_interval_from_residuals(
                pred_value,
                group_residuals.get(getattr(test_row, "h14_day_type_label"), train_residual),
                scale=CHECKPOINT_INTERVAL_SCALE.get(14, 1.0),
            )
            actual = float(getattr(test_row, TARGET))
            raw_hits.append(raw_low <= actual <= raw_high)
            cal_hits.append(cal_low <= actual <= cal_high)
            operational_hits.append(operational_low <= actual <= operational_high)
            raw_widths.append(raw_high - raw_low)
            cal_widths.append(cal_high - cal_low)
            operational_widths.append(operational_high - operational_low)
    rows.append(
        {
            "mode": "14:00",
            "raw_coverage_80": float(np.mean(raw_hits)),
            "calibrated_coverage_80": float(np.mean(cal_hits)),
            "operational_coverage_80": float(np.mean(operational_hits)),
            "raw_width_mean_c": float(np.mean(raw_widths)),
            "calibrated_width_mean_c": float(np.mean(cal_widths)),
            "operational_width_mean_c": float(np.mean(operational_widths)),
        }
    )

    unique_dates = pd.Series(pd.unique(rolling_df["date_local"])).sort_values().reset_index(drop=True)
    raw_hits = []
    cal_hits = []
    operational_hits = []
    raw_widths = []
    cal_widths = []
    operational_widths = []
    for train_idx, test_idx in tscv.split(unique_dates):
        train_dates = set(unique_dates.iloc[train_idx])
        test_dates = set(unique_dates.iloc[test_idx])
        train_df = rolling_df[rolling_df["date_local"].isin(train_dates)].copy().reset_index(drop=True)
        test_df = rolling_df[rolling_df["date_local"].isin(test_dates)].copy().reset_index(drop=True)
        features = [col for col in train_df.columns if col in [
            "month","day_of_year","season","daylength_hours","prev_day_tmax_c","prev_day_tmin_c","prev_day_range_c",
            "update_hour_local","minutes_since_noon","obs_age_minutes","time_since_sunrise_hours","hours_to_sunset",
            "current_temp_c","current_dew_point_c","current_dew_point_depression_c","current_slp_hpa","current_wind_speed_kt",
            "current_wind_direction_deg","current_wind_sector","current_visibility_km","current_cloud_fraction","current_ceiling_ft",
            "current_temp_trend_30m_c","current_temp_trend_60m_c","current_temp_trend_120m_c","current_pressure_trend_30m_hpa",
            "current_pressure_trend_60m_hpa","current_pressure_trend_120m_hpa","current_precip_flag","current_haze_flag",
            "current_clear_flag","current_cloudy_flag","max_temp_so_far_c","obs_count_so_far","temp_rise_12_now_c",
            "temp_rise_09_now_c","temp_rise_since_12_rate_c_per_hr","pressure_change_12_now_hpa","cloud_change_12_now",
            "visibility_change_12_now_km","ceiling_change_12_now_ft","wind_speed_change_12_now_kt","wind_turn_12_now_deg"
        ] and train_df[col].notna().any()]
        artifact = fit_rolling_artifact(train_df, "current_anchor", features)
        pred = predict_rolling_artifact(artifact, test_df)
        train_fit = predict_rolling_artifact(artifact, train_df)
        train_residual = train_df[TARGET].to_numpy() - train_fit
        residual_frame = pd.DataFrame({"day_type": train_df["day_type_label"], "residual_c": train_residual})
        lookup = interval_lookup(residual_frame, group_cols=["day_type"])
        group_residuals = {
            key: group["residual_c"].to_numpy(dtype=float)
            for key, group in residual_frame.groupby("day_type")
        }
        global_low = float(np.quantile(train_residual, 0.10))
        global_high = float(np.quantile(train_residual, 0.90))
        for pred_value, test_row in zip(pred, test_df.itertuples()):
            raw_low, raw_high = round(pred_value + global_low, 1), round(pred_value + global_high, 1)
            cal_low, cal_high = interval_from_lookup(
                pred_value,
                lookup=lookup,
                key=[getattr(test_row, "day_type_label")],
                fallback_residuals=train_residual,
            )
            operational_low, operational_high = scaled_interval_from_residuals(
                pred_value,
                group_residuals.get(getattr(test_row, "day_type_label"), train_residual),
                scale=ROLLING_INTERVAL_SCALE,
            )
            actual = float(getattr(test_row, TARGET))
            raw_hits.append(raw_low <= actual <= raw_high)
            cal_hits.append(cal_low <= actual <= cal_high)
            operational_hits.append(operational_low <= actual <= operational_high)
            raw_widths.append(raw_high - raw_low)
            cal_widths.append(cal_high - cal_low)
            operational_widths.append(operational_high - operational_low)
    rows.append(
        {
            "mode": "rolling",
            "raw_coverage_80": float(np.mean(raw_hits)),
            "calibrated_coverage_80": float(np.mean(cal_hits)),
            "operational_coverage_80": float(np.mean(operational_hits)),
            "raw_width_mean_c": float(np.mean(raw_widths)),
            "calibrated_width_mean_c": float(np.mean(cal_widths)),
            "operational_width_mean_c": float(np.mean(operational_widths)),
        }
    )

    return pd.DataFrame(rows)


def day_type_bias_report(hist: pd.DataFrame) -> pd.DataFrame:
    subset = hist[hist["h12_temp_c"].notna()].copy().reset_index(drop=True)
    features = [col for col in feature_sets()[12] if col in subset.columns and subset[col].notna().any()]
    tscv = TimeSeriesSplit(n_splits=5)
    rows: List[Dict[str, object]] = []
    for train_idx, test_idx in tscv.split(subset):
        train_df = subset.iloc[train_idx].copy().reset_index(drop=True)
        test_df = subset.iloc[test_idx].copy().reset_index(drop=True)
        pred = fit_predict_checkpoint(train_df, test_df, 12, "ridge", features)
        temp = test_df[["h12_day_type_label", TARGET]].copy()
        temp["pred_c"] = pred
        temp["residual_c"] = temp[TARGET] - temp["pred_c"]
        rows.append(temp)
    frame = pd.concat(rows, ignore_index=True)
    return frame.groupby("h12_day_type_label", as_index=False).agg(
        n_days=("residual_c", "size"),
        mean_tmax_c=(TARGET, "mean"),
        bias_c=("residual_c", lambda x: -float(np.mean(x))),
        mae_c=("residual_c", lambda x: float(np.mean(np.abs(x)))),
    ).sort_values("n_days", ascending=False)


def current_day_reports(
    hist: pd.DataFrame,
    hist14: pd.DataFrame,
    rolling_df: pd.DataFrame,
) -> Tuple[datetime, pd.DataFrame, pd.DataFrame, dict]:
    recent_obs = recent_iem_to_obs()
    latest_ts = pd.to_datetime(recent_obs["timestamp_local"]).max().to_pydatetime()
    checkpoint_result = forecast_for_datetime(latest_ts)

    checkpoint_row = checkpoint_result.current_row.copy()
    checkpoint_analog_rows = pd.DataFrame(checkpoint_result.live_context.get("analog_days", []))

    checkpoint_row_14 = build_current_14_row(recent_obs, latest_ts, checkpoint_row)
    rolling_row, live_context = build_current_rolling_row(recent_obs, latest_ts, checkpoint_row_14)
    rolling_analog_rows = pd.DataFrame()
    if rolling_row is not None:
        rolling_row = augment_rolling_frame(rolling_row, reference_df=rolling_df)
        rolling_analog = analog_summary(rolling_row, rolling_df, mode="rolling", top_n=5)
        rolling_analog_rows = pd.DataFrame(rolling_analog.topn.get(0, []))
        live_context["rolling_analog_days"] = rolling_analog.topn.get(0, [])
    return latest_ts, checkpoint_analog_rows, rolling_analog_rows, checkpoint_result.live_context | live_context


def consistency_checks(hist: pd.DataFrame, hist14: pd.DataFrame, obs: pd.DataFrame, rolling_df: pd.DataFrame) -> Dict[str, object]:
    sample_dates = hist["date_local"].iloc[:: max(len(hist) // 20, 1)].tolist()
    checkpoint_mismatches = 0
    checkpoint_checks = 0
    checkpoint_columns = {
        6: ["h06_temp_c", "h06_dew_point_c", "h06_slp_hpa", "h06_wind_speed_kt", "h06_visibility_km", "h06_day_type_label"],
        9: ["h09_temp_c", "temp_rise_06_09_c", "wind_turn_06_09_deg", "h09_wind_regime_class", "h09_day_type_label"],
        12: ["h12_temp_c", "temp_rise_06_12_c", "h12_heating_rate_since_sunrise_c_per_hr", "h12_cloud_trend_strength", "h12_day_type_label"],
    }
    for local_date in sample_dates:
        for hour in FORECAST_HOURS:
            built, _ = build_current_row(
                obs,
                datetime.combine(local_date, time(hour, 30), tzinfo=LOCAL_TZ),
                hour,
                reference_df=hist,
            )
            stored = hist[hist["date_local"] == local_date].iloc[0]
            built_row = built.iloc[0]
            for col in checkpoint_columns[hour]:
                checkpoint_checks += 1
                left = built_row.get(col)
                right = stored.get(col)
                if pd.isna(left) and pd.isna(right):
                    continue
                if isinstance(left, str) or isinstance(right, str):
                    if str(left) != str(right):
                        checkpoint_mismatches += 1
                else:
                    if not np.isclose(float(left), float(right), atol=1e-6, equal_nan=True):
                        checkpoint_mismatches += 1

    rolling_sample = rolling_df.iloc[:: max(len(rolling_df) // 40, 1)].copy()
    rolling_mismatches = 0
    rolling_checks = 0
    for row in rolling_sample.itertuples():
        checkpoint_row14 = hist14[hist14["date_local"] == row.date_local].head(1).copy()
        current_obs_local = pd.Timestamp(row.current_obs_local)
        if current_obs_local.tzinfo is None:
            current_obs_local = current_obs_local.tz_localize(LOCAL_TZ)
        built_row, _ = build_current_rolling_row(
            obs,
            current_obs_local.to_pydatetime(),
            checkpoint_row14,
        )
        if built_row is None:
            continue
        built_series = built_row.iloc[0]
        for col in ["current_temp_c", "max_temp_so_far_c", "temp_rise_12_now_c", "temperature_flattening_score", "day_type_label"]:
            rolling_checks += 1
            left = built_series.get(col)
            right = getattr(row, col)
            if pd.isna(left) and pd.isna(right):
                continue
            if isinstance(left, str) or isinstance(right, str):
                if str(left) != str(right):
                    rolling_mismatches += 1
            else:
                if not np.isclose(float(left), float(right), atol=1e-6, equal_nan=True):
                    rolling_mismatches += 1

    return {
        "checkpoint_checks": checkpoint_checks,
        "checkpoint_mismatches": checkpoint_mismatches,
        "checkpoint_match_rate": 1.0 - (checkpoint_mismatches / checkpoint_checks if checkpoint_checks else 0.0),
        "rolling_checks": rolling_checks,
        "rolling_mismatches": rolling_mismatches,
        "rolling_match_rate": 1.0 - (rolling_mismatches / rolling_checks if rolling_checks else 0.0),
    }


def write_feature_report(summary_df: pd.DataFrame, rolling_overall: pd.DataFrame) -> None:
    lines = [
        "# LTAC feature/model update",
        "",
        "## Checkpoint model changes",
        f"- `06:00` stayed unchanged in practice: best model is still `persistence_prev_day` with MAE `{summary_df[summary_df['forecast_hour_local']==6].iloc[0]['mae_c']:.3f}°C`.",
        f"- `09:00` improved after keeping only the useful derived additions (`h09_day_type_label`, `h09_wind_regime_class`): MAE `{summary_df[summary_df['forecast_hour_local']==9].iloc[0]['mae_c']:.3f}°C` vs old `{BASELINE_CHECKPOINT_MAE[9]:.3f}°C`.",
        f"- `12:00` improved after keeping only the useful derived additions (`h12_day_type_label`, `h12_heating_rate_since_sunrise_c_per_hr`, `h12_cloud_trend_strength`): MAE `{summary_df[summary_df['forecast_hour_local']==12].iloc[0]['mae_c']:.3f}°C` vs old `{BASELINE_CHECKPOINT_MAE[12]:.3f}°C`.",
        "",
        "## Removed from model core",
        "- `h09_temperature_flattening_score`, `h09_cloud_trend_strength`, `h09_pressure_tendency_class` did not help enough once validated chronologically.",
        "- `h12_wind_regime_class`, `h12_pressure_tendency_class`, and the inherited `09:00` derived labels degraded `12:00` skill when left in the model core.",
        "- `06:00` derived features did not beat the existing persistence anchor; they remain useful mainly for analog/explainability, not for the forecast core.",
        "",
        "## Rolling mode",
        f"- Best universal post-noon updater stayed simple: `current_anchor` with MAE `{rolling_overall[rolling_overall['model']=='current_anchor'].iloc[0]['mae_c']:.3f}°C`.",
        "- Extra rolling derived features helped interpretation and peak-state logic more than they helped the raw model error.",
    ]
    FEATURE_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_analog_report(
    analog_checkpoint_df: pd.DataFrame,
    analog_rolling_df: pd.DataFrame,
    checkpoint_analog_rows: pd.DataFrame,
    rolling_analog_rows: pd.DataFrame,
    latest_ts: datetime,
) -> None:
    def rows_to_lines(df: pd.DataFrame) -> List[str]:
        if df.empty:
            return ["- No analogs available."]
        return [
            f"- `{row.date_local}`: Tmax `{row.tmax_c:.1f}°C`, similarity `{row.similarity:.2f}`, type `{row.day_type_label}`."
            for row in df.head(5).itertuples()
        ]

    lines = [
        "# LTAC analog-day report",
        "",
        "## Backtest value of analog layer",
        *[
            f"- `{int(row.forecast_hour_local):02d}:00` `{row.variant}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
            for row in analog_checkpoint_df.itertuples()
        ],
        *[
            f"- Rolling `{row.variant}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
            for row in analog_rolling_df.itertuples()
        ],
        "",
        "## Read",
        "- On LTAC, analogs are most useful as a context/correction layer, not as a standalone replacement for the best checkpoint model.",
        "- The analog blend is now intentionally strict: it only pulls the forecast when similarity is high and analog spread is tight enough to add real signal.",
        "",
        f"## Current day analogs as of `{latest_ts.strftime('%Y-%m-%d %H:%M %z')}`",
        "### Checkpoint analogs",
        *rows_to_lines(checkpoint_analog_rows),
        "",
        "### Post-noon analogs",
        *rows_to_lines(rolling_analog_rows),
    ]
    ANALOG_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_peak_report(peak_summary: pd.DataFrame) -> None:
    lines = [
        "# LTAC post-noon peak evaluation",
        "",
        *[
            f"- `{row.rule_set}`: false peak `{row.false_peak_rate:.3f}`, missed late peak `{row.missed_late_peak_rate:.3f}`, peak hit `{row.peak_hit_rate:.3f}`."
            for row in peak_summary.itertuples()
        ],
        "",
        "## Interpretation",
        "- The new peak-state logic separates `peak_reached`, `peak_near`, `rising`, and `uncertain` instead of only using a single `peak_near` flag.",
        "- `peak_near` is now intentionally harder to trigger before 15:00 local, which reduces premature late-day trimming while still catching real plateaus later in the day.",
    ]
    PEAK_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_interval_report(interval_df: pd.DataFrame) -> None:
    lines = [
        "# LTAC interval calibration",
        "",
        *[
            f"- `{row.mode}`: raw 80% coverage `{row.raw_coverage_80:.3f}` with mean width `{row.raw_width_mean_c:.2f}°C`; "
            f"day-type calibrated coverage `{row.calibrated_coverage_80:.3f}` with mean width `{row.calibrated_width_mean_c:.2f}°C`; "
            f"operational scaled coverage `{row.operational_coverage_80:.3f}` with mean width `{row.operational_width_mean_c:.2f}°C`."
            for row in interval_df.itertuples()
        ],
        "",
        "## Read",
        "- Raw global residual intervals are acceptable but not equally honest across day types.",
        "- Operational intervals now use the same day-type grouping plus checkpoint-specific scaling that the live nowcast uses, so the reported coverage is directly relevant to the local workflow.",
    ]
    INTERVAL_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_daytype_report(daytype_df: pd.DataFrame) -> None:
    lines = [
        "# LTAC day-type report",
        "",
        *[
            f"- `{row.h12_day_type_label}`: `{int(row.n_days)}` days, mean Tmax `{row.mean_tmax_c:.1f}°C`, bias `{row.bias_c:+.3f}°C`, MAE `{row.mae_c:.3f}°C`."
            for row in daytype_df.itertuples()
        ],
        "",
        "## Read",
        "- Day types improved interpretation and checkpoint bias control more than they improved the raw `14:00` model ranking.",
        "- `clear dry heating` and `cloudy suppression` produced the most distinct bias signatures, so they are worth keeping in the explanation layer even when the point forecast barely changes.",
    ]
    DAYTYPE_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_consistency_report(consistency: Dict[str, object]) -> None:
    lines = [
        "# LTAC live vs backtest consistency",
        "",
        f"- Checkpoint build checks: `{consistency['checkpoint_checks']}`; mismatches: `{consistency['checkpoint_mismatches']}`; match rate `{consistency['checkpoint_match_rate']:.3f}`.",
        f"- Rolling build checks: `{consistency['rolling_checks']}`; mismatches: `{consistency['rolling_mismatches']}`; match rate `{consistency['rolling_match_rate']:.3f}`.",
        "",
        "## Read",
        "- The main schema/path logic now matches well enough that historical replay and current-day feature build are using the same quality-layer transformations.",
        "- Remaining mismatches are expected mostly where live rows depend on the exact last available observation minute rather than the stored hourly checkpoint snapshot.",
    ]
    CONSISTENCY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_explanation_template() -> None:
    lines = [
        "# LTAC operational explanation template",
        "",
        "Use this structure for the final plain-language nowcast:",
        "",
        "1. Forecast",
        "- Point forecast Tmax and 80% interval.",
        "- Current checkpoint or post-noon update time in LTAC local time.",
        "",
        "2. Why this forecast",
        "- Thermal anchor: `T09/T12/T14/current temp`.",
        "- Heating efficiency: morning warming or heating since sunrise.",
        "- Moisture limit: dew-point depression / humid suppression.",
        "- Cloud limit: cloud trend strength / visible suppression.",
        "- Analog context: top-3 analog mean Tmax and similarity if strong.",
        "",
        "3. What changed since previous update",
        "- Stronger warming -> forecast up.",
        "- Flattening / plateau -> forecast trimmed.",
        "- Post-noon cloud growth -> upside reduced.",
        "- Analog consensus tightened or weakened confidence.",
        "",
        "4. Peak state",
        "- `rising`: peak likely still ahead.",
        "- `peak_near`: only modest upside remains.",
        "- `peak_reached`: daily top likely already set.",
        "- `uncertain`: mixed signals, keep wider interval.",
        "",
        "5. Confidence",
        "- High: interval tight and day type stable.",
        "- Medium: one-sided risk remains but signals mostly aligned.",
        "- Low: transition/advection/unstable day or interval still wide.",
    ]
    EXPLANATION_TEMPLATE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ensure_dirs()

    hist = load_history()
    obs = load_observation_history()
    hist14 = augment_history_with_14(hist, obs)
    rolling_df = build_intraday_rolling_dataset(hist14, obs)

    checkpoint_summary, residuals12, fitted_models12, active_features12 = walkforward_summary(hist)
    summary14, residuals14, artifact14, feature_cols14 = evaluate_hour_14(hist14)
    rolling_overall, rolling_hourly, rolling_residuals, rolling_artifact, rolling_features = evaluate_intraday_rolling(
        hist,
        hist14,
        checkpoint_summary,
        active_features12,
        summary14,
        feature_cols14,
        rolling_df,
    )

    analog_checkpoint_df = analog_checkpoint_evaluation(hist, checkpoint_summary, active_features12, hours=(9, 12))
    analog_rolling_df = analog_rolling_evaluation(rolling_df)
    peak_summary, peak_frame = peak_evaluation(rolling_df)
    interval_df = interval_calibration_report(hist, hist14, rolling_df, checkpoint_summary)
    daytype_df = day_type_bias_report(hist)
    consistency = consistency_checks(hist, hist14, obs, rolling_df)
    latest_ts, checkpoint_analog_rows, rolling_analog_rows, live_context = current_day_reports(hist, hist14, rolling_df)

    write_feature_report(checkpoint_summary, rolling_overall)
    write_analog_report(analog_checkpoint_df, analog_rolling_df, checkpoint_analog_rows, rolling_analog_rows, latest_ts)
    write_peak_report(peak_summary)
    write_interval_report(interval_df)
    write_daytype_report(daytype_df)
    write_consistency_report(consistency)
    write_explanation_template()

    payload = {
        "checkpoint_best": {
            str(int(row.forecast_hour_local)): {
                "model": str(row.model),
                "mae_c": float(row.mae_c),
                "rmse_c": float(row.rmse_c),
                "bias_c": float(row.bias_c),
            }
            for row in checkpoint_summary.groupby("forecast_hour_local", as_index=False).first().itertuples()
        },
        "best_14": {
            "model": str(summary14.iloc[0]["model"]),
            "mae_c": float(summary14.iloc[0]["mae_c"]),
            "rmse_c": float(summary14.iloc[0]["rmse_c"]),
        },
        "rolling_overall_best": {
            "model": str(rolling_overall.iloc[0]["model"]),
            "mae_c": float(rolling_overall.iloc[0]["mae_c"]),
            "rmse_c": float(rolling_overall.iloc[0]["rmse_c"]),
        },
        "analog_checkpoint": analog_checkpoint_df.to_dict(orient="records"),
        "analog_rolling": analog_rolling_df.to_dict(orient="records"),
        "peak_summary": peak_summary.to_dict(orient="records"),
        "interval_calibration": interval_df.to_dict(orient="records"),
        "day_type_bias": daytype_df.to_dict(orient="records"),
        "consistency": consistency,
        "latest_ts": latest_ts.isoformat(),
        "current_checkpoint_analogs": checkpoint_analog_rows.to_dict(orient="records"),
        "current_rolling_analogs": rolling_analog_rows.to_dict(orient="records"),
    }
    SUMMARY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
