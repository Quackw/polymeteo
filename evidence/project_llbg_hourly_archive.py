from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: LLBG hourly airport-observation archive builder for historical backtest and audit support.
"""

import csv
import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from project_paths import BASE_DIR


STATION_ICAO = "LLBG"
STATION_NAME = "Ben Gurion International Airport"
LOCAL_TZ_NAME = "Asia/Jerusalem"
LOCAL_TZ = ZoneInfo(LOCAL_TZ_NAME)
START_DATE = date(2023, 1, 1)
END_DATE = date(2025, 12, 31)

NOAA_HISTORY_URL = "https://www.ncei.noaa.gov/pub/data/noaa/isd-history.csv"
NOAA_GLOBAL_HOURLY_URL = "https://www.ncei.noaa.gov/access/services/data/v1"
IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
IEM_SITE_URL = "https://mesonet.agron.iastate.edu/sites/site.php"
IEM_NETWORK_CANDIDATES = ("IL__ASOS",)
USER_AGENT = "Polymeteo-LLBG-Hourly-Archive/1.0"

RAW_DIR = Path("data/llbg/raw")
CANONICAL_CSV_PATH = Path("reports/analysis/llbg_hourly_archive.csv")
NOTES_PATH = Path("reports/analysis/llbg_hourly_archive_notes.md")
SOURCE_MAP_PATH = Path("reports/analysis/llbg_source_map.md")
QUALITY_SUMMARY_PATH = Path("reports/analysis/llbg_quality_summary.md")

MISSING_TOKENS = {"", "M", "NULL", "null", "None", "nan", "NaN", "9999", "+9999", "-9999"}


@dataclass(frozen=True)
class StationMetadata:
    station_id: str
    usaf: str
    wban: str
    station_name: str
    icao: str
    latitude: str
    longitude: str
    elevation_m: str


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text or text in MISSING_TOKENS:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _round_or_blank(value: Optional[float], digits: int = 1) -> str:
    if value is None or not math.isfinite(value):
        return ""
    rounded = round(float(value), digits)
    if digits == 0:
        return str(int(rounded))
    return f"{rounded:.{digits}f}"


def _parse_datetime_utc(value: Any) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _timestamp_key(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _fetch_text(url: str, params: Optional[Dict[str, str]] = None, timeout: int = 240) -> str:
    full_url = url
    if params:
        full_url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(full_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed trusted weather archive URLs.
        payload = response.read()
        charset = response.headers.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Optional[Sequence[str]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        keys: List[str] = []
        for row in rows:
            for key in row.keys():
                if key not in keys:
                    keys.append(key)
        fieldnames = keys
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def noaa_history_path(raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / "noaa_isd_history.csv"


def noaa_hourly_path(start_date: date = START_DATE, end_date: date = END_DATE, raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / f"llbg_noaa_global_hourly_{start_date.isoformat()}_{end_date.isoformat()}.json"


def iem_hourly_path(start_date: date = START_DATE, end_date: date = END_DATE, raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / f"llbg_iem_asos_{start_date.isoformat()}_{end_date.isoformat()}.csv"


def iem_site_path(raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / "llbg_iem_site.html"


def find_llbg_station_metadata(history_path: Path) -> StationMetadata:
    rows = _read_csv_rows(history_path)
    candidates: List[Dict[str, str]] = []
    for row in rows:
        icao = _clean(row.get("ICAO")).upper()
        call = _clean(row.get("CALL")).upper()
        name = _clean(row.get("STATION NAME") or row.get("STATION_NAME")).upper()
        if icao == STATION_ICAO or call == STATION_ICAO or "BEN GURION" in name:
            candidates.append(row)
    if not candidates:
        raise RuntimeError("LLBG was not found in NOAA ISD station history.")
    row = candidates[0]
    usaf = _clean(row.get("USAF"))
    wban = _clean(row.get("WBAN")) or "99999"
    station_id = f"{usaf}{wban}"
    return StationMetadata(
        station_id=station_id,
        usaf=usaf,
        wban=wban,
        station_name=_clean(row.get("STATION NAME") or row.get("STATION_NAME") or STATION_NAME),
        icao=_clean(row.get("ICAO") or row.get("CALL") or STATION_ICAO),
        latitude=_clean(row.get("LAT") or row.get("LATITUDE")),
        longitude=_clean(row.get("LON") or row.get("LONGITUDE")),
        elevation_m=_clean(row.get("ELEV(M)") or row.get("ELEVATION")),
    )


def download_raw_sources(
    start_date: date = START_DATE,
    end_date: date = END_DATE,
    raw_dir: Path = RAW_DIR,
    force: bool = False,
) -> Dict[str, Any]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    history_path = noaa_history_path(raw_dir)
    if force or not history_path.exists():
        _write_text(history_path, _fetch_text(NOAA_HISTORY_URL, timeout=300))

    metadata = find_llbg_station_metadata(history_path)
    noaa_path = noaa_hourly_path(start_date, end_date, raw_dir)
    if force or not noaa_path.exists():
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
        _write_text(noaa_path, _fetch_text(NOAA_GLOBAL_HOURLY_URL, params=params, timeout=420))

    iem_path = iem_hourly_path(start_date, end_date, raw_dir)
    iem_status = "not_attempted"
    iem_network = ""
    iem_error = ""
    if force or not iem_path.exists():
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

    site_path = iem_site_path(raw_dir)
    if force or not site_path.exists():
        for network in IEM_NETWORK_CANDIDATES:
            try:
                site_text = _fetch_text(IEM_SITE_URL, params={"station": STATION_ICAO, "network": network}, timeout=180)
            except OSError:
                continue
            _write_text(site_path, site_text)
            break

    return {
        "metadata": metadata,
        "history_path": history_path,
        "noaa_path": noaa_path,
        "iem_path": iem_path if iem_path.exists() else None,
        "iem_site_path": site_path if site_path.exists() else None,
        "iem_status": iem_status if iem_path.exists() else iem_status,
        "iem_network": iem_network,
        "iem_error": iem_error,
    }


def parse_noaa_encoded_number(value: Any, missing_codes: Iterable[str], scale: float = 1.0) -> Optional[float]:
    text = _clean(value)
    if not text or text in MISSING_TOKENS:
        return None
    if "," in text:
        text = text.split(",", 1)[0].strip()
    if text in set(missing_codes):
        return None
    number = _safe_float(text)
    if number is None:
        return None
    return number / scale


def parse_noaa_temperature(value: Any) -> Optional[float]:
    text = _clean(value)
    if "," in text:
        return parse_noaa_encoded_number(text, {"9999", "+9999", "-9999"}, scale=10.0)
    number = _safe_float(value)
    if number is not None and abs(number) > 200:
        return number / 10.0
    return number


def parse_noaa_pressure(value: Any) -> Optional[float]:
    text = _clean(value)
    if "," in text:
        return parse_noaa_encoded_number(text, {"99999", "9999", "+9999", "-9999"}, scale=10.0)
    number = _safe_float(value)
    if number is not None and number > 2000:
        return number / 10.0
    return number


def parse_noaa_wind(value: Any) -> Tuple[Optional[float], Optional[float]]:
    text = _clean(value)
    if not text:
        return None, None
    parts = [part.strip() for part in text.split(",")]
    direction = None
    speed_kt = None
    if len(parts) >= 1 and parts[0] not in {"999", "9999"}:
        direction = _safe_float(parts[0])
    if len(parts) >= 4 and parts[3] not in {"9999", "+9999", "-9999"}:
        speed_ms = _safe_float(parts[3])
        if speed_ms is not None:
            speed_kt = (speed_ms / 10.0) * 1.9438444924
    return direction, speed_kt


def parse_noaa_visibility_m(value: Any) -> Optional[float]:
    text = _clean(value)
    if "," in text:
        return parse_noaa_encoded_number(text, {"999999", "99999"}, scale=1.0)
    return _safe_float(text)


def parse_noaa_ma1_pressure(value: Any) -> Tuple[Optional[float], Optional[float]]:
    text = _clean(value)
    if not text:
        return None, None
    parts = [part.strip() for part in text.split(",")]
    altimeter = None
    station_pressure = None
    if len(parts) >= 1 and parts[0] not in {"99999", "9999", "+9999", "-9999"}:
        raw = _safe_float(parts[0])
        if raw is not None:
            altimeter = raw / 10.0 if raw > 2000 else raw
    if len(parts) >= 3 and parts[2] not in {"99999", "9999", "+9999", "-9999"}:
        raw = _safe_float(parts[2])
        if raw is not None:
            station_pressure = raw / 10.0 if raw > 2000 else raw
    return altimeter, station_pressure


def parse_noaa_cig(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    parts = [part.strip() for part in text.split(",")]
    if not parts or parts[0] in {"99999", "999999"}:
        return ""
    return f"CIG {parts[0]}m"


def _fahrenheit_to_c(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return (value - 32.0) * 5.0 / 9.0


def _inhg_to_hpa(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return value * 33.8638866667


def _miles_to_meters(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return value * 1609.344


def _clouds_from_iem(row: Dict[str, str]) -> str:
    layers: List[str] = []
    for idx in range(1, 5):
        code = _clean(row.get(f"skyc{idx}")).upper()
        height = _clean(row.get(f"skyl{idx}"))
        if not code or code in MISSING_TOKENS:
            continue
        if height and height not in MISSING_TOKENS:
            layers.append(f"{code}{height}ft")
        else:
            layers.append(code)
    return " ".join(layers)


def load_noaa_records(path: Path) -> Tuple[Dict[str, Dict[str, Any]], int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError("NOAA Global Hourly response is not a JSON list.")
    records_by_time: Dict[str, Dict[str, Any]] = {}
    duplicate_count = 0
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        timestamp = _parse_datetime_utc(raw.get("DATE"))
        if timestamp is None:
            continue
        key = _timestamp_key(timestamp)
        wind_direction, wind_speed_kt = parse_noaa_wind(raw.get("WND"))
        altimeter, station_pressure = parse_noaa_ma1_pressure(raw.get("MA1"))
        record = {
            "timestamp_utc": key,
            "temperature_c": parse_noaa_temperature(raw.get("TMP")),
            "dew_point_c": parse_noaa_temperature(raw.get("DEW")),
            "pressure_hpa": parse_noaa_pressure(raw.get("SLP")) or altimeter or station_pressure,
            "wind_speed_kt": wind_speed_kt,
            "wind_direction_deg": wind_direction,
            "clouds": parse_noaa_cig(raw.get("CIG")),
            "visibility_m": parse_noaa_visibility_m(raw.get("VIS")),
            "source_name": "NOAA_ISD",
            "raw_observation": "",
            "report_type": _clean(raw.get("REPORT_TYPE")),
        }
        completeness = sum(1 for field in ("temperature_c", "dew_point_c", "pressure_hpa", "wind_speed_kt", "wind_direction_deg", "visibility_m") if record.get(field) is not None)
        if key in records_by_time:
            duplicate_count += 1
            previous = records_by_time[key]
            previous_completeness = int(previous.get("_completeness", 0))
            if completeness <= previous_completeness:
                continue
        record["_completeness"] = completeness
        records_by_time[key] = record
    return records_by_time, duplicate_count


def load_iem_records(path: Optional[Path]) -> Tuple[Dict[str, Dict[str, Any]], int]:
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
        completeness = sum(1 for field in ("temperature_c", "dew_point_c", "pressure_hpa", "wind_speed_kt", "wind_direction_deg", "visibility_m") if record.get(field) is not None)
        if key in records_by_time:
            duplicate_count += 1
            previous = records_by_time[key]
            previous_completeness = int(previous.get("_completeness", 0))
            if completeness <= previous_completeness:
                continue
        record["_completeness"] = completeness
        records_by_time[key] = record
    return records_by_time, duplicate_count


def _coalesce(primary: Optional[float], fallback: Optional[float]) -> Optional[float]:
    return primary if primary is not None else fallback


def _merge_source_name(noaa: Optional[Dict[str, Any]], iem: Optional[Dict[str, Any]]) -> str:
    if noaa and iem:
        return "NOAA_ISD+IEM_ASOS"
    if noaa:
        return "NOAA_ISD"
    if iem:
        return "IEM_ASOS"
    return ""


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


def build_canonical_rows(
    noaa_records: Dict[str, Dict[str, Any]],
    iem_records: Dict[str, Dict[str, Any]],
    start_date: date = START_DATE,
    end_date: date = END_DATE,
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
        row = {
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
        rows.append(row)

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
    }
    hour_counts: Dict[str, int] = {}
    for row in rows:
        timestamp = datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")).astimezone(timezone.utc)
        hour_key = timestamp.replace(minute=0, second=0, microsecond=0).isoformat()
        hour_counts[hour_key] = hour_counts.get(hour_key, 0) + 1
    stats["hourly_buckets"] = len(hour_counts)
    stats["multi_observation_hours"] = sum(1 for count in hour_counts.values() if count > 1)
    stats["max_observations_per_hour"] = max(hour_counts.values()) if hour_counts else 0
    return rows, stats


CANONICAL_FIELDNAMES = [
    "timestamp_utc",
    "timestamp_local",
    "temperature_c",
    "dew_point_c",
    "pressure_hpa",
    "wind_speed",
    "wind_direction",
    "clouds",
    "visibility_m",
    "source_name",
    "source_quality",
    "source_conflict",
    "missing_fields",
    "raw_observation",
]


def _field_completeness(rows: Sequence[Dict[str, Any]], field: str) -> Tuple[int, float]:
    present = sum(1 for row in rows if _clean(row.get(field)))
    pct = (present / len(rows) * 100.0) if rows else 0.0
    return present, pct


def render_notes(start_date: date, end_date: date) -> str:
    return "\n".join(
        [
            "# LLBG Hourly Archive Notes",
            "",
            f"- Scope: `{STATION_ICAO}` {STATION_NAME}, `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
            "- Role: historical airport-observation layer for backtest, truth comparison and nightly audit support.",
            "- This dataset is not live truth and does not change settlement confirmation logic.",
            "- Primary backbone: NOAA Global Hourly / ISD station record.",
            "- Support/fallback: IEM ASOS/METAR archive when available for raw METAR, clouds and cross-check fields.",
            "- Weather Underground remains settlement cross-check only and is not used as the primary observation archive here.",
            "- Time: `timestamp_utc` is canonical; `timestamp_local` is rendered in `Asia/Jerusalem`.",
            "- Units: temperature/dew point in Celsius, pressure in hPa, `wind_speed` in knots, `wind_direction` in degrees, visibility in meters.",
            "- Granularity: NOAA Global Hourly and IEM METAR may provide multiple airport observations inside one hour; all timestamps are retained so daily max/truth analysis does not lose sub-hourly airport evidence.",
            "- Downstream code that needs exactly one row per hour should bucket this file explicitly instead of assuming one observation per hour.",
            "- Missing numeric values are blank for machine parsing; `missing_fields` lists the missing fields explicitly.",
            "- Source conflicts are preserved in `source_conflict`; they are not hidden or promoted to final truth.",
            "",
        ]
    )


def render_source_map(metadata: StationMetadata, raw_info: Dict[str, Any], start_date: date, end_date: date) -> str:
    iem_path = raw_info.get("iem_path")
    site_path = raw_info.get("iem_site_path")
    return "\n".join(
        [
            "# LLBG Source Map",
            "",
            "| Source | Role | Status | Path / ID | Notes |",
            "| --- | --- | --- | --- | --- |",
            f"| NOAA ISD / Global Hourly | primary historical airport backbone | available | `{metadata.station_id}` / `{raw_info.get('noaa_path')}` | station `{metadata.station_name}`, USAF `{metadata.usaf}`, WBAN `{metadata.wban}` |",
            f"| IEM ASOS/METAR | support/fallback and raw METAR/cloud layer | {'available' if iem_path else raw_info.get('iem_status', 'unavailable')} | `{iem_path or ''}` | network `{raw_info.get('iem_network') or 'IL__ASOS candidate'}`; {raw_info.get('iem_error') or 'used only as airport archive support'} |",
            f"| IEM station metadata | support metadata | {'available' if site_path else 'unavailable'} | `{site_path or ''}` | station page cache only |",
            "| Weather Underground history | settlement cross-check only | not ingested | - | not primary airport-observation truth |",
            "",
            "## Requested Window",
            "",
            f"- Start: `{start_date.isoformat()}`",
            f"- End: `{end_date.isoformat()}`",
            f"- Local timezone: `{LOCAL_TZ_NAME}`",
            "",
        ]
    )


def render_quality_summary(
    rows: Sequence[Dict[str, Any]],
    stats: Dict[str, Any],
    noaa_duplicates: int,
    iem_duplicates: int,
) -> str:
    lines = [
        "# LLBG Hourly Archive Quality Summary",
        "",
        f"- Canonical rows: `{stats.get('canonical_rows', 0)}`.",
        f"- Hourly buckets represented: `{stats.get('hourly_buckets', 0)}`; multi-observation hours: `{stats.get('multi_observation_hours', 0)}`; max observations per hour: `{stats.get('max_observations_per_hour', 0)}`.",
        f"- UTC range: `{stats.get('start_timestamp_utc') or 'missing'}` → `{stats.get('end_timestamp_utc') or 'missing'}`.",
        f"- NOAA source rows after dedupe: `{stats.get('noaa_rows', 0)}`; duplicate NOAA rows removed/ignored: `{noaa_duplicates}`.",
        f"- IEM source rows after dedupe: `{stats.get('iem_rows', 0)}`; duplicate IEM rows removed/ignored: `{iem_duplicates}`.",
        f"- Rows with both sources: `{stats.get('both_source_rows', 0)}`.",
        f"- NOAA-only rows: `{stats.get('noaa_only_rows', 0)}`.",
        f"- IEM-only rows: `{stats.get('iem_only_rows', 0)}`.",
        f"- Temperature conflicts >1C: `{stats.get('temperature_conflicts', 0)}`.",
        "",
        "## Field Completeness",
        "",
        "| Field | Present | Coverage |",
        "| --- | ---: | ---: |",
    ]
    for field in ["temperature_c", "dew_point_c", "pressure_hpa", "wind_speed", "wind_direction", "clouds", "visibility_m", "raw_observation"]:
        present, pct = _field_completeness(rows, field)
        lines.append(f"| `{field}` | {present} | {pct:.1f}% |")
    lines.extend(
        [
            "",
            "## Acceptance Notes",
            "",
            "- The archive is airport-observation based, not city-station weather.",
            "- `NOAA_ISD` remains the canonical historical backbone when both sources exist.",
            "- `IEM_ASOS` fills raw METAR/cloud details and acts as a support cross-check.",
            "- Conflicts are retained as audit flags; no settlement truth or live market logic is modified.",
            "",
        ]
    )
    return "\n".join(lines)


def build_llbg_hourly_archive_outputs(
    repo_root: Optional[Path] = None,
    start_date: date = START_DATE,
    end_date: date = END_DATE,
    force_download: bool = False,
    skip_download: bool = False,
) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    raw_dir = root / RAW_DIR
    if skip_download:
        raw_info: Dict[str, Any] = {
            "history_path": noaa_history_path(raw_dir),
            "noaa_path": noaa_hourly_path(start_date, end_date, raw_dir),
            "iem_path": iem_hourly_path(start_date, end_date, raw_dir) if iem_hourly_path(start_date, end_date, raw_dir).exists() else None,
            "iem_site_path": iem_site_path(raw_dir) if iem_site_path(raw_dir).exists() else None,
            "iem_status": "local_only",
            "iem_network": "IL__ASOS",
            "iem_error": "",
        }
        metadata = find_llbg_station_metadata(raw_info["history_path"])
        raw_info["metadata"] = metadata
    else:
        raw_info = download_raw_sources(start_date=start_date, end_date=end_date, raw_dir=raw_dir, force=force_download)
        metadata = raw_info["metadata"]

    noaa_records, noaa_duplicates = load_noaa_records(raw_info["noaa_path"])
    iem_records, iem_duplicates = load_iem_records(raw_info.get("iem_path"))
    rows, stats = build_canonical_rows(noaa_records, iem_records, start_date=start_date, end_date=end_date)

    csv_path = root / CANONICAL_CSV_PATH
    notes_path = root / NOTES_PATH
    source_map_path = root / SOURCE_MAP_PATH
    quality_path = root / QUALITY_SUMMARY_PATH

    _write_csv_rows(csv_path, rows, fieldnames=CANONICAL_FIELDNAMES)
    _write_text(notes_path, render_notes(start_date, end_date))
    _write_text(source_map_path, render_source_map(metadata, raw_info, start_date, end_date))
    _write_text(quality_path, render_quality_summary(rows, stats, noaa_duplicates, iem_duplicates))

    return {
        "csv_path": str(csv_path),
        "notes_path": str(notes_path),
        "source_map_path": str(source_map_path),
        "quality_summary_path": str(quality_path),
        "raw_noaa_path": str(raw_info["noaa_path"]),
        "raw_iem_path": str(raw_info.get("iem_path") or ""),
        "rows": len(rows),
        "stats": stats,
    }


__all__ = [
    "build_llbg_hourly_archive_outputs",
    "build_canonical_rows",
    "find_llbg_station_metadata",
    "load_noaa_records",
    "load_iem_records",
    "parse_noaa_temperature",
    "parse_noaa_wind",
    "parse_noaa_pressure",
    "parse_noaa_visibility_m",
]
