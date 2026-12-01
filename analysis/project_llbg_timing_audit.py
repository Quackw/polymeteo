from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: LLBG archive timing audit for max detection lag, bucket timing sensitivity, and boundary-day review.
"""

import csv
import math
from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_llbg_bucket_calibration import build_hourly_bucket_rows, load_llbg_archive_rows
from analysis.project_llbg_hourly_archive import END_DATE, START_DATE


LLBG_MAX_TIMELINE_PATH = Path("reports/analysis/llbg_max_timeline.csv")
LLBG_ALERT_LAG_METRICS_PATH = Path("reports/analysis/llbg_alert_lag_metrics.csv")
LLBG_TIMING_AUDIT_PATH = Path("reports/analysis/llbg_timing_audit.md")
LLBG_BOUNDARY_DAY_REVIEW_PATH = Path("reports/analysis/llbg_boundary_day_review.md")
LLBG_TIMING_RECOMMENDATION_PATH = Path("reports/analysis/llbg_timing_recommendation.md")

POLICIES = ("max_preserving", "last_valid", "hybrid")
MEANINGFUL_RISE_C = 0.5
PREALERT_WITHIN_C = 0.5
ON_TIME_TOLERANCE_MIN = 15.0
BOUNDARY_HOURS = {0, 1, 22, 23}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _safe_int(value: Any) -> int:
    text = _clean(value)
    if not text:
        return 0
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def _round(value: Optional[float], digits: int = 2) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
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


def _group_by_day(rows: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("local_date") or "")].append(row)
    return {
        day: sorted(day_rows, key=lambda item: item["timestamp_local"])
        for day, day_rows in grouped.items()
        if day
    }


def _temperature_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [row for row in rows if row.get("temperature_c") is not None]


def _first_peak_row(rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    temps = _temperature_rows(rows)
    if not temps:
        return None
    max_temp = max(float(row["temperature_c"]) for row in temps)
    return next(row for row in temps if float(row["temperature_c"]) == max_temp)


def _last_peak_row(rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    temps = _temperature_rows(rows)
    if not temps:
        return None
    max_temp = max(float(row["temperature_c"]) for row in temps)
    for row in reversed(temps):
        if float(row["temperature_c"]) == max_temp:
            return row
    return None


def _first_meaningful_rise_row(rows: Sequence[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], bool]:
    temps = _temperature_rows(rows)
    if not temps:
        return None, False
    running_min = float(temps[0]["temperature_c"])
    for row in temps[1:]:
        temp = float(row["temperature_c"])
        if temp <= running_min:
            running_min = temp
            continue
        if temp - running_min >= MEANINGFUL_RISE_C:
            return row, True
    return temps[0], False


def _first_within_peak_band(rows: Sequence[Dict[str, Any]], raw_peak_temp: float) -> Optional[Dict[str, Any]]:
    threshold = raw_peak_temp - PREALERT_WITHIN_C
    for row in _temperature_rows(rows):
        if float(row["temperature_c"]) >= threshold:
            return row
    return None


def _minutes_between(start: Optional[datetime], end: Optional[datetime]) -> Optional[float]:
    if start is None or end is None:
        return None
    return (end - start).total_seconds() / 60.0


def _iso(row: Optional[Dict[str, Any]], key: str = "timestamp_local") -> str:
    if not row:
        return ""
    value = row.get(key)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return _clean(value)


def _source_at_timestamp(day_rows: Sequence[Dict[str, Any]], timestamp: Optional[datetime]) -> str:
    if timestamp is None:
        return ""
    for row in day_rows:
        if row.get("timestamp_local") == timestamp:
            return _clean(row.get("source_name"))
    return ""


def _source_mix(rows: Sequence[Dict[str, Any]]) -> str:
    counts: Dict[str, int] = defaultdict(int)
    for row in rows:
        source = _clean(row.get("source_name")) or "unknown"
        counts[source] += 1
    return ";".join(f"{source}:{count}" for source, count in sorted(counts.items()))


def _season(month: int) -> str:
    if month in {12, 1, 2}:
        return "DJF"
    if month in {3, 4, 5}:
        return "MAM"
    if month in {6, 7, 8}:
        return "JJA"
    return "SON"


def _temperature_regime(temp_c: Optional[float]) -> str:
    if temp_c is None:
        return "unknown"
    if temp_c < 15:
        return "cool"
    if temp_c < 25:
        return "mild"
    if temp_c < 32:
        return "warm"
    return "hot"


def _minute_of_day(timestamp: datetime) -> int:
    return timestamp.hour * 60 + timestamp.minute


def _minutes_to_local_midnight(timestamp: datetime) -> float:
    midnight = datetime.combine(timestamp.date() + timedelta(days=1), time(0, 0), tzinfo=timestamp.tzinfo)
    return (midnight - timestamp).total_seconds() / 60.0


def _minutes_since_local_midnight(timestamp: datetime) -> float:
    midnight = datetime.combine(timestamp.date(), time(0, 0), tzinfo=timestamp.tzinfo)
    return (timestamp - midnight).total_seconds() / 60.0


def _alert_classification(timestamp_error_min: Optional[float], temp_delta_c: Optional[float]) -> str:
    if temp_delta_c is not None and temp_delta_c < -0.05:
        return "not_at_all"
    if timestamp_error_min is None:
        return "not_at_all"
    if timestamp_error_min < -ON_TIME_TOLERANCE_MIN:
        return "too_early"
    if timestamp_error_min > ON_TIME_TOLERANCE_MIN:
        return "too_late"
    return "exactly_on_time"


def _policy_peak(day_policy_rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return _first_peak_row(day_policy_rows)


def _peak_hour_source_info(day_rows: Sequence[Dict[str, Any]], raw_peak_time: datetime) -> Tuple[str, bool, int]:
    peak_hour = raw_peak_time.replace(minute=0, second=0, microsecond=0).isoformat()
    hour_rows = [row for row in day_rows if str(row.get("local_hour")) == peak_hour]
    sources = {str(row.get("source_name") or "") for row in hour_rows}
    return _source_mix(hour_rows), len(sources) > 1, len(sources)


def _raw_day_timeline(day: str, day_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    temps = _temperature_rows(day_rows)
    earliest = temps[0] if temps else (day_rows[0] if day_rows else None)
    last = temps[-1] if temps else (day_rows[-1] if day_rows else None)
    raw_peak = _first_peak_row(day_rows)
    raw_last_peak = _last_peak_row(day_rows)
    rise_row, rise_detected = _first_meaningful_rise_row(day_rows)

    if not raw_peak:
        return {
            "local_date": day,
            "observation_count": len(day_rows),
            "timeline_status": "missing_temperature",
        }

    raw_peak_temp = float(raw_peak["temperature_c"])
    prealert = _first_within_peak_band(day_rows, raw_peak_temp)
    peak_time = raw_peak["timestamp_local"]
    first_rise_time = rise_row["timestamp_local"] if rise_row else None
    last_time = last["timestamp_local"] if last else None
    earliest_time = earliest["timestamp_local"] if earliest else None
    if first_rise_time is not None and first_rise_time <= peak_time:
        detection_start_time = first_rise_time
        detection_reference = "first_meaningful_rise"
    else:
        detection_start_time = earliest_time
        detection_reference = "earliest_obs_peak_already_present"
    peak_hour_mix, source_switch_in_peak_hour, source_count_in_peak_hour = _peak_hour_source_info(day_rows, peak_time)
    post_peak_drift = (float(last["temperature_c"]) - raw_peak_temp) if last and last.get("temperature_c") is not None else None

    boundary_candidate = peak_time.hour in BOUNDARY_HOURS
    settlement_sensitive_1h_shift = _minutes_since_local_midnight(peak_time) < 60 or _minutes_to_local_midnight(peak_time) <= 60
    return {
        "local_date": day,
        "timeline_status": "ok",
        "observation_count": len(day_rows),
        "hourly_bucket_count": len({str(row.get("local_hour") or "") for row in day_rows}),
        "source_mix": _source_mix(day_rows),
        "conflict_day": any(row.get("source_conflict") for row in day_rows),
        "earliest_obs_local": _iso(earliest),
        "earliest_temp_c": _round(_safe_float(earliest.get("temperature_c")) if earliest else None, 1),
        "first_meaningful_rise_local": _iso(rise_row),
        "first_meaningful_rise_temp_c": _round(_safe_float(rise_row.get("temperature_c")) if rise_row else None, 1),
        "meaningful_rise_detected": rise_detected,
        "rise_lag_from_open_min": _round(_minutes_between(earliest["timestamp_local"] if earliest else None, first_rise_time), 1),
        "raw_peak_time_local": _iso(raw_peak),
        "raw_last_peak_time_local": _iso(raw_last_peak),
        "raw_peak_temp_c": _round(raw_peak_temp, 1),
        "raw_peak_source": _clean(raw_peak.get("source_name")),
        "raw_peak_minute_of_day": _minute_of_day(peak_time),
        "raw_peak_hour": f"{peak_time.hour:02d}:00",
        "season": _season(peak_time.month),
        "temperature_regime": _temperature_regime(raw_peak_temp),
        "raw_prealert_time_local": _iso(prealert),
        "raw_prealert_lead_min": _round(_minutes_between(prealert["timestamp_local"] if prealert else None, peak_time), 1),
        "raw_alert_trigger_time_local": peak_time.isoformat(timespec="seconds"),
        "raw_alert_lag_from_peak_min": "0.0",
        "max_detection_reference": detection_reference,
        "max_detection_lag_minutes": _round(_minutes_between(detection_start_time, peak_time), 1),
        "last_obs_before_midnight_local": _iso(last),
        "last_temp_c": _round(_safe_float(last.get("temperature_c")) if last else None, 1),
        "peak_to_last_obs_lag_min": _round(_minutes_between(peak_time, last_time), 1),
        "settlement_downstream_decision_time_local": _iso(last),
        "settlement_downstream_lag_min": _round(_minutes_between(peak_time, last_time), 1),
        "post_peak_drift_c": _round(post_peak_drift, 1),
        "post_peak_drift_status": "cooled" if post_peak_drift is not None and post_peak_drift <= -0.5 else "held_or_warmed",
        "peak_hour_source_mix": peak_hour_mix,
        "source_switch_in_peak_hour": source_switch_in_peak_hour,
        "source_count_in_peak_hour": source_count_in_peak_hour,
        "boundary_candidate": boundary_candidate,
        "settlement_sensitive_1h_shift": settlement_sensitive_1h_shift,
    }


def _add_policy_timing_fields(
    row: Dict[str, Any],
    policy: str,
    raw_day_rows: Sequence[Dict[str, Any]],
    policy_day_rows: Sequence[Dict[str, Any]],
    raw_peak_time: datetime,
    raw_peak_temp: float,
) -> None:
    peak = _policy_peak(policy_day_rows)
    if not peak or peak.get("temperature_c") is None:
        row[f"{policy}_peak_time_local"] = ""
        row[f"{policy}_peak_temp_c"] = ""
        row[f"{policy}_peak_timestamp_error_min"] = ""
        row[f"{policy}_alert_trigger_time_local"] = ""
        row[f"{policy}_alert_lag_from_peak_min"] = ""
        row[f"{policy}_downstream_decision_time_local"] = ""
        row[f"{policy}_downstream_decision_lag_min"] = ""
        row[f"{policy}_temp_delta_c"] = ""
        row[f"{policy}_alert_classification"] = "not_at_all"
        row[f"{policy}_changed_peak_timing"] = True
        row[f"{policy}_changed_final_daily_max"] = True
        row[f"{policy}_source_at_peak"] = ""
        row[f"{policy}_source_switch_timing_delta_min"] = ""
        return

    policy_time = peak["timestamp_local"]
    policy_temp = float(peak["temperature_c"])
    timestamp_error = _minutes_between(raw_peak_time, policy_time)
    temp_delta = policy_temp - raw_peak_temp
    source_at_policy_peak = _source_at_timestamp(raw_day_rows, policy_time)
    source_switch_delta = timestamp_error if source_at_policy_peak and source_at_policy_peak != row.get("raw_peak_source") else 0.0
    changed_final = temp_delta < -0.05 or int(math.floor(policy_temp + 0.5)) != int(math.floor(raw_peak_temp + 0.5))

    row[f"{policy}_peak_time_local"] = policy_time.isoformat(timespec="seconds")
    row[f"{policy}_peak_temp_c"] = _round(policy_temp, 1)
    row[f"{policy}_peak_timestamp_error_min"] = _round(timestamp_error, 1)
    row[f"{policy}_alert_trigger_time_local"] = policy_time.isoformat(timespec="seconds")
    row[f"{policy}_alert_lag_from_peak_min"] = _round(timestamp_error, 1)
    row[f"{policy}_downstream_decision_time_local"] = policy_time.isoformat(timespec="seconds")
    row[f"{policy}_downstream_decision_lag_min"] = _round(timestamp_error, 1)
    row[f"{policy}_temp_delta_c"] = _round(temp_delta, 2)
    row[f"{policy}_alert_classification"] = _alert_classification(timestamp_error, temp_delta)
    row[f"{policy}_changed_peak_timing"] = bool(timestamp_error and abs(timestamp_error) > 0.1)
    row[f"{policy}_changed_final_daily_max"] = changed_final
    row[f"{policy}_source_at_peak"] = source_at_policy_peak
    row[f"{policy}_source_switch_timing_delta_min"] = _round(source_switch_delta, 1)


def _boundary_reason(row: Dict[str, Any]) -> str:
    reasons: List[str] = []
    if row.get("boundary_candidate"):
        reasons.append("peak_near_day_boundary")
    if row.get("settlement_sensitive_1h_shift"):
        reasons.append("one_hour_shift_can_cross_local_day")
    if _clean(row.get("last_valid_changed_final_daily_max")) == "True" or row.get("last_valid_changed_final_daily_max") is True:
        reasons.append("last_valid_changes_final_max")
    if abs(_safe_float(row.get("last_valid_peak_timestamp_error_min")) or 0.0) >= 60:
        reasons.append("last_valid_peak_time_shift_ge_60m")
    return ";".join(reasons)


def build_max_timeline_rows(archive_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    raw_by_day = _group_by_day(archive_rows)
    policy_by_day = {
        policy: _group_by_day(build_hourly_bucket_rows(archive_rows, policy))
        for policy in POLICIES
    }

    rows: List[Dict[str, Any]] = []
    for day in sorted(raw_by_day):
        if day < START_DATE.isoformat() or day > END_DATE.isoformat():
            continue
        day_rows = raw_by_day[day]
        row = _raw_day_timeline(day, day_rows)
        if row.get("timeline_status") != "ok":
            rows.append(row)
            continue

        raw_peak_time = datetime.fromisoformat(str(row["raw_peak_time_local"]))
        raw_peak_temp = _safe_float(row.get("raw_peak_temp_c")) or 0.0
        for policy in POLICIES:
            _add_policy_timing_fields(
                row,
                policy,
                day_rows,
                policy_by_day[policy].get(day, []),
                raw_peak_time,
                raw_peak_temp,
            )

        row["bucket_policy_sensitive"] = bool(row.get("last_valid_changed_final_daily_max"))
        row["intra_hour_peak_loss"] = bool(row.get("last_valid_changed_final_daily_max"))
        row["bucket_policy_timing_delta_min"] = row.get("last_valid_peak_timestamp_error_min")
        row["boundary_sensitivity"] = bool(row.get("boundary_candidate")) or bool(row.get("settlement_sensitive_1h_shift"))
        row["timing_changes_final_daily_max"] = bool(row.get("last_valid_changed_final_daily_max"))
        row["downstream_card_explanation_would_change"] = bool(row.get("last_valid_changed_final_daily_max")) and ((_safe_float(row.get("last_valid_temp_delta_c")) or 0.0) <= -0.5)
        row["boundary_reason"] = _boundary_reason(row)
        rows.append(row)

    return rows


def _metric(values: Sequence[float], kind: str) -> Optional[float]:
    clean = [value for value in values if math.isfinite(value)]
    if not clean:
        return None
    if kind == "mean":
        return sum(clean) / len(clean)
    if kind == "median":
        return float(median(clean))
    if kind == "p90_abs":
        ordered = sorted(abs(value) for value in clean)
    else:
        ordered = sorted(clean)
    index = min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)
    return float(ordered[index])


def _bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> float:
    if not rows:
        return 0.0
    return sum(1 for row in rows if row.get(key) is True or _clean(row.get(key)) == "True") / len(rows)


def _segment_value(row: Dict[str, Any], segment_type: str) -> str:
    if segment_type == "overall":
        return "all"
    if segment_type == "source_type":
        return _clean(row.get("raw_peak_source")) or "unknown"
    if segment_type == "season":
        return _clean(row.get("season")) or "unknown"
    if segment_type == "local_hour":
        return _clean(row.get("raw_peak_hour")) or "unknown"
    if segment_type == "temperature_regime":
        return _clean(row.get("temperature_regime")) or "unknown"
    if segment_type == "conflict_flagged":
        return "conflict" if row.get("conflict_day") is True or _clean(row.get("conflict_day")) == "True" else "clean"
    if segment_type == "boundary_sensitivity":
        return "boundary_sensitive" if row.get("boundary_sensitivity") is True or _clean(row.get("boundary_sensitivity")) == "True" else "standard_day"
    return "unknown"


def _lag_metric_row(policy: str, segment_type: str, segment_value: str, rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    timestamp_errors = [_safe_float(row.get(f"{policy}_peak_timestamp_error_min")) for row in rows]
    timestamp_errors = [value for value in timestamp_errors if value is not None]
    max_detection_lags = [_safe_float(row.get("max_detection_lag_minutes")) for row in rows]
    max_detection_lags = [value for value in max_detection_lags if value is not None]
    prealert_leads = [_safe_float(row.get("raw_prealert_lead_min")) for row in rows]
    prealert_leads = [value for value in prealert_leads if value is not None]
    source_switch_deltas = [_safe_float(row.get(f"{policy}_source_switch_timing_delta_min")) for row in rows]
    source_switch_deltas = [value for value in source_switch_deltas if value is not None]
    classifications = [_clean(row.get(f"{policy}_alert_classification")) for row in rows]
    total = len(rows)

    def rate(label: str) -> float:
        return (sum(1 for item in classifications if item == label) / total) if total else 0.0

    return {
        "policy": policy,
        "segment_type": segment_type,
        "segment_value": segment_value,
        "days": total,
        "median_max_detection_lag_min": _round(_metric(max_detection_lags, "median"), 1),
        "p90_max_detection_lag_min": _round(_metric(max_detection_lags, "p90"), 1),
        "median_peak_timestamp_error_min": _round(_metric(timestamp_errors, "median"), 1),
        "p90_abs_peak_timestamp_error_min": _round(_metric(timestamp_errors, "p90_abs"), 1),
        "mean_alert_lag_min": _round(_metric(timestamp_errors, "mean"), 1),
        "too_early_rate": _round(rate("too_early"), 3),
        "exactly_on_time_rate": _round(rate("exactly_on_time"), 3),
        "too_late_rate": _round(rate("too_late"), 3),
        "not_at_all_rate": _round(rate("not_at_all"), 3),
        "median_prealert_lead_min": _round(_metric(prealert_leads, "median"), 1),
        "intra_hour_peak_loss_rate": _round(_bool_rate(rows, f"{policy}_changed_final_daily_max"), 3),
        "bucket_policy_sensitive_rate": _round(_bool_rate(rows, "bucket_policy_sensitive"), 3),
        "boundary_sensitivity_rate": _round(_bool_rate(rows, "boundary_sensitivity"), 3),
        "conflict_day_rate": _round(_bool_rate(rows, "conflict_day"), 3),
        "source_switch_peak_hour_rate": _round(_bool_rate(rows, "source_switch_in_peak_hour"), 3),
        "mean_source_switch_timing_delta_min": _round(_metric(source_switch_deltas, "mean"), 1),
    }


def build_alert_lag_metric_rows(timeline_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ok_rows = [row for row in timeline_rows if row.get("timeline_status") == "ok"]
    output: List[Dict[str, Any]] = []
    for policy in POLICIES:
        for segment_type in ["overall", "source_type", "season", "local_hour", "temperature_regime", "conflict_flagged", "boundary_sensitivity"]:
            grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for row in ok_rows:
                grouped[_segment_value(row, segment_type)].append(row)
            for segment_value in sorted(grouped):
                output.append(_lag_metric_row(policy, segment_type, segment_value, grouped[segment_value]))
    return output


def _metric_lookup(rows: Sequence[Dict[str, Any]], policy: str, segment_type: str = "overall", segment_value: str = "all") -> Dict[str, Any]:
    for row in rows:
        if row.get("policy") == policy and row.get("segment_type") == segment_type and row.get("segment_value") == segment_value:
            return row
    return {}


def _markdown_table(rows: Sequence[Dict[str, Any]], columns: Sequence[str]) -> List[str]:
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    if not rows:
        lines.append("| " + " | ".join("-" for _ in columns) + " |")
        return lines
    for row in rows:
        lines.append("| " + " | ".join(_clean(row.get(column)) for column in columns) + " |")
    return lines


def render_timing_audit(timeline_rows: Sequence[Dict[str, Any]], metric_rows: Sequence[Dict[str, Any]]) -> str:
    ok_rows = [row for row in timeline_rows if row.get("timeline_status") == "ok"]
    overall = [_metric_lookup(metric_rows, policy) for policy in POLICIES]
    boundary_days = [row for row in ok_rows if row.get("boundary_sensitivity") is True]
    bucket_sensitive_days = [row for row in ok_rows if row.get("bucket_policy_sensitive") is True]
    changed_max_days = [row for row in ok_rows if row.get("timing_changes_final_daily_max") is True]
    card_change_days = [row for row in ok_rows if row.get("downstream_card_explanation_would_change") is True]
    lines = [
        "# LLBG Timing Audit",
        "",
        "Scope: LLBG archive-derived timing analysis only. Live runtime, settlement logic, and production alert thresholds are unchanged.",
        "",
        "## Shadow Trigger Definitions",
        "",
        f"- `first_meaningful_rise`: first observation at least `{MEANINGFUL_RISE_C:.1f}C` above the running daily low.",
        f"- `prealert`: first raw observation within `{PREALERT_WITHIN_C:.1f}C` of the eventual raw daily max.",
        "- `alert_classification`: bucketed peak time vs raw peak time; `not_at_all` means the policy lost the true daily max.",
        "",
        "## Overall Lag Distribution",
        "",
    ]
    lines.extend(
        _markdown_table(
            overall,
            [
                "policy",
                "days",
                "median_max_detection_lag_min",
                "p90_max_detection_lag_min",
                "median_peak_timestamp_error_min",
                "p90_abs_peak_timestamp_error_min",
                "too_late_rate",
                "not_at_all_rate",
                "intra_hour_peak_loss_rate",
                "bucket_policy_sensitive_rate",
            ],
        )
    )
    lines.extend(
        [
            "",
            "## Boundary / Downstream Sensitivity",
            "",
            f"- Days analysed: `{len(ok_rows)}`.",
            f"- Boundary-sensitive days: `{len(boundary_days)}`.",
            f"- Bucket-policy-sensitive days: `{len(bucket_sensitive_days)}`.",
            f"- Days where aggressive one-row hourly bucketing changed final max: `{len(changed_max_days)}`.",
            f"- Days where card/downstream explanation could change materially: `{len(card_change_days)}`.",
            "",
            "## Interpretation",
            "",
            "- `max_preserving` and `hybrid` preserve the raw daily max timing because temperature uses the intra-hour max observation.",
            "- `last_valid` is useful for runtime-like replay, but it can detect a lower or later max and is not safe as a hard max alert backbone.",
            "- Raw multiple observations inside the hour must stay visible in timing analysis; hiding them creates false confidence about alert latency.",
            "",
        ]
    )
    return "\n".join(lines)


def _boundary_rows(timeline_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        row
        for row in timeline_rows
        if row.get("timeline_status") == "ok" and (
            row.get("boundary_sensitivity") is True
            or row.get("settlement_sensitive_1h_shift") is True
            or (row.get("timing_changes_final_daily_max") is True and _clean(row.get("raw_peak_hour")) in {"00:00", "01:00", "21:00", "22:00", "23:00"})
        )
    ]


def render_boundary_day_review(timeline_rows: Sequence[Dict[str, Any]]) -> str:
    rows = _boundary_rows(timeline_rows)
    changed = [row for row in rows if row.get("timing_changes_final_daily_max") is True]
    settlement_sensitive = [row for row in rows if row.get("settlement_sensitive_1h_shift") is True]
    sample = sorted(
        rows,
        key=lambda row: (
            not bool(row.get("downstream_card_explanation_would_change")),
            not bool(row.get("settlement_sensitive_1h_shift")),
            -abs(_safe_float(row.get("last_valid_temp_delta_c")) or 0.0),
            str(row.get("local_date")),
        ),
    )[:40]
    lines = [
        "# LLBG Boundary Day Review",
        "",
        "Boundary review is shadow-only. It checks whether timing or bucket policy could change max detection, card interpretation, or settlement-sensitive closeout review.",
        "",
        "## Summary",
        "",
        f"- Boundary/sensitive rows: `{len(rows)}`.",
        f"- Timing changed final daily max under `last_valid`: `{len(changed)}`.",
        f"- One-hour shift could cross local day boundary: `{len(settlement_sensitive)}`.",
        "",
        "## Sample Cases",
        "",
        "| Date | Raw peak | Raw max | Last-valid peak | Last-valid delta | Timestamp error | Card change? | Settlement-sensitive? | Reason |",
        "| --- | --- | ---: | --- | ---: | ---: | --- | --- | --- |",
    ]
    for row in sample:
        lines.append(
            "| {date} | {raw_peak} | {raw_max} | {lv_peak} | {lv_delta} | {error} | {card} | {settlement} | {reason} |".format(
                date=row.get("local_date"),
                raw_peak=row.get("raw_peak_time_local"),
                raw_max=row.get("raw_peak_temp_c"),
                lv_peak=row.get("last_valid_peak_time_local"),
                lv_delta=row.get("last_valid_temp_delta_c"),
                error=row.get("last_valid_peak_timestamp_error_min"),
                card=row.get("downstream_card_explanation_would_change"),
                settlement=row.get("settlement_sensitive_1h_shift"),
                reason=row.get("boundary_reason"),
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_timing_recommendation(timeline_rows: Sequence[Dict[str, Any]], metric_rows: Sequence[Dict[str, Any]]) -> str:
    last_valid = _metric_lookup(metric_rows, "last_valid")
    max_preserving = _metric_lookup(metric_rows, "max_preserving")
    hybrid = _metric_lookup(metric_rows, "hybrid")
    lines = [
        "# LLBG Timing Recommendation",
        "",
        "## Verdict",
        "",
        "- Use raw LLBG observations as the timing reference for max detection studies.",
        "- Use `max_preserving` or `hybrid` for hourly features when daily max preservation matters.",
        "- Keep `last_valid` only for runtime-like replay and never as a final hard max alert source.",
        "",
        "## Why",
        "",
        f"- `max_preserving` not-at-all rate: `{max_preserving.get('not_at_all_rate')}`; p90 abs timestamp error `{max_preserving.get('p90_abs_peak_timestamp_error_min')}` min.",
        f"- `hybrid` not-at-all rate: `{hybrid.get('not_at_all_rate')}`; p90 abs timestamp error `{hybrid.get('p90_abs_peak_timestamp_error_min')}` min.",
        f"- `last_valid` not-at-all rate: `{last_valid.get('not_at_all_rate')}`; p90 abs timestamp error `{last_valid.get('p90_abs_peak_timestamp_error_min')}` min.",
        "",
        "## Guardrails",
        "",
        "- Do not hide multiple observations inside the hour in timing reports.",
        "- Do not use bucketed `last_valid` as market-confirmed max evidence.",
        "- Do not change live alert thresholds from this audit alone.",
        "- Boundary-sensitive days should be reviewed in nightly/operator context before any timing policy promotion.",
        "",
        "## Next Use",
        "",
        "- Safe now: shadow alert timing replay, late-day boundary risk review, archive-based timing diagnostics.",
        "- Not safe yet: production alert threshold retuning or settlement truth rewrite.",
        "",
    ]
    return "\n".join(lines)


def build_llbg_timing_audit_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    archive_rows = load_llbg_archive_rows(root)
    timeline_rows = build_max_timeline_rows(archive_rows)
    metric_rows = build_alert_lag_metric_rows(timeline_rows)

    timeline_path = root / LLBG_MAX_TIMELINE_PATH
    metrics_path = root / LLBG_ALERT_LAG_METRICS_PATH
    audit_path = root / LLBG_TIMING_AUDIT_PATH
    boundary_path = root / LLBG_BOUNDARY_DAY_REVIEW_PATH
    recommendation_path = root / LLBG_TIMING_RECOMMENDATION_PATH

    _write_csv_rows(timeline_path, timeline_rows)
    _write_csv_rows(metrics_path, metric_rows)
    _write_text(audit_path, render_timing_audit(timeline_rows, metric_rows))
    _write_text(boundary_path, render_boundary_day_review(timeline_rows))
    _write_text(recommendation_path, render_timing_recommendation(timeline_rows, metric_rows))

    return {
        "timeline_path": str(timeline_path),
        "metrics_path": str(metrics_path),
        "audit_path": str(audit_path),
        "boundary_review_path": str(boundary_path),
        "recommendation_path": str(recommendation_path),
        "timeline_rows": len(timeline_rows),
        "metric_rows": len(metric_rows),
    }


__all__ = [
    "LLBG_MAX_TIMELINE_PATH",
    "LLBG_ALERT_LAG_METRICS_PATH",
    "LLBG_TIMING_AUDIT_PATH",
    "LLBG_BOUNDARY_DAY_REVIEW_PATH",
    "LLBG_TIMING_RECOMMENDATION_PATH",
    "build_llbg_timing_audit_outputs",
    "build_max_timeline_rows",
    "build_alert_lag_metric_rows",
    "render_timing_audit",
    "render_boundary_day_review",
    "render_timing_recommendation",
]
