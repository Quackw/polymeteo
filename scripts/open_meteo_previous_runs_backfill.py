#!/usr/bin/env python3
"""Build Forecast Error Memory anchors from Open-Meteo Previous Runs.

This script is deliberately offline-safe for the live bot: it writes a joined
CSV first, and only mutates the Quant Memory daily archive when --merge-daily is
explicitly passed. It uses previous_day1 forecast curves as the first reliable
historical anchor layer.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

try:
    from project_paths import BASE_DIR
    from scripts.quant_memory_core import STATION_PROFILES
except ModuleNotFoundError:  # pragma: no cover - direct script execution.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import BASE_DIR
    from scripts.quant_memory_core import STATION_PROFILES


ENDPOINT = "https://previous-runs-api.open-meteo.com/v1/forecast"
ANCHOR_SOURCE = "open_meteo_previous_runs"
ANCHOR_MODEL = "gfs_seamless"
ANCHOR_RUN = "previous_day1"
REQUEST_VARIABLES = (
    "temperature_2m_previous_day1",
    "cloud_cover_previous_day1",
    "wind_speed_10m_previous_day1",
)

STATION_COORDS = {
    "EDDM": {"lat": 48.3667, "lon": 11.7833, "tz": "Europe/Berlin"},
    "EFHK": {"lat": 60.32, "lon": 25.20, "tz": "Europe/Helsinki"},
    "EGLC": {"lat": 51.5048, "lon": 0.0495, "tz": "Europe/London"},
    "EHAM": {"lat": 52.31, "lon": 4.76, "tz": "Europe/Amsterdam"},
    "EPWA": {"lat": 52.17, "lon": 21.01, "tz": "Europe/Warsaw"},
    "LEMD": {"lat": 40.45, "lon": -3.70, "tz": "Europe/Madrid"},
    "LFPB": {"lat": 48.9694, "lon": 2.4414, "tz": "Europe/Paris"},
    "LLBG": {"lat": 32.0055, "lon": 34.8854, "tz": "Asia/Jerusalem"},
    "LTAC": {"lat": 39.93, "lon": 32.99, "tz": "Europe/Istanbul"},
    "LTFM": {"lat": 41.2753, "lon": 28.7519, "tz": "Europe/Istanbul"},
    "RJTT": {"lat": 35.5494, "lon": 139.7798, "tz": "Asia/Tokyo"},
    "RKSI": {"lat": 37.4691, "lon": 126.4505, "tz": "Asia/Seoul"},
    "RKPK": {"lat": 35.1795, "lon": 128.9382, "tz": "Asia/Seoul"},
    "KLGA": {"lat": 40.7769, "lon": -73.8740, "tz": "America/New_York"},
    "KLAX": {"lat": 33.9425, "lon": -118.4081, "tz": "America/Los_Angeles"},
    "KSEA": {"lat": 47.4502, "lon": -122.3088, "tz": "America/Los_Angeles"},
    "KAUS": {"lat": 30.1945, "lon": -97.6699, "tz": "America/Chicago"},
    "KDAL": {"lat": 32.8471, "lon": -96.8518, "tz": "America/Chicago"},
    "KATL": {"lat": 33.6407, "lon": -84.4277, "tz": "America/New_York"},
    "KHOU": {"lat": 29.6454, "lon": -95.2789, "tz": "America/Chicago"},
    "KORD": {"lat": 41.9742, "lon": -87.9073, "tz": "America/Chicago"},
    "KMIA": {"lat": 25.7959, "lon": -80.2870, "tz": "America/New_York"},
    "CYYZ": {"lat": 43.6777, "lon": -79.6248, "tz": "America/Toronto"},
    "KBKF": {"lat": 39.7017, "lon": -104.7518, "tz": "America/Denver"},
    "KSFO": {"lat": 37.6213, "lon": -122.3790, "tz": "America/Los_Angeles"},
    "LIMC": {"lat": 45.6306, "lon": 8.7281, "tz": "Europe/Rome"},
    "HKO": {"lat": 22.3022, "lon": 114.1742, "tz": "Asia/Hong_Kong"},
    "NZWN": {"lat": -41.3272, "lon": 174.8053, "tz": "Pacific/Auckland"},
    "RCSS": {"lat": 25.0697, "lon": 121.5525, "tz": "Asia/Taipei"},
    "UUWW": {"lat": 55.5953, "lon": 37.2617, "tz": "Europe/Moscow"},
    "ZSPD": {"lat": 31.14, "lon": 121.81, "tz": "Asia/Shanghai"},
    "ZGSZ": {"lat": 22.6393, "lon": 113.8107, "tz": "Asia/Shanghai"},
    "ZGGG": {"lat": 23.3964, "lon": 113.3008, "tz": "Asia/Shanghai"},
    "ZHHH": {"lat": 30.7838, "lon": 114.2081, "tz": "Asia/Shanghai"},
    "ZUUU": {"lat": 30.5785, "lon": 103.9471, "tz": "Asia/Shanghai"},
    "MMMX": {"lat": 19.4363, "lon": -99.0721, "tz": "America/Mexico_City"},
    "SAEZ": {"lat": -34.8222, "lon": -58.5358, "tz": "America/Argentina/Buenos_Aires"},
    "OEJN": {"lat": 21.6796, "lon": 39.1565, "tz": "Asia/Riyadh"},
    "VILK": {"lat": 26.7606, "lon": 80.8893, "tz": "Asia/Kolkata"},
    "OPKC": {"lat": 24.9065, "lon": 67.1608, "tz": "Asia/Karachi"},
    "RPLL": {"lat": 14.5086, "lon": 121.0197, "tz": "Asia/Manila"},
    "WMKK": {"lat": 2.7456, "lon": 101.7099, "tz": "Asia/Kuala_Lumpur"},
    "WSSS": {"lat": 1.3644, "lon": 103.9915, "tz": "Asia/Singapore"},
    "ZBAA": {"lat": 40.0799, "lon": 116.6031, "tz": "Asia/Shanghai"},
    "ZSQD": {"lat": 36.3619, "lon": 120.0882, "tz": "Asia/Shanghai"},
    "ZUCK": {"lat": 29.7192, "lon": 106.6417, "tz": "Asia/Shanghai"},
    "SBGR": {"lat": -23.4356, "lon": -46.4731, "tz": "America/Sao_Paulo"},
    "FACT": {"lat": -33.9648, "lon": 18.6017, "tz": "Africa/Johannesburg"},
}
STATION_ALIASES = {"LFPG": "LFPB"}

ANCHOR_COLUMNS = (
    "anchor_tmax_c",
    "forecast_error_c",
    "anchor_source",
    "anchor_model",
    "anchor_run",
    "anchor_peak_hour_local",
    "avg_cloud_cover_pct",
    "avg_wind_speed_kmh",
)


def _resolve_station(station: str) -> str:
    code = str(station or "").upper().strip()
    return STATION_ALIASES.get(code, code)


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        text = str(value).strip()
        if not text or text.lower() in {"nan", "none", "null"}:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _round_or_blank(value: Optional[float], digits: int = 1) -> str:
    if value is None:
        return ""
    return f"{float(value):.{int(digits)}f}"


def _date_or_today(value: Optional[str]) -> str:
    return str(value or date.today().isoformat())


def _load_daily_truth(station: str) -> dict[str, float]:
    profile = STATION_PROFILES[station]
    truth: dict[str, float] = {}
    with profile.daily_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            local_date = str(row.get(profile.daily_date_column) or row.get("local_date") or row.get("date") or "").strip()
            tmax = _safe_float(row.get(profile.daily_tmax_column))
            if local_date and tmax is not None:
                truth[local_date] = float(tmax)
    return truth


def _fetch_previous_runs(
    *,
    station: str,
    start_date: str,
    end_date: str,
    timeout_sec: float,
    max_retries: int,
) -> dict[str, Any]:
    meta = STATION_COORDS[station]
    params = {
        "latitude": f"{float(meta['lat']):.5f}",
        "longitude": f"{float(meta['lon']):.5f}",
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(REQUEST_VARIABLES),
        "models": ANCHOR_MODEL,
        "timezone": str(meta["tz"]),
    }
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    errors: list[str] = []
    for attempt in range(max(1, int(max_retries))):
        timeout = float(timeout_sec) * (2 ** attempt)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if isinstance(payload, Mapping) and payload.get("error"):
                raise RuntimeError(str(payload.get("reason") or payload))
            return dict(payload)
        except Exception as exc:
            errors.append(f"attempt={attempt + 1} timeout={timeout:g}s error={str(exc)[:180]}")
            if attempt < max_retries - 1:
                time.sleep(min(2 ** attempt, 10))
    raise RuntimeError("Open-Meteo previous-runs fetch failed: " + " | ".join(errors))


def _mean(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [float(value) for value in values if value is not None]
    if not clean:
        return None
    return sum(clean) / len(clean)


def _build_anchor_rows(station: str, payload: Mapping[str, Any], truth: Mapping[str, float]) -> list[dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload, Mapping) else {}
    if not isinstance(hourly, Mapping):
        raise ValueError("Open-Meteo payload has no hourly block.")
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m_previous_day1") or []
    clouds = hourly.get("cloud_cover_previous_day1") or []
    winds = hourly.get("wind_speed_10m_previous_day1") or []
    if not isinstance(times, list) or not isinstance(temps, list):
        raise ValueError("Open-Meteo payload has invalid previous_day1 hourly arrays.")

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for idx, timestamp in enumerate(times):
        local_date = str(timestamp)[:10]
        grouped[local_date].append(
            {
                "timestamp_local": str(timestamp),
                "temp": _safe_float(temps[idx] if idx < len(temps) else None),
                "cloud": _safe_float(clouds[idx] if idx < len(clouds) else None),
                "wind": _safe_float(winds[idx] if idx < len(winds) else None),
            }
        )

    rows: list[dict[str, Any]] = []
    for local_date in sorted(grouped):
        day_rows = [row for row in grouped[local_date] if row["temp"] is not None]
        if not day_rows:
            continue
        peak_row = max(day_rows, key=lambda row: float(row["temp"]))
        anchor_tmax = float(peak_row["temp"])
        actual = truth.get(local_date)
        rows.append(
            {
                "icao": station,
                "local_date": local_date,
                "anchor_tmax_c": round(anchor_tmax, 1),
                "actual_wu_tmax_c": None if actual is None else round(float(actual), 1),
                "forecast_error_c": None if actual is None else round(float(actual) - anchor_tmax, 1),
                "anchor_source": ANCHOR_SOURCE,
                "anchor_model": ANCHOR_MODEL,
                "anchor_run": ANCHOR_RUN,
                "anchor_peak_hour_local": str(peak_row["timestamp_local"])[11:16],
                "avg_cloud_cover_pct": None if _mean(row["cloud"] for row in day_rows) is None else round(float(_mean(row["cloud"] for row in day_rows)), 1),
                "avg_wind_speed_kmh": None if _mean(row["wind"] for row in day_rows) is None else round(float(_mean(row["wind"] for row in day_rows)), 1),
            }
        )
    return rows


def _write_anchor_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "local_date",
        "anchor_tmax_c",
        "actual_wu_tmax_c",
        "forecast_error_c",
        "anchor_source",
        "anchor_model",
        "anchor_run",
        "anchor_peak_hour_local",
        "avg_cloud_cover_pct",
        "avg_wind_speed_kmh",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _merge_daily_archive(station: str, anchor_rows: list[dict[str, Any]]) -> int:
    profile = STATION_PROFILES[station]
    by_date = {str(row["local_date"]): row for row in anchor_rows}
    with profile.daily_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    for column in ANCHOR_COLUMNS:
        if column not in fieldnames:
            fieldnames.append(column)

    changed = 0
    for row in rows:
        local_date = str(row.get(profile.daily_date_column) or row.get("local_date") or row.get("date") or "").strip()
        anchor = by_date.get(local_date)
        if not anchor:
            continue
        row["anchor_tmax_c"] = _round_or_blank(_safe_float(anchor.get("anchor_tmax_c")))
        row["forecast_error_c"] = _round_or_blank(_safe_float(anchor.get("forecast_error_c")))
        row["anchor_source"] = str(anchor.get("anchor_source") or ANCHOR_SOURCE)
        row["anchor_model"] = str(anchor.get("anchor_model") or ANCHOR_MODEL)
        row["anchor_run"] = str(anchor.get("anchor_run") or ANCHOR_RUN)
        row["anchor_peak_hour_local"] = str(anchor.get("anchor_peak_hour_local") or "")
        row["avg_cloud_cover_pct"] = _round_or_blank(_safe_float(anchor.get("avg_cloud_cover_pct")))
        row["avg_wind_speed_kmh"] = _round_or_blank(_safe_float(anchor.get("avg_wind_speed_kmh")))
        changed += 1

    backup_dir = BASE_DIR / "backups" / "open_meteo_anchor_merge"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"{profile.daily_path.name}.bak"
    if not backup_path.exists():
        backup_path.write_bytes(profile.daily_path.read_bytes())

    tmp_path = profile.daily_path.with_suffix(profile.daily_path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp_path.replace(profile.daily_path)
    return changed


def run_station(args: argparse.Namespace, station: str) -> dict[str, Any]:
    station = _resolve_station(station)
    if station not in STATION_PROFILES:
        raise ValueError(f"Unsupported Quant Memory station: {station}")
    if station not in STATION_COORDS:
        raise ValueError(f"Missing Open-Meteo coordinates for station: {station}")

    truth = _load_daily_truth(station)
    payload = _fetch_previous_runs(
        station=station,
        start_date=args.start_date,
        end_date=args.end_date,
        timeout_sec=args.timeout_sec,
        max_retries=args.max_retries,
    )
    rows = _build_anchor_rows(station, payload, truth)
    out_path = BASE_DIR / "reports" / "analysis" / f"{station}_forecast_error_memory.csv"
    _write_anchor_csv(out_path, rows)
    merged_rows = _merge_daily_archive(station, rows) if args.merge_daily else 0
    usable_rows = sum(1 for row in rows if row.get("forecast_error_c") is not None)
    return {
        "station": station,
        "rows": len(rows),
        "usable_rows": usable_rows,
        "merged_daily_rows": merged_rows,
        "output": str(out_path),
        "daily_archive": str(STATION_PROFILES[station].daily_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill Open-Meteo previous-runs Forecast Error Memory anchors.")
    parser.add_argument("--station", action="append", required=True, help="ICAO station. Repeat for multiple stations.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", default=_date_or_today(None))
    parser.add_argument("--merge-daily", action="store_true", help="Append anchor columns to the station daily max archive.")
    parser.add_argument("--sleep-sec", type=float, default=2.0)
    parser.add_argument("--timeout-sec", type=float, default=10.0)
    parser.add_argument("--max-retries", type=int, default=3)
    args = parser.parse_args()

    results = []
    failures = []
    for index, raw_station in enumerate(args.station):
        try:
            results.append(run_station(args, raw_station))
        except Exception as exc:
            failures.append({"station": raw_station, "error": str(exc)})
        if index < len(args.station) - 1 and args.sleep_sec > 0:
            time.sleep(float(args.sleep_sec))

    payload = {"results": results, "failures": failures}
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
