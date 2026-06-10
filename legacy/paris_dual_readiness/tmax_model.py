"""Tmax regime statistics and model calibration helpers for Paris dual readiness."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, List, Sequence

from legacy.paris_dual_readiness.calendar import in_day_window
from legacy.paris_dual_readiness.io_format import _safe_float, fmt, present_floats, present_local_hours, top_counter
from legacy.paris_dual_readiness.paths import MODEL_FIELDS


def build_tmax_regime_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("low_coverage_flag")) != "true":
            grouped[str(row.get("day_regime") or "unknown")].append(row)
    output = []
    for regime, subset in sorted(grouped.items()):
        tmax_values = present_floats(row.get("tmax_lfpb") for row in subset)
        peak_hours = present_local_hours(row.get("hour_of_max_local") for row in subset)
        output.append(
            {
                "day_regime": regime,
                "day_count": len(subset),
                "avg_tmax_lfpb": fmt(mean(tmax_values) if tmax_values else None, 2),
                "std_tmax_lfpb": fmt(pstdev(tmax_values) if len(tmax_values) > 1 else 0, 2),
                "typical_peak_hour_local": fmt(mean(peak_hours) if peak_hours else None, 2),
                "top_months": top_counter(row.get("month") for row in subset),
            }
        )
    return output


def build_tmax_seasonal_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("low_coverage_flag")) != "true":
            grouped[str(row.get("season") or "unknown")].append(row)
    output = []
    for season, subset in sorted(grouped.items()):
        values = present_floats(row.get("tmax_lfpb") for row in subset)
        peak_hours = present_local_hours(row.get("hour_of_max_local") for row in subset)
        regimes = Counter(str(row.get("day_regime") or "unknown") for row in subset)
        output.append(
            {
                "season": season,
                "day_count": len(subset),
                "avg_tmax": fmt(mean(values) if values else None, 2),
                "min_tmax": fmt(min(values) if values else None, 2),
                "max_tmax": fmt(max(values) if values else None, 2),
                "std_tmax": fmt(pstdev(values) if len(values) > 1 else 0, 2),
                "typical_peak_hour_local": fmt(mean(peak_hours) if peak_hours else None, 2),
                "dominant_regime": regimes.most_common(1)[0][0] if regimes else "",
            }
        )
    return output


def load_previous_runs_payload(path: Path) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def build_tmax_model_calibration(tmax_rows: Sequence[Dict[str, Any]], payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    forecasts = build_forecast_tmax_by_date(payload)
    rows: List[Dict[str, Any]] = []
    for actual in tmax_rows:
        if str(actual.get("low_coverage_flag")) == "true":
            continue
        day = str(actual.get("date") or "")
        forecast = forecasts.get(day, {})
        actual_tmax = _safe_float(actual.get("tmax_lfpb"))
        if actual_tmax is None or not forecast:
            continue
        row: Dict[str, Any] = {
            "date": day,
            "actual_tmax_lfpb": fmt(actual_tmax, 2),
            "day_regime": actual.get("day_regime", ""),
            "season": actual.get("season", ""),
            "month": actual.get("month", ""),
            "source": "open_meteo_previous_runs_day1",
        }
        for model in ("gfs", "ecmwf"):
            value = _safe_float(forecast.get(f"{model}_tmax_forecast"))
            row[f"{model}_tmax_forecast"] = fmt(value, 2)
            row[f"error_{model}"] = fmt(value - actual_tmax, 2) if value is not None else ""
            row[f"abs_error_{model}"] = fmt(abs(value - actual_tmax), 2) if value is not None else ""
            row[f"{model}_hour_count"] = forecast.get(f"{model}_forecast_hour_count", "")
        rows.append(row)
    return rows


def build_tmax_source_aware_model_calibration(
    source_aligned_rows: Sequence[Dict[str, Any]],
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    forecasts = build_forecast_tmax_by_date(payload)
    rows: List[Dict[str, Any]] = []
    for actual in source_aligned_rows:
        if str(actual.get("source_aligned_status")) != "ready":
            continue
        if str(actual.get("market_event_closed")) != "True":
            continue
        day = str(actual.get("date") or "")
        forecast = forecasts.get(day, {})
        actual_tmax = _safe_float(actual.get("source_aligned_tmax"))
        if actual_tmax is None or not forecast:
            continue
        row: Dict[str, Any] = {
            "date": day,
            "settlement_station": actual.get("settlement_station", ""),
            "actual_tmax_source_aligned": fmt(actual_tmax, 2),
            "support_tmax": actual.get("support_tmax", ""),
            "source_aligned_bucket": actual.get("source_aligned_bucket", ""),
            "day_regime": actual.get("day_regime", ""),
            "season": actual.get("season", ""),
            "month": actual.get("month", ""),
            "source": "open_meteo_previous_runs_day1;actual_station_from_market_note",
        }
        for model in ("gfs", "ecmwf"):
            value = _safe_float(forecast.get(f"{model}_tmax_forecast"))
            row[f"{model}_tmax_forecast"] = fmt(value, 2)
            row[f"error_{model}"] = fmt(value - actual_tmax, 2) if value is not None else ""
            row[f"abs_error_{model}"] = fmt(abs(value - actual_tmax), 2) if value is not None else ""
            row[f"{model}_hour_count"] = forecast.get(f"{model}_forecast_hour_count", "")
        rows.append(row)
    return rows


def build_forecast_tmax_by_date(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    parsed = []
    for text in times:
        try:
            parsed.append(datetime.fromisoformat(str(text)).replace(tzinfo=timezone.utc))
        except ValueError:
            parsed.append(None)
    output: Dict[str, Dict[str, Any]] = defaultdict(dict)
    for model, field in MODEL_FIELDS.items():
        values = hourly.get(field) if isinstance(hourly.get(field), list) else []
        grouped: Dict[str, List[float]] = defaultdict(list)
        for idx, ts in enumerate(parsed):
            if ts is None or idx >= len(values) or not in_day_window(ts):
                continue
            value = _safe_float(values[idx])
            if value is None:
                continue
            grouped[ts.date().isoformat()].append(value)
        for day, temps in grouped.items():
            output[day][f"{model}_tmax_forecast"] = round(max(temps), 2)
            output[day][f"{model}_forecast_hour_count"] = len(temps)
    return dict(output)
