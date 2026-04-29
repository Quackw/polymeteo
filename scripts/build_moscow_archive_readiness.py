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


def _expected_hours(start_date: date, end_date: date) -> int:
    return int(((end_date + timedelta(days=1)) - start_date).total_seconds() // 3600)


def _observed_hour_bounds(rows: Sequence[Dict[str, Any]]) -> Tuple[Optional[datetime], Optional[datetime]]:
    hours = sorted(
        {
            datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
            for row in rows
        }
    )
    if not hours:
        return None, None
    return hours[0], hours[-1]


def _hour_span_count(start_hour: Optional[datetime], end_hour: Optional[datetime]) -> int:
    if not start_hour or not end_hour or end_hour < start_hour:
        return 0
    return int((end_hour - start_hour).total_seconds() // 3600) + 1


def _hourly_bucket_count(rows: Sequence[Dict[str, Any]], source_filter: Optional[str] = None) -> int:
    hours = set()
    for row in rows:
        if source_filter and source_filter not in _clean(row.get("source_name")):
            continue
        timestamp = datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc)
        hours.add(timestamp.replace(minute=0, second=0, microsecond=0).isoformat())
    return len(hours)


def _month_key_from_local(row: Dict[str, Any]) -> str:
    dt = datetime.fromisoformat(str(row["timestamp_local"]))
    return dt.strftime("%Y-%m")


def _field_coverage(rows: Sequence[Dict[str, Any]], field: str) -> float:
    if not rows:
        return 0.0
    return sum(1 for row in rows if _clean(row.get(field))) / len(rows)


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


def _longest_missing_hour_run(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> Tuple[int, str, str]:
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


def _source_switch_rate(rows: Sequence[Dict[str, Any]]) -> float:
    previous = None
    switches = 0
    comparable = 0
    for row in rows:
        source = _clean(row.get("source_name"))
        if not source:
            continue
        if previous is not None:
            comparable += 1
            if source != previous:
                switches += 1
        previous = source
    return switches / comparable if comparable else 0.0


def _source_status(coverage: float, conflict_rate: float = 0.0) -> str:
    if coverage >= 0.90 and conflict_rate <= 0.005:
        return "OK"
    if coverage >= 0.50 and conflict_rate <= 0.02:
        return "FRAGILE"
    return "WEAK"


def _readiness_status(hourly_coverage: float, temp_coverage: float, good_day_rate: float, conflict_rate: float, longest_gap_hours: int) -> str:
    if hourly_coverage >= 0.95 and temp_coverage >= 0.98 and good_day_rate >= 0.90 and conflict_rate <= 0.005 and longest_gap_hours <= 72:
        return "READY"
    if hourly_coverage >= 0.80 and temp_coverage >= 0.90 and good_day_rate >= 0.75 and conflict_rate <= 0.02:
        return "PARTIAL"
    if hourly_coverage >= 0.40 and temp_coverage >= 0.60:
        return "WEAK"
    return "NO-GO"


def _cap_readiness_for_cutoff(status: str, cutoff_gap_hours: int) -> str:
    if cutoff_gap_hours <= 24 * 30:
        return status
    if status == "READY":
        return "PARTIAL"
    return status


def _month_gap_summary(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> List[Tuple[str, int, int, float]]:
    observed_by_month: Counter[str] = Counter()
    for row in rows:
        observed_by_month[_month_key_from_local(row)] += 1
    expected_by_month: Counter[str] = Counter()
    current = datetime.combine(start_date, datetime.min.time(), tzinfo=LOCAL_TZ)
    end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=LOCAL_TZ)
    while current < end:
        expected_by_month[current.strftime("%Y-%m")] += 1
        current += timedelta(hours=1)
    summary = []
    for month in sorted(expected_by_month):
        expected = expected_by_month[month]
        covered = min(expected, observed_by_month.get(month, 0))
        summary.append((month, covered, expected, covered / expected if expected else 0.0))
    return summary


def _render_notes(metadata: StationMetadata, raw_info: Dict[str, Any], start_date: date, end_date: date) -> str:
    return "\n".join(
        [
            "# Moscow Hourly Archive Notes",
            "",
            f"- Scope: `{STATION_ICAO}` {STATION_NAME}, `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
            "- Role: lightweight historical airport-observation skeleton for readiness assessment.",
            "- This dataset is not live truth and does not change settlement confirmation, alerts, thresholds, or Telegram runtime.",
            f"- NOAA station: `{metadata.station_id}` / `{metadata.station_name}` / USAF `{metadata.usaf}` / WBAN `{metadata.wban}`.",
            f"- Local timezone: `{LOCAL_TZ_NAME}`.",
            "- Primary backbone: NOAA Global Hourly / ISD.",
            f"- IEM ASOS fallback status: `{raw_info.get('iem_status')}`; network `{raw_info.get('iem_network') or 'not confirmed'}`.",
            "- Missing numeric values are blank; `missing_fields` lists absent fields.",
            "- If raw METAR is blank, the row came from NOAA Global Hourly rather than an IEM raw METAR row.",
            "",
        ]
    )


def _render_quality_summary(
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    noaa_duplicates: int,
    iem_duplicates: int,
    longest_gap: Tuple[int, str, str],
    month_gaps: Sequence[Tuple[str, int, int, float]],
) -> str:
    expected = _expected_hours(start_date, end_date)
    hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
    first_hour, last_hour = _observed_hour_bounds(rows)
    available_expected = _hour_span_count(first_hour, last_hour)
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
        lines.append(f"| `{field}` | {_field_coverage(rows, field):.1%} |")
    lines.extend(["", "## Weakest Months By Hour Coverage", "", "| Month | Covered | Expected | Coverage |", "| --- | ---: | ---: | ---: |"])
    for month, covered, expected_month, coverage in worst_months:
        lines.append(f"| {month} | {covered} | {expected_month} | {coverage:.1%} |")
    lines.append("")
    return "\n".join(lines)


def _render_source_snapshot(
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    raw_info: Dict[str, Any],
) -> str:
    expected = _expected_hours(start_date, end_date)
    first_hour, last_hour = _observed_hour_bounds(rows)
    available_expected = _hour_span_count(first_hour, last_hour) or expected
    noaa_hourly_coverage = _hourly_bucket_count(rows, "NOAA_ISD") / available_expected if available_expected else 0.0
    iem_hourly_coverage = _hourly_bucket_count(rows, "IEM_ASOS") / available_expected if available_expected else 0.0
    conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
    switch_rate = _source_switch_rate(rows)
    lines = [
        "# Moscow Source Snapshot",
        "",
        f"- Source switch rate: `{switch_rate:.3f}`.",
        f"- Temperature conflict rate: `{conflict_rate:.5f}`.",
        f"- IEM status: `{raw_info.get('iem_status')}`; error `{raw_info.get('iem_error') or ''}`.",
        "",
        "| Source | Status | Coverage | Comment |",
        "| --- | --- | ---: | --- |",
        f"| NOAA_ISD / Global Hourly | {_source_status(noaa_hourly_coverage, conflict_rate)} | {noaa_hourly_coverage:.1%} | Primary airport-observation backbone for UUWW inside available window. |",
        f"| IEM_ASOS | {_source_status(iem_hourly_coverage, conflict_rate) if stats['iem_rows'] else 'WEAK'} | {iem_hourly_coverage:.1%} | Raw METAR/cloud fallback; treat as unavailable if row count is zero. |",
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


def _render_daily_max_notes(daily_rows: Sequence[Dict[str, Any]], daily_stats: Dict[str, Any]) -> str:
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


def _render_readiness(
    readiness: str,
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    daily_stats: Dict[str, Any],
    start_date: date,
    end_date: date,
    longest_gap: Tuple[int, str, str],
) -> str:
    expected = _expected_hours(start_date, end_date)
    hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
    first_hour, last_hour = _observed_hour_bounds(rows)
    available_expected = _hour_span_count(first_hour, last_hour)
    available_hourly_coverage = stats["hourly_buckets"] / available_expected if available_expected else 0.0
    requested_end_hour = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) - timedelta(hours=1)
    cutoff_gap_hours = int((requested_end_hour - last_hour).total_seconds() // 3600) if last_hour else expected
    conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
    temp_coverage = _field_coverage(rows, "temperature_c")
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
            f"- Daily max good-coverage rate: `{daily_stats['good_day_rate']:.1%}`.",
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


def build_outputs(root: Path, start_date: date, end_date: date, force_download: bool, skip_download: bool) -> Dict[str, Any]:
    raw_info = _download_raw_sources(root, start_date, end_date, force_download, skip_download)
    metadata = raw_info["metadata"]
    noaa_records, noaa_duplicates = load_noaa_records(raw_info["noaa_path"])
    iem_records, iem_duplicates = _load_iem_records(raw_info.get("iem_path"))
    rows, stats = _build_canonical_rows(noaa_records, iem_records, start_date, end_date)
    daily_rows, daily_stats = _build_daily_max(rows, start_date, end_date)
    longest_gap = _longest_missing_hour_run(rows, start_date, end_date)
    month_gaps = _month_gap_summary(rows, start_date, end_date)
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
