from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import sqrt
from pathlib import Path
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from forecast.project_ecmwf_ai_benchmark import (
    CACHE_PATH,
    build_station_day_benchmark_rows,
    load_ecmwf_cache,
    load_forecast_history,
    load_station_metadata,
    safe_float,
)


DEEPENING_SPEC_PATH = Path("reports/analysis/ecmwf_benchmark_deepening_spec.md")
ENS_COVERAGE_REPORT_PATH = Path("reports/analysis/ecmwf_ens_coverage_report.csv")
REGIME_SCORECARDS_PATH = Path("reports/analysis/ecmwf_regime_scorecards.csv")
CALIBRATION_REPORT_PATH = Path("reports/analysis/ecmwf_calibration_report.md")
LEADLAG_DEEP_DIVE_PATH = Path("reports/analysis/ecmwf_leadlag_deep_dive.md")
DECISION_USEFULNESS_MATRIX_PATH = Path("reports/analysis/ecmwf_decision_usefulness_matrix.csv")
DEEPENING_SHADOW_REPORT_PATH = Path("reports/analysis/ecmwf_deepening_shadow_report.md")


def write_csv(path: Path, rows: Sequence[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    materialized = list(rows)
    if not materialized:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in materialized:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _iso_to_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_local_hhmm(value: Optional[str]) -> Optional[float]:
    if not value or ":" not in str(value):
        return None
    hour_text, minute_text = str(value).split(":", 1)
    try:
        return int(hour_text) + int(minute_text) / 60.0
    except ValueError:
        return None


def _bucket_label_c(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    return str(int(round(value)))


def _mean(values: Sequence[float]) -> Optional[float]:
    return None if not values else float(mean(values))


def _rmse(values: Sequence[float]) -> Optional[float]:
    return None if not values else sqrt(sum(value * value for value in values) / len(values))


def _hours_between(predicted_local: Optional[str], actual_local: Optional[str]) -> Optional[float]:
    predicted = _parse_local_hhmm(predicted_local)
    actual = _parse_local_hhmm(actual_local)
    if predicted is None or actual is None:
        return None
    return round(actual - predicted, 2)


def _hours_between_abs(predicted_local: Optional[str], actual_local: Optional[str]) -> Optional[float]:
    diff = _hours_between(predicted_local, actual_local)
    return None if diff is None else round(abs(diff), 2)


def _nearest_bin(probability: float) -> float:
    clipped = max(0.0, min(1.0, probability))
    return round(round(clipped * 10.0) / 10.0, 1)


def _event_distribution_metrics(forecasts: Sequence[Dict[str, object]]) -> Dict[str, Optional[float]]:
    if not forecasts:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    buckets = sorted(
        {
            bucket
            for forecast in forecasts
            for bucket in set((forecast.get("distribution") or {}).keys()) | {str(forecast.get("actual_bucket"))}
            if bucket not in (None, "")
        },
        key=lambda item: int(item),
    )
    if not buckets:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    event_rows: List[Tuple[float, float]] = []
    realized_probs: List[float] = []
    sharpness_values: List[float] = []
    for forecast in forecasts:
        distribution = {str(key): float(value) for key, value in (forecast.get("distribution") or {}).items()}
        actual_bucket = str(forecast.get("actual_bucket"))
        realized_probs.append(float(distribution.get(actual_bucket, 0.0)))
        sharpness_values.append(max(distribution.values()) if distribution else 0.0)
        for bucket in buckets:
            probability = float(distribution.get(bucket, 0.0))
            outcome = 1.0 if bucket == actual_bucket else 0.0
            event_rows.append((probability, outcome))

    if not event_rows:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    total_count = len(event_rows)
    brier_score = sum((p - y) ** 2 for p, y in event_rows) / total_count
    climatology = sum(y for _p, y in event_rows) / total_count
    grouped: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    for probability, outcome in event_rows:
        grouped[_nearest_bin(probability)].append((probability, outcome))

    reliability = 0.0
    resolution = 0.0
    for rows in grouped.values():
        weight = len(rows) / total_count
        mean_probability = sum(item[0] for item in rows) / len(rows)
        event_rate = sum(item[1] for item in rows) / len(rows)
        reliability += weight * (mean_probability - event_rate) ** 2
        resolution += weight * (event_rate - climatology) ** 2
    uncertainty = climatology * (1.0 - climatology)
    brier_skill = None if uncertainty <= 0 else 1.0 - (brier_score / uncertainty)
    return {
        "brier_score": round(brier_score, 4),
        "reliability": round(reliability, 4),
        "resolution": round(resolution, 4),
        "uncertainty": round(uncertainty, 4),
        "brier_skill": None if brier_skill is None else round(brier_skill, 4),
        "sharpness": round(mean(sharpness_values), 4),
        "mean_realized_bucket_probability": round(mean(realized_probs), 4),
    }


def _load_snapshot_series(repo_root: Path, target_dates: Sequence[str]) -> Dict[Tuple[str, str], List[Dict]]:
    grouped: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    backtest_dir = repo_root / "data" / "backtest_snapshots"
    for date in target_dates:
        path = backtest_dir / f"{date}.jsonl"
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                icao = str(row.get("icao") or "")
                local_date = str(row.get("local_date") or "")
                if icao and local_date == date:
                    grouped[(icao, local_date)].append(row)
    for rows in grouped.values():
        rows.sort(key=lambda item: str(item.get("timestamp_utc") or ""))
    return grouped


def _derive_internal_metrics(rows: Sequence[Dict], station_tz: str, actual_bucket: Optional[str]) -> Dict[str, object]:
    if not rows:
        return {}
    first = rows[0]
    first_dt_utc = _iso_to_dt(first.get("timestamp_utc"))
    first_signal = first.get("signals", {}).get("last_signal") or {}
    hours_to_peak = safe_float(first_signal.get("hours_to_peak"))
    issue_local = first_dt_utc.astimezone(ZoneInfo(station_tz)) if first_dt_utc else None
    predicted_peak_local = None
    if issue_local is not None and hours_to_peak is not None:
        minutes = int(round(hours_to_peak * 60.0))
        predicted_peak_local = (issue_local.replace(second=0, microsecond=0) + timedelta(minutes=minutes)).strftime("%H:%M")

    buckets: List[Tuple[str, str]] = []
    shift_time_utc = None
    forecast_values: List[float] = []
    for row in rows:
        timestamp_utc = str(row.get("timestamp_utc") or "")
        forecast_value = safe_float(row.get("forecast", {}).get("final_max"))
        if forecast_value is None:
            continue
        forecast_values.append(forecast_value)
        bucket = _bucket_label_c(forecast_value)
        buckets.append((timestamp_utc, bucket or ""))
        if actual_bucket and bucket == actual_bucket and shift_time_utc is None:
            shift_time_utc = timestamp_utc

    flip_times: List[datetime] = []
    previous_bucket = None
    for timestamp_text, bucket in buckets:
        if previous_bucket is None:
            previous_bucket = bucket
            continue
        if bucket != previous_bucket:
            dt = _iso_to_dt(timestamp_text)
            if dt is not None:
                flip_times.append(dt)
            previous_bucket = bucket
    min_flip_gap_minutes = None
    if len(flip_times) >= 2:
        gaps = [
            (second - first).total_seconds() / 60.0
            for first, second in zip(flip_times, flip_times[1:])
        ]
        if gaps:
            min_flip_gap_minutes = round(min(gaps), 1)

    return {
        "internal_issue_time_utc": first.get("timestamp_utc"),
        "internal_predicted_peak_local": predicted_peak_local,
        "internal_shift_time_utc": shift_time_utc,
        "internal_bucket_flip_count": max(0, len(flip_times)),
        "internal_min_flip_gap_minutes": min_flip_gap_minutes,
        "internal_forecast_value_count": len(forecast_values),
    }


def _group_single_step_series(cache: Dict, stations: Dict[str, Dict[str, object]]) -> Dict[Tuple[str, str], List[Dict]]:
    grouped: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for record in cache.get("single_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            station = stations.get(icao)
            if not station:
                continue
            valid_dt_utc = _iso_to_dt(record.get("valid_time_utc"))
            if valid_dt_utc is None:
                continue
            local_date = valid_dt_utc.astimezone(ZoneInfo(str(station["tz"]))).date().isoformat()
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            grouped[(icao, local_date)].append(
                {
                    "value_c": safe_float(value),
                    "valid_time_utc": record.get("valid_time_utc"),
                    "step_hours": record.get("step_hours"),
                }
            )
    for rows in grouped.values():
        rows.sort(key=lambda item: safe_float(item.get("step_hours")) or 0.0)
    return grouped


def _group_ens_step_series(cache: Dict, stations: Dict[str, Dict[str, object]]) -> Dict[Tuple[str, str], Dict[int, List[float]]]:
    grouped: Dict[Tuple[str, str], Dict[int, List[float]]] = defaultdict(lambda: defaultdict(list))
    for record in cache.get("ens_cf_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            station = stations.get(icao)
            if not station:
                continue
            valid_dt_utc = _iso_to_dt(record.get("valid_time_utc"))
            if valid_dt_utc is None:
                continue
            local_date = valid_dt_utc.astimezone(ZoneInfo(str(station["tz"]))).date().isoformat()
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            step = int(record.get("step_hours") or 0)
            grouped[(icao, local_date)][step].append(float(value))
    for record in cache.get("ens_pf_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            station = stations.get(icao)
            if not station:
                continue
            valid_dt_utc = _iso_to_dt(record.get("valid_time_utc"))
            if valid_dt_utc is None:
                continue
            local_date = valid_dt_utc.astimezone(ZoneInfo(str(station["tz"]))).date().isoformat()
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            step = int(record.get("step_hours") or 0)
            grouped[(icao, local_date)][step].append(float(value))
    return grouped


def _group_ens_member_dailymax_distributions(cache: Dict, stations: Dict[str, Dict[str, object]]) -> Dict[Tuple[str, str], Dict[str, float]]:
    per_member: Dict[Tuple[str, str, str], List[float]] = defaultdict(list)
    for record in cache.get("ens_cf_records", []):
        for icao, value in (record.get("station_values_c") or {}).items():
            station = stations.get(icao)
            if not station:
                continue
            valid_dt_utc = _iso_to_dt(record.get("valid_time_utc"))
            if valid_dt_utc is None:
                continue
            local_date = valid_dt_utc.astimezone(ZoneInfo(str(station["tz"]))).date().isoformat()
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            per_member[(icao, local_date, "cf")].append(float(value))
    for record in cache.get("ens_pf_records", []):
        member = str(record.get("member") or "")
        for icao, value in (record.get("station_values_c") or {}).items():
            station = stations.get(icao)
            if not station:
                continue
            valid_dt_utc = _iso_to_dt(record.get("valid_time_utc"))
            if valid_dt_utc is None:
                continue
            local_date = valid_dt_utc.astimezone(ZoneInfo(str(station["tz"]))).date().isoformat()
            if local_date.replace("-", "") != str(record.get("run_date") or ""):
                continue
            per_member[(icao, local_date, member)].append(float(value))

    grouped: Dict[Tuple[str, str], Dict[str, float]] = defaultdict(dict)
    for (icao, local_date, member), values in per_member.items():
        if values:
            grouped[(icao, local_date)][member] = max(values)
    return grouped


def _derive_regime_tags(row: Dict[str, object]) -> List[str]:
    tags: List[str] = []
    actual = safe_float(row.get("actual_daymax_c"))
    issue_temp = safe_float(row.get("metar_temp_at_issue_c"))
    actual_peak = row.get("actual_peak_last_uptick_local")
    actual_peak_hour = _parse_local_hhmm(actual_peak)
    if actual is not None and issue_temp is not None and actual - issue_temp >= 7.0:
        tags.append("cold_morning")
    if actual_peak_hour is not None and actual_peak_hour >= 15.0:
        tags.append("warming_afternoon")
    if str(row.get("boundary_risk_status") or "") in {"high", "medium"}:
        tags.append("boundary_day")
    day_state = str(row.get("day_state") or "")
    closeout_hour = _parse_local_hhmm(row.get("actual_peak_closeout_local"))
    if day_state == "PEAK_LOCKED" or (
        closeout_hour is not None and actual_peak_hour is not None and closeout_hour - actual_peak_hour >= 2.0
    ):
        tags.append("post_peak_decay")
    cloud_cover = safe_float(row.get("cloud_cover"))
    if cloud_cover is not None:
        if cloud_cover <= 30.0:
            tags.append("clear_transition")
        elif cloud_cover >= 70.0:
            tags.append("cloudy_transition")
    return sorted(set(tags)) or ["unclassified"]


def _build_joined_rows(repo_root: Path) -> List[Dict[str, object]]:
    benchmark = build_station_day_benchmark_rows(repo_root)
    single_rows = benchmark.get("single_rows") or []
    ens_rows = benchmark.get("ens_rows") or []
    cache = load_ecmwf_cache(repo_root / CACHE_PATH)
    forecast_history = load_forecast_history(repo_root)
    stations = cache.get("stations") or load_station_metadata(repo_root)
    target_dates = sorted({row["local_date"] for row in single_rows})
    snapshot_series = _load_snapshot_series(repo_root, target_dates)
    single_step_series = _group_single_step_series(cache, stations)
    ens_step_series = _group_ens_step_series(cache, stations)
    ens_member_dailymax = _group_ens_member_dailymax_distributions(cache, stations)

    single_by_key = {(row["icao"], row["local_date"]): row for row in single_rows}
    ens_by_key = {(row["icao"], row["local_date"]): row for row in ens_rows}

    joined: List[Dict[str, object]] = []
    for key in sorted(set(single_by_key) | set(ens_by_key)):
        icao, local_date = key
        single = dict(single_by_key.get(key) or {})
        ens = dict(ens_by_key.get(key) or {})
        history = dict((forecast_history.get(icao, {}) or {}).get(local_date) or {})
        station = stations.get(icao, {})
        snapshots = snapshot_series.get(key) or []
        actual_bucket = _bucket_label_c(safe_float(single.get("actual_daymax_c")) or safe_float(ens.get("actual_daymax_c")) or safe_float(history.get("real_max")))
        internal_metrics = _derive_internal_metrics(snapshots, str(station.get("tz") or "UTC"), actual_bucket)

        single_steps = single_step_series.get(key) or []
        single_peak_record = None
        for item in single_steps:
            if item.get("value_c") is None:
                continue
            if single_peak_record is None or float(item["value_c"]) > float(single_peak_record["value_c"]):
                single_peak_record = item
        aifs_single_peak_local = None
        if single_peak_record is not None:
            peak_dt_utc = _iso_to_dt(single_peak_record.get("valid_time_utc"))
            if peak_dt_utc is not None:
                aifs_single_peak_local = peak_dt_utc.astimezone(ZoneInfo(str(station.get("tz") or "UTC"))).strftime("%H:%M")

        ens_step_values = ens_step_series.get(key) or {}
        ens_peak_step = None
        ens_peak_value = None
        for step, values in ens_step_values.items():
            if not values:
                continue
            step_mean = mean(values)
            if ens_peak_value is None or step_mean > ens_peak_value:
                ens_peak_value = step_mean
                ens_peak_step = step
        aifs_ens_peak_local = None
        run_date = str(single.get("run_date") or "")
        if ens_peak_step is not None and run_date:
            run_dt_utc = datetime.strptime(f"{run_date}0000", "%Y%m%d%H%M").replace(tzinfo=ZoneInfo("UTC"))
            peak_dt_utc = run_dt_utc + timedelta(hours=int(ens_peak_step))
            aifs_ens_peak_local = peak_dt_utc.astimezone(ZoneInfo(str(station.get("tz") or "UTC"))).strftime("%H:%M")

        member_dailymaxes = ens_member_dailymax.get(key) or {}
        total_member_count = len(member_dailymaxes)
        bucket_counter = Counter(_bucket_label_c(value) for value in member_dailymaxes.values() if _bucket_label_c(value) is not None)
        distribution = {
            bucket: round(count / total_member_count, 4)
            for bucket, count in sorted(bucket_counter.items(), key=lambda item: int(item[0]))
        } if total_member_count else {}

        row: Dict[str, object] = {
            "icao": icao,
            "city": single.get("city") or ens.get("city") or station.get("name") or icao,
            "local_date": local_date,
            "run_date": single.get("run_date"),
            "run_cycle": single.get("run_cycle"),
            "actual_daymax_c": safe_float(single.get("actual_daymax_c")) or safe_float(ens.get("actual_daymax_c")) or safe_float(history.get("real_max")),
            "actual_bucket": actual_bucket,
            "aifs_single_dailymax_c": safe_float(single.get("aifs_single_dailymax_c")),
            "aifs_ens_mean_dailymax_c": safe_float(ens.get("aifs_ens_mean_dailymax_c")),
            "internal_forecast_max_c": safe_float(single.get("internal_forecast_max_c")) or safe_float(ens.get("internal_forecast_max_c")) or safe_float(history.get("predicted_max")),
            "aifs_single_error_c": safe_float(single.get("aifs_single_error_c")),
            "aifs_ens_error_c": safe_float(ens.get("aifs_ens_error_c")),
            "internal_error_c": safe_float(single.get("internal_error_c")) or safe_float(ens.get("internal_error_c")) or safe_float(history.get("error")),
            "aifs_single_peak_local": aifs_single_peak_local,
            "aifs_ens_peak_local": aifs_ens_peak_local,
            "internal_predicted_peak_local": internal_metrics.get("internal_predicted_peak_local"),
            "actual_peak_last_uptick_local": history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local"),
            "actual_peak_closeout_local": history.get("actual_peak_closeout_local"),
            "aifs_single_timing_drift_h": _hours_between(aifs_single_peak_local, history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "aifs_ens_timing_drift_h": _hours_between(aifs_ens_peak_local, history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "internal_timing_drift_h": _hours_between(internal_metrics.get("internal_predicted_peak_local"), history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "aifs_single_timing_abs_drift_h": _hours_between_abs(aifs_single_peak_local, history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "aifs_ens_timing_abs_drift_h": _hours_between_abs(aifs_ens_peak_local, history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "internal_timing_abs_drift_h": _hours_between_abs(internal_metrics.get("internal_predicted_peak_local"), history.get("actual_peak_last_uptick_local") or history.get("actual_peak_local")),
            "cloud_cover": safe_float(history.get("cloud_cover")),
            "humidity": safe_float(history.get("humidity")),
            "day_state": history.get("day_state") or single.get("regime"),
            "boundary_risk_status": history.get("boundary_risk_status") or single.get("boundary_risk_status"),
            "nowcast_status": history.get("nowcast_status") or single.get("nowcast_status"),
            "metar_temp_at_issue_c": safe_float(single.get("metar_temp_at_issue_c")),
            "metar_age_at_issue_min": safe_float(single.get("metar_age_at_issue_min")),
            "lead_hours_mean": safe_float(single.get("lead_hours_mean")),
            "ens_spread_c": safe_float(ens.get("aifs_ens_spread_c")),
            "ens_sampled_member_count": int(ens.get("sampled_member_count") or 0),
            "ens_expected_member_count": int(ens.get("expected_member_count") or cache.get("ens_expected_member_count") or 51),
            "ens_coverage_state": ens.get("coverage_state"),
            "ens_coverage_ratio_total": round((int(ens.get("sampled_member_count") or 0) + (1 if safe_float(ens.get("aifs_ens_control_dailymax_c")) is not None else 0)) / max(1, int(ens.get("expected_member_count") or cache.get("ens_expected_member_count") or 51)), 3),
            "ens_distribution_json": json.dumps(distribution, ensure_ascii=False, sort_keys=True),
            "internal_issue_time_utc": internal_metrics.get("internal_issue_time_utc"),
            "internal_shift_time_utc": internal_metrics.get("internal_shift_time_utc"),
            "internal_bucket_flip_count": internal_metrics.get("internal_bucket_flip_count"),
            "internal_min_flip_gap_minutes": internal_metrics.get("internal_min_flip_gap_minutes"),
        }
        row["regime_tags"] = _derive_regime_tags(row)
        joined.append(row)
    return joined


def _build_coverage_rows(cache: Dict) -> List[Dict]:
    expected_total = int(cache.get("ens_expected_member_count") or 51)
    requested_members = [str(item) for item in (cache.get("ens_sampled_members") or [])]
    requested_pf_members = len(requested_members)
    control_present = defaultdict(int)
    pf_members_by_key: Dict[Tuple[str, int], set[str]] = defaultdict(set)
    missing_by_key: Dict[Tuple[str, int], int] = defaultdict(int)

    for record in cache.get("ens_cf_records", []):
        control_present[(str(record.get("run_date") or ""), int(record.get("step_hours") or 0))] = 1
    for record in cache.get("ens_pf_records", []):
        pf_members_by_key[(str(record.get("run_date") or ""), int(record.get("step_hours") or 0))].add(str(record.get("member") or ""))
    for item in cache.get("missing_items", []):
        if item.get("model") == "aifs-ens-pf":
            missing_by_key[(str(item.get("run_date") or ""), int(item.get("step") or 0))] += 1

    all_keys = sorted(set(control_present) | set(pf_members_by_key) | set(missing_by_key))
    rows: List[Dict] = []
    for run_date, step in all_keys:
        fetched_pf = len(pf_members_by_key.get((run_date, step), set()))
        control = control_present.get((run_date, step), 0)
        available_total = fetched_pf + control
        requested_total = requested_pf_members + 1
        rows.append(
            {
                "run_date": run_date,
                "step_hours": step,
                "control_present": bool(control),
                "pf_members_requested": requested_pf_members,
                "pf_members_fetched": fetched_pf,
                "members_expected_total": expected_total,
                "coverage_ratio_requested": round(available_total / max(1, requested_total), 3),
                "coverage_ratio_total": round(available_total / max(1, expected_total), 3),
                "missing_fetch_events": missing_by_key.get((run_date, step), 0),
                "coverage_state": (
                    "full_requested"
                    if available_total >= requested_total
                    else "partial_requested"
                ),
            }
        )
    return rows


def _scorecard_rows(joined_rows: Sequence[Dict[str, object]]) -> List[Dict]:
    grouped: Dict[Tuple[str, str, str], List[Dict[str, object]]] = defaultdict(list)
    for row in joined_rows:
        icao = str(row.get("icao") or "")
        for tag in row.get("regime_tags") or ["unclassified"]:
            grouped[(icao, str(row.get("city") or icao), str(tag))].append(row)

    scorecards: List[Dict] = []
    for (icao, city, regime_tag), rows in sorted(grouped.items()):
        for model_name, error_key, timing_key in [
            ("aifs_single", "aifs_single_error_c", "aifs_single_timing_abs_drift_h"),
            ("aifs_ens", "aifs_ens_error_c", "aifs_ens_timing_abs_drift_h"),
            ("internal", "internal_error_c", "internal_timing_abs_drift_h"),
        ]:
            errors = [float(row[error_key]) for row in rows if safe_float(row.get(error_key)) is not None]
            timing = [float(row[timing_key]) for row in rows if safe_float(row.get(timing_key)) is not None]
            if not errors:
                continue
            scorecards.append(
                {
                    "icao": icao,
                    "city": city,
                    "regime_tag": regime_tag,
                    "model_name": model_name,
                    "sample_days": len(errors),
                    "bias_c": round(mean(errors), 2),
                    "mae_c": round(mean(abs(item) for item in errors), 2),
                    "rmse_c": round(_rmse(errors) or 0.0, 2),
                    "mean_peak_timing_abs_drift_h": None if not timing else round(mean(timing), 2),
                    "avg_ens_spread_c": None if model_name != "aifs_ens" else round(mean(float(row["ens_spread_c"]) for row in rows if safe_float(row.get("ens_spread_c")) is not None), 2) if any(safe_float(row.get("ens_spread_c")) is not None for row in rows) else None,
                    "avg_internal_flip_count": None if model_name != "internal" else round(mean(float(row["internal_bucket_flip_count"]) for row in rows if row.get("internal_bucket_flip_count") is not None), 2) if any(row.get("internal_bucket_flip_count") is not None for row in rows) else None,
                }
            )
    return scorecards


def _calibration_rows(joined_rows: Sequence[Dict[str, object]]) -> Dict[str, Dict[str, Optional[float]]]:
    model_forecasts: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    for row in joined_rows:
        actual_bucket = row.get("actual_bucket")
        if actual_bucket in (None, ""):
            continue
        single_bucket = _bucket_label_c(safe_float(row.get("aifs_single_dailymax_c")))
        internal_bucket = _bucket_label_c(safe_float(row.get("internal_forecast_max_c")))
        if single_bucket:
            model_forecasts["aifs_single"].append({"actual_bucket": actual_bucket, "distribution": {single_bucket: 1.0}})
        if internal_bucket:
            model_forecasts["internal"].append({"actual_bucket": actual_bucket, "distribution": {internal_bucket: 1.0}})
        distribution = json.loads(str(row.get("ens_distribution_json") or "{}"))
        if distribution:
            model_forecasts["aifs_ens"].append({"actual_bucket": actual_bucket, "distribution": distribution})
    return {
        model_name: _event_distribution_metrics(forecasts)
        for model_name, forecasts in model_forecasts.items()
    }


def _leadlag_rows(joined_rows: Sequence[Dict[str, object]]) -> List[Dict]:
    rows: List[Dict] = []
    for row in joined_rows:
        actual_bucket = row.get("actual_bucket")
        aifs_bucket = _bucket_label_c(safe_float(row.get("aifs_single_dailymax_c")))
        internal_bucket = _bucket_label_c(safe_float(row.get("internal_forecast_max_c")))
        run_date = str(row.get("run_date") or "")
        if not run_date:
            continue
        aifs_signal_time = f"{run_date[:4]}-{run_date[4:6]}-{run_date[6:]}T00:00:00+00:00" if aifs_bucket == actual_bucket else None
        internal_signal_time = row.get("internal_shift_time_utc") if internal_bucket == actual_bucket or row.get("internal_shift_time_utc") else None
        category = "no_clear_lead"
        lead_minutes = None
        if aifs_signal_time and internal_signal_time:
            aifs_dt = _iso_to_dt(str(aifs_signal_time))
            internal_dt = _iso_to_dt(str(internal_signal_time))
            if aifs_dt is not None and internal_dt is not None:
                lead_minutes = round((internal_dt - aifs_dt).total_seconds() / 60.0, 1)
                if lead_minutes > 5:
                    category = "aifs_led"
                elif abs(lead_minutes) <= 5:
                    category = "simultaneous"
                else:
                    category = "internal_led"
        elif aifs_signal_time and not internal_signal_time:
            category = "aifs_led"
        elif internal_signal_time and not aifs_signal_time:
            category = "internal_led"
        rows.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "regime_tags": ",".join(row.get("regime_tags") or []),
                "aifs_signal_time_utc": aifs_signal_time,
                "internal_signal_time_utc": internal_signal_time,
                "lead_minutes": lead_minutes,
                "leadlag_category": category,
                "internal_bucket_flip_count": row.get("internal_bucket_flip_count"),
                "internal_min_flip_gap_minutes": row.get("internal_min_flip_gap_minutes"),
                "ens_spread_c": row.get("ens_spread_c"),
                "ens_coverage_ratio_total": row.get("ens_coverage_ratio_total"),
            }
        )
    return rows


def _decision_usefulness_rows(joined_rows: Sequence[Dict[str, object]], leadlag_rows: Sequence[Dict]) -> List[Dict]:
    leadlag_by_key = {(row["icao"], row["local_date"]): row for row in leadlag_rows}
    grouped: Dict[Tuple[str, str], List[Dict[str, object]]] = defaultdict(list)
    for row in joined_rows:
        for tag in row.get("regime_tags") or ["unclassified"]:
            grouped[(str(row.get("icao") or ""), str(tag))].append(row)

    result: List[Dict] = []
    for (icao, regime_tag), rows in sorted(grouped.items()):
        benchmark_better_days = 0
        internal_better_days = 0
        aifs_led_days = 0
        unstable_days = 0
        advantages: List[float] = []
        coverage_values: List[float] = []
        for row in rows:
            aifs_candidates = [
                abs(value)
                for value in [
                    safe_float(row.get("aifs_single_error_c")),
                    safe_float(row.get("aifs_ens_error_c")),
                ]
                if value is not None
            ]
            internal_error = safe_float(row.get("internal_error_c"))
            if aifs_candidates and internal_error is not None:
                benchmark_error = min(aifs_candidates)
                advantages.append(internal_error.__abs__() - benchmark_error)
                if benchmark_error + 1e-9 < abs(internal_error):
                    benchmark_better_days += 1
                elif benchmark_error > abs(internal_error) + 1e-9:
                    internal_better_days += 1
            leadlag = leadlag_by_key.get((str(row.get("icao")), str(row.get("local_date"))))
            if leadlag and leadlag.get("leadlag_category") == "aifs_led":
                aifs_led_days += 1
            if (safe_float(row.get("ens_spread_c")) or 0.0) > 2.0 or (safe_float(row.get("internal_min_flip_gap_minutes")) or 999.0) <= 5.0:
                unstable_days += 1
            if safe_float(row.get("ens_coverage_ratio_total")) is not None:
                coverage_values.append(float(row["ens_coverage_ratio_total"]))

        sample_days = len(rows)
        mean_advantage = _mean(advantages)
        mean_coverage = _mean(coverage_values)
        if sample_days < 2:
            usefulness = "tentative_shadow_only"
            rationale = "sample is too small for decision support"
        elif mean_coverage is not None and mean_coverage < 0.4:
            usefulness = "coverage_limited_shadow_only"
            rationale = "ENS coverage is still too partial for reliable benchmark support"
        elif internal_better_days >= benchmark_better_days + 1:
            usefulness = "unsafe_noise"
            rationale = "internal stack wins more often, so benchmark divergence is risky"
        elif unstable_days >= max(1, sample_days // 2):
            usefulness = "pretty_but_noisy"
            rationale = "benchmark can look smart but is unstable on spread/flip windows"
        elif mean_advantage is not None and mean_advantage > 0.5 and aifs_led_days >= 1:
            usefulness = "shadow_decision_support"
            rationale = "benchmark shows repeatable same-timestamp advantage and at least one lead day"
        else:
            usefulness = "diagnostic_shadow_only"
            rationale = "benchmark is useful for divergence review, but not for stronger decision support"

        result.append(
            {
                "icao": icao,
                "city": rows[0].get("city"),
                "regime_tag": regime_tag,
                "sample_days": sample_days,
                "benchmark_better_days": benchmark_better_days,
                "internal_better_days": internal_better_days,
                "aifs_led_days": aifs_led_days,
                "unstable_days": unstable_days,
                "mean_advantage_c": None if mean_advantage is None else round(mean_advantage, 2),
                "mean_ens_coverage_ratio_total": None if mean_coverage is None else round(mean_coverage, 3),
                "decision_usefulness": usefulness,
                "action_mode": "shadow_only",
                "rationale": rationale,
            }
        )
    return result


def render_deepening_spec() -> str:
    return "\n".join(
        [
            "# ECMWF benchmark deepening spec",
            "",
            "## Mission",
            "- Move the ECMWF AI benchmark from simple average-error comparison to regime-aware, timing-aware, and reliability-aware shadow verification.",
            "",
            "## Rules",
            "- AIFS remains benchmark-only and shadow-only.",
            "- Partial ENS coverage is allowed, but every report must say when coverage is incomplete.",
            "- Divergence with the internal stack is decomposed by regime and timing before any usefulness verdict is assigned.",
            "",
            "## Target outputs",
            "- ENS coverage report by run date and step.",
            "- Station/regime scorecards with error, timing drift, and stability.",
            "- Calibration/reliability report with bucket-based probability diagnostics.",
            "- Lead/lag deep dive that shows whether AIFS leads or only looks good after the fact.",
            "- Decision usefulness matrix that explicitly blocks any move to live action.",
        ]
    ) + "\n"


def render_calibration_report(calibration: Dict[str, Dict[str, Optional[float]]], decision_rows: Sequence[Dict]) -> str:
    useful = [row for row in decision_rows if row.get("decision_usefulness") == "shadow_decision_support"]
    noisy = [row for row in decision_rows if row.get("decision_usefulness") in {"pretty_but_noisy", "unsafe_noise"}]
    return "\n".join(
        [
            "# ECMWF calibration report",
            "",
            "## Reading rule",
            "- This report uses bucket-based probability diagnostics on integer Tmax buckets.",
            "- For `AIFS Single` and `internal`, the distribution is degenerate (100% on one bucket).",
            "- For `AIFS ENS`, probabilities come from sampled member daily-max buckets, so calibration numbers are informative but still limited by coverage.",
            "",
            render_table(
                ["Model", "Brier", "Reliability", "Resolution", "Uncertainty", "Skill", "Sharpness", "P(realized bucket)"],
                [
                    [
                        model,
                        metrics.get("brier_score"),
                        metrics.get("reliability"),
                        metrics.get("resolution"),
                        metrics.get("uncertainty"),
                        metrics.get("brier_skill"),
                        metrics.get("sharpness"),
                        metrics.get("mean_realized_bucket_probability"),
                    ]
                    for model, metrics in calibration.items()
                ],
            ),
            "",
            "## Interpretation",
            f"- Strongest shadow-usefulness rows: **{len(useful)}**.",
            f"- Noisy / unsafe rows: **{len(noisy)}**.",
            "- Lower reliability is better; higher resolution and sharpness are better only if they do not come from unstable partial-sample noise.",
            "- Because ENS is still partially sampled, treat calibration improvements as benchmark evidence, not as action permission.",
        ]
    ) + "\n"


def render_leadlag_deep_dive(leadlag_rows: Sequence[Dict], usefulness_rows: Sequence[Dict]) -> str:
    counts = Counter(str(row.get("leadlag_category") or "unknown") for row in leadlag_rows)
    strongest = sorted(
        [row for row in leadlag_rows if row.get("leadlag_category") == "aifs_led" and safe_float(row.get("lead_minutes")) is not None],
        key=lambda row: float(row["lead_minutes"]),
        reverse=True,
    )[:8]
    support_rows = [row for row in usefulness_rows if row.get("decision_usefulness") == "shadow_decision_support"]
    support_summary = ", ".join(f"{row['icao']}:{row['regime_tag']}" for row in support_rows) if support_rows else "none"
    return "\n".join(
        [
            "# ECMWF lead/lag deep dive",
            "",
            "## Headline",
            f"- `aifs_led`: **{counts.get('aifs_led', 0)}**",
            f"- `internal_led`: **{counts.get('internal_led', 0)}**",
            f"- `simultaneous`: **{counts.get('simultaneous', 0)}**",
            f"- `no_clear_lead`: **{counts.get('no_clear_lead', 0)}**",
            "",
            "## Best AIFS-led cases",
            render_table(
                ["Station", "Date", "Lead (min)", "Regimes", "Internal flips", "Min flip gap"],
                [
                    [
                        row.get("icao"),
                        row.get("local_date"),
                        row.get("lead_minutes"),
                        row.get("regime_tags"),
                        row.get("internal_bucket_flip_count"),
                        row.get("internal_min_flip_gap_minutes"),
                    ]
                    for row in strongest
                ],
            ),
            "",
            "## Decision reading",
            f"- Regime rows currently strong enough for `shadow_decision_support`: **{support_summary}**.",
            "- If AIFS leads but ENS spread is wide or internal flips collapse into <=5 minute windows, keep the case in shadow and treat it as execution-fragile.",
        ]
    ) + "\n"


def render_shadow_report(joined_rows: Sequence[Dict], coverage_rows: Sequence[Dict], usefulness_rows: Sequence[Dict]) -> str:
    full_requested = sum(1 for row in coverage_rows if row.get("coverage_state") == "full_requested")
    total_coverage_rows = len(coverage_rows)
    strong_support = [row for row in usefulness_rows if row.get("decision_usefulness") == "shadow_decision_support"]
    diagnostic_only = [row for row in usefulness_rows if row.get("decision_usefulness") == "diagnostic_shadow_only"]
    coverage_limited = [row for row in usefulness_rows if row.get("decision_usefulness") == "coverage_limited_shadow_only"]
    tentative = [row for row in usefulness_rows if row.get("decision_usefulness") == "tentative_shadow_only"]
    noisy = [row for row in usefulness_rows if row.get("decision_usefulness") in {"pretty_but_noisy", "unsafe_noise"}]
    return "\n".join(
        [
            "# ECMWF deepening shadow report",
            "",
            "## Status",
            f"- Station-day benchmark rows: **{len(joined_rows)}**.",
            f"- ENS coverage rows at run-step level: **{total_coverage_rows}**, full-requested: **{full_requested}**.",
            "- ECMWF AI remains `shadow-only` and is not wired into live action.",
            "",
            "## Decision usefulness verdict",
            f"- Strong shadow-decision-support rows: **{len(strong_support)}**.",
            f"- Diagnostic-only rows: **{len(diagnostic_only)}**.",
            f"- Coverage-limited shadow-only rows: **{len(coverage_limited)}**.",
            f"- Tentative shadow-only rows: **{len(tentative)}**.",
            f"- Noisy / unsafe rows: **{len(noisy)}**.",
            "",
            "## Plain-language reading",
            "- The benchmark is now good enough to say *where* AIFS helps, where it only looks smart, and where partial ENS coverage or short-window instability still blocks stronger use.",
            "- This still does not authorize live action. It only strengthens shadow evaluation and divergence review.",
        ]
    ) + "\n"


def build_ecmwf_ai_deepening_outputs(repo_root: Path) -> Dict[str, object]:
    cache = load_ecmwf_cache(repo_root / CACHE_PATH)
    joined_rows = _build_joined_rows(repo_root)
    coverage_rows = _build_coverage_rows(cache)
    regime_scorecards = _scorecard_rows(joined_rows)
    calibration = _calibration_rows(joined_rows)
    leadlag_rows = _leadlag_rows(joined_rows)
    usefulness_rows = _decision_usefulness_rows(joined_rows, leadlag_rows)

    spec_path = repo_root / DEEPENING_SPEC_PATH
    coverage_path = repo_root / ENS_COVERAGE_REPORT_PATH
    scorecards_path = repo_root / REGIME_SCORECARDS_PATH
    calibration_path = repo_root / CALIBRATION_REPORT_PATH
    leadlag_path = repo_root / LEADLAG_DEEP_DIVE_PATH
    usefulness_path = repo_root / DECISION_USEFULNESS_MATRIX_PATH
    shadow_path = repo_root / DEEPENING_SHADOW_REPORT_PATH

    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(render_deepening_spec(), encoding="utf-8")
    write_csv(coverage_path, coverage_rows)
    write_csv(scorecards_path, regime_scorecards)
    calibration_path.write_text(render_calibration_report(calibration, usefulness_rows), encoding="utf-8")
    leadlag_path.write_text(render_leadlag_deep_dive(leadlag_rows, usefulness_rows), encoding="utf-8")
    write_csv(usefulness_path, usefulness_rows)
    shadow_path.write_text(render_shadow_report(joined_rows, coverage_rows, usefulness_rows), encoding="utf-8")

    return {
        "spec_path": spec_path,
        "coverage_path": coverage_path,
        "scorecards_path": scorecards_path,
        "calibration_path": calibration_path,
        "leadlag_path": leadlag_path,
        "usefulness_path": usefulness_path,
        "shadow_report_path": shadow_path,
        "joined_rows": joined_rows,
        "coverage_rows": coverage_rows,
        "regime_scorecards": regime_scorecards,
        "calibration": calibration,
        "leadlag_rows": leadlag_rows,
        "usefulness_rows": usefulness_rows,
    }
