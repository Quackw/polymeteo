"""Report-rendering helpers for LTAC expected-output publishing.

These helpers render markdown/YAML text only. They do not write files, publish
surfaces, append history, or mutate runtime state.
"""

from __future__ import annotations

from typing import Sequence

import pandas as pd


def model_comparison_report_text(
    best_models_df: pd.DataFrame,
    feature_df: pd.DataFrame,
    checkpoint_hours: Sequence[int],
) -> str:
    lines = [
        "# LTAC Model Comparison",
        "",
        "## Best Models",
    ]
    for row in best_models_df.itertuples():
        lines.append(
            f"- `{int(row.forecast_hour_local):02d}:00`: `{row.model}` with MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
        )
    lines.extend(["", "## Main Factors"])
    for hour in checkpoint_hours:
        subset = feature_df[feature_df["forecast_hour_local"] == hour].head(6)
        if subset.empty:
            lines.append(f"- `{hour:02d}:00`: the best model is a direct hour anchor, so the dominant signal is the checkpoint temperature itself.")
            continue
        joined = ", ".join(
            f"{row.feature} ({row.direction}, {row.importance:.3f})"
            for row in subset.itertuples()
        )
        lines.append(f"- `{hour:02d}:00`: {joined}")
    lines.extend(
        [
            "",
            "## Interpretation",
            "- `06:00`: previous-day warmth is the strongest stable signal; early same-day features add only limited incremental skill.",
            "- `09:00`: current morning state becomes useful and the best model switches from persistence to ridge regression.",
            "- `12:00`: noon thermal state and morning heating rate dominate; this is the strongest operational checkpoint for LTAC.",
            "- `14:00`: the simple hour anchor becomes extremely strong because LTAC is often already close to its final Tmax range.",
            "- Wind direction alone is weak. Thermal and radiative signals matter more than pure wind-direction cues.",
        ]
    )
    return "\n".join(lines) + "\n"


def operational_rules_text(best_models_df: pd.DataFrame) -> str:
    model_map = {
        f"{int(row.forecast_hour_local):02d}:00": row.model
        for row in best_models_df.itertuples()
    }
    return f"""station_id: LTAC
timezone: Europe/Istanbul
target: daily_tmax
checkpoints:
  "06:00":
    primary_model: {model_map.get("06:00")}
    use_case: early morning anchor
    key_inputs:
      - prev_day_tmax_c
      - h06_dew_point_depression_c
      - h06_pressure_trend_60m_hpa
    rule: anchor on previous-day Tmax and adjust only slightly before 09:00
  "09:00":
    primary_model: {model_map.get("09:00")}
    use_case: first model-based nowcast
    key_inputs:
      - h09_temp_c
      - h09_dew_point_c
      - h09_pressure_trend_30m_hpa
      - prev_day_tmax_c
    rule: update forecast from current morning thermal state and short pressure trend
  "12:00":
    primary_model: {model_map.get("12:00")}
    use_case: main operational Tmax forecast
    key_inputs:
      - h12_temp_c
      - morning_temp_trend_60m_mean_c
      - h09_temp_c
      - h12_dew_point_depression_c
    rule: use noon model as the main forecast and then apply live corrections
  "14:00":
    primary_model: {model_map.get("14:00")}
    use_case: post-noon checkpoint anchor
    key_inputs:
      - h14_temp_c
      - temp_rise_12_14_c
      - max_temp_so_far_14_c
    rule: switch to the 14:00 anchor when a valid 14:00-local observation exists
rolling_updater:
  strategy: universal_post_noon_updater
  refresh_hours:
    - "13:00"
    - "14:00"
    - "15:00"
    - "16:00"
    - "17:00"
  rule: after 12:00, refresh the forecast from the latest available LTAC observation without training separate hourly models
post_model_adjustments:
  - trigger: increasing_cloudiness_after_checkpoint
    action: lower_tmax_forecast
  - trigger: warming_stalls_after_noon
    action: trim_upper_tail_and_flag_peak_near
  - trigger: fast_continued_warming_under_dry_air
    action: raise_tmax_forecast
  - trigger: frontal_or_advection_signal
    action: widen_uncertainty_interval
"""


def model_14_report_text(
    summary14: pd.DataFrame,
    learned_ranking_14: pd.DataFrame,
    best_12_row: pd.Series,
) -> str:
    best_14 = summary14.iloc[0]
    lines = [
        "# LTAC 14:00 Checkpoint Comparison",
        "",
        "## Summary",
        f"- Best `14:00` checkpoint model: `{best_14['model']}` with MAE `{best_14['mae_c']:.3f}°C`, RMSE `{best_14['rmse_c']:.3f}°C`, bias `{best_14['bias_c']:+.3f}°C`.",
        f"- Best existing `12:00` checkpoint for comparison: `{best_12_row['model']}` with MAE `{best_12_row['mae_c']:.3f}°C`, RMSE `{best_12_row['rmse_c']:.3f}°C`.",
        f"- Incremental gain from `12:00` to `14:00`: MAE improvement `{best_12_row['mae_c'] - best_14['mae_c']:+.3f}°C`, RMSE improvement `{best_12_row['rmse_c'] - best_14['rmse_c']:+.3f}°C`.",
        "",
        "## Full Comparison",
    ]
    for row in summary14.itertuples():
        lines.append(
            f"- `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        )
    lines.extend(["", "## Interpretation"])
    lines.append("- `14:00` works well at LTAC because by then the air mass and realized daytime heating already constrain the remaining upside tightly.")
    if str(best_14["model"]).startswith("hour_anchor_"):
        lines.append("- The winning model is the simple `T14 + typical remaining residual` anchor, so the dominant signal is the observed 14:00 temperature itself.")
    if not learned_ranking_14.empty:
        lines.extend(["", "## Learned-Model Signals"])
        for row in learned_ranking_14.head(8).itertuples():
            lines.append(f"- `{row.feature}`: `{row.direction}` ({row.importance:.3f})")
    return "\n".join(lines) + "\n"


def intraday_rolling_report_text(
    rolling_overall: pd.DataFrame,
    rolling_hourly: pd.DataFrame,
    best_12_row: pd.Series,
    best_14_row: pd.Series,
) -> str:
    updater_best = rolling_overall[rolling_overall["model"].isin(["current_anchor", "rolling_ridge", "rolling_random_forest"])].iloc[0]
    frozen12 = rolling_overall[rolling_overall["model"] == "frozen_12"].iloc[0]
    checkpoint14 = rolling_overall[rolling_overall["model"] == "checkpoint_14"].iloc[0]
    lines = [
        "# LTAC Intraday Rolling Evaluation",
        "",
        "## Chosen Approach",
        f"- Dedicated `14:00` checkpoint model plus one universal post-noon updater.",
        f"- Best universal updater over `13:00-17:00`: `{updater_best['model']}` with MAE `{updater_best['mae_c']:.3f}°C`, RMSE `{updater_best['rmse_c']:.3f}°C`.",
        "",
        "## Improvement Versus 12:00-Only",
        f"- Frozen `12:00` baseline over post-noon updates: MAE `{frozen12['mae_c']:.3f}°C`, RMSE `{frozen12['rmse_c']:.3f}°C`.",
        f"- Dedicated `14:00` checkpoint over hours `>=14`: MAE `{checkpoint14['mae_c']:.3f}°C`, RMSE `{checkpoint14['rmse_c']:.3f}°C`.",
        f"- Universal updater improvement vs frozen `12:00`: MAE `{frozen12['mae_c'] - updater_best['mae_c']:+.3f}°C`, RMSE `{frozen12['rmse_c'] - updater_best['rmse_c']:+.3f}°C`.",
        "",
        "## Overall Comparison",
    ]
    for row in rolling_overall.itertuples():
        lines.append(
            f"- `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        )
    lines.extend(["", "## By Update Hour"])
    for update_hour in sorted(rolling_hourly["update_hour_local"].unique()):
        subset = rolling_hourly[rolling_hourly["update_hour_local"] == update_hour].copy().sort_values(["mae_c", "rmse_c"])
        joined = ", ".join(
            f"{row.model}: MAE {row.mae_c:.3f}°C / RMSE {row.rmse_c:.3f}°C"
            for row in subset.itertuples()
        )
        lines.append(f"- `{int(update_hour):02d}:00`: {joined}")
    lines.extend(
        [
            "",
            "## Practical Read",
            f"- `12:00` remains the last formal morning checkpoint and still anchors the day well with `{best_12_row['model']}`.",
            f"- `14:00` adds a large skill jump with `{best_14_row['model']}`.",
            "- After that, the universal post-noon updater is enough; there was no need to introduce a separate model for every hour.",
        ]
    )
    return "\n".join(lines) + "\n"


def peak_detection_rules_text() -> str:
    return """station_id: LTAC
timezone: Europe/Istanbul
peak_detection:
  peak_near:
    required_signals:
      - current_temp_within_0_5c_of_forecast
      - 60m_temp_trend_at_or_below_0_4c
    optional_support:
      - 30m_temp_trend_at_or_below_0_2c_after_15_local
      - post_noon_cloud_increase_at_or_above_0_20
    action:
      - trim_upper_tail
      - cap_forecast_near_max_so_far
  continued_upside:
    signals:
      - 60m_temp_trend_above_0_6c
      - current_temp_more_than_0_7c_below_forecast
      - no_large_post_noon_cloud_growth
    action:
      - keep_or_raise_forecast_slightly
  cloud_limited:
    signals:
      - cloud_change_12_now_at_or_above_0_25
      - warming_slowing
    action:
      - lower_forecast_slightly
      - narrow_remaining_upside
"""
