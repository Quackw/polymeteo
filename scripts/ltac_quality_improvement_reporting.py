#!/usr/bin/env python3
"""
Pure reporting and summary helpers for LTAC quality improvement pass.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, median_absolute_error


FORECAST_HOURS = (6, 9, 12)


def ensure_dirs(*paths: Path) -> None:
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def best_checkpoint_models(
    summary_df: pd.DataFrame,
    forecast_hours: Sequence[int] = FORECAST_HOURS,
) -> Dict[int, str]:
    best: Dict[int, str] = {}
    for hour in forecast_hours:
        subset = summary_df[summary_df["forecast_hour_local"] == hour].copy()
        best[hour] = str(subset.iloc[0]["model"])
    return best


def metric_block(
    y_true: Sequence[float],
    y_pred: Sequence[float],
    *,
    to_rmse,
    to_bias,
) -> Dict[str, float]:
    return {
        "mae_c": float(mean_absolute_error(y_true, y_pred)),
        "rmse_c": float(to_rmse(y_true, y_pred)),
        "bias_c": float(to_bias(y_true, y_pred)),
        "medae_c": float(median_absolute_error(y_true, y_pred)),
    }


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


def factor_lines_from_importance(
    importance_df: pd.DataFrame,
    *,
    forecast_hours: Sequence[int] = FORECAST_HOURS,
) -> List[str]:
    lines: List[str] = []
    for hour in forecast_hours:
        perm = importance_df[
            (importance_df["forecast_hour_local"] == hour)
            & (importance_df["importance_type"] == "random_forest_permutation")
        ].sort_values("importance", ascending=False).head(5)
        joined = ", ".join(f"{row.feature} ({row.importance:.3f})" for row in perm.itertuples())
        lines.append(f"- {hour:02d}:00: {joined}")
    return lines


def write_feature_report(
    report_path: Path,
    summary_df: pd.DataFrame,
    rolling_overall: pd.DataFrame,
    baseline_checkpoint_mae: Dict[int, float],
) -> None:
    lines = [
        "# LTAC feature/model update",
        "",
        "## Checkpoint model changes",
        f"- `06:00` stayed unchanged in practice: best model is still `persistence_prev_day` with MAE `{summary_df[summary_df['forecast_hour_local']==6].iloc[0]['mae_c']:.3f}°C`.",
        f"- `09:00` improved after keeping only the useful derived additions (`h09_day_type_label`, `h09_wind_regime_class`): MAE `{summary_df[summary_df['forecast_hour_local']==9].iloc[0]['mae_c']:.3f}°C` vs old `{baseline_checkpoint_mae[9]:.3f}°C`.",
        f"- `12:00` improved after keeping only the useful derived additions (`h12_day_type_label`, `h12_heating_rate_since_sunrise_c_per_hr`, `h12_cloud_trend_strength`): MAE `{summary_df[summary_df['forecast_hour_local']==12].iloc[0]['mae_c']:.3f}°C` vs old `{baseline_checkpoint_mae[12]:.3f}°C`.",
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_analog_report(
    report_path: Path,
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_peak_report(report_path: Path, peak_summary: pd.DataFrame) -> None:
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_interval_report(report_path: Path, interval_df: pd.DataFrame) -> None:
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_daytype_report(report_path: Path, daytype_df: pd.DataFrame) -> None:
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_consistency_report(report_path: Path, consistency: Dict[str, object]) -> None:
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_explanation_template(report_path: Path) -> None:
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
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
