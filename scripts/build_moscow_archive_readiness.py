from __future__ import annotations

import argparse
import csv
import http.client
import json
import math
import shutil
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_llbg_hourly_archive import (  # noqa: E402
    CANONICAL_FIELDNAMES,
    NOAA_GLOBAL_HOURLY_URL,
    NOAA_HISTORY_URL,
    IEM_ASOS_URL,
    IEM_SITE_URL,
    StationMetadata,
    _clean,
    _clouds_from_iem,
    _coalesce,
    _fahrenheit_to_c,
    _inhg_to_hpa,
    _miles_to_meters,
    _parse_datetime_utc,
    _read_csv_rows,
    _round_or_blank,
    _safe_float,
    _timestamp_key,
    _write_csv_rows,
    _write_text,
    load_noaa_records,
    parse_noaa_cig,
    parse_noaa_ma1_pressure,
    parse_noaa_pressure,
    parse_noaa_temperature,
    parse_noaa_visibility_m,
    parse_noaa_wind,
)
from scripts.moscow_archive_readiness_outputs import (  # noqa: E402
    cap_readiness_for_cutoff,
    expected_hours,
    field_coverage,
    hour_span_count,
    hourly_bucket_count,
    longest_missing_hour_run,
    month_gap_summary,
    observed_hour_bounds,
    readiness_status,
    render_daily_max_notes,
    render_notes,
    render_quality_summary,
    render_readiness,
    render_source_snapshot,
    source_status,
    source_switch_rate,
)

# Compatibility aliases for sibling archive scripts that patch the Moscow base
# module by its historical helper names.
_expected_hours = expected_hours
_observed_hour_bounds = observed_hour_bounds
_hour_span_count = hour_span_count
_hourly_bucket_count = hourly_bucket_count
_field_coverage = field_coverage
_longest_missing_hour_run = longest_missing_hour_run
_source_switch_rate = source_switch_rate
_source_status = source_status
_readiness_status = readiness_status
_cap_readiness_for_cutoff = cap_readiness_for_cutoff
_month_gap_summary = month_gap_summary
_render_quality_summary = render_quality_summary
_render_source_snapshot = render_source_snapshot
_render_daily_max_notes = render_daily_max_notes
_render_readiness = render_readiness


def _render_notes(metadata: StationMetadata, raw_info: Dict[str, Any], start_date: date, end_date: date) -> str:
    return render_notes(
        station_icao=STATION_ICAO,
        station_name=STATION_NAME,
        local_tz_name=LOCAL_TZ_NAME,
        metadata=metadata,
        raw_info=raw_info,
        start_date=start_date,
        end_date=end_date,
    )


STATION_ICAO = "UUWW"
STATION_NAME = "Moscow Vnukovo International Airport"
LOCAL_TZ_NAME = "Europe/Moscow"
LOCAL_TZ = ZoneInfo(LOCAL_TZ_NAME)
DEFAULT_START_DATE = date(2023, 1, 1)
DEFAULT_END_DATE = date(2026, 4, 24)
USER_AGENT = "Polymeteo-Moscow-Archive-Readiness/1.0"

RAW_DIR = Path("data/moscow/raw")
HOURLY_ARCHIVE_PATH = Path("reports/analysis/moscow_hourly_archive.csv")
HOURLY_NOTES_PATH = Path("reports/analysis/moscow_hourly_archive_notes.md")
QUALITY_SUMMARY_PATH = Path("reports/analysis/moscow_archive_quality_summary.md")
SOURCE_SNAPSHOT_PATH = Path("reports/analysis/moscow_source_snapshot.md")
DAILY_MAX_PATH = Path("reports/analysis/moscow_daily_max_series.csv")
DAILY_MAX_NOTES_PATH = Path("reports/analysis/moscow_daily_max_notes.md")
READINESS_PATH = Path("reports/analysis/moscow_archive_readiness.md")

IEM_NETWORK_CANDIDATES = ("RU__ASOS", "RU_ASOS")


def _fetch_text(url: str, params: Optional[Dict[str, str]] = None, timeout: int = 300, attempts: int = 3) -> str:
    full_url = url
    if params:
        full_url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(full_url, headers={"User-Agent": USER_AGENT})
    last_error: Optional[BaseException] = None
    for _ in range(max(1, attempts)):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - trusted public weather archives.
                payload = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
        except (OSError, http.client.IncompleteRead) as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("fetch failed without explicit exception")


def _noaa_history_path(raw_dir: Path) -> Path:
    return raw_dir / "noaa_isd_history.csv"


def _noaa_hourly_path(raw_dir: Path, start_date: date, end_date: date) -> Path:
    return raw_dir / f"moscow_noaa_global_hourly_{start_date.isoformat()}_{end_date.isoformat()}.json"


def _iem_hourly_path(raw_dir: Path, start_date: date, end_date: date) -> Path:
    return raw_dir / f"moscow_iem_asos_{start_date.isoformat()}_{end_date.isoformat()}.csv"


def _iem_site_path(raw_dir: Path) -> Path:
    return raw_dir / "moscow_iem_site.html"


def _parse_isd_date(value: str) -> str:
    text = _clean(value)
    return text if text and text != "0" else ""


def _find_station_metadata(history_path: Path) -> StationMetadata:
    rows = _read_csv_rows(history_path)
    candidates: List[Dict[str, str]] = []
    for row in rows:
        icao = _clean(row.get("ICAO")).upper()
        call = _clean(row.get("CALL")).upper()
        name = _clean(row.get("STATION NAME") or row.get("STATION_NAME")).upper()
        if icao == STATION_ICAO or call == STATION_ICAO or "VNUKOVO" in name:
            candidates.append(row)
    if not candidates:
        raise RuntimeError("UUWW was not found in NOAA ISD station history.")

    def sort_key(row: Dict[str, str]) -> Tuple[str, str]:
        return (_parse_isd_date(row.get("END", "")), _parse_isd_date(row.get("BEGIN", "")))

    row = sorted(candidates, key=sort_key, reverse=True)[0]
    usaf = _clean(row.get("USAF"))
    wban = _clean(row.get("WBAN")) or "99999"
    return StationMetadata(
        station_id=f"{usaf}{wban}",
        usaf=usaf,
        wban=wban,
        station_name=_clean(row.get("STATION NAME") or row.get("STATION_NAME") or STATION_NAME),
        icao=_clean(row.get("ICAO") or row.get("CALL") or STATION_ICAO),
        latitude=_clean(row.get("LAT") or row.get("LATITUDE")),
        longitude=_clean(row.get("LON") or row.get("LONGITUDE")),
        elevation_m=_clean(row.get("ELEV(M)") or row.get("ELEVATION")),
    )


def _download_raw_sources(
    root: Path,
    start_date: date,
    end_date: date,
    force: bool,
    skip_download: bool,
) -> Dict[str, Any]:
    raw_dir = root / RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    history_path = _noaa_history_path(raw_dir)
    fallback_histories = [
        root / "data/llbg/raw/noaa_isd_history.csv",
        root / "data/ltac/raw/noaa_isd_history.csv",
    ]
    if not history_path.exists():
        for fallback in fallback_histories:
            if fallback.exists():
                shutil.copyfile(fallback, history_path)
                break
    if not skip_download and (force or not history_path.exists()):
        _write_text(history_path, _fetch_text(NOAA_HISTORY_URL, timeout=300))
    metadata = _find_station_metadata(history_path)

    noaa_path = _noaa_hourly_path(raw_dir, start_date, end_date)
    if not skip_download and (force or not noaa_path.exists()):
        params = {
            "dataset": "global-hourly",
            "stations": metadata.station_id,
            "startDate": start_date.isoformat(),
            "endDate": (end_date + timedelta(days=1)).isoformat(),
            "format": "json",
            "units": "metric",
            "includeStationName": "true",
            "includeStationLocation": "1",
        }
        _write_text(noaa_path, _fetch_text(NOAA_GLOBAL_HOURLY_URL, params=params, timeout=480))

    iem_path = _iem_hourly_path(raw_dir, start_date, end_date)
    iem_status = "local_only" if iem_path.exists() else "not_attempted"
    iem_network = ""
    iem_error = ""
    if not skip_download and (force or not iem_path.exists()):
        for network in IEM_NETWORK_CANDIDATES:
            params = {
                "station": STATION_ICAO,
                "network": network,
                "data": "all",
                "format": "onlycomma",
                "latlon": "yes",
                "elev": "yes",
                "missing": "M",
                "trace": "T",
                "direct": "no",
                "tz": "UTC",
                "sts": f"{start_date.isoformat()}T00:00:00Z",
                "ets": f"{(end_date + timedelta(days=1)).isoformat()}T00:00:00Z",
            }
            try:
                text = _fetch_text(IEM_ASOS_URL, params=params, timeout=420)
            except OSError as exc:
                iem_status = "fetch_failed"
                iem_error = str(exc)
                continue
            first_line = text.splitlines()[0] if text.splitlines() else ""
            if "valid" in first_line.lower() and len(text.splitlines()) > 1:
                _write_text(iem_path, text)
                iem_status = "success"
                iem_network = network
                break
            iem_status = "empty_or_unrecognized"
            iem_error = first_line[:200]

    site_path = _iem_site_path(raw_dir)
    if not skip_download and (force or not site_path.exists()):
        for network in IEM_NETWORK_CANDIDATES:
            try:
                _write_text(site_path, _fetch_text(IEM_SITE_URL, params={"station": STATION_ICAO, "network": network}, timeout=180))
                break
            except OSError:
                continue

    return {
        "metadata": metadata,
        "history_path": history_path,
        "noaa_path": noaa_path,
        "iem_path": iem_path if iem_path.exists() else None,
        "iem_site_path": site_path if site_path.exists() else None,
        "iem_status": iem_status,
        "iem_network": iem_network,
        "iem_error": iem_error,
    }


def _load_iem_records(path: Optional[Path]) -> Tuple[Dict[str, Dict[str, Any]], int]:
    if not path or not path.exists():
        return {}, 0
    rows = _read_csv_rows(path)
    records_by_time: Dict[str, Dict[str, Any]] = {}
    duplicate_count = 0
    for raw in rows:
        timestamp = _parse_datetime_utc(raw.get("valid") or raw.get("utc_valid"))
        if timestamp is None:
            continue
        key = _timestamp_key(timestamp)
        temp_c = _fahrenheit_to_c(_safe_float(raw.get("tmpf")))
        dew_c = _fahrenheit_to_c(_safe_float(raw.get("dwpf")))
        pressure_hpa = _safe_float(raw.get("mslp")) or _inhg_to_hpa(_safe_float(raw.get("alti")))
        record = {
            "timestamp_utc": key,
            "temperature_c": temp_c,
            "dew_point_c": dew_c,
            "pressure_hpa": pressure_hpa,
            "wind_speed_kt": _safe_float(raw.get("sknt")),
            "wind_direction_deg": _safe_float(raw.get("drct")),
            "clouds": _clouds_from_iem(raw),
            "visibility_m": _miles_to_meters(_safe_float(raw.get("vsby"))),
            "source_name": "IEM_ASOS",
            "raw_observation": _clean(raw.get("metar")),
            "present_weather": _clean(raw.get("wxcodes")),
        }
        completeness = sum(
            1
            for field in ("temperature_c", "dew_point_c", "pressure_hpa", "wind_speed_kt", "wind_direction_deg", "visibility_m")
            if record.get(field) is not None
        )
        if key in records_by_time:
            duplicate_count += 1
            previous = records_by_time[key]
            if completeness <= int(previous.get("_completeness", 0)):
                continue
        record["_completeness"] = completeness
        records_by_time[key] = record
    return records_by_time, duplicate_count


def _source_quality(noaa: Optional[Dict[str, Any]], iem: Optional[Dict[str, Any]], conflict: bool, missing_fields: Sequence[str]) -> str:
    if conflict:
        return "conflict_flagged"
    if noaa and iem:
        return "primary_with_iem_support"
    if noaa and not missing_fields:
        return "primary_complete"
    if noaa:
        return "primary_partial"
    if iem:
        return "iem_fallback"
    return "missing"


def _merge_source_name(noaa: Optional[Dict[str, Any]], iem: Optional[Dict[str, Any]]) -> str:
    if noaa and iem:
        return "NOAA_ISD+IEM_ASOS"
    if noaa:
        return "NOAA_ISD"
    if iem:
        return "IEM_ASOS"
    return ""


def _build_canonical_rows(
    noaa_records: Dict[str, Dict[str, Any]],
    iem_records: Dict[str, Dict[str, Any]],
    start_date: date,
    end_date: date,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    keys = sorted(
        key
        for key in set(noaa_records) | set(iem_records)
        if start_date <= datetime.fromisoformat(key.replace("Z", "+00:00")).date() <= end_date
    )
    rows: List[Dict[str, Any]] = []
    conflicts = 0
    for key in keys:
        noaa = noaa_records.get(key)
        iem = iem_records.get(key)
        timestamp = datetime.fromisoformat(key.replace("Z", "+00:00")).astimezone(timezone.utc)
        local_timestamp = timestamp.astimezone(LOCAL_TZ)
        temp_conflict = False
        if noaa and iem and noaa.get("temperature_c") is not None and iem.get("temperature_c") is not None:
            temp_conflict = abs(float(noaa["temperature_c"]) - float(iem["temperature_c"])) > 1.0
        if temp_conflict:
            conflicts += 1
        temperature = _coalesce(noaa.get("temperature_c") if noaa else None, iem.get("temperature_c") if iem else None)
        dew_point = _coalesce(noaa.get("dew_point_c") if noaa else None, iem.get("dew_point_c") if iem else None)
        pressure = _coalesce(noaa.get("pressure_hpa") if noaa else None, iem.get("pressure_hpa") if iem else None)
        wind_speed = _coalesce(noaa.get("wind_speed_kt") if noaa else None, iem.get("wind_speed_kt") if iem else None)
        wind_direction = _coalesce(noaa.get("wind_direction_deg") if noaa else None, iem.get("wind_direction_deg") if iem else None)
        visibility = _coalesce(noaa.get("visibility_m") if noaa else None, iem.get("visibility_m") if iem else None)
        clouds = _clean(iem.get("clouds") if iem else "") or _clean(noaa.get("clouds") if noaa else "")
        raw_observation = _clean(iem.get("raw_observation") if iem else "") or _clean(noaa.get("raw_observation") if noaa else "")
        missing_fields = [
            name
            for name, value in {
                "temperature_c": temperature,
                "dew_point_c": dew_point,
                "pressure_hpa": pressure,
                "wind_speed": wind_speed,
                "wind_direction": wind_direction,
                "clouds": clouds,
                "visibility_m": visibility,
                "raw_observation": raw_observation,
            }.items()
            if value is None or _clean(value) == ""
        ]
        rows.append(
            {
                "timestamp_utc": key,
                "timestamp_local": local_timestamp.isoformat(timespec="seconds"),
                "temperature_c": _round_or_blank(temperature, 1),
                "dew_point_c": _round_or_blank(dew_point, 1),
                "pressure_hpa": _round_or_blank(pressure, 1),
                "wind_speed": _round_or_blank(wind_speed, 1),
                "wind_direction": _round_or_blank(wind_direction, 0),
                "clouds": clouds,
                "visibility_m": _round_or_blank(visibility, 0),
                "source_name": _merge_source_name(noaa, iem),
                "source_quality": _source_quality(noaa, iem, temp_conflict, missing_fields),
                "source_conflict": "temperature_delta_gt_1c" if temp_conflict else "",
                "missing_fields": ";".join(missing_fields),
                "raw_observation": raw_observation,
            }
        )

    hour_counts: Dict[str, int] = {}
    for row in rows:
        timestamp = datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc)
        hour_key = timestamp.replace(minute=0, second=0, microsecond=0).isoformat()
        hour_counts[hour_key] = hour_counts.get(hour_key, 0) + 1
    stats = {
        "canonical_rows": len(rows),
        "noaa_rows": len(noaa_records),
        "iem_rows": len(iem_records),
        "both_source_rows": sum(1 for row in rows if row["source_name"] == "NOAA_ISD+IEM_ASOS"),
        "noaa_only_rows": sum(1 for row in rows if row["source_name"] == "NOAA_ISD"),
        "iem_only_rows": sum(1 for row in rows if row["source_name"] == "IEM_ASOS"),
        "temperature_conflicts": conflicts,
        "start_timestamp_utc": rows[0]["timestamp_utc"] if rows else "",
        "end_timestamp_utc": rows[-1]["timestamp_utc"] if rows else "",
        "hourly_buckets": len(hour_counts),
        "multi_observation_hours": sum(1 for count in hour_counts.values() if count > 1),
        "max_observations_per_hour": max(hour_counts.values()) if hour_counts else 0,
    }
    return rows, stats


def _build_daily_max(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not _clean(row.get("temperature_c")):
            continue
        local_dt = datetime.fromisoformat(str(row["timestamp_local"]))
        grouped[local_dt.date().isoformat()].append(row)

    output: List[Dict[str, Any]] = []
    peak_hours: Counter[int] = Counter()
    low_coverage_days = 0
    missing_days = 0
    current = start_date
    while current <= end_date:
        local_day = current.isoformat()
        day_rows = grouped.get(local_day, [])
        hourly_buckets = {
            datetime.fromisoformat(str(row["timestamp_local"])).replace(minute=0, second=0, microsecond=0).isoformat()
            for row in day_rows
        }
        if not day_rows:
            missing_days += 1
            output.append(
                {
                    "local_date": local_day,
                    "daily_max_c": "",
                    "daily_max_time_local": "",
                    "observations": 0,
                    "covered_hours": 0,
                    "coverage_ratio": "0.000",
                    "quality_flag": "missing_day",
                    "source_names": "",
                }
            )
            current += timedelta(days=1)
            continue
        best = max(day_rows, key=lambda row: float(row["temperature_c"]))
        best_local = datetime.fromisoformat(str(best["timestamp_local"]))
        peak_hours[best_local.hour] += 1
        coverage_ratio = min(1.0, len(hourly_buckets) / 24.0)
        quality_flag = "ok"
        if len(hourly_buckets) < 12:
            quality_flag = "low_hourly_coverage"
            low_coverage_days += 1
        elif len(hourly_buckets) < 18:
            quality_flag = "partial_hourly_coverage"
            low_coverage_days += 1
        output.append(
            {
                "local_date": local_day,
                "daily_max_c": best["temperature_c"],
                "daily_max_time_local": best_local.isoformat(timespec="seconds"),
                "observations": len(day_rows),
                "covered_hours": len(hourly_buckets),
                "coverage_ratio": f"{coverage_ratio:.3f}",
                "quality_flag": quality_flag,
                "source_names": ",".join(sorted({_clean(row.get("source_name")) for row in day_rows if _clean(row.get("source_name"))})),
            }
        )
        current += timedelta(days=1)

    valid_days = len([row for row in output if row["daily_max_c"] != ""])
    good_days = len([row for row in output if row["quality_flag"] == "ok"])
    stats = {
        "total_days": len(output),
        "valid_days": valid_days,
        "missing_days": missing_days,
        "good_days": good_days,
        "low_or_partial_days": low_coverage_days,
        "good_day_rate": good_days / len(output) if output else 0.0,
        "valid_day_rate": valid_days / len(output) if output else 0.0,
        "peak_hour_counts": dict(sorted(peak_hours.items())),
        "common_peak_hours": peak_hours.most_common(5),
    }
    return output, stats


def build_outputs(root: Path, start_date: date, end_date: date, force_download: bool, skip_download: bool) -> Dict[str, Any]:
    raw_info = _download_raw_sources(root, start_date, end_date, force_download, skip_download)
    metadata = raw_info["metadata"]
    noaa_records, noaa_duplicates = load_noaa_records(raw_info["noaa_path"])
    iem_records, iem_duplicates = _load_iem_records(raw_info.get("iem_path"))
    rows, stats = _build_canonical_rows(noaa_records, iem_records, start_date, end_date)
    daily_rows, daily_stats = _build_daily_max(rows, start_date, end_date)
    longest_gap = longest_missing_hour_run(rows, start_date, end_date)
    month_gaps = month_gap_summary(rows, start_date, end_date)
    expected = _expected_hours(start_date, end_date)
    hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
    first_hour, last_hour = _observed_hour_bounds(rows)
    available_expected = _hour_span_count(first_hour, last_hour)
    available_hourly_coverage = stats["hourly_buckets"] / available_expected if available_expected else 0.0
    available_end_date = last_hour.date() if last_hour else end_date
    _, available_daily_stats = _build_daily_max(rows, start_date, available_end_date)
    daily_stats["available_good_day_rate"] = available_daily_stats["good_day_rate"]
    requested_end_hour = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) - timedelta(hours=1)
    cutoff_gap_hours = int((requested_end_hour - last_hour).total_seconds() // 3600) if last_hour else expected
    temp_coverage = _field_coverage(rows, "temperature_c")
    conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
    base_readiness = _readiness_status(available_hourly_coverage, temp_coverage, available_daily_stats["good_day_rate"], conflict_rate, 0)
    readiness = _cap_readiness_for_cutoff(base_readiness, max(0, cutoff_gap_hours))

    _write_csv_rows(root / HOURLY_ARCHIVE_PATH, rows, fieldnames=CANONICAL_FIELDNAMES)
    _write_text(root / HOURLY_NOTES_PATH, _render_notes(metadata, raw_info, start_date, end_date))
    _write_text(root / QUALITY_SUMMARY_PATH, _render_quality_summary(rows, stats, start_date, end_date, noaa_duplicates, iem_duplicates, longest_gap, month_gaps))
    _write_text(root / SOURCE_SNAPSHOT_PATH, _render_source_snapshot(rows, stats, start_date, end_date, raw_info))
    _write_csv_rows(root / DAILY_MAX_PATH, daily_rows)
    _write_text(root / DAILY_MAX_NOTES_PATH, _render_daily_max_notes(daily_rows, daily_stats))
    _write_text(root / READINESS_PATH, _render_readiness(readiness, rows, stats, daily_stats, start_date, end_date, longest_gap))
    return {
        "rows": len(rows),
        "readiness": readiness,
        "hourly_coverage": hourly_coverage,
        "available_hourly_coverage": available_hourly_coverage,
        "daily_good_rate": daily_stats["good_day_rate"],
        "available_daily_good_rate": available_daily_stats["good_day_rate"],
        "paths": [
            str(root / HOURLY_ARCHIVE_PATH),
            str(root / HOURLY_NOTES_PATH),
            str(root / QUALITY_SUMMARY_PATH),
            str(root / SOURCE_SNAPSHOT_PATH),
            str(root / DAILY_MAX_PATH),
            str(root / DAILY_MAX_NOTES_PATH),
            str(root / READINESS_PATH),
        ],
    }


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build lightweight Moscow UUWW archive readiness artifacts.")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE.isoformat())
    parser.add_argument("--end-date", default=DEFAULT_END_DATE.isoformat())
    parser.add_argument("--force-download", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    outputs = build_outputs(
        REPO_ROOT,
        start_date=_parse_date(args.start_date),
        end_date=_parse_date(args.end_date),
        force_download=args.force_download,
        skip_download=args.skip_download,
    )
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
