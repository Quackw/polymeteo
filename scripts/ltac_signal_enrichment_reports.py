#!/usr/bin/env python3
"""
Report helpers for the LTAC signal enrichment study.

These helpers only build keep/drop summaries and markdown outputs. They do not
change model logic, training, or production entrypoints.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import pandas as pd


BASELINE_VARIANT_BY_STAGE: Dict[str, str] = {
    "06:00": "model_only_base__analog_blend",
    "09:00": "model_only_base__analog_blend",
    "12:00": "model_only_base",
    "14:00": "hour_anchor_h14",
    "rolling": "current_anchor",
}


def keep_drop_table(
    all_summary: pd.DataFrame,
    all_subgroups: pd.DataFrame,
) -> pd.DataFrame:
    del all_subgroups
    rows: List[Dict[str, object]] = []
    for stage in sorted(all_summary["stage"].unique()):
        stage_summary = all_summary[all_summary["stage"] == stage].copy()
        baseline_variant = BASELINE_VARIANT_BY_STAGE.get(stage, "model_only_base")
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
    *,
    candidates_report: Path,
    interaction_report: Path,
    ablation_report: Path,
    before_after_report: Path,
    keep_drop_report: Path,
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
    candidates_report.write_text("\n".join(candidate_lines) + "\n", encoding="utf-8")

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
        baseline_variant = BASELINE_VARIANT_BY_STAGE.get(stage, "model_only_base")
        if baseline_variant not in set(subset["variant"]):
            baseline_variant = str(subset.iloc[-1]["variant"])
        baseline = subset[subset["variant"] == baseline_variant].iloc[0]
        ablation_lines.append(
            f"- Baseline `{baseline_variant}`: MAE `{baseline.mae_c:.3f}°C`, RMSE `{baseline.rmse_c:.3f}°C`, coverage `{baseline.interval_80_coverage:.3f}`."
        )
        ablation_lines.append(
            f"- Best enriched `{best.variant}`: MAE `{best.mae_c:.3f}°C`, RMSE `{best.rmse_c:.3f}°C`, coverage `{best.interval_80_coverage:.3f}`."
        )
        ablation_lines.append(f"- Absolute MAE gain: `{baseline.mae_c - best.mae_c:+.3f}°C`.")
        ablation_lines.append("")
    ablation_report.write_text("\n".join(ablation_lines) + "\n", encoding="utf-8")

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
    interaction_report.write_text("\n".join(interaction_lines) + "\n", encoding="utf-8")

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
    before_after_report.write_text("\n".join(subgroup_lines) + "\n", encoding="utf-8")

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
    keep_drop_report.write_text("\n".join(keep_lines) + "\n", encoding="utf-8")


def subgroup_before_after(
    checkpoint_subgroups: pd.DataFrame,
    rolling_subgroups: pd.DataFrame,
    keep_df: pd.DataFrame,
) -> pd.DataFrame:
    all_groups = pd.concat([checkpoint_subgroups, rolling_subgroups], ignore_index=True)
    rows: List[Dict[str, object]] = []
    for stage in keep_df["stage"]:
        best_variant = str(keep_df.loc[keep_df["stage"] == stage, "best_variant"].iloc[0])
        baseline_variant = BASELINE_VARIANT_BY_STAGE.get(stage, "model_only_base")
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
