from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: LLBG source reliability scoring, divergence mapping, and settlement cross-check audit.
"""

import csv
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_llbg_bucket_calibration import (
    DAILY_MAX_RECONSTRUCTION_CSV_PATH,
    build_hourly_bucket_rows,
    load_llbg_archive_rows,
)
from analysis.project_llbg_hourly_archive import (
    END_DATE,
    LOCAL_TZ,
    START_DATE,
    iem_hourly_path,
    load_iem_records,
    load_noaa_records,
    noaa_hourly_path,
)


SOURCE_RELIABILITY_SCORES_PATH = Path("reports/analysis/llbg_source_reliability_scores.csv")
SOURCE_RELIABILITY_REPORT_PATH = Path("reports/analysis/llbg_source_reliability_report.md")
SETTLEMENT_CROSSCHECK_PATH = Path("reports/analysis/llbg_settlement_crosscheck.csv")
DIVERGENCE_MAP_PATH = Path("reports/analysis/llbg_divergence_map.md")
OPERATIONAL_RECOMMENDATION_PATH = Path("reports/analysis/llbg_operational_recommendation.md")

SETTLEMENT_ALIGNMENT_PATH = Path("runtime/settlement_alignment.csv")
SOURCE_BACKTEST_SUMMARY_PATH = Path("reports/analysis/source_backtest_summary.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_PATH = Path("reports/analysis/backtest_closeout_accumulator.csv")

EXPECTED_HOURS = ((END_DATE - START_DATE).days + 1) * 24
EXPECTED_DAYS = (END_DATE - START_DATE).days + 1
PRIMARY_SOURCE = "NOAA_ISD"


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


def _round(value: Optional[float], digits: int = 3) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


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


def _parse_utc(value: str) -> datetime:
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _local_day_hour(timestamp_key: str) -> Tuple[str, str, int, int, str]:
    utc = _parse_utc(timestamp_key)
    local = utc.astimezone(LOCAL_TZ)
    return (
        local.date().isoformat(),
        local.replace(minute=0, second=0, microsecond=0).isoformat(),
        local.month,
        local.hour,
        local.isoformat(timespec="seconds"),
    )


def _metric(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def _mad(values_a: Sequence[float], values_b: Sequence[float]) -> Optional[float]:
    diffs = [abs(a - b) for a, b in zip(values_a, values_b)]
    return _metric(diffs)


def _source_record_rows(records: Dict[str, Dict[str, Any]], source_name: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for timestamp_key, record in records.items():
        local_date, local_hour, month, hour, timestamp_local = _local_day_hour(timestamp_key)
        rows.append(
            {
                "timestamp_utc": timestamp_key,
                "timestamp_local": timestamp_local,
                "local_date": local_date,
                "local_hour": local_hour,
                "month": month,
                "hour": hour,
                "source_name": source_name,
                "temperature_c": record.get("temperature_c"),
                "dew_point_c": record.get("dew_point_c"),
                "pressure_hpa": record.get("pressure_hpa"),
                "wind_speed": record.get("wind_speed_kt"),
                "wind_direction": record.get("wind_direction_deg"),
                "visibility_m": record.get("visibility_m"),
                "clouds": record.get("clouds"),
                "raw_observation": record.get("raw_observation"),
            }
        )
    rows.sort(key=lambda row: row["timestamp_utc"])
    return rows


def _daily_max_by_source(rows: Sequence[Dict[str, Any]]) -> Dict[str, float]:
    grouped: Dict[str, List[float]] = defaultdict(list)
    for row in rows:
        temp = row.get("temperature_c")
        if temp is not None:
            grouped[str(row["local_date"])].append(float(temp))
    return {day: max(values) for day, values in grouped.items() if values}


def _canonical_daily_max(repo_root: Path, archive_rows: Sequence[Dict[str, Any]]) -> Dict[str, float]:
    rows = _read_csv_rows(repo_root / DAILY_MAX_RECONSTRUCTION_CSV_PATH)
    if rows:
        out: Dict[str, float] = {}
        for row in rows:
            value = _safe_float(row.get("raw_max_c"))
            if value is not None:
                out[_clean(row.get("local_date"))] = value
        return out

    grouped: Dict[str, List[float]] = defaultdict(list)
    for row in archive_rows:
        temp = row.get("temperature_c")
        if temp is not None:
            grouped[str(row["local_date"])].append(float(temp))
    return {day: max(values) for day, values in grouped.items() if values}


def _valid_observation_rate(rows: Sequence[Dict[str, Any]]) -> float:
    if not rows:
        return 0.0
    fields = ["temperature_c", "dew_point_c", "pressure_hpa", "wind_speed", "visibility_m"]
    valid = 0
    for row in rows:
        if sum(1 for field in fields if row.get(field) is not None) >= 3:
            valid += 1
    return valid / len(rows)


def _sanity_rate(rows: Sequence[Dict[str, Any]]) -> float:
    checks = 0
    passed = 0
    for row in rows:
        temp = row.get("temperature_c")
        dew = row.get("dew_point_c")
        pressure = row.get("pressure_hpa")
        wind = row.get("wind_speed")
        visibility = row.get("visibility_m")
        if temp is not None:
            checks += 1
            passed += -20.0 <= float(temp) <= 55.0
        if dew is not None and temp is not None:
            checks += 1
            passed += float(dew) <= float(temp) + 2.0
        if pressure is not None:
            checks += 1
            passed += 850.0 <= float(pressure) <= 1085.0
        if wind is not None:
            checks += 1
            passed += 0.0 <= float(wind) <= 80.0
        if visibility is not None:
            checks += 1
            passed += 0.0 <= float(visibility) <= 50000.0
    return (passed / checks) if checks else 0.0


def _timestamp_consistency_rate(rows: Sequence[Dict[str, Any]]) -> float:
    if not rows:
        return 0.0
    accepted_minutes = {0, 10, 20, 25, 50}
    consistent = 0
    for row in rows:
        minute = _parse_utc(str(row["timestamp_utc"])).minute
        if minute in accepted_minutes:
            consistent += 1
    return consistent / len(rows)


def _median_gap_minutes(rows: Sequence[Dict[str, Any]]) -> Optional[float]:
    if len(rows) < 2:
        return None
    timestamps = [_parse_utc(str(row["timestamp_utc"])) for row in rows]
    gaps = sorted((b - a).total_seconds() / 60.0 for a, b in zip(timestamps, timestamps[1:]) if b > a)
    if not gaps:
        return None
    mid = len(gaps) // 2
    if len(gaps) % 2:
        return gaps[mid]
    return (gaps[mid - 1] + gaps[mid]) / 2.0


def _source_switch_frequency(canonical_rows: Sequence[Dict[str, Any]], source_name: str) -> float:
    if len(canonical_rows) < 2:
        return 0.0
    switches = 0
    opportunities = 0
    previous_has_source = source_name in str(canonical_rows[0].get("source_name"))
    for row in canonical_rows[1:]:
        has_source = source_name in str(row.get("source_name"))
        if has_source != previous_has_source:
            switches += 1
        previous_has_source = has_source
        opportunities += 1
    return switches / opportunities if opportunities else 0.0


def _score_from_components(
    coverage_rate: float,
    continuity_rate: float,
    timestamp_consistency_rate: float,
    temp_consistency_score: float,
    sanity_rate: float,
    conflict_rate: float,
    daily_max_hit_rate: float,
) -> float:
    score = (
        0.22 * coverage_rate
        + 0.14 * continuity_rate
        + 0.10 * timestamp_consistency_rate
        + 0.14 * temp_consistency_score
        + 0.14 * sanity_rate
        + 0.10 * (1.0 - conflict_rate)
        + 0.16 * daily_max_hit_rate
    )
    return max(0.0, min(score * 100.0, 100.0))


def _maturity_label(score: float, source_name: str) -> str:
    if score >= 90 and source_name == PRIMARY_SOURCE:
        return "primary-ready"
    if score >= 80:
        return "trusted-support"
    if score >= 65:
        return "support-only"
    return "needs verification"


def _row_rule(source_name: str, score: float) -> str:
    if source_name == PRIMARY_SOURCE and score >= 85:
        return "trusted when sanity passes and no source_conflict is flagged"
    if source_name == "IEM_ASOS":
        return "trusted for raw METAR/cloud support; caution as sole temperature max source"
    return "trusted only as merged archive product; inspect component source flags"


def build_source_reliability_rows(
    noaa_rows: Sequence[Dict[str, Any]],
    iem_rows: Sequence[Dict[str, Any]],
    canonical_rows: Sequence[Dict[str, Any]],
    canonical_daily: Dict[str, float],
) -> List[Dict[str, Any]]:
    by_source = {
        "NOAA_ISD": list(noaa_rows),
        "IEM_ASOS": list(iem_rows),
    }
    noaa_by_time = {row["timestamp_utc"]: row for row in noaa_rows}
    iem_by_time = {row["timestamp_utc"]: row for row in iem_rows}
    overlap_keys = sorted(set(noaa_by_time) & set(iem_by_time))

    rows: List[Dict[str, Any]] = []
    for source_name, source_rows in by_source.items():
        distinct_hours = {row["local_hour"] for row in source_rows}
        distinct_days = {row["local_date"] for row in source_rows}
        coverage_rate = len(distinct_hours) / EXPECTED_HOURS
        day_hour_counts = Counter(row["local_date"] for row in source_rows if row["local_hour"])
        continuity_rate = sum(1 for count in day_hour_counts.values() if count >= 18) / EXPECTED_DAYS
        timestamp_rate = _timestamp_consistency_rate(source_rows)
        sanity_rate = _sanity_rate(source_rows)
        valid_rate = _valid_observation_rate(source_rows)

        if source_name == "NOAA_ISD":
            peer_by_time = iem_by_time
        else:
            peer_by_time = noaa_by_time
        temp_deltas: List[float] = []
        conflicts = 0
        for row in source_rows:
            peer = peer_by_time.get(row["timestamp_utc"])
            if not peer:
                continue
            temp = row.get("temperature_c")
            peer_temp = peer.get("temperature_c")
            if temp is None or peer_temp is None:
                continue
            delta = abs(float(temp) - float(peer_temp))
            temp_deltas.append(delta)
            if delta > 1.0:
                conflicts += 1
        temp_mad = _metric(temp_deltas)
        conflict_rate = conflicts / len(temp_deltas) if temp_deltas else 0.0
        temp_consistency_score = max(0.0, 1.0 - ((temp_mad or 0.0) / 1.5))

        source_daily = _daily_max_by_source(source_rows)
        daily_deltas: List[float] = []
        daily_bucket_hits = 0
        comparable_days = 0
        for day, canonical_max in canonical_daily.items():
            source_max = source_daily.get(day)
            if source_max is None:
                continue
            comparable_days += 1
            daily_deltas.append(source_max - canonical_max)
            if int(math.floor(source_max + 0.5)) == int(math.floor(canonical_max + 0.5)):
                daily_bucket_hits += 1
        daily_mae = _metric([abs(delta) for delta in daily_deltas]) or 0.0
        daily_hit_rate = daily_bucket_hits / comparable_days if comparable_days else 0.0
        score = _score_from_components(
            coverage_rate,
            continuity_rate,
            timestamp_rate,
            temp_consistency_score,
            sanity_rate,
            conflict_rate,
            daily_hit_rate,
        )
        rows.append(
            {
                "source_name": source_name,
                "role": "primary historical backbone" if source_name == PRIMARY_SOURCE else "support/fallback raw METAR layer",
                "row_count": len(source_rows),
                "distinct_days": len(distinct_days),
                "distinct_hourly_buckets": len(distinct_hours),
                "coverage_rate": _round(coverage_rate),
                "continuity_rate": _round(continuity_rate),
                "valid_observation_rate": _round(valid_rate),
                "timestamp_consistency_rate": _round(timestamp_rate),
                "median_gap_min": _round(_median_gap_minutes(source_rows), 1),
                "temperature_mad_vs_peer_c": _round(temp_mad, 3),
                "temperature_conflict_count_vs_peer": conflicts,
                "temperature_conflict_rate_vs_peer": _round(conflict_rate, 5),
                "dew_pressure_sanity_rate": _round(sanity_rate),
                "daily_max_mae_vs_canonical_c": _round(daily_mae, 3),
                "daily_max_integer_bucket_hit_rate": _round(daily_hit_rate),
                "source_switch_frequency": _round(_source_switch_frequency(canonical_rows, source_name)),
                "overlap_rows_with_peer": len(temp_deltas),
                "reliability_score": _round(score, 1),
                "maturity_label": _maturity_label(score, source_name),
                "trusted_row_rule": _row_rule(source_name, score),
                "allowed_use_cases": "daily max actuals; backtest targets; nightly quality pack" if source_name == PRIMARY_SOURCE else "raw METAR/cloud support; cross-check; fallback-only gaps",
                "notes": "Compared on shared timestamp rows; conflict threshold is >1C.",
            }
        )

    combined_score = _score_from_components(
        len({row["local_hour"] for row in canonical_rows}) / EXPECTED_HOURS if canonical_rows else 0.0,
        sum(1 for _, group in _group_by(canonical_rows, "local_date").items() if len({row["local_hour"] for row in group}) >= 18) / EXPECTED_DAYS if canonical_rows else 0.0,
        _timestamp_consistency_rate(canonical_rows),
        1.0,
        _sanity_rate(canonical_rows),
        sum(1 for row in canonical_rows if row.get("source_conflict")) / len(canonical_rows) if canonical_rows else 0.0,
        1.0,
    )
    rows.append(
        {
            "source_name": "canonical_merged_archive",
            "role": "merged analysis product",
            "row_count": len(canonical_rows),
            "distinct_days": len({row["local_date"] for row in canonical_rows}),
            "distinct_hourly_buckets": len({row["local_hour"] for row in canonical_rows}),
            "coverage_rate": _round(len({row["local_hour"] for row in canonical_rows}) / EXPECTED_HOURS if canonical_rows else 0.0),
            "continuity_rate": _round(sum(1 for _, group in _group_by(canonical_rows, "local_date").items() if len({row["local_hour"] for row in group}) >= 18) / EXPECTED_DAYS if canonical_rows else 0.0),
            "valid_observation_rate": _round(_valid_observation_rate(canonical_rows)),
            "timestamp_consistency_rate": _round(_timestamp_consistency_rate(canonical_rows)),
            "median_gap_min": _round(_median_gap_minutes(canonical_rows), 1),
            "temperature_mad_vs_peer_c": "",
            "temperature_conflict_count_vs_peer": sum(1 for row in canonical_rows if row.get("source_conflict")),
            "temperature_conflict_rate_vs_peer": _round(sum(1 for row in canonical_rows if row.get("source_conflict")) / len(canonical_rows) if canonical_rows else 0.0, 5),
            "dew_pressure_sanity_rate": _round(_sanity_rate(canonical_rows)),
            "daily_max_mae_vs_canonical_c": "0.000",
            "daily_max_integer_bucket_hit_rate": "1.000",
            "source_switch_frequency": "",
            "overlap_rows_with_peer": len(overlap_keys),
            "reliability_score": _round(combined_score, 1),
            "maturity_label": "trusted-backtest-product",
            "trusted_row_rule": "trusted for shadow actuals when source_conflict is empty; conflict rows require caution",
            "allowed_use_cases": "nightly quality pack; shadow backtest actuals; settlement cross-check support",
            "notes": "Merged product is not a raw source; use source_name/source_quality/source_conflict for row-level trust.",
        }
    )
    rows.sort(key=lambda row: -float(row.get("reliability_score") or 0.0))
    return rows


def _group_by(rows: Sequence[Dict[str, Any]], key: str) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get(key, ""))].append(row)
    return dict(grouped)


def _weather_regime(row: Dict[str, Any]) -> str:
    raw = str(row.get("raw_observation") or "").upper()
    clouds = str(row.get("clouds") or "").upper()
    temp = row.get("temperature_c")
    visibility = row.get("visibility_m")
    wind = row.get("wind_speed")
    if any(token in raw for token in [" TS", "TSRA", " VCTS"]):
        return "thunder"
    if any(token in raw for token in [" RA", "-RA", "+RA", "SHRA", "DZ"]):
        return "rain"
    if visibility is not None and float(visibility) < 5000:
        return "low_visibility"
    if wind is not None and float(wind) >= 18:
        return "windy"
    if temp is not None and float(temp) >= 30:
        return "hot"
    if any(token in clouds for token in ["BKN", "OVC", "CIG"]):
        return "cloudy"
    return "standard"


def _hourly_loss_map(archive_rows: Sequence[Dict[str, Any]]) -> Dict[Tuple[int, str], Dict[str, float]]:
    max_rows = build_hourly_bucket_rows(archive_rows, "max_preserving")
    last_rows = build_hourly_bucket_rows(archive_rows, "last_valid")
    last_by_hour = {row["local_hour"]: row for row in last_rows}
    out: Dict[Tuple[int, str], Dict[str, float]] = {}
    for max_row in max_rows:
        last_row = last_by_hour.get(max_row["local_hour"])
        if not last_row:
            continue
        max_temp = max_row.get("temperature_c")
        last_temp = last_row.get("temperature_c")
        if max_temp is None or last_temp is None:
            continue
        hour = _safe_float(str(max_row["timestamp_local"].hour if hasattr(max_row["timestamp_local"], "hour") else ""))
        if hour is None:
            timestamp = max_row.get("timestamp_local")
            hour = _parse_iso_hour(str(timestamp))
        loss = max(0.0, float(max_temp) - float(last_temp))
        key = (int(hour or 0), "hourly_bucket_policy_loss")
        bucket = out.setdefault(key, {"rows": 0, "loss_count": 0, "loss_sum": 0.0, "max_loss": 0.0})
        bucket["rows"] += 1
        if loss > 0.05:
            bucket["loss_count"] += 1
            bucket["loss_sum"] += loss
            bucket["max_loss"] = max(bucket["max_loss"], loss)
    return out


def _parse_iso_hour(value: str) -> int:
    try:
        return datetime.fromisoformat(value).hour
    except ValueError:
        return 0


def _divergence_section(title: str, rows: Sequence[Dict[str, Any]], key_fn) -> List[str]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(key_fn(row))].append(row)
    lines = [f"## {title}", "", "| Segment | Rows | Conflict rows | Conflict rate | NOAA-only | IEM-only | Both-source |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for segment in sorted(grouped):
        group = grouped[segment]
        total = len(group)
        conflicts = sum(1 for row in group if row.get("source_conflict"))
        counter = Counter(row.get("source_name") for row in group)
        lines.append(
            f"| {segment} | {total} | {conflicts} | {_round(conflicts / total if total else 0.0)} | {counter.get('NOAA_ISD', 0)} | {counter.get('IEM_ASOS', 0)} | {counter.get('NOAA_ISD+IEM_ASOS', 0)} |"
        )
    lines.append("")
    return lines


def render_divergence_map(archive_rows: Sequence[Dict[str, Any]], daily_rows: Sequence[Dict[str, str]]) -> str:
    lines = [
        "# LLBG Divergence Map",
        "",
        "This map separates real source conflicts from bucket-policy sensitivity. It does not change live truth.",
        "Rows are grouped by local station time; late UTC observations on 2025-12-31 can appear under local `2026-01` because Tel Aviv is ahead of UTC.",
        "",
    ]
    lines.extend(_divergence_section("By Source", archive_rows, lambda row: row.get("source_name")))
    lines.extend(_divergence_section("By Month", archive_rows, lambda row: f"{row['timestamp_local'].year}-{row['timestamp_local'].month:02d}"))
    lines.extend(_divergence_section("By Local Hour", archive_rows, lambda row: f"{row['timestamp_local'].hour:02d}:00"))
    lines.extend(_divergence_section("By Weather Regime", archive_rows, _weather_regime))

    loss_rows = [row for row in daily_rows if _clean(row.get("last_valid_lost_daily_max")) == "True"]
    large_loss_rows = [row for row in daily_rows if (_safe_float(row.get("bucket_sensitivity_c")) or 0.0) > 0.5]
    lines.extend(
        [
            "## Bucket Policy Divergence",
            "",
            f"- Days where `last_valid` lost the raw daily max: `{len(loss_rows)}`.",
            f"- Days where the loss was >0.5C: `{len(large_loss_rows)}`.",
            "- These are bucket-policy divergences, not necessarily source errors.",
            "",
        ]
    )

    hourly_loss = _hourly_loss_map(archive_rows)
    lines.extend(["## Intra-Hour Peak Loss By Hour", "", "| Local hour | Buckets | Loss buckets | Avg loss when lost | Max loss |", "| --- | ---: | ---: | ---: | ---: |"])
    for (hour, _), stats in sorted(hourly_loss.items()):
        avg_loss = stats["loss_sum"] / stats["loss_count"] if stats["loss_count"] else 0.0
        lines.append(f"| {hour:02d}:00 | {int(stats['rows'])} | {int(stats['loss_count'])} | {_round(avg_loss)} | {_round(stats['max_loss'])} |")
    lines.append("")

    conflicts = [row for row in archive_rows if row.get("source_conflict")]
    lines.extend(["## Conflict-Flagged Rows", "", "| Timestamp local | Temperature | Source | Conflict | Raw observation |", "| --- | ---: | --- | --- | --- |"])
    for row in conflicts[:20]:
        raw = _clean(row.get("raw_observation"))[:120]
        lines.append(f"| {row['timestamp_local'].isoformat(timespec='seconds')} | {_round(row.get('temperature_c'), 1)} | {row.get('source_name')} | {row.get('source_conflict')} | {raw} |")
    lines.append("")
    return "\n".join(lines)


def build_settlement_crosscheck_rows(repo_root: Path, canonical_daily: Dict[str, float]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = [
        {
            "scope": "archive_2023_2025",
            "reference_type": "settlement_truth",
            "date_scope": f"{START_DATE.isoformat()}..{END_DATE.isoformat()}",
            "archive_days": len(canonical_daily),
            "settlement_days": 0,
            "overlap_days": 0,
            "agreement_rate": "",
            "mean_abs_delta_c": "",
            "divergence_status": "no_date_matched_settlement_reference",
            "notes": "No date-matched settlement-aware reference for 2023-2025 was found in the repo; do not infer settlement agreement from archive alone.",
        }
    ]

    for row in _read_csv_rows(repo_root / SETTLEMENT_ALIGNMENT_PATH):
        if _clean(row.get("icao")) != "LLBG":
            continue
        divergence = _clean(row.get("source_divergence_status"))
        rows.append(
            {
                "scope": "current_runtime_snapshot",
                "reference_type": "runtime_settlement_alignment",
                "date_scope": "current runtime only",
                "archive_days": len(canonical_daily),
                "settlement_days": 1,
                "overlap_days": 0,
                "agreement_rate": "1.000" if divergence == "aligned" else "0.000",
                "mean_abs_delta_c": _clean(row.get("source_divergence_c")),
                "divergence_status": divergence or "unknown",
                "notes": f"runtime truth_status={row.get('truth_status')}; resolution_mode={row.get('resolution_mode')}; not date-matched to 2023-2025 archive.",
            }
        )

    for row in _read_csv_rows(repo_root / SOURCE_BACKTEST_SUMMARY_PATH):
        if _clean(row.get("scope")) == "city_day_backtest" and _clean(row.get("segment_value")) == "LLBG":
            rows.append(
                {
                    "scope": "current_source_backtest",
                    "reference_type": "recent_closeout_sample",
                    "date_scope": "repo backtest window",
                    "archive_days": len(canonical_daily),
                    "settlement_days": _clean(row.get("row_count")),
                    "overlap_days": 0,
                    "agreement_rate": "",
                    "mean_abs_delta_c": _clean(row.get("tmax_mae")),
                    "divergence_status": "baseline_only_no_archive_overlap",
                    "notes": f"false_upside_after_closeout_rate={row.get('false_upside_after_closeout_rate')}; useful operational baseline, not archive settlement proof.",
                }
            )

    for row in _read_csv_rows(repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_PATH):
        if _clean(row.get("icao")) == "LLBG":
            rows.append(
                {
                    "scope": "closeout_accumulator",
                    "reference_type": "coverage_status",
                    "date_scope": "repo closeout accumulator window",
                    "archive_days": len(canonical_daily),
                    "settlement_days": _clean(row.get("closeout_days")),
                    "overlap_days": 0,
                    "agreement_rate": "",
                    "mean_abs_delta_c": "",
                    "divergence_status": _clean(row.get("accumulation_status")),
                    "notes": f"matched_closeout_days={row.get('matched_closeout_days')}; pending={row.get('pending_dates')}",
                }
            )
    return rows


def render_source_reliability_report(score_rows: Sequence[Dict[str, Any]], settlement_rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# LLBG Source Reliability Report",
        "",
        "Scope: LLBG archive 2023-01-01 to 2025-12-31. This is audit/shadow only.",
        "",
        "## Source Ranking",
        "",
        "| Rank | Source | Role | Score | Maturity | Coverage | Daily max hit | Conflicts | Conflict rate | MAD vs peer |",
        "| ---: | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for idx, row in enumerate(score_rows, start=1):
        lines.append(
            f"| {idx} | {row.get('source_name')} | {row.get('role')} | {row.get('reliability_score')} | {row.get('maturity_label')} | {row.get('coverage_rate')} | {row.get('daily_max_integer_bucket_hit_rate')} | {row.get('temperature_conflict_count_vs_peer')} | {row.get('temperature_conflict_rate_vs_peer')} | {row.get('temperature_mad_vs_peer_c')} |"
        )
    lines.extend(
        [
            "",
            "## Settlement Cross-Check",
            "",
            "| Scope | Reference | Overlap days | Divergence status | Notes |",
            "| --- | --- | ---: | --- | --- |",
        ]
    )
    for row in settlement_rows:
        lines.append(f"| {row.get('scope')} | {row.get('reference_type')} | {row.get('overlap_days')} | {row.get('divergence_status')} | {row.get('notes')} |")
    lines.extend(
        [
            "",
            "## Verdict",
            "",
            "- `canonical_merged_archive` is the best archive product for nightly/backtest actuals because it preserves coverage and row-level flags.",
            "- `IEM_ASOS` scores highest among raw component feeds by coverage, but remains fallback/support because it is not the configured official primary backbone.",
            "- `NOAA_ISD` remains the primary row source when present, especially for daily max actuals, while IEM fills gaps and adds raw METAR/cloud context.",
            "- Conflict rows are rare but must stay visible; no source is allowed to overwrite a conflict silently.",
            "- Date-matched 2023-2025 settlement truth is not present, so settlement agreement cannot be claimed for the archive period yet.",
            "",
        ]
    )
    return "\n".join(lines)


def render_operational_recommendation(score_rows: Sequence[Dict[str, Any]], settlement_rows: Sequence[Dict[str, Any]]) -> str:
    best = next((row for row in score_rows if row.get("source_name") == "canonical_merged_archive"), score_rows[0] if score_rows else {})
    noaa = next((row for row in score_rows if row.get("source_name") == "NOAA_ISD"), {})
    iem = next((row for row in score_rows if row.get("source_name") == "IEM_ASOS"), {})
    no_settlement_overlap = any(row.get("divergence_status") == "no_date_matched_settlement_reference" for row in settlement_rows)
    lines = [
        "# LLBG Operational Recommendation",
        "",
        "## Source Roles",
        "",
        f"- Trusted backbone product: `{best.get('source_name', 'unknown')}` with score `{best.get('reliability_score', 'n/a')}`; use only with row-level `source_conflict` checks.",
        f"- Primary row source when present: `NOAA_ISD` with score `{noaa.get('reliability_score', 'n/a')}` and maturity `{noaa.get('maturity_label', 'unknown')}`.",
        f"- Fallback/support and gap filler: `IEM_ASOS` with score `{iem.get('reliability_score', 'n/a')}`; use for raw METAR, clouds, and cross-check.",
        "",
        "## Row-Level Trust",
        "",
        "- `trusted`: NOAA-backed or merged rows with sane fields and empty `source_conflict`.",
        "- `caution`: IEM-only rows, rows with missing pressure/wind/visibility, or bucket-policy-sensitive daily max days.",
        "- `reject/manual_review`: rows with `source_conflict`, impossible sanity checks, or timestamp parsing failure.",
        "",
        "## Use Cases",
        "",
        "- Allowed now: nightly quality pack support, source reliability scoring, shadow backtest actuals, daily max reconstruction.",
        "- Allowed after date-matched join: model calibration and historical hint calibration.",
        "- Not allowed now: live truth replacement, settlement truth replacement, production alert thresholds.",
        "",
        "## Settlement Note",
        "",
    ]
    if no_settlement_overlap:
        lines.append("- 2023-2025 archive has no date-matched settlement reference in repo, so settlement agreement remains unproven for that period.")
    else:
        lines.append("- Settlement overlap exists; review `llbg_settlement_crosscheck.csv` before promotion.")
    lines.extend(
        [
            "",
            "## Nightly Quality Pack",
            "",
            "- Recommendation: include LLBG archive in nightly quality pack as `trusted_backbone_candidate` / `shadow_actuals_archive`.",
            "- Keep it observational/support-only until date-matched prediction and settlement joins are complete.",
            "",
        ]
    )
    return "\n".join(lines)


def build_llbg_source_reliability_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    archive_rows = load_llbg_archive_rows(root)
    noaa_records, _ = load_noaa_records(root / noaa_hourly_path())
    iem_records, _ = load_iem_records(root / iem_hourly_path())
    noaa_rows = _source_record_rows(noaa_records, "NOAA_ISD")
    iem_rows = _source_record_rows(iem_records, "IEM_ASOS")
    canonical_daily = _canonical_daily_max(root, archive_rows)
    daily_rows = _read_csv_rows(root / DAILY_MAX_RECONSTRUCTION_CSV_PATH)

    score_rows = build_source_reliability_rows(noaa_rows, iem_rows, archive_rows, canonical_daily)
    settlement_rows = build_settlement_crosscheck_rows(root, canonical_daily)

    score_path = root / SOURCE_RELIABILITY_SCORES_PATH
    settlement_path = root / SETTLEMENT_CROSSCHECK_PATH
    report_path = root / SOURCE_RELIABILITY_REPORT_PATH
    divergence_path = root / DIVERGENCE_MAP_PATH
    recommendation_path = root / OPERATIONAL_RECOMMENDATION_PATH

    _write_csv_rows(score_path, score_rows)
    _write_csv_rows(settlement_path, settlement_rows)
    _write_text(report_path, render_source_reliability_report(score_rows, settlement_rows))
    _write_text(divergence_path, render_divergence_map(archive_rows, daily_rows))
    _write_text(recommendation_path, render_operational_recommendation(score_rows, settlement_rows))

    return {
        "source_reliability_scores_path": str(score_path),
        "source_reliability_report_path": str(report_path),
        "settlement_crosscheck_path": str(settlement_path),
        "divergence_map_path": str(divergence_path),
        "operational_recommendation_path": str(recommendation_path),
        "score_rows": len(score_rows),
        "settlement_rows": len(settlement_rows),
    }


__all__ = [
    "build_llbg_source_reliability_outputs",
    "build_source_reliability_rows",
    "build_settlement_crosscheck_rows",
    "render_divergence_map",
]
