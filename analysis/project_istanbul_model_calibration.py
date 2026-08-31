from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Istanbul LTFM day-ahead Tmax model calibration.

This is a shadow/readiness layer only.  It reads Istanbul archive outputs and
Open-Meteo historical forecast snapshots, then writes operator evidence reports.
It does not touch runtime truth, thresholds, alerts, Telegram routing, or
settlement contracts.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from project_paths import BASE_DIR
from core.project_runtime import fetch_text


ISTANBUL_DAILY_MAX_PATH = Path("reports/analysis/istanbul_daily_max_series.csv")
RAW_FORECAST_PATH = Path("data/raw/open_meteo_ltfm_previous_runs_day1_latest.json")

MODEL_CALIBRATION_PATH = Path("reports/analysis/istanbul_model_calibration.csv")
MODEL_CORRECTIONS_PATH = Path("reports/analysis/istanbul_model_corrections.csv")
MODEL_SUMMARY_PATH = Path("reports/analysis/istanbul_model_calibration_summary.md")
MODEL_DECISION_PATH = Path("reports/analysis/istanbul_model_decision.md")
MODEL_READINESS_PATH = Path("reports/analysis/istanbul_model_calibration_readiness.md")

LTFM_LATITUDE = 41.2753
LTFM_LONGITUDE = 28.7519
DAY_WINDOW_START_UTC = 5
DAY_WINDOW_END_UTC = 18
MIN_GROUP_N = 5

MODEL_FIELDS = {
    "gfs": "temperature_2m_previous_day1_gfs_seamless",
    "ecmwf": "temperature_2m_previous_day1_ecmwf_ifs025",
}


def run_istanbul_model_calibration(repo_root: Optional[Path] = None, fetch_if_missing: bool = False) -> Dict[str, Any]:
    root = repo_root or BASE_DIR
    daily_rows = load_csv_rows(root / ISTANBUL_DAILY_MAX_PATH)
    if not daily_rows:
        outputs = write_blocked_outputs(root, "Istanbul daily Tmax archive is missing or empty.")
        return {"status": "BLOCKED_ARCHIVE_MISSING", "matched_rows": 0, "outputs": outputs}

    forecast_path = root / RAW_FORECAST_PATH
    if fetch_if_missing and (not forecast_path.exists() or forecast_path.stat().st_size == 0):
        start_date, end_date = default_forecast_window(daily_rows)
        payload = fetch_open_meteo_previous_runs(start_date, end_date)
        if payload:
            write_json(forecast_path, payload)

    payload = load_json(forecast_path)
    if not payload:
        outputs = write_blocked_outputs(
            root,
            "Open-Meteo previous-runs forecast snapshot is missing. Run with --fetch to collect it.",
        )
        return {"status": "BLOCKED_FORECAST_SNAPSHOTS_MISSING", "matched_rows": 0, "outputs": outputs}

    forecasts = build_forecast_tmax_by_date(payload)
    matrix = build_calibration_matrix(daily_rows, forecasts)
    corrections = grouped_metric_rows(matrix)
    decision = choose_model(matrix)

    outputs = {
        "calibration": root / MODEL_CALIBRATION_PATH,
        "corrections": root / MODEL_CORRECTIONS_PATH,
        "summary": root / MODEL_SUMMARY_PATH,
        "decision": root / MODEL_DECISION_PATH,
        "readiness": root / MODEL_READINESS_PATH,
    }
    write_csv(outputs["calibration"], matrix)
    write_csv(outputs["corrections"], corrections)
    write_text(outputs["summary"], render_summary(matrix, corrections, decision, forecast_path))
    write_text(outputs["decision"], render_decision(decision, corrections))
    write_text(outputs["readiness"], render_readiness(matrix, decision, forecast_path))
    return {"status": "OK" if matrix else "NO_MATCHED_ROWS", "matched_rows": len(matrix), "decision": decision, "outputs": outputs}


def fetch_open_meteo_previous_runs(start_date: str, end_date: str) -> Dict[str, Any]:
    params = {
        "latitude": LTFM_LATITUDE,
        "longitude": LTFM_LONGITUDE,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m,temperature_2m_previous_day1",
        "models": "gfs_seamless,ecmwf_ifs025",
        "timezone": "UTC",
    }
    url = "https://historical-forecast-api.open-meteo.com/v1/forecast?" + urlencode(params)
    text = fetch_text(url, timeout=30, retries=1, retry_delay=1, source="IstanbulModelCalibration")
    if not text:
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def default_forecast_window(daily_rows: Sequence[Dict[str, Any]], days: int = 94) -> Tuple[str, str]:
    dates = []
    for row in daily_rows:
        day = str(row.get("date") or "")
        if not day:
            continue
        if row_is_low_coverage(row):
            continue
        try:
            dates.append(date.fromisoformat(day))
        except ValueError:
            continue
    if not dates:
        today = date.today()
        return (today - timedelta(days=days - 1)).isoformat(), today.isoformat()
    end_date = max(dates)
    start_date = end_date - timedelta(days=days - 1)
    return start_date.isoformat(), end_date.isoformat()


def build_forecast_tmax_by_date(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    parsed_times: List[Optional[datetime]] = []
    for text in times:
        try:
            parsed_times.append(datetime.fromisoformat(str(text)).replace(tzinfo=timezone.utc))
        except ValueError:
            parsed_times.append(None)

    output: Dict[str, Dict[str, Any]] = defaultdict(dict)
    for model, field in MODEL_FIELDS.items():
        values = hourly.get(field) if isinstance(hourly.get(field), list) else []
        grouped: Dict[str, List[float]] = defaultdict(list)
        grouped_times: Dict[str, List[str]] = defaultdict(list)
        for idx, timestamp in enumerate(parsed_times):
            if timestamp is None or idx >= len(values) or not in_day_window(timestamp):
                continue
            value = safe_float(values[idx])
            if value is None:
                continue
            day = timestamp.date().isoformat()
            grouped[day].append(value)
            grouped_times[day].append(timestamp.strftime("%Y-%m-%dT%H:%MZ"))
        for day, temps in grouped.items():
            tmax = max(temps)
            max_index = temps.index(tmax)
            output[day][f"{model}_tmax_forecast"] = round(tmax, 2)
            output[day][f"{model}_forecast_hour_count"] = len(temps)
            output[day][f"{model}_tmax_time_utc"] = grouped_times[day][max_index]
    return dict(output)


def build_calibration_matrix(
    daily_rows: Sequence[Dict[str, Any]],
    forecasts: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for actual in daily_rows:
        if row_is_low_coverage(actual):
            continue
        day = str(actual.get("date") or "")
        actual_tmax = safe_float(actual.get("tmax_ltfm"))
        forecast = forecasts.get(day, {})
        if not day or actual_tmax is None or not forecast:
            continue
        gfs = safe_float(forecast.get("gfs_tmax_forecast"))
        ecmwf = safe_float(forecast.get("ecmwf_tmax_forecast"))
        if gfs is None and ecmwf is None:
            continue
        rows.append(
            {
                "date": day,
                "month": day[5:7],
                "season": season_for_month(int(day[5:7])),
                "day_regime": actual.get("day_regime") or "",
                "actual_tmax_ltfm": fmt(actual_tmax, 2),
                "hour_of_max_local": actual.get("hour_of_max_local") or "",
                "gfs_tmax_forecast": fmt(gfs, 2),
                "gfs_error_forecast_minus_actual": fmt(gfs - actual_tmax, 2) if gfs is not None else "",
                "gfs_abs_error": fmt(abs(gfs - actual_tmax), 2) if gfs is not None else "",
                "gfs_forecast_hour_count": forecast.get("gfs_forecast_hour_count", ""),
                "gfs_tmax_time_utc": forecast.get("gfs_tmax_time_utc", ""),
                "ecmwf_tmax_forecast": fmt(ecmwf, 2),
                "ecmwf_error_forecast_minus_actual": fmt(ecmwf - actual_tmax, 2) if ecmwf is not None else "",
                "ecmwf_abs_error": fmt(abs(ecmwf - actual_tmax), 2) if ecmwf is not None else "",
                "ecmwf_forecast_hour_count": forecast.get("ecmwf_forecast_hour_count", ""),
                "ecmwf_tmax_time_utc": forecast.get("ecmwf_tmax_time_utc", ""),
                "source": "open_meteo_previous_runs_day1",
            }
        )
    return rows


def metric_summary(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = [safe_float(row.get(f"{model}_error_forecast_minus_actual")) for row in rows]
    errors = [value for value in errors if value is not None]
    if not errors:
        return {"model": model, "n": 0}
    abs_errors = [abs(error) for error in errors]
    return {
        "model": model,
        "n": len(errors),
        "mae": round(mean(abs_errors), 3),
        "bias_forecast_minus_actual": round(mean(errors), 3),
        "rmse": round(math.sqrt(mean(error * error for error in errors)), 3),
        "hit_rate_1c": round(sum(1 for error in errors if abs(error) <= 1.0) / len(errors), 4),
        "hit_rate_05c": round(sum(1 for error in errors if abs(error) <= 0.5) / len(errors), 4),
    }


def grouped_metric_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for group_name in ("month", "season", "day_regime"):
        keys = sorted({str(row.get(group_name) or "") for row in rows if row.get(group_name)})
        for key in keys:
            subset = [row for row in rows if str(row.get(group_name) or "") == key]
            for model in ("gfs", "ecmwf"):
                metrics = metric_summary(subset, model)
                if not metrics.get("n"):
                    continue
                bias = float(metrics.get("bias_forecast_minus_actual") or 0.0)
                output.append(
                    {
                        "group": group_name,
                        "value": key,
                        "model": model,
                        "n": metrics.get("n"),
                        "mae": metrics.get("mae"),
                        "bias_forecast_minus_actual": metrics.get("bias_forecast_minus_actual"),
                        "correction_c": round(-bias, 3),
                        "rmse": metrics.get("rmse"),
                        "hit_rate_1c": metrics.get("hit_rate_1c"),
                        "hit_rate_05c": metrics.get("hit_rate_05c"),
                        "status": "usable" if int(metrics.get("n") or 0) >= MIN_GROUP_N else "low_sample",
                    }
                )
    return output


def choose_model(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    gfs = metric_summary(rows, "gfs")
    ecmwf = metric_summary(rows, "ecmwf")
    if not gfs.get("n") and not ecmwf.get("n"):
        return {"decision": "NO_MODEL", "reason": "no matched forecast rows", "gfs": gfs, "ecmwf": ecmwf}
    if not ecmwf.get("n"):
        return {"decision": "GFS_ONLY_SHADOW", "reason": "ECMWF rows unavailable", "gfs": gfs, "ecmwf": ecmwf}
    if not gfs.get("n"):
        return {"decision": "ECMWF_ONLY_SHADOW", "reason": "GFS rows unavailable", "gfs": gfs, "ecmwf": ecmwf}
    gap = float(gfs["mae"]) - float(ecmwf["mae"])
    if abs(gap) <= 0.15:
        decision = "WEIGHTED_CONSENSUS_SHADOW"
        reason = "GFS and ECMWF MAE are close; use a cautious consensus for Istanbul support."
    elif gap > 0:
        decision = "ECMWF_PRIMARY_SHADOW"
        reason = "ECMWF has lower MAE in the available Istanbul previous-runs window."
    else:
        decision = "GFS_PRIMARY_SHADOW"
        reason = "GFS has lower MAE in the available Istanbul previous-runs window."
    return {"decision": decision, "reason": reason, "gfs": gfs, "ecmwf": ecmwf}


def render_summary(
    rows: Sequence[Dict[str, Any]],
    corrections: Sequence[Dict[str, Any]],
    decision: Dict[str, Any],
    forecast_path: Path,
) -> str:
    gfs = decision.get("gfs") or metric_summary(rows, "gfs")
    ecmwf = decision.get("ecmwf") or metric_summary(rows, "ecmwf")
    date_range = f"{rows[0].get('date')}->{rows[-1].get('date')}" if rows else "none"
    april_rows = [row for row in rows if row.get("month") == "04"]
    april_gfs = metric_summary(april_rows, "gfs")
    april_ecmwf = metric_summary(april_rows, "ecmwf")
    return "\n".join(
        [
            "# Istanbul Model Calibration Summary",
            "",
            "Scope: LTFM day-ahead Tmax calibration against the archive-ready Istanbul daily Tmax series.",
            "",
            f"- Forecast source: `{forecast_path}`.",
            f"- Matched date range: **{date_range}**.",
            f"- Matrix rows: **{len(rows)}**.",
            "- Window: 05:00-18:00 UTC, matching the Istanbul archive Tmax window.",
            "",
            "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            metric_line("GFS", gfs),
            metric_line("ECMWF", ecmwf),
            "",
            "April slice:",
            "",
            "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            metric_line("GFS", april_gfs),
            metric_line("ECMWF", april_ecmwf),
            "",
            f"Decision: **{decision.get('decision')}**.",
            "",
            f"Reason: {decision.get('reason')}",
            "",
            "Readiness note:",
            "",
            "- This closes the first Istanbul model-calibration pass for the available Open-Meteo Previous Runs window.",
            "- It is **not** a full 2-3 year model archive; deeper TIGGE/ECMWF archive work is still needed before trading use.",
            "- Istanbul remains blocked from trading readiness until settlement station evidence exists.",
        ]
    ) + "\n"


def render_decision(decision: Dict[str, Any], corrections: Sequence[Dict[str, Any]]) -> str:
    usable = [row for row in corrections if row.get("status") == "usable"]
    return "\n".join(
        [
            "# Istanbul Model Decision",
            "",
            f"Decision: **{decision.get('decision')}**.",
            "",
            f"Reason: {decision.get('reason')}",
            "",
            "Operational use:",
            "",
            "- Use only as a shadow/support calibration layer for Istanbul cards and network readiness.",
            "- Do not use it as settlement truth or as a market decision source.",
            "- Apply corrections only when the group row is marked `usable`.",
            "",
            f"Usable correction rows: **{len(usable)}**.",
        ]
    ) + "\n"


def render_readiness(rows: Sequence[Dict[str, Any]], decision: Dict[str, Any], forecast_path: Path) -> str:
    status = "PARTIAL-CLOSED" if rows else "BLOCKED"
    return "\n".join(
        [
            "# Istanbul Model Calibration Readiness",
            "",
            f"- Status: `{status}`.",
            f"- Matched rows: `{len(rows)}`.",
            f"- Forecast snapshot: `{forecast_path}`.",
            f"- Decision: `{decision.get('decision')}`.",
            "",
            "Meaning:",
            "",
            "- Istanbul now has archive + first-pass model calibration if matched rows are present.",
            "- This is enough for paper-readiness discussion, not trading-readiness.",
            "- Settlement remains `UNKNOWN` unless Polymarket Istanbul closed markets are found and verified.",
        ]
    ) + "\n"


def write_blocked_outputs(root: Path, reason: str) -> Dict[str, Path]:
    outputs = {
        "summary": root / MODEL_SUMMARY_PATH,
        "decision": root / MODEL_DECISION_PATH,
        "readiness": root / MODEL_READINESS_PATH,
    }
    text = "\n".join(
        [
            "# Istanbul Model Calibration Summary",
            "",
            "Status: **BLOCKED**.",
            "",
            f"Reason: {reason}",
            "",
            "No synthetic model calibration was created.",
        ]
    ) + "\n"
    write_text(outputs["summary"], text)
    write_text(outputs["decision"], text.replace("Summary", "Decision"))
    write_text(outputs["readiness"], text.replace("Summary", "Readiness"))
    return outputs


def in_day_window(timestamp_utc: datetime) -> bool:
    return DAY_WINDOW_START_UTC <= timestamp_utc.hour <= DAY_WINDOW_END_UTC


def row_is_low_coverage(row: Dict[str, Any]) -> bool:
    return str(row.get("low_coverage_flag") or "").strip().lower() in {"true", "1", "yes"}


def season_for_month(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def metric_line(label: str, metrics: Dict[str, Any]) -> str:
    return (
        f"| {label} | {metrics.get('n', 0)} | {fmt(metrics.get('mae'), 3)} | "
        f"{fmt(metrics.get('bias_forecast_minus_actual'), 3)} | {fmt(metrics.get('rmse'), 3)} | "
        f"{fmt(metrics.get('hit_rate_1c'), 3)} | {fmt(metrics.get('hit_rate_05c'), 3)} |"
    )


def safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == "M":
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_json(path: Path) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    import sys

    result = run_istanbul_model_calibration(fetch_if_missing="--fetch" in sys.argv)
    print(
        "Istanbul model calibration: "
        f"status={result.get('status')} matched_rows={result.get('matched_rows')} "
        f"decision={(result.get('decision') or {}).get('decision', '')}"
    )
