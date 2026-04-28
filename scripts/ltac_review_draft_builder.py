#!/usr/bin/env python3
"""
Build auto-filled LTAC daily and weekly review drafts from existing operational logs.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_runtime_paths import (
    DAILY_REVIEW_DRAFT_PATH,
    FORECAST_LOG_PATH,
    LIVE_ARCHIVE_LOG_PATH,
    OPERATIONAL_ACTUALS_PATH,
    VALIDATION_LOG_PATH,
    WEEKLY_REVIEW_DRAFT_PATH,
    ensure_runtime_dirs,
)


LOCAL_TZ = ZoneInfo("Europe/Istanbul")


def load_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def fmt_float(value: object, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
        return ""
    return f"{float(value):.{digits}f}"


def fmt_pct(value: object, digits: int = 1) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
        return ""
    return f"{100.0 * float(value):.{digits}f}%"


def parse_dates(frame: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_datetime(frame[column], errors="coerce")


def stage_rows_for_day(day_frame: pd.DataFrame) -> Dict[str, pd.Series]:
    rows: Dict[str, pd.Series] = {}
    if day_frame.empty:
        return rows

    day_frame = day_frame.copy()
    day_frame["as_of_local_dt"] = parse_dates(day_frame, "as_of_local")
    day_frame = day_frame.sort_values("as_of_local_dt")

    for checkpoint in ["06:00", "09:00", "12:00"]:
        subset = day_frame[day_frame["checkpoint_local"] == checkpoint]
        if not subset.empty:
            rows[checkpoint] = subset.iloc[0]

    checkpoint_14 = day_frame[day_frame["checkpoint_local"] == "14:00"]
    if not checkpoint_14.empty:
        rows["14:00"] = checkpoint_14.iloc[0]

    rolling_subset = day_frame[day_frame["forecast_mode"] == "rolling_updater"]
    if not rolling_subset.empty:
        rows["Final rolling"] = rolling_subset.iloc[-1]
    elif not checkpoint_14.empty:
        rows["Final rolling"] = checkpoint_14.iloc[-1]
    return rows


def actual_row_for_day(date_local: str, actuals: pd.DataFrame, validation: pd.DataFrame) -> pd.Series:
    if not validation.empty:
        subset = validation[validation["forecast_date_local"].astype(str) == str(date_local)]
        if not subset.empty:
            subset = subset.copy()
            subset["as_of_local_dt"] = parse_dates(subset, "as_of_local")
            subset = subset.sort_values("as_of_local_dt")
            return subset.iloc[-1]
    if not actuals.empty:
        subset = actuals[actuals["date_local"].astype(str) == str(date_local)]
        if not subset.empty:
            return subset.iloc[-1]
    return pd.Series(dtype=object)


def compute_largest_gap_minutes(date_local: str) -> float:
    obs = load_csv(LIVE_ARCHIVE_LOG_PATH)
    if obs.empty or "date_local" not in obs.columns:
        return float("nan")
    obs = obs[obs["date_local"].astype(str) == str(date_local)].copy()
    if obs.empty:
        return float("nan")
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], errors="coerce")
    obs = obs.dropna(subset=["timestamp_local"]).sort_values("timestamp_local")
    if len(obs) < 2:
        return 0.0
    deltas = obs["timestamp_local"].diff().dropna().dt.total_seconds().div(60.0)
    return float(deltas.max()) if not deltas.empty else 0.0


def classify_interval_hit(point_actual: object, low: object, high: object) -> tuple[str, str]:
    if pd.isna(point_actual) or pd.isna(low) or pd.isna(high):
        return "", ""
    actual = float(point_actual)
    low_f = float(low)
    high_f = float(high)
    if low_f <= actual <= high_f:
        return "hit", "inside"
    if actual < low_f:
        return "miss", "below"
    return "miss", "above"


def forecast_error(row: pd.Series, actual_tmax: object) -> float:
    if row.empty or pd.isna(actual_tmax) or pd.isna(row.get("point_forecast_tmax_c")):
        return float("nan")
    return float(row["point_forecast_tmax_c"]) - float(actual_tmax)


def help_vs_previous(current_error: float, prev_error: float) -> str:
    if np.isnan(current_error) or np.isnan(prev_error):
        return ""
    if abs(current_error) + 1e-9 < abs(prev_error):
        return "helped"
    if abs(current_error) - 1e-9 > abs(prev_error):
        return "hurt"
    return "flat"


def build_daily_review() -> str:
    forecasts = load_csv(FORECAST_LOG_PATH)
    validation = load_csv(VALIDATION_LOG_PATH)
    actuals = load_csv(OPERATIONAL_ACTUALS_PATH)
    if forecasts.empty:
        return "# LTAC Daily Review Auto\n\n- No forecast rows available yet.\n"

    forecast_dates = pd.to_datetime(forecasts["forecast_date_local"], errors="coerce").dt.date.dropna()
    latest_date = max(forecast_dates).isoformat()
    day_frame = forecasts[forecasts["forecast_date_local"].astype(str) == latest_date].copy()
    stage_map = stage_rows_for_day(day_frame)
    actual_row = actual_row_for_day(latest_date, actuals, validation)
    actual_tmax = actual_row.get("actual_tmax_c", np.nan)
    actual_tmin = actual_row.get("actual_tmin_c", np.nan)
    actual_status = str(actual_row.get("actual_status", "missing"))
    actual_source = str(actual_row.get("actual_source", "missing"))
    actual_tmax_time = actual_row.get("actual_tmax_time_local", "")
    actual_tmin_time = actual_row.get("actual_tmin_time_local", "")

    latest_stage_row = stage_map.get("Final rolling")
    if latest_stage_row is None:
        latest_stage_row = stage_map.get("14:00")
    if latest_stage_row is None:
        latest_stage_row = day_frame.iloc[-1]
    latest_as_of = pd.to_datetime(latest_stage_row.get("as_of_local"), errors="coerce")
    latest_obs = pd.to_datetime(latest_stage_row.get("latest_obs_local"), errors="coerce")
    obs_delay = ""
    if pd.notna(latest_as_of) and pd.notna(latest_obs):
        obs_delay = fmt_float((latest_as_of - latest_obs).total_seconds() / 60.0, 0) + " min"

    largest_gap = compute_largest_gap_minutes(latest_date)

    lines = [
        "# LTAC Daily Review Auto",
        "",
        "## Day Header",
        f"- Date local: `{latest_date}`",
        f"- Review completed at: `{datetime.now(tz=LOCAL_TZ).isoformat(timespec='minutes')}`",
        "- Reviewer: `auto-draft`",
        f"- Actual Tmax / time: `{fmt_float(actual_tmax, 1)}` / `{actual_tmax_time}`",
        f"- Actual Tmin / time: `{fmt_float(actual_tmin, 1)}` / `{actual_tmin_time}`",
        f"- Actual source: `{actual_source}`",
        f"- Actual status: `{actual_status}`",
        f"- Final day type: `{latest_stage_row.get('scenario_label', '')}`",
        f"- Final coarse scenario: `{latest_stage_row.get('scenario_label', '')}`",
        "",
        "## 1. Forecast Timeline",
        "| Stage | Forecast Tmax | Interval | Scenario | Confidence | Error vs actual | Helped vs previous |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    prev_error = float("nan")
    for stage in ["06:00", "09:00", "12:00", "14:00", "Final rolling"]:
        row = stage_map.get(stage, pd.Series(dtype=object))
        error = forecast_error(row, actual_tmax) if not row.empty else float("nan")
        interval = ""
        if not row.empty:
            interval = f"{fmt_float(row.get('interval_low_c'), 1)}..{fmt_float(row.get('interval_high_c'), 1)}"
        helped = help_vs_previous(error, prev_error)
        lines.append(
            "| {stage} | {forecast} | {interval} | {scenario} | {confidence} | {error} | {helped} |".format(
                stage=stage,
                forecast=fmt_float(row.get("point_forecast_tmax_c"), 1) if not row.empty else "",
                interval=interval,
                scenario=str(row.get("scenario_label", "")) if not row.empty else "",
                confidence=str(row.get("confidence", "")) if not row.empty else "",
                error=fmt_float(error, 1),
                helped=helped,
            )
        )
        if not np.isnan(error):
            prev_error = error

    interval_hit, interval_side = classify_interval_hit(
        actual_tmax,
        latest_stage_row.get("interval_low_c"),
        latest_stage_row.get("interval_high_c"),
    )
    final_error = forecast_error(latest_stage_row, actual_tmax)

    predicted_peak_sequence = []
    rolling = load_csv(ROOT / "reports" / "operational" / "rolling_update_log.csv")
    if not rolling.empty:
        rolling = rolling[rolling["forecast_date_local"].astype(str) == latest_date].copy()
        rolling["as_of_local_dt"] = parse_dates(rolling, "as_of_local")
        rolling = rolling.sort_values("as_of_local_dt")
        for _, row in rolling.iterrows():
            peak_state = row.get("peak_state", "")
            if pd.isna(peak_state) or not str(peak_state).strip():
                peak_state = "not_set"
            predicted_peak_sequence.append(
                f"{row.get('update_hour_local', '')}:00={peak_state}"
            )

    lines.extend(
        [
            "",
            "## 2. Source / QC Context",
            f"- Latest live obs delay: `{obs_delay}`",
            f"- Largest intraday gap: `{fmt_float(largest_gap, 0)} min`",
            "- Fallback used: `not auto-detected from local logs`",
            "- Contract violations: `not auto-linked in this draft`",
            "- Missing cloud / ceiling / gust impact: `historically weak signals; interpret cloud-driven explanation with caution`",
            "",
            "## 3. Forecast vs Actual",
            f"- Was the final forecast an underforecast or overforecast: `{'underforecast' if pd.notna(final_error) and final_error < 0 else 'overforecast' if pd.notna(final_error) and final_error > 0 else 'on target / pending'}`",
            f"- Absolute error: `{fmt_float(abs(final_error) if pd.notna(final_error) else np.nan, 1)}`",
            f"- Interval hit / miss: `{interval_hit}`",
            f"- If interval missed, which side: `{interval_side}`",
            "",
            "## 4. When Did Divergence Begin",
        ]
    )

    first_div_stage = ""
    first_div_error = np.nan
    if pd.notna(actual_tmax):
        for stage in ["06:00", "09:00", "12:00", "14:00", "Final rolling"]:
            row = stage_map.get(stage, pd.Series(dtype=object))
            err = forecast_error(row, actual_tmax) if not row.empty else float("nan")
            if pd.notna(err) and abs(err) >= 1.0:
                first_div_stage = stage
                first_div_error = err
                break

    lines.extend(
        [
            f"- First checkpoint with material divergence: `{first_div_stage}`",
            f"- Error at that stage: `{fmt_float(first_div_error, 1)}`",
            f"- Did the error grow or shrink afterward: `{'shrank' if pd.notna(first_div_error) and pd.notna(final_error) and abs(final_error) < abs(first_div_error) else 'grew / stayed large' if pd.notna(first_div_error) else ''}`",
            "",
            "## 5. Physical Explanation",
            f"- Morning thermal state: `{stage_map.get('12:00', pd.Series(dtype=object)).get('notes', '') if '12:00' in stage_map else ''}`",
            "- Humidity / dew point effect: `manual interpretation still needed`",
            "- Cloud suppression effect: `manual interpretation still needed`",
            "- Wind / advection / mixing effect: `manual interpretation still needed`",
            f"- Late-day peak behavior: `{latest_stage_row.get('notes', '')}`",
            "",
            "## 6. Peak Logic Review",
            f"- Predicted peak state sequence: `{'; '.join(predicted_peak_sequence)}`",
            f"- Actual peak timing: `{actual_tmax_time}`",
            f"- False peak detection: `{'yes' if str(latest_stage_row.get('peak_near', '')) == 'True' and pd.notna(actual_tmax) and float(actual_tmax) > float(latest_stage_row.get('point_forecast_tmax_c', np.nan)) + 0.5 else 'no / not confirmed'}`",
            "- Missed late peak: `manual check needed`",
            "- Overtrim / undertrim: `manual check needed`",
            "",
            "## 7. Revision Review",
        ]
    )

    revision_pairs = [("06:00", "09:00"), ("09:00", "12:00"), ("12:00", "14:00"), ("14:00", "Final rolling")]
    for left, right in revision_pairs:
        left_row = stage_map.get(left, pd.Series(dtype=object))
        right_row = stage_map.get(right, pd.Series(dtype=object))
        left_err = forecast_error(left_row, actual_tmax) if not left_row.empty else float("nan")
        right_err = forecast_error(right_row, actual_tmax) if not right_row.empty else float("nan")
        lines.append(f"- `{left} -> {right}` helped or hurt: `{help_vs_previous(right_err, left_err)}`")
    lines.extend(
        [
            f"- Was rolling updater worth keeping for this day: `{'yes' if 'Final rolling' in stage_map and '14:00' in stage_map and help_vs_previous(forecast_error(stage_map['Final rolling'], actual_tmax), forecast_error(stage_map['14:00'], actual_tmax)) == 'helped' else 'no / not proven'}`",
            "",
            "## 8. Error Flags",
            f"- `large_underforecast`: `{'yes' if pd.notna(final_error) and final_error <= -2.0 else 'no'}`",
            f"- `large_overforecast`: `{'yes' if pd.notna(final_error) and final_error >= 2.0 else 'no'}`",
            f"- `checkpoint_divergence_early`: `{'yes' if first_div_stage in {'06:00', '09:00'} else 'no'}`",
            f"- `checkpoint_divergence_noon`: `{'yes' if first_div_stage in {'12:00', '14:00'} else 'no'}`",
            f"- `rolling_hurt`: `{'yes' if 'Final rolling' in stage_map and '14:00' in stage_map and help_vs_previous(forecast_error(stage_map['Final rolling'], actual_tmax), forecast_error(stage_map['14:00'], actual_tmax)) == 'hurt' else 'no'}`",
            "- `false_peak_detection`: `manual check needed`",
            "- `missed_late_peak`: `manual check needed`",
            f"- `interval_too_narrow`: `{'yes' if interval_hit == 'miss' else 'no'}`",
            f"- `stale_live_data`: `{'yes' if pd.notna(largest_gap) and largest_gap >= 90 else 'no'}`",
            "",
            "## 9. Root Cause Classification",
            "- Primary cause: `pending manual diagnosis`",
            "- Secondary cause: `pending manual diagnosis`",
            "- Confidence in diagnosis: `low`",
            "",
            "## 10. Action Decision",
            "- `rule-based`: `pending manual decision`",
            "- `recalibration`: `pending manual decision`",
            "- `bias correction`: `pending manual decision`",
            "- `feature candidate`: `pending manual decision`",
            "- `retraining queue`: `pending manual decision`",
            f"- `no action / data issue only`: `{'yes' if actual_status.startswith('pending') else 'no'}`",
            "",
            "## 11. Notes For Weekly Review",
            f"- Should this day go into worst-case audit: `{'yes' if pd.notna(final_error) and abs(final_error) >= 1.5 else 'no'}`",
            "- What exact pattern should be searched for in other days: `pending manual diagnosis`",
            "- What should stay untouched until larger sample arrives: `rare suppressed/transition cases`",
            "",
        ]
    )
    return "\n".join(lines)


def scenario_bucket(label: object) -> str:
    if pd.isna(label):
        return "unknown"
    text = str(label).lower()
    if "clear" in text:
        return "clear"
    if "cloud" in text:
        return "cloudy"
    if "wind" in text:
        return "windy"
    if "advection" in text:
        return "advection"
    if "unstable" in text or "frontal" in text:
        return "unstable"
    return "other"


def compute_revision_stats(frame: pd.DataFrame, left_stage: str, right_stage: str) -> tuple[str, str, str]:
    if frame.empty:
        return "", "", ""
    improvements = []
    for _, group in frame.groupby("forecast_date_local"):
        group = group.sort_values("as_of_local_dt")
        left = group[group["review_stage"] == left_stage]
        right = group[group["review_stage"] == right_stage]
        if left.empty or right.empty:
            continue
        left_err = abs(float(left.iloc[-1]["error_c"]))
        right_err = abs(float(right.iloc[-1]["error_c"]))
        improvements.append(right_err - left_err)
    if not improvements:
        return "", "", ""
    arr = np.asarray(improvements, dtype=float)
    return fmt_pct(np.mean(arr < 0)), fmt_pct(np.mean(arr > 0)), fmt_float(np.mean(arr), 3)


def build_weekly_review() -> str:
    validation = load_csv(VALIDATION_LOG_PATH)
    if validation.empty:
        return "# LTAC Weekly Review Auto\n\n- No validation rows available yet.\n"

    validation = validation.copy()
    validation["forecast_date_local"] = pd.to_datetime(validation["forecast_date_local"], errors="coerce").dt.date
    validation["as_of_local_dt"] = parse_dates(validation, "as_of_local")
    validation["error_c"] = pd.to_numeric(validation["point_forecast_tmax_c"], errors="coerce") - pd.to_numeric(
        validation["actual_tmax_c"], errors="coerce"
    )
    validation["interval_hit"] = (
        pd.to_numeric(validation["actual_tmax_c"], errors="coerce")
        .between(
            pd.to_numeric(validation["interval_low_c"], errors="coerce"),
            pd.to_numeric(validation["interval_high_c"], errors="coerce"),
            inclusive="both",
        )
    )
    validation["interval_width_c"] = pd.to_numeric(validation["interval_high_c"], errors="coerce") - pd.to_numeric(
        validation["interval_low_c"], errors="coerce"
    )
    validation["review_stage"] = np.where(
        validation["forecast_mode"].fillna("") == "rolling_updater",
        "rolling",
        validation["checkpoint_local"].fillna("unknown"),
    )
    validation["scenario_bucket"] = validation["scenario_label"].map(scenario_bucket)

    latest_day = validation["forecast_date_local"].dropna().max()
    week_start = latest_day - pd.Timedelta(days=6)
    window = validation[validation["forecast_date_local"].between(week_start, latest_day)].copy()
    validated = window[window["validation_status"] == "validated"].copy()
    pending = window[window["validation_status"] != "validated"].copy()

    lines = [
        "# LTAC Weekly Review Auto",
        "",
        "## Week Header",
        f"- Review window: `{week_start} -> {latest_day}`",
        f"- Review completed at: `{datetime.now(tz=LOCAL_TZ).isoformat(timespec='minutes')}`",
        f"- Number of validated days: `{validated['forecast_date_local'].nunique() if not validated.empty else 0}`",
        f"- Number of pending days: `{pending['forecast_date_local'].nunique() if not pending.empty else 0}`",
        "",
        "## 1. Core Accuracy",
        "| Scope | n | MAE | RMSE | Bias | Hit ±1°C | Hit ±2°C |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    for scope in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        group = validated[validated["review_stage"] == scope]
        if group.empty:
            lines.append(f"| {scope} | 0 |  |  |  |  |  |")
            continue
        err = group["error_c"].astype(float)
        lines.append(
            f"| {scope} | {len(group)} | {fmt_float(err.abs().mean(), 3)} | "
            f"{fmt_float(np.sqrt(np.mean(err.pow(2))), 3)} | {fmt_float(err.mean(), 3)} | "
            f"{fmt_pct((err.abs() <= 1.0).mean())} | {fmt_pct((err.abs() <= 2.0).mean())} |"
        )

    lines.extend(
        [
            "",
            "## 2. Calibration",
            "| Scope | 80% coverage | Mean width | Assessment |",
            "| --- | --- | --- | --- |",
        ]
    )
    for scope in ["06:00", "09:00", "12:00", "14:00", "rolling"]:
        group = validated[validated["review_stage"] == scope]
        if group.empty:
            lines.append(f"| {scope} |  |  | pending sample |")
            continue
        coverage = float(group["interval_hit"].mean())
        width = float(group["interval_width_c"].mean())
        if coverage < 0.7:
            assessment = "too narrow"
        elif coverage > 0.9:
            assessment = "too wide"
        else:
            assessment = "acceptable"
        lines.append(f"| {scope} | {fmt_pct(coverage)} | {fmt_float(width, 3)} | {assessment} |")

    lines.extend(
        [
            "",
            "## 3. Revision Quality",
            "| Revision | Improvement rate | Worsening rate | Mean gain/loss | Decision |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for left, right in [("06:00", "09:00"), ("09:00", "12:00"), ("12:00", "14:00"), ("14:00", "rolling")]:
        improve, worsen, mean_delta = compute_revision_stats(validated, left, right)
        decision = "pending sample"
        if improve:
            decision = "keep" if float(improve.strip("%")) >= 55.0 else "review"
        lines.append(f"| {left} -> {right} | {improve} | {worsen} | {mean_delta} | {decision} |")

    mean_churn = ""
    zigzag_rate = ""
    large_jumps = 0
    if not window.empty:
        churn_vals = []
        zigzags = []
        for _, group in window.groupby("forecast_date_local"):
            group = group.sort_values("as_of_local_dt")
            values = pd.to_numeric(group["point_forecast_tmax_c"], errors="coerce").dropna().to_numpy(dtype=float)
            if len(values) >= 2:
                diffs = np.diff(values)
                churn_vals.extend(np.abs(diffs).tolist())
                if len(diffs) >= 2:
                    zigzags.append(bool(np.any(np.sign(diffs[1:]) != np.sign(diffs[:-1]))))
                large_jumps += int(np.sum(np.abs(diffs) >= 1.5))
        if churn_vals:
            mean_churn = fmt_float(np.mean(churn_vals), 3)
        if zigzags:
            zigzag_rate = fmt_pct(np.mean(zigzags))

    lines.extend(
        [
            "",
            "## 4. Stability",
            f"- Mean churn: `{mean_churn}`",
            f"- Zigzag rate: `{zigzag_rate}`",
            "- Number of unnecessary late rolling updates: `pending validated sample`",
            f"- Days with large revision jumps: `{large_jumps}`",
            "",
            "## 5. Scenario Bias",
            "| Scenario | n | MAE | Bias | Notes |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for scenario in ["clear", "cloudy", "windy", "advection", "unstable"]:
        group = validated[validated["scenario_bucket"] == scenario]
        if group.empty:
            lines.append(f"| {scenario} | 0 |  |  | pending sample |")
            continue
        err = group["error_c"].astype(float)
        lines.append(
            f"| {scenario} | {len(group)} | {fmt_float(err.abs().mean(), 3)} | "
            f"{fmt_float(err.mean(), 3)} | sample from validated rows |"
        )

    lines.extend(
        [
            "",
            "## 6. Data Quality / Source Health",
            "- Days with stale live data: `not auto-counted in this draft`",
            "- Days with fallback source usage: `not auto-counted in this draft`",
            "- Days with required completeness issues: `not auto-counted in this draft`",
            "- Repeated contract violations: `not auto-counted in this draft`",
            "",
            "## 7. Worst Cases This Week",
        ]
    )
    if validated.empty:
        lines.extend(
            [
                "- Largest underforecast: `pending validated sample`",
                "- Largest overforecast: `pending validated sample`",
                "- False peak detections: `pending validated sample`",
                "- Missed late peaks: `pending validated sample`",
            ]
        )
    else:
        validated_sorted = validated.sort_values("error_c")
        under = validated_sorted.iloc[0]
        over = validated_sorted.iloc[-1]
        lines.extend(
            [
                f"- Largest underforecast: `{under['forecast_date_local']} {under['review_stage']} {fmt_float(under['error_c'], 2)}°C`",
                f"- Largest overforecast: `{over['forecast_date_local']} {over['review_stage']} {fmt_float(over['error_c'], 2)}°C`",
                "- False peak detections: `manual late-day review still required`",
                "- Missed late peaks: `manual late-day review still required`",
            ]
        )

    lines.extend(
        [
            "",
            "## 8. Decisions",
            f"- Interval recalibration needed: `{'yes' if not validated.empty and any(validated.groupby('review_stage')['interval_hit'].mean().fillna(0) < 0.7) else 'not enough evidence / no'}`",
            "- Bias-correction update needed: `pending sample`",
            "- Rule updates needed: `pending sample`",
            "- Feature-set experiment needed: `pending sample`",
            "- Full retraining needed: `no`",
            "",
            "## 9. Do Not Touch Yet",
            "- Changes blocked by too little sample: `scenario-level live corrections and weekly bias tables`",
            "- Rare scenarios with insufficient evidence: `cloudy suppression`, `unstable transition day`",
            "",
            "## 10. Backlog For Next Week",
            "- Highest ROI rule fix: `continue collecting validated late-day rolling cases`",
            "- Highest ROI calibration fix: `re-check rolling interval coverage once validated sample exists`",
            "- Highest ROI analysis task: `review 14 -> rolling revisions on finalized days`",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    ensure_runtime_dirs()
    DAILY_REVIEW_DRAFT_PATH.write_text(build_daily_review(), encoding="utf-8")
    WEEKLY_REVIEW_DRAFT_PATH.write_text(build_weekly_review(), encoding="utf-8")
    print(DAILY_REVIEW_DRAFT_PATH)
    print(WEEKLY_REVIEW_DRAFT_PATH)


if __name__ == "__main__":
    main()
