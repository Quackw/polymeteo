#!/usr/bin/env python3
"""Capture the exact NOAA WRH Timeseries data product for one station.

WRH currently obtains station observations from Synoptic's Time Series API.
This observer is deliberately fail-closed: it requires an explicit API token
and never substitutes METAR, WU, or another weather product.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUTPUTS = ROOT / "outputs"
API_URL = "https://api.synopticdata.com/v2/stations/timeseries"
PRODUCT_URL = "https://www.weather.gov/wrh/timeseries?site={station}"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def javascript_round(value: float) -> int:
    """Match ECMAScript Math.round for temperatures, including negatives."""
    return math.floor(value + 0.5)


def local_day_window(timezone_name: str, now: datetime | None = None) -> tuple[str, str, str]:
    """Return Synoptic UTC start/end values for the complete current local day so far."""
    zone = ZoneInfo(timezone_name)
    current = (now or datetime.now(timezone.utc)).astimezone(zone)
    local_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    # Synoptic expects minute precision. Include the current minute without
    # requesting future observations.
    utc_start = local_start.astimezone(timezone.utc)
    utc_end = current.astimezone(timezone.utc).replace(second=0, microsecond=0)
    if utc_end <= utc_start:
        utc_end = utc_start + timedelta(minutes=1)
    return utc_start.strftime("%Y%m%d%H%M"), utc_end.strftime("%Y%m%d%H%M"), local_start.date().isoformat()


def temperature_series(payload: Any, station: str) -> list[dict[str, Any]]:
    stations = payload.get("STATION") if isinstance(payload, dict) else None
    if not isinstance(stations, list):
        return []
    target = next(
        (row for row in stations if isinstance(row, dict) and str(row.get("STID") or "").upper() == station.upper()),
        None,
    )
    observations = target.get("OBSERVATIONS") if isinstance(target, dict) else None
    if not isinstance(observations, dict):
        return []
    times = observations.get("date_time")
    if not isinstance(times, list):
        return []
    keys = sorted(key for key in observations if key.startswith("air_temp_set_") and not key.endswith("_qc"))
    rows: list[dict[str, Any]] = []
    for index, observed_at in enumerate(times):
        values = []
        for key in keys:
            series = observations.get(key)
            value = fnum(series[index]) if isinstance(series, list) and index < len(series) else None
            if value is not None:
                values.append((key, value))
        if not values or parse_time(observed_at) is None:
            continue
        sensor, value = values[0]
        rows.append({
            "observation_utc": str(observed_at),
            # Backward-compatible name used by the existing exact-product
            # consumers. Keep the explicit raw name for the newer schema too.
            "temp_c": value,
            "raw_air_temp_c": value,
            "temp_column_c": javascript_round(value),
            "display_rule": "ECMAScript Math.round",
            "sensor_key": sensor,
        })
    return sorted(rows, key=lambda row: parse_time(row["observation_utc"]) or datetime.min.replace(tzinfo=timezone.utc))


def request_payload(station: str, token: str, start: str | None, end: str | None, recent: int, timeout: float) -> Any:
    query: dict[str, Any] = {
        "stid": station,
        "units": "temp|C",
        "obtimezone": "local",
        "complete": 1,
        "showemptystations": 1,
        "output": "json",
        "token": token,
    }
    if start and end:
        query.update({"start": start, "end": end})
    else:
        query["recent"] = recent
    request = urllib.request.Request(
        API_URL + "?" + urllib.parse.urlencode(query),
        headers={"User-Agent": "Polymeteo-WRH-Exact-Product-Observer/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="strict"))


def build_snapshot(station: str, captured_at: str, payload: Any | None, error: str = "") -> dict[str, Any]:
    rows = temperature_series(payload, station) if payload is not None else []
    raw_temps = [float(row["raw_air_temp_c"]) for row in rows]
    displayed_temps = [int(row["temp_column_c"]) for row in rows]
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8") if payload is not None else b""
    return {
        "schema_version": "noaa_wrh_timeseries_exact_v1",
        "captured_at_utc": captured_at,
        "station": station,
        "product": "NOAA_WRH_TIMESERIES",
        "product_url": PRODUCT_URL.format(station=station),
        "upstream": "SYNOPTIC_TIMESERIES_API",
        "field": "Temp / air_temp_set_1",
        "unit": "C",
        "display_rule": "ECMAScript Math.round",
        "status": "ok" if rows and not error else ("credentials_required" if error == "missing_synoptic_token" else "unavailable"),
        "error": error,
        "observation_count": len(rows),
        "max_temp_c_precise": max(raw_temps) if raw_temps else None,
        "max_temp_column_c": max(displayed_temps) if displayed_temps else None,
        "response_sha256": hashlib.sha256(canonical).hexdigest() if canonical else None,
        "observations": rows,
        "settlement_permission": bool(rows and not error),
        "substitution_allowed": False,
        "shadow_only": True,
    }


def atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def append_history(path: Path, snapshot: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(snapshot, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station", default="UUWW")
    parser.add_argument("--start", help="UTC YYYYmmddHHMM; requires --end")
    parser.add_argument("--end", help="UTC YYYYmmddHHMM; requires --start")
    parser.add_argument("--local-day", action="store_true", help="capture the complete current local day so far")
    parser.add_argument("--timezone", default="Europe/Moscow", help="IANA timezone used with --local-day")
    parser.add_argument("--recent", type=int, default=180)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--fail-on-unavailable", action="store_true", help="return non-zero when the exact product is unavailable")
    args = parser.parse_args()
    if bool(args.start) != bool(args.end):
        parser.error("--start and --end must be supplied together")
    if args.local_day and (args.start or args.end):
        parser.error("--local-day cannot be combined with --start/--end")

    station = args.station.upper()
    captured_at = now_utc()
    request_start = args.start
    request_end = args.end
    local_date = None
    if args.local_day:
        request_start, request_end, local_date = local_day_window(args.timezone)
    token = os.environ.get("SYNOPTIC_API_TOKEN", "").strip()
    payload = None
    error = ""
    if not token:
        error = "missing_synoptic_token"
    else:
        try:
            payload = request_payload(station, token, request_start, request_end, args.recent, args.timeout)
            summary = payload.get("SUMMARY") if isinstance(payload, dict) else None
            if isinstance(summary, dict) and int(summary.get("RESPONSE_CODE") or 0) != 1:
                error = "upstream_response:" + str(summary.get("RESPONSE_MESSAGE") or summary.get("RESPONSE_CODE"))
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
    snapshot = build_snapshot(station, captured_at, payload, error)
    snapshot["request_window"] = {
        "mode": "local_day" if args.local_day else ("explicit_utc" if request_start else "recent"),
        "timezone": args.timezone if args.local_day else None,
        "local_date": local_date,
        "start_utc": request_start,
        "end_utc": request_end,
        "recent_minutes": None if request_start else args.recent,
    }
    atomic(args.outputs / f"noaa_wrh_timeseries_{station}_latest.json", snapshot)
    append_history(args.outputs / f"noaa_wrh_timeseries_{station}_history.jsonl", snapshot)
    print(json.dumps({key: snapshot[key] for key in ("station", "status", "observation_count", "max_temp_c_precise", "error")}, ensure_ascii=False))
    # Lack of account coverage is an observed source state, not a crashed
    # collector.  The snapshot remains fail-closed (no settlement permission),
    # while systemd stays healthy unless strict diagnostics are requested.
    return 2 if args.fail_on_unavailable and snapshot["status"] != "ok" else 0


if __name__ == "__main__":
    raise SystemExit(main())
