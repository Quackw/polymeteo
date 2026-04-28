#!/usr/bin/env python3
"""
Operational LTAC forecast validation and weekly accuracy reporting.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_runtime_paths import (
    OPERATIONAL_ACTUALS_PATH,
    OPERATIONAL_ALERT_LOG_PATH,
    PUBLISH_HISTORY_PATH,
    QUALITY_ALERT_LOG_PATH,
    VALIDATION_CLOSEOUT_PATH,
    VALIDATION_LOG_PATH,
    WEEKLY_ACCURACY_PATH,
    ensure_runtime_dirs,
)

LOCAL_TZ = ZoneInfo("Europe/Istanbul")

FORECAST_LOG_PATH = ROOT / "reports" / "operational" / "daily_forecast_log.csv"


def ensure_dirs() -> None:
    ensure_runtime_dirs()


def load_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    forecasts = pd.read_csv(FORECAST_LOG_PATH) if FORECAST_LOG_PATH.exists() else pd.DataFrame()
    actuals = pd.read_csv(OPERATIONAL_ACTUALS_PATH) if OPERATIONAL_ACTUALS_PATH.exists() else pd.DataFrame()
    publish_history = pd.read_csv(PUBLISH_HISTORY_PATH) if PUBLISH_HISTORY_PATH.exists() else pd.DataFrame()
    return forecasts, actuals, publish_history


def metric_frame(df: pd.DataFrame, group_cols: List[str]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=group_cols + ["n", "mae_c", "rmse_c", "bias_c", "hit_rate_pm1c", "hit_rate_pm2c"])

    rows: List[Dict[str, object]] = []
    grouped = df.groupby(group_cols, dropna=False, sort=True)
    for keys, group in grouped:
        key_tuple = keys if isinstance(keys, tuple) else (keys,)
        key_map = dict(zip(group_cols, key_tuple))
        error = group["error_c"]
        rows.append(
            {
                **key_map,
                "n": int(len(group)),
                "mae_c": float(error.abs().mean()),
                "rmse_c": float(np.sqrt(np.mean(error.pow(2)))),
                "bias_c": float(error.mean()),
                "hit_rate_pm1c": float((error.abs() <= 1.0).mean()),
                "hit_rate_pm2c": float((error.abs() <= 2.0).mean()),
            }
        )
    return pd.DataFrame(rows).sort_values(group_cols).reset_index(drop=True)


def publish_outcome_label(row: pd.Series) -> str:
    if str(row.get("publish_status")) == "published":
        return "fresh_prediction"
    status = str(row.get("status") or "")
    return {
        "dns_unavailable": "dns_failure",
        "source_unavailable": "source_unavailable",
        "stale": "stale_data",
        "partial": "partial_data",
        "validation_failed": "validation_failure",
        "model_unavailable": "model_unavailable",
        "inference_failed": "inference_failed",
        "publish_blocked": "publish_blocked",
        "invalid/latest_missing": "invalid_latest_missing",
    }.get(status, "status_only_publish")


def prepare_publish_history(publish_history: pd.DataFrame, actuals: pd.DataFrame) -> pd.DataFrame:
    if publish_history.empty:
        return pd.DataFrame()
    history = publish_history.copy()
    history["forecast_date_local"] = pd.to_datetime(history["forecast_date_local"], errors="coerce").dt.date
    history["published_at_dt"] = pd.to_datetime(history["published_at"], errors="coerce")
    history["predicted_daily_temperature"] = pd.to_numeric(history["predicted_daily_temperature"], errors="coerce")
    actual_subset = actuals[["date_local", "actual_tmax_c", "actual_status", "actual_source"]].copy()
    history = history.merge(actual_subset, left_on="forecast_date_local", right_on="date_local", how="left")
    history["validated_actual_available"] = history["actual_status"].astype(str).str.startswith("final") & history["actual_tmax_c"].notna()
    history["error_c"] = np.where(
        (history["publish_status"].astype(str) == "published") & history["validated_actual_available"],
        history["predicted_daily_temperature"] - pd.to_numeric(history["actual_tmax_c"], errors="coerce"),
        np.nan,
    )
    history["publish_outcome"] = history.apply(publish_outcome_label, axis=1)
    return history.sort_values(["forecast_date_local", "published_at_dt"], na_position="last").reset_index(drop=True)


def write_closeout_validation_report(publish_history: pd.DataFrame) -> Dict[str, int]:
    if publish_history.empty:
        VALIDATION_CLOSEOUT_PATH.write_text(
            "# LTAC Closeout Validation\n\n- No publish history is available yet.\n",
            encoding="utf-8",
        )
        return {
            "publish_rows": 0,
            "fresh_published_rows": 0,
            "blocked_rows": 0,
        }

    recent_dates = sorted(
        [d for d in publish_history["forecast_date_local"].dropna().unique().tolist()],
        reverse=True,
    )[:3]
    recent = publish_history[publish_history["forecast_date_local"].isin(recent_dates)].copy()
    counts = recent["publish_outcome"].value_counts(dropna=False).to_dict()

    lines = [
        "# LTAC Closeout Validation",
        "",
        f"- As of local time: `{datetime.now(tz=LOCAL_TZ).strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Publish history rows tracked: `{len(publish_history)}`",
        f"- Fresh published forecasts: `{int((publish_history['publish_status'].astype(str) == 'published').sum())}`",
        f"- Status-only / blocked publishes: `{int((publish_history['publish_status'].astype(str) == 'blocked').sum())}`",
        "",
        "## Recent Publish Outcomes",
    ]
    for key, value in sorted(counts.items()):
        lines.append(f"- `{key}`: `{value}`")
    if not recent_dates:
        lines.append("- No recent forecast dates yet.")
    for forecast_date in recent_dates:
        subset = recent[recent["forecast_date_local"] == forecast_date].copy()
        latest_actual = subset[["actual_tmax_c", "actual_status", "actual_source"]].dropna(how="all").tail(1)
        lines.extend(["", f"## {forecast_date}"])
        if latest_actual.empty:
            lines.append("- Actual closeout: `pending`")
        else:
            row = latest_actual.iloc[-1]
            lines.append(
                f"- Actual closeout: `{row['actual_status']}` via `{row['actual_source']}`"
                + (
                    f", Tmax `{float(row['actual_tmax_c']):.1f}°C`"
                    if pd.notna(row["actual_tmax_c"])
                    else ""
                )
            )
        lines.append("- Publish attempts:")
        for row in subset.itertuples():
            error_text = ""
            if pd.notna(row.error_c):
                error_text = f", error `{row.error_c:+.1f}°C`"
            if pd.notna(row.publish_block_reason):
                reason_value = row.publish_block_reason
            elif pd.notna(row.error_reason):
                reason_value = row.error_reason
            else:
                reason_value = "-"
            lines.append(
                f"  - `{row.published_at}` `{row.checkpoint_local or 'n/a'}` / `{row.publish_outcome}`"
                f": publish `{row.publish_status}`, status `{row.status}`, forecast `{row.predicted_daily_temperature}`"
                f", reason `{reason_value}`{error_text}"
            )
    VALIDATION_CLOSEOUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "publish_rows": int(len(publish_history)),
        "fresh_published_rows": int((publish_history["publish_status"].astype(str) == "published").sum()),
        "blocked_rows": int((publish_history["publish_status"].astype(str) == "blocked").sum()),
    }


def run_validation() -> Dict[str, object]:
    ensure_dirs()
    forecasts, actuals, publish_history = load_frames()
    if forecasts.empty or actuals.empty:
        payload = {
            "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
            "completed_rows": 0,
            "reason": "missing forecast log or actual daily targets",
        }
        WEEKLY_ACCURACY_PATH.write_text(
            "# LTAC Weekly Accuracy\n\n- No completed operational forecasts can be validated yet.\n",
            encoding="utf-8",
        )
        write_closeout_validation_report(prepare_publish_history(publish_history, actuals))
        return payload

    forecasts = forecasts.copy()
    actuals = actuals.copy()
    forecasts["forecast_date_local"] = pd.to_datetime(forecasts["forecast_date_local"], errors="coerce").dt.date
    actuals["date_local"] = pd.to_datetime(actuals["date_local"], errors="coerce").dt.date

    merged = forecasts.merge(
        actuals[["date_local", "actual_tmax_c", "actual_status", "actual_source"]],
        left_on="forecast_date_local",
        right_on="date_local",
        how="left",
    )
    merged["actual_status"] = merged["actual_status"].fillna("pending_no_actual")
    merged["validation_status"] = np.where(
        merged["actual_status"].astype(str).str.startswith("final") & merged["actual_tmax_c"].notna(),
        "validated",
        "pending",
    )
    pending = merged[merged["validation_status"] == "pending"].copy()
    validated = merged[merged["validation_status"] == "validated"].copy()
    publish_tracking = prepare_publish_history(publish_history, actuals)
    publish_summary = write_closeout_validation_report(publish_tracking)

    if validated.empty:
        merged.to_csv(VALIDATION_LOG_PATH, index=False)
        payload = {
            "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
            "completed_rows": 0,
            "pending_rows": int(len(pending)),
            "publish_rows": publish_summary["publish_rows"],
            "blocked_publish_rows": publish_summary["blocked_rows"],
            "reason": "no operational forecast dates have finalized actual Tmax yet",
        }
        lines = [
            "# LTAC Weekly Accuracy",
            "",
            "- Forecast log exists, but no forecast dates have finalized actual `daily_tmax` yet.",
            f"- Pending forecast rows awaiting actuals: `{len(pending)}`",
        ]
        if not publish_tracking.empty:
            lines.extend(
                [
                    "",
                    "## Publish Outcome Tracking",
                    f"- Publish history rows: `{publish_summary['publish_rows']}`",
                    f"- Fresh published forecasts: `{publish_summary['fresh_published_rows']}`",
                    f"- Status-only / blocked publishes: `{publish_summary['blocked_rows']}`",
                ]
            )
        WEEKLY_ACCURACY_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return payload

    validated["point_forecast_tmax_c"] = pd.to_numeric(validated["point_forecast_tmax_c"], errors="coerce")
    validated["actual_tmax_c"] = pd.to_numeric(validated["actual_tmax_c"], errors="coerce")
    validated["error_c"] = validated["point_forecast_tmax_c"] - validated["actual_tmax_c"]
    validated["abs_error_c"] = validated["error_c"].abs()
    validated["forecast_mode"] = validated.get("forecast_mode", pd.Series("", index=validated.index)).fillna("checkpoint_only").replace("", "checkpoint_only")
    validated["checkpoint_local"] = validated["checkpoint_local"].fillna("unknown")

    merged.to_csv(VALIDATION_LOG_PATH, index=False)

    weekly_anchor = pd.Timestamp(validated["forecast_date_local"].max()) - pd.Timedelta(days=6)
    weekly = validated[validated["forecast_date_local"] >= weekly_anchor.date()].copy()

    by_checkpoint = metric_frame(weekly, ["checkpoint_local"])
    by_mode = metric_frame(weekly, ["forecast_mode"])
    by_checkpoint_mode = metric_frame(weekly, ["checkpoint_local", "forecast_mode"])
    worst = weekly.sort_values(["abs_error_c", "forecast_date_local"], ascending=[False, False]).head(5)
    daily_error = (
        weekly.groupby("forecast_date_local", as_index=False)["abs_error_c"]
        .mean()
        .sort_values("forecast_date_local")
        .reset_index(drop=True)
    )
    chart_values = ", ".join(f"{v:.2f}" for v in daily_error["abs_error_c"].tolist())
    chart_labels = ", ".join(str(v) for v in daily_error["forecast_date_local"].tolist())

    lines = [
        "# LTAC Weekly Accuracy",
        "",
        f"- As of local time: `{datetime.now(tz=LOCAL_TZ).strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Validated forecasts in rolling 7-day window: `{len(weekly)}`",
        f"- Unique validated dates in rolling 7-day window: `{weekly['forecast_date_local'].nunique()}`",
        f"- Pending forecast rows awaiting actuals: `{len(pending)}`",
        "",
        "## By Checkpoint",
    ]
    if by_checkpoint.empty:
        lines.append("- No validated checkpoints yet.")
    else:
        for row in by_checkpoint.itertuples():
            lines.append(
                f"- `{row.checkpoint_local}`: n `{row.n}`, MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, hit ±1°C `{row.hit_rate_pm1c:.1%}`, hit ±2°C `{row.hit_rate_pm2c:.1%}`."
            )

    lines.extend(["", "## By Forecast Mode"])
    if by_mode.empty:
        lines.append("- No validated forecast modes yet.")
    else:
        for row in by_mode.itertuples():
            lines.append(
                f"- `{row.forecast_mode}`: n `{row.n}`, MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, hit ±1°C `{row.hit_rate_pm1c:.1%}`, hit ±2°C `{row.hit_rate_pm2c:.1%}`."
            )

    lines.extend(["", "## Weekly Error Chart"])
    if daily_error.empty:
        lines.append("- No validated chart data yet.")
    else:
        lines.extend(
            [
                "```mermaid",
                "xychart-beta",
                '  title "LTAC Weekly Mean Absolute Error"',
                f"  x-axis [{chart_labels}]",
                '  y-axis "Abs Error (C)" 0 --> 5',
                f"  bar [{chart_values}]",
                "```",
            ]
        )

    lines.extend(["", "## Worst Cases"])
    if worst.empty:
        lines.append("- No validated worst cases yet.")
    else:
        for row in worst.itertuples():
            lines.append(
                f"- `{row.forecast_date_local}` `{row.checkpoint_local}` / `{row.forecast_mode}`: forecast `{row.point_forecast_tmax_c:.1f}°C`, actual `{row.actual_tmax_c:.1f}°C`, error `{row.error_c:+.1f}°C`."
            )

    lines.extend(["", "## Operational Notes"])
    if weekly["forecast_date_local"].nunique() < 7:
        lines.append("- Sample is still too small for stable live operational conclusions; keep building the daily log.")
    if "rolling_updater" in set(weekly["forecast_mode"]):
        rolling_subset = weekly[weekly["forecast_mode"] == "rolling_updater"]
        if not rolling_subset.empty:
            lines.append(
                f"- Rolling updater live sample: n `{len(rolling_subset)}`, MAE `{rolling_subset['abs_error_c'].mean():.3f}°C`."
            )
    lines.extend(["", "## Publish Outcome Tracking"])
    if publish_tracking.empty:
        lines.append("- No publish history rows available yet.")
    else:
        weekly_publish_anchor = pd.Timestamp(weekly["forecast_date_local"].max()) - pd.Timedelta(days=6)
        publish_week = publish_tracking[publish_tracking["forecast_date_local"] >= weekly_publish_anchor.date()].copy()
        if publish_week.empty:
            lines.append("- No publish attempts fall inside the rolling 7-day window yet.")
        else:
            for outcome, count in publish_week["publish_outcome"].value_counts(dropna=False).items():
                lines.append(f"- `{outcome}`: `{int(count)}`")
            blocked = publish_week[publish_week["publish_status"].astype(str) == "blocked"].copy()
            if not blocked.empty:
                top_reasons = blocked["publish_block_reason"].fillna(blocked["error_reason"]).fillna("-").value_counts().head(5)
                lines.append("- Top blocked reasons:")
                for reason, count in top_reasons.items():
                    lines.append(f"  - `{reason}`: `{int(count)}`")

    WEEKLY_ACCURACY_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    quality_alerts: List[Dict[str, object]] = []
    sla_targets = {
        "12:00": 1.5,
        "14:00": 1.0,
        "rolling_updater": 1.0,
    }
    for row in by_checkpoint.itertuples():
        target = sla_targets.get(str(row.checkpoint_local))
        if target is not None and row.n >= 3 and row.mae_c > target:
            quality_alerts.append(
                {
                    "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
                    "scope": "checkpoint_weekly_accuracy",
                    "checkpoint_local": row.checkpoint_local,
                    "mae_c": round(float(row.mae_c), 3),
                    "target_mae_c": target,
                    "message": f"Weekly MAE for {row.checkpoint_local} degraded above target.",
                }
            )
    for row in by_mode.itertuples():
        target = sla_targets.get(str(row.forecast_mode))
        if target is not None and row.n >= 3 and row.mae_c > target:
            quality_alerts.append(
                {
                    "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
                    "scope": "forecast_mode_weekly_accuracy",
                    "forecast_mode": row.forecast_mode,
                    "mae_c": round(float(row.mae_c), 3),
                    "target_mae_c": target,
                    "message": f"Weekly MAE for {row.forecast_mode} degraded above target.",
                }
            )
    if quality_alerts:
        with QUALITY_ALERT_LOG_PATH.open("a", encoding="utf-8") as fh:
            for row in quality_alerts:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        with OPERATIONAL_ALERT_LOG_PATH.open("a", encoding="utf-8") as fh:
            for row in quality_alerts:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {
        "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
        "completed_rows": int(len(validated)),
        "weekly_rows": int(len(weekly)),
        "validated_dates": int(validated["forecast_date_local"].nunique()),
        "pending_rows": int(len(pending)),
        "publish_rows": publish_summary["publish_rows"],
        "blocked_publish_rows": publish_summary["blocked_rows"],
        "fresh_published_rows": publish_summary["fresh_published_rows"],
        "quality_alerts": len(quality_alerts),
    }


def main() -> None:
    payload = run_validation()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
