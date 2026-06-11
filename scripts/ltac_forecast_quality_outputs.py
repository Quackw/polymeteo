"""Output helpers for ltac_forecast_quality_upgrade.

Pure LTAC forecast-quality report rendering/writing helpers. This module does
not build datasets, fit models, or change the benchmark/calibration logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import pandas as pd


def write_calibration_report(path: Path, calibration_rows: List[Dict[str, object]]) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_bias_report(path: Path, bias_payload: Dict[str, Dict[str, pd.DataFrame]]) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_benchmark_report(path: Path, benchmarks: pd.DataFrame, final_variants: Dict[str, str]) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_revision_report(path: Path, revision_df: pd.DataFrame) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_stability_report(path: Path, stability_df: pd.DataFrame, stability_summary: Dict[str, float]) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_taxonomy_report(path: Path, taxonomy_summary: pd.DataFrame, taxonomy_cases: pd.DataFrame, target_col: str) -> None:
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
                    f"- `{case.date_local}` `{case.category}`: forecast `{case.forecast_c:.1f}°C`, actual `{getattr(case, target_col):.1f}°C`, error `{case.error_c:+.1f}°C`, scenario `{case.scenario_class}`."
                )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_explanation_template(path: Path) -> None:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
