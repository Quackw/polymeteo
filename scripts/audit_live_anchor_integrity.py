#!/usr/bin/env python3
"""Audit that live cards do not confuse today's anchor with historical memory.

The invariant is simple:
  * today's card anchor can come from gamma_anchors.json for the exact
    station/date, or from today's Open-Meteo daily forecast;
  * forecast_error_memory / daily historical anchor columns are only analogue
    history and must never be treated as today's live forecast.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

with contextlib.redirect_stdout(io.StringIO()):
    import polymeteo_unified as live

from core.time_oracle import TimeOracle
from project_paths import data_file


WARN_DELTA_C = 1.5


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _fetch_open_meteo_tmax(cfg: Mapping[str, Any], target_date: str) -> tuple[Optional[float], str]:
    lat = _safe_float(cfg.get("lat"))
    lon = _safe_float(cfg.get("lon"))
    tz_name = str(cfg.get("tz") or cfg.get("timezone") or "UTC")
    if lat is None or lon is None:
        return None, "missing_coordinates"
    params = {
        "latitude": f"{lat:.5f}",
        "longitude": f"{lon:.5f}",
        "daily": "temperature_2m_max",
        "timezone": tz_name,
        "start_date": target_date,
        "end_date": target_date,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    fetch_errors: list[str] = []
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        fetch_errors.append(f"urllib:{type(exc).__name__}")
        try:
            completed = subprocess.run(
                ["curl", "-L", "-sS", url],
                check=False,
                capture_output=True,
                text=True,
                timeout=12,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                payload = json.loads(completed.stdout)
            else:
                fetch_errors.append(f"curl:{completed.returncode}")
                return None, "fetch_failed:" + ",".join(fetch_errors)
        except Exception as curl_exc:
            fetch_errors.append(f"curl:{type(curl_exc).__name__}")
            return None, "fetch_failed:" + ",".join(fetch_errors)
    daily = payload.get("daily") if isinstance(payload, Mapping) else {}
    times = daily.get("time") if isinstance(daily, Mapping) else []
    values = daily.get("temperature_2m_max") if isinstance(daily, Mapping) else []
    if not isinstance(times, list) or not isinstance(values, list):
        return None, "missing_daily_block"
    for date_value, value in zip(times, values):
        if str(date_value) == str(target_date):
            return _safe_float(value), "ok"
    return None, "target_date_missing"


def _latest_historical_anchor(icao: str) -> tuple[Optional[str], Optional[float]]:
    candidates = [
        REPO_ROOT / "reports" / "analysis" / f"{icao}_forecast_error_memory.csv",
        REPO_ROOT / "reports" / "analysis" / f"{icao}_daily_max_series.csv",
    ]
    if icao == "RJTT":
        candidates.insert(0, REPO_ROOT / "reports" / "analysis" / "RJTT_forecast_error_memory.csv")
    rows: list[dict[str, str]] = []
    for path in candidates:
        if not path.exists():
            continue
        try:
            with path.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
        except Exception:
            rows = []
        if rows:
            break
    for row in reversed(rows):
        anchor = _safe_float(row.get("anchor_tmax_c"))
        local_date = row.get("local_date")
        if anchor is not None and local_date:
            return str(local_date), anchor
    return None, None


def audit() -> list[dict[str, Any]]:
    state = _load_json(data_file("day_state.json"))
    anchors = _load_json(data_file("gamma_anchors.json"))
    rows: list[dict[str, Any]] = []
    for icao in live.TELEGRAM_ACTIVE_ICAOS:
        cfg = live.STATIONS.get(icao) or {}
        local_now = TimeOracle.get_local_time(
            icao,
            now_utc=datetime.now(timezone.utc),
            timezone_name=cfg.get("tz"),
            fallback_utc_offset=cfg.get("utc_offset"),
        )
        target_date = local_now.date().isoformat()
        live_tmax, live_status = _fetch_open_meteo_tmax(cfg, target_date)
        cache_key = f"{icao}:{target_date}"
        cache_row = anchors.get(cache_key) if isinstance(anchors, Mapping) else None
        cache_anchor = _safe_float(cache_row.get("anchor_tmax")) if isinstance(cache_row, Mapping) else None
        station_state = state.get(icao, {}) if isinstance(state, Mapping) else {}
        day_state_anchor = _safe_float(
            station_state.get("anchor_tmax_c") or station_state.get("gamma_anchor_tmax")
        )
        hist_date, hist_anchor = _latest_historical_anchor(icao)
        active_anchor = day_state_anchor if day_state_anchor is not None else cache_anchor
        delta = (
            round(abs(active_anchor - live_tmax), 2)
            if active_anchor is not None and live_tmax is not None
            else None
        )
        historical_confusion = (
            active_anchor is not None
            and hist_anchor is not None
            and hist_date != target_date
            and abs(active_anchor - hist_anchor) < 0.05
        )
        status = "PASS"
        reason = "live anchor clean"
        if live_tmax is None:
            status = "WARN"
            reason = f"Open-Meteo live fetch unavailable ({live_status})"
        elif delta is not None and delta >= WARN_DELTA_C:
            status = "FAIL"
            reason = f"active anchor differs from live Open-Meteo by {delta:.1f}°C"
        elif historical_confusion:
            status = "FAIL"
            reason = f"active anchor matches historical row {hist_date}, not today"
        rows.append(
            {
                "icao": icao,
                "city": cfg.get("name", icao),
                "target_date": target_date,
                "live_open_meteo_tmax": live_tmax,
                "cache_anchor": cache_anchor,
                "day_state_anchor": day_state_anchor,
                "active_delta_c": delta,
                "latest_historical_anchor_date": hist_date,
                "latest_historical_anchor": hist_anchor,
                "status": status,
                "reason": reason,
            }
        )
    return rows


def main() -> int:
    rows = audit()
    print("| ICAO | City | Date | Live OM | Cache | DayState | Hist latest | Status | Reason |")
    print("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for row in rows:
        hist = (
            f"{row['latest_historical_anchor_date']}={row['latest_historical_anchor']}"
            if row.get("latest_historical_anchor") is not None
            else "—"
        )
        print(
            "| {icao} | {city} | {target_date} | {live} | {cache} | {day_state} | {hist} | {status} | {reason} |".format(
                icao=row["icao"],
                city=row["city"],
                target_date=row["target_date"],
                live="—" if row["live_open_meteo_tmax"] is None else f"{row['live_open_meteo_tmax']:.1f}",
                cache="—" if row["cache_anchor"] is None else f"{row['cache_anchor']:.1f}",
                day_state="—" if row["day_state_anchor"] is None else f"{row['day_state_anchor']:.1f}",
                hist=hist,
                status=row["status"],
                reason=row["reason"],
            )
        )
    return 1 if any(row["status"] == "FAIL" for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
