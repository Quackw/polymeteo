from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris Tmin day-ahead model calibration against LFPB observations.

The calibration source is Open-Meteo Previous Runs API, using
`temperature_2m_previous_day1_*` as the day-ahead forecast proxy.  This is a
shadow/operator layer only; it does not alter live truth, settlement, or alerts.
"""

import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


FORECAST_RAW_PATH = Path("data/night_markets/paris/raw/open_meteo_previous_runs_lfpb_day1_2026-01-24_2026-04-26.json")
PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")

PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH = Path("reports/analysis/paris_tmin_model_calibration_matrix.csv")
PARIS_TMIN_GFS_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_gfs_calibration.csv")
PARIS_TMIN_ECMWF_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_ecmwf_calibration.csv")
PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmin_model_calibration_summary.md")
PARIS_TMIN_MODEL_CORRECTIONS_PATH = Path("reports/analysis/paris_tmin_model_corrections.csv")
PARIS_TMIN_MODEL_DECISION_PATH = Path("reports/analysis/paris_tmin_model_decision.md")

MARKET_NIGHT_START_HOUR_UTC = 22
MARKET_NIGHT_END_HOUR_UTC = 6
MIN_GROUP_N = 5

MODEL_FIELDS = {
    "gfs": "temperature_2m_previous_day1_gfs_seamless",
    "ecmwf": "temperature_2m_previous_day1_ecmwf_ifs025",
}


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_previous_runs_payload(path: Path = FORECAST_RAW_PATH) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def build_forecast_tmin_by_market_date(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    output: Dict[str, Dict[str, Any]] = defaultdict(dict)

    parsed_times: List[Optional[datetime]] = []
    for text in times:
        try:
            parsed_times.append(datetime.fromisoformat(str(text)).replace(tzinfo=timezone.utc))
        except ValueError:
            parsed_times.append(None)

    for model, field in MODEL_FIELDS.items():
        values = hourly.get(field) if isinstance(hourly.get(field), list) else []
        grouped: Dict[str, List[float]] = defaultdict(list)
        grouped_times: Dict[str, List[str]] = defaultdict(list)
        for idx, timestamp in enumerate(parsed_times):
            if timestamp is None or idx >= len(values):
                continue
            if not in_market_night_window(timestamp):
                continue
            value = _safe_float(values[idx])
            if value is None:
                continue
            market_date = market_date_for_night_window(timestamp)
            grouped[market_date].append(value)
            grouped_times[market_date].append(timestamp.strftime("%Y-%m-%dT%H:%MZ"))
        for market_date, temps in grouped.items():
            forecast_tmin = min(temps)
            output[market_date][f"{model}_tmin_forecast"] = round(forecast_tmin, 2)
            output[market_date][f"{model}_forecast_hour_count"] = len(temps)
            min_index = temps.index(forecast_tmin)
            output[market_date][f"{model}_tmin_time_utc"] = grouped_times[market_date][min_index]
    return dict(output)


def build_calibration_matrix(
    archive_rows: Sequence[Dict[str, Any]],
    forecast_by_date: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for archive in archive_rows:
        market_date = str(archive.get("market_date") or "")
        forecast = forecast_by_date.get(market_date, {})
        actual = _safe_float(archive.get("tmin_c"))
        if not market_date or actual is None:
            continue
        gfs = _safe_float(forecast.get("gfs_tmin_forecast"))
        ecmwf = _safe_float(forecast.get("ecmwf_tmin_forecast"))
        if gfs is None and ecmwf is None:
            continue
        rows.append(
            {
                "date": market_date,
                "month": market_date[5:7],
                "night_type": archive.get("night_type") or "",
                "actual_tmin_lfpb": _fmt(actual, 2),
                "actual_bucket": archive.get("tmin_bucket") or "",
                "gfs_tmin_forecast": _fmt(gfs, 2),
                "gfs_error_forecast_minus_actual": _fmt(gfs - actual, 2) if gfs is not None else "",
                "gfs_abs_error": _fmt(abs(gfs - actual), 2) if gfs is not None else "",
                "gfs_forecast_hour_count": forecast.get("gfs_forecast_hour_count", ""),
                "gfs_tmin_time_utc": forecast.get("gfs_tmin_time_utc", ""),
                "ecmwf_tmin_forecast": _fmt(ecmwf, 2),
                "ecmwf_error_forecast_minus_actual": _fmt(ecmwf - actual, 2) if ecmwf is not None else "",
                "ecmwf_abs_error": _fmt(abs(ecmwf - actual), 2) if ecmwf is not None else "",
                "ecmwf_forecast_hour_count": forecast.get("ecmwf_forecast_hour_count", ""),
                "ecmwf_tmin_time_utc": forecast.get("ecmwf_tmin_time_utc", ""),
                "source": "open_meteo_previous_runs_day1",
            }
        )
    return rows


def model_rows(matrix_rows: Sequence[Dict[str, Any]], model: str) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for row in matrix_rows:
        forecast = row.get(f"{model}_tmin_forecast")
        if forecast in ("", None):
            continue
        output.append(
            {
                "date": row.get("date"),
                "month": row.get("month"),
                "night_type": row.get("night_type"),
                "model": model,
                "forecast_tmin": forecast,
                "actual_tmin_lfpb": row.get("actual_tmin_lfpb"),
                "error_forecast_minus_actual": row.get(f"{model}_error_forecast_minus_actual"),
                "abs_error": row.get(f"{model}_abs_error"),
                "forecast_hour_count": row.get(f"{model}_forecast_hour_count"),
                "forecast_tmin_time_utc": row.get(f"{model}_tmin_time_utc"),
                "source": row.get("source"),
            }
        )
    return output


def metric_summary(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = [_safe_float(row.get(f"{model}_error_forecast_minus_actual")) for row in rows]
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
    for group_name in ("month", "night_type"):
        keys = sorted({str(row.get(group_name) or "") for row in rows if row.get(group_name)})
        for key in keys:
            subset = [row for row in rows if str(row.get(group_name) or "") == key]
            for model in ("gfs", "ecmwf"):
                metrics = metric_summary(subset, model)
                if not metrics.get("n"):
                    continue
                output.append(
                    {
                        "group": group_name,
                        "value": key,
                        "model": model,
                        "n": metrics.get("n"),
                        "mae": metrics.get("mae"),
                        "bias_forecast_minus_actual": metrics.get("bias_forecast_minus_actual"),
                        "correction_c": round(-float(metrics.get("bias_forecast_minus_actual")), 3),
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
        return {"decision": "NO_MODEL", "reason": "no matched forecast rows"}
    if not ecmwf.get("n"):
        return {"decision": "GFS_ONLY_SHADOW", "reason": "ECMWF rows unavailable", "gfs": gfs, "ecmwf": ecmwf}
    if not gfs.get("n"):
        return {"decision": "ECMWF_ONLY_SHADOW", "reason": "GFS rows unavailable", "gfs": gfs, "ecmwf": ecmwf}
    gap = float(gfs["mae"]) - float(ecmwf["mae"])
    if abs(gap) <= 0.15:
        decision = "WEIGHTED_CONSENSUS_SHADOW"
        reason = "GFS and ECMWF MAE are close; use consensus until more resolved Paris Tmin nights arrive"
    elif gap > 0:
        decision = "ECMWF_PRIMARY_SHADOW"
        reason = "ECMWF has lower MAE in the available previous-runs window"
    else:
        decision = "GFS_PRIMARY_SHADOW"
        reason = "GFS has lower MAE in the available previous-runs window"
    return {"decision": decision, "reason": reason, "gfs": gfs, "ecmwf": ecmwf}


def render_calibration_summary(rows: Sequence[Dict[str, Any]], corrections: Sequence[Dict[str, Any]], decision: Dict[str, Any]) -> str:
    gfs = decision.get("gfs") or metric_summary(rows, "gfs")
    ecmwf = decision.get("ecmwf") or metric_summary(rows, "ecmwf")
    date_range = ""
    if rows:
        date_range = f"{rows[0].get('date')}->{rows[-1].get('date')}"
    lines = [
        "# Paris Tmin Model Calibration Summary",
        "",
        "Calibration source: Open-Meteo Previous Runs API, using `temperature_2m_previous_day1_*` as the day-ahead forecast proxy.",
        "",
        f"- Matched date range: **{date_range or 'none'}**.",
        f"- Matrix rows: **{len(rows)}**.",
        "",
        "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        _metric_line("GFS", gfs),
        _metric_line("ECMWF", ecmwf),
        "",
        "April / night-type corrections are written to `paris_tmin_model_corrections.csv`.",
        "",
        f"Decision: **{decision.get('decision')}**.",
        "",
        f"Reason: {decision.get('reason')}.",
        "",
        "Gate status:",
        "",
        "- This closes the `forecast snapshots missing` blocker only for the available Previous Runs window.",
        "- It does **not** create a 2-3 year GFS/ECMWF calibration; that would require TIGGE/ECMWF archive or another forecast-run archive.",
        "- Paris Tmin remains below full `TRADING-READY` until settlement verification also reaches 7-10 closed markets.",
    ]
    return "\n".join(lines) + "\n"


def render_model_decision(decision: Dict[str, Any], corrections: Sequence[Dict[str, Any]]) -> str:
    usable_corrections = [row for row in corrections if row.get("status") == "usable"]
    lines = [
        "# Paris Tmin Model Decision",
        "",
        f"Decision: **{decision.get('decision')}**.",
        "",
        f"Reason: {decision.get('reason')}.",
        "",
        "Operational use:",
        "",
        "- Use model output as a support layer for night-card reasoning and operator edge checks.",
        "- Do not let model output override LFPB settlement reconstruction.",
        "- Apply month/night-type corrections only when the correction row has `status=usable`.",
        "- If model and LFPB/live observation conflict after the night has started, live LFPB wins.",
        "",
        f"Usable correction rows: **{len(usable_corrections)}**.",
        "",
        "Promotion note:",
        "",
        "This block can be marked as `PARTIAL-CLOSED`: we now have day-ahead GFS/ECMWF calibration for the available Open-Meteo Previous Runs window, but not for the full 2-3 year archive.",
    ]
    return "\n".join(lines) + "\n"


def write_paris_tmin_forecast_calibration_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    archive_rows = load_csv_rows(root / PARIS_TMIN_ARCHIVE_PATH)
    payload = load_previous_runs_payload(root / FORECAST_RAW_PATH)
    forecast_by_date = build_forecast_tmin_by_market_date(payload)
    matrix = build_calibration_matrix(archive_rows, forecast_by_date)
    corrections = grouped_metric_rows(matrix)
    decision = choose_model(matrix)

    outputs = {
        "matrix_path": root / PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH,
        "gfs_calibration_path": root / PARIS_TMIN_GFS_CALIBRATION_PATH,
        "ecmwf_calibration_path": root / PARIS_TMIN_ECMWF_CALIBRATION_PATH,
        "summary_path": root / PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH,
        "corrections_path": root / PARIS_TMIN_MODEL_CORRECTIONS_PATH,
        "decision_path": root / PARIS_TMIN_MODEL_DECISION_PATH,
    }
    _write_csv(outputs["matrix_path"], matrix)
    _write_csv(outputs["gfs_calibration_path"], model_rows(matrix, "gfs"))
    _write_csv(outputs["ecmwf_calibration_path"], model_rows(matrix, "ecmwf"))
    _write_csv(outputs["corrections_path"], corrections)
    _write_text(outputs["summary_path"], render_calibration_summary(matrix, corrections, decision))
    _write_text(outputs["decision_path"], render_model_decision(decision, corrections))
    return outputs


def market_date_for_night_window(timestamp_utc: datetime) -> str:
    if timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC:
        return (timestamp_utc.date() + timedelta(days=1)).isoformat()
    return timestamp_utc.date().isoformat()


def in_market_night_window(timestamp_utc: datetime) -> bool:
    return timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC or timestamp_utc.hour < MARKET_NIGHT_END_HOUR_UTC or (
        timestamp_utc.hour == MARKET_NIGHT_END_HOUR_UTC and timestamp_utc.minute == 0
    )


def _metric_line(label: str, metrics: Dict[str, Any]) -> str:
    return (
        f"| {label} | {metrics.get('n', 0)} | {_fmt(metrics.get('mae'), 3)} | "
        f"{_fmt(metrics.get('bias_forecast_minus_actual'), 3)} | {_fmt(metrics.get('rmse'), 3)} | "
        f"{_fmt(metrics.get('hit_rate_1c'), 3)} | {_fmt(metrics.get('hit_rate_05c'), 3)} |"
    )


def _safe_float(value: Any) -> Optional[float]:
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


def _fmt(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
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


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


__all__ = [
    "build_calibration_matrix",
    "build_forecast_tmin_by_market_date",
    "choose_model",
    "grouped_metric_rows",
    "metric_summary",
    "write_paris_tmin_forecast_calibration_outputs",
]
