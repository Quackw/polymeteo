"""Pure output/policy helpers for build_moscow_archive_readiness.

This module contains only archive coverage/readiness calculations and markdown
rendering helpers. It does not download data, merge sources, or write files.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Optional, Sequence, Tuple


def expected_hours(start_date: date, end_date: date) -> int:
    return int(((end_date + timedelta(days=1)) - start_date).total_seconds() // 3600)


def observed_hour_bounds(rows: Sequence[Dict[str, Any]]) -> Tuple[Optional[datetime], Optional[datetime]]:
    hours = sorted(
        {
            datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
            for row in rows
        }
    )
    if not hours:
        return None, None
    return hours[0], hours[-1]


def hour_span_count(start_hour: Optional[datetime], end_hour: Optional[datetime]) -> int:
    if not start_hour or not end_hour or end_hour < start_hour:
        return 0
    return int((end_hour - start_hour).total_seconds() // 3600) + 1


def hourly_bucket_count(rows: Sequence[Dict[str, Any]], source_filter: Optional[str] = None) -> int:
    hours = set()
    for row in rows:
        if source_filter and source_filter not in str(row.get("source_name") or ""):
            continue
        timestamp = datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc)
        hours.add(timestamp.replace(minute=0, second=0, microsecond=0).isoformat())
    return len(hours)


def month_key_from_local(row: Dict[str, Any]) -> str:
    dt = datetime.fromisoformat(str(row["timestamp_local"]))
    return dt.strftime("%Y-%m")


def field_coverage(rows: Sequence[Dict[str, Any]], field: str) -> float:
    if not rows:
        return 0.0
    covered = 0
    for row in rows:
        value = row.get(field)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        covered += 1
    return covered / len(rows)


def longest_missing_hour_run(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> Tuple[int, str, str]:
    observed_hours = {
        datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).replace(minute=0, second=0, microsecond=0)
        for row in rows
    }
    current = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    best_len = 0
    best_start: Optional[datetime] = None
    run_start: Optional[datetime] = None
    run_len = 0
    while current < end:
        if current not in observed_hours:
            if run_start is None:
                run_start = current
            run_len += 1
        else:
            if run_len > best_len:
                best_len = run_len
                best_start = run_start
            run_start = None
            run_len = 0
        current += timedelta(hours=1)
    if run_len > best_len:
        best_len = run_len
        best_start = run_start
    if not best_start:
        return 0, "", ""
    return best_len, best_start.isoformat(), (best_start + timedelta(hours=best_len - 1)).isoformat()


def source_switch_rate(rows: Sequence[Dict[str, Any]]) -> float:
    previous = None
    switches = 0
    comparable = 0
    for row in rows:
        source = str(row.get("source_name") or "").strip()
        if not source:
            continue
        if previous is not None:
            comparable += 1
            if source != previous:
                switches += 1
        previous = source
    return switches / comparable if comparable else 0.0


def source_status(coverage: float, conflict_rate: float = 0.0) -> str:
    if coverage >= 0.90 and conflict_rate <= 0.005:
        return "OK"
    if coverage >= 0.50 and conflict_rate <= 0.02:
        return "FRAGILE"
    return "WEAK"


def readiness_status(hourly_coverage: float, temp_coverage: float, good_day_rate: float, conflict_rate: float, longest_gap_hours: int) -> str:
    if hourly_coverage >= 0.95 and temp_coverage >= 0.98 and good_day_rate >= 0.90 and conflict_rate <= 0.005 and longest_gap_hours <= 72:
        return "READY"
    if hourly_coverage >= 0.80 and temp_coverage >= 0.90 and good_day_rate >= 0.75 and conflict_rate <= 0.02:
        return "PARTIAL"
    if hourly_coverage >= 0.40 and temp_coverage >= 0.60:
        return "WEAK"
    return "NO-GO"


def cap_readiness_for_cutoff(status: str, cutoff_gap_hours: int) -> str:
    if cutoff_gap_hours <= 24 * 30:
        return status
    if status == "READY":
        return "PARTIAL"
    return status


def month_gap_summary(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> list[Tuple[str, int, int, float]]:
    observed_by_month: Counter[str] = Counter()
    for row in rows:
        observed_by_month[month_key_from_local(row)] += 1
    expected_by_month: Counter[str] = Counter()
    current = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    while current < end:
        expected_by_month[current.strftime("%Y-%m")] += 1
        current += timedelta(hours=1)
    summary = []
    for month in sorted(expected_by_month):
        expected = expected_by_month[month]
        covered = min(expected, observed_by_month.get(month, 0))
        summary.append((month, covered, expected, covered / expected if expected else 0.0))
    return summary


def render_notes(
    *,
    station_icao: str,
    station_name: str,
    local_tz_name: str,
    metadata: Any,
    raw_info: Dict[str, Any],
    start_date: date,
    end_date: date,
) -> str:
    return "\n".join(
        [
            "# Moscow Hourly Archive Notes",
            "",
            f"- Scope: `{station_icao}` {station_name}, `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
            "- Role: lightweight historical airport-observation skeleton for readiness assessment.",
            "- This dataset is not live truth and does not change settlement confirmation, alerts, thresholds, or Telegram runtime.",
            f"- NOAA station: `{metadata.station_id}` / `{metadata.station_name}` / USAF `{metadata.usaf}` / WBAN `{metadata.wban}`.",
            f"- Local timezone: `{local_tz_name}`.",
            "- Primary backbone: NOAA Global Hourly / ISD.",
            f"- IEM ASOS fallback status: `{raw_info.get('iem_status')}`; network `{raw_info.get('iem_network') or 'not confirmed'}`.",
            "- Missing numeric values are blank; `missing_fields` lists absent fields.",
            "- If raw METAR is blank, the row came from NOAA Global Hourly rather than an IEM raw METAR row.",
            "",
        ]
    )


def render_quality_summary(
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    noaa_duplicates: int,
    iem_duplicates: int,
    longest_gap: Tuple[int, str, str],
    month_gaps: Sequence[Tuple[str, int, int, float]],
) -> str:
    expected = expected_hours(start_date, end_date)
    hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
    first_hour, last_hour = observed_hour_bounds(rows)
    available_expected = hour_span_count(first_hour, last_hour)
    available_hourly_coverage = stats["hourly_buckets"] / available_expected if available_expected else 0.0
    worst_months = sorted(month_gaps, key=lambda item: item[3])[:5]
    lines = [
        "# Moscow Archive Quality Summary",
        "",
        f"- Range: `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
        f"- Available observation range: `{first_hour.isoformat() if first_hour else 'missing'}` → `{last_hour.isoformat() if last_hour else 'missing'}`.",
        f"- Rows: `{stats['canonical_rows']}`.",
        f"- Covered hourly buckets in requested window: `{stats['hourly_buckets']}` / `{expected}` = `{hourly_coverage:.3%}`.",
        f"- Covered hourly buckets inside available window: `{stats['hourly_buckets']}` / `{available_expected}` = `{available_hourly_coverage:.3%}`.",
        f"- UTC range: `{stats.get('start_timestamp_utc') or 'missing'}` → `{stats.get('end_timestamp_utc') or 'missing'}`.",
        f"- Multi-observation hours: `{stats['multi_observation_hours']}`; max observations per hour: `{stats['max_observations_per_hour']}`.",
        f"- NOAA rows: `{stats['noaa_rows']}`; duplicate NOAA rows ignored: `{noaa_duplicates}`.",
        f"- IEM rows: `{stats['iem_rows']}`; duplicate IEM rows ignored: `{iem_duplicates}`.",
        f"- Temperature conflicts >1C: `{stats['temperature_conflicts']}`.",
        f"- Longest missing-hour run: `{longest_gap[0]}` hours (`{longest_gap[1]}` → `{longest_gap[2]}`).",
        "",
        "## Field Coverage",
        "",
        "| Field | Coverage |",
        "| --- | ---: |",
    ]
    for field in ["temperature_c", "dew_point_c", "pressure_hpa", "wind_speed", "wind_direction", "clouds", "visibility_m", "raw_observation"]:
        lines.append(f"| `{field}` | {field_coverage(rows, field):.1%} |")
    lines.extend(["", "## Weakest Months By Hour Coverage", "", "| Month | Covered | Expected | Coverage |", "| --- | ---: | ---: | ---: |"])
    for month, covered, expected_month, coverage in worst_months:
        lines.append(f"| {month} | {covered} | {expected_month} | {coverage:.1%} |")
    lines.append("")
    return "\n".join(lines)


def render_source_snapshot(
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    raw_info: Dict[str, Any],
) -> str:
    expected = expected_hours(start_date, end_date)
    first_hour, last_hour = observed_hour_bounds(rows)
    available_expected = hour_span_count(first_hour, last_hour) or expected
    noaa_hourly_coverage = hourly_bucket_count(rows, "NOAA_ISD") / available_expected if available_expected else 0.0
    iem_hourly_coverage = hourly_bucket_count(rows, "IEM_ASOS") / available_expected if available_expected else 0.0
    conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
    switch_rate = source_switch_rate(rows)
    lines = [
        "# Moscow Source Snapshot",
        "",
        f"- Source switch rate: `{switch_rate:.3f}`.",
        f"- Temperature conflict rate: `{conflict_rate:.5f}`.",
        f"- IEM status: `{raw_info.get('iem_status')}`; error `{raw_info.get('iem_error') or ''}`.",
        "",
        "| Source | Status | Coverage | Comment |",
        "| --- | --- | ---: | --- |",
        f"| NOAA_ISD / Global Hourly | {source_status(noaa_hourly_coverage, conflict_rate)} | {noaa_hourly_coverage:.1%} | Primary airport-observation backbone for UUWW inside available window. |",
        f"| IEM_ASOS | {source_status(iem_hourly_coverage, conflict_rate) if stats['iem_rows'] else 'WEAK'} | {iem_hourly_coverage:.1%} | Raw METAR/cloud fallback; treat as unavailable if row count is zero. |",
        f"| Local/WU support | WEAK | 0.0% | No dedicated Moscow WU/PWS historical support was found in the project. |",
        "",
        "## Operational Source Takeaway",
        "",
    ]
    if noaa_hourly_coverage >= 0.90:
        lines.append("- METAR/ISD backbone is usable for a lightweight Moscow historical skeleton.")
    else:
        lines.append("- METAR/ISD backbone is not dense enough for a confident LLBG-like rollout path.")
    if stats["iem_rows"]:
        lines.append("- IEM can support raw METAR/cloud cross-checks where present.")
    else:
        lines.append("- IEM is not currently a meaningful fallback for this archive run.")
    return "\n".join(lines)


def render_daily_max_notes(daily_rows: Sequence[Dict[str, Any]], daily_stats: Dict[str, Any]) -> str:
    common = ", ".join(f"{hour}:00 ({count})" for hour, count in daily_stats["common_peak_hours"])
    low_months = Counter(row["local_date"][:7] for row in daily_rows if row["quality_flag"] != "ok")
    problem_months = ", ".join(month for month, _ in low_months.most_common(6)) or "none"
    return "\n".join(
        [
            "# Moscow Daily Max Notes",
            "",
            f"- Days: `{daily_stats['total_days']}`; valid max days: `{daily_stats['valid_days']}` (`{daily_stats['valid_day_rate']:.1%}`).",
            f"- Good-coverage max days: `{daily_stats['good_days']}` (`{daily_stats['good_day_rate']:.1%}`).",
            f"- Available-window good-coverage rate: `{daily_stats.get('available_good_day_rate', daily_stats['good_day_rate']):.1%}`.",
            f"- Missing days: `{daily_stats['missing_days']}`; low/partial coverage days: `{daily_stats['low_or_partial_days']}`.",
            f"- Most common peak local hours: {common}.",
            f"- Problem months by daily max coverage: `{problem_months}`.",
            "",
            "## Interpretation",
            "",
            "- This is a lightweight daily-max skeleton, not a full LLBG bucket/timing audit.",
            "- If the readiness status is READY/PARTIAL, the next step is max-preserving bucket policy and timing lag audit.",
            "- If the readiness status is WEAK/NO-GO, keep Moscow as light support only.",
            "",
        ]
    )


def render_readiness(
    readiness: str,
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    daily_stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    longest_gap: Tuple[int, str, str],
) -> str:
    expected = expected_hours(start_date, end_date)
    hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
    first_hour, last_hour = observed_hour_bounds(rows)
    available_expected = hour_span_count(first_hour, last_hour)
    available_hourly_coverage = stats["hourly_buckets"] / available_expected if available_expected else 0.0
    requested_end_hour = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) - timedelta(hours=1)
    cutoff_gap_hours = int((requested_end_hour - last_hour).total_seconds() // 3600) if last_hour else expected
    conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
    temp_coverage = field_coverage(rows, "temperature_c")
    next_route = {
        "READY": "Proceed to LLBG-like Phase 1: bucket policy, source scoring, timing audit, and shadow calibration.",
        "PARTIAL": "Proceed with guarded bucket/timing experiments only inside the available archive window; keep Moscow out of promotion decisions until post-cutoff history is repaired.",
        "WEAK": "Use as support/nightly monitoring only; do not start a full rollout path yet.",
        "NO-GO": "Do not use as a rollout candidate; collect or repair source history first.",
    }[readiness]
    return "\n".join(
        [
            "# Moscow Archive Readiness",
            "",
            f"- Status: `{readiness}`.",
            f"- Date range: `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
            f"- Rows: `{stats['canonical_rows']}`.",
            f"- Requested-window hourly coverage: `{hourly_coverage:.1%}`.",
            f"- Available-window hourly coverage: `{available_hourly_coverage:.1%}`.",
            f"- Temperature coverage: `{temp_coverage:.1%}`.",
            f"- Daily max valid rate: `{daily_stats['valid_day_rate']:.1%}`.",
            f"- Daily max good-coverage rate: `{daily_stats['good_days'] / daily_stats['total_days'] if daily_stats['total_days'] else 0.0:.1%}`.",
            f"- Available-window daily max good-coverage rate: `{daily_stats.get('available_good_day_rate', daily_stats['good_day_rate']):.1%}`.",
            f"- Conflict rate: `{conflict_rate:.5f}`.",
            f"- Longest missing-hour run: `{longest_gap[0]}` hours.",
            f"- Post-cutoff gap to requested end: `{max(0, cutoff_gap_hours)}` hours.",
            "",
            "## Decision",
            "",
            next_route,
            "",
            "## Recommended Next Steps",
            "",
            "1. Keep live/runtime settings untouched.",
            "2. If status is READY or PARTIAL, run a max-preserving vs last-valid vs hybrid bucket test next.",
            "3. Add settlement/date-matched closeout comparison only after the archive skeleton is stable.",
            "4. Do not use Moscow archive as market truth or alert authority in this readiness phase.",
            "",
        ]
    )
