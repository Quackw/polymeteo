#!/usr/bin/env python3
"""Morning forecast anchor for Quant Memory delta probabilities.

The anchor is deliberately conservative: the first usable 06:00-09:00 local
forecast is frozen for the station/day and reused for the rest of the session.
If the live API is unavailable after retries, the anchor fails closed and marks
the station as blocked instead of substituting an unverified local forecast.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo


try:
    from project_paths import BASE_DIR, data_file
except ModuleNotFoundError:  # pragma: no cover - direct script execution.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import BASE_DIR, data_file


ANCHOR_CACHE_PATH = data_file("gamma_anchors.json")
MORNING_ANCHOR_START_HOUR = 6
MORNING_ANCHOR_END_HOUR = 9
CRITICAL_ANCHOR_FAILURE_FLAG = "[⚠️ CRITICAL ANCHOR FAILURE]"


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result:
        return None
    return result


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _local_now(tz_name: str, now_utc: Optional[datetime] = None) -> datetime:
    now = now_utc or _utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        return now.astimezone(ZoneInfo(tz_name))
    except Exception:
        return now.astimezone(timezone.utc)


def _cache_key(icao: str, local_date: str) -> str:
    return f"{str(icao or '').upper()}:{local_date}"


def load_anchor_cache(path: Path = ANCHOR_CACHE_PATH) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def save_anchor_cache(cache: Mapping[str, Any], path: Path = ANCHOR_CACHE_PATH) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(dict(cache), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        tmp_path.replace(path)
    except Exception:
        # Anchor persistence must never break the live Telegram loop.
        return


def fetch_open_meteo_anchor(
    *,
    latitude: float,
    longitude: float,
    timezone_name: str,
    target_date: str,
    timeout_sec: float = 3.0,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Fetch daily Tmax from Open-Meteo Forecast API for the target local day."""
    params = {
        "latitude": f"{float(latitude):.5f}",
        "longitude": f"{float(longitude):.5f}",
        "daily": "temperature_2m_max",
        "timezone": timezone_name,
        "start_date": target_date,
        "end_date": target_date,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    retry_timeouts = [float(timeout_sec), 5.0, 10.0]
    attempts = max(1, int(max_retries or 1))
    errors = []
    payload = None
    for attempt in range(attempts):
        effective_timeout = retry_timeouts[min(attempt, len(retry_timeouts) - 1)]
        try:
            with urllib.request.urlopen(url, timeout=effective_timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except Exception as exc:
            errors.append(f"attempt={attempt + 1} timeout={effective_timeout:g}s error={str(exc)[:180]}")
            if attempt < attempts - 1:
                time.sleep(min(2 ** attempt, 4))

    if payload is None:
        return {
            "anchor_tmax": None,
            "anchor_source": "open_meteo",
            "anchor_status": "critical_anchor_failure",
            "flag": CRITICAL_ANCHOR_FAILURE_FLAG,
            "risk_grade": "D",
            "trade_blocked": True,
            "error": " | ".join(errors)[-720:],
            "url": url,
        }

    daily = payload.get("daily") if isinstance(payload, Mapping) else {}
    dates = daily.get("time") if isinstance(daily, Mapping) else None
    values = daily.get("temperature_2m_max") if isinstance(daily, Mapping) else None
    if not isinstance(dates, list) or not isinstance(values, list):
        return {
            "anchor_tmax": None,
            "anchor_source": "open_meteo",
            "anchor_status": "missing_daily_tmax",
            "flag": CRITICAL_ANCHOR_FAILURE_FLAG,
            "risk_grade": "D",
            "trade_blocked": True,
            "url": url,
        }

    for date_value, tmax_value in zip(dates, values):
        if str(date_value) == str(target_date):
            anchor = _safe_float(tmax_value)
            return {
                "anchor_tmax": None if anchor is None else round(anchor, 1),
                "anchor_source": "open_meteo",
                "anchor_status": "ready" if anchor is not None else "missing_daily_tmax",
                "flag": None if anchor is not None else CRITICAL_ANCHOR_FAILURE_FLAG,
                "risk_grade": None if anchor is not None else "D",
                "trade_blocked": anchor is None,
                "url": url,
            }

    return {
        "anchor_tmax": None,
        "anchor_source": "open_meteo",
        "anchor_status": "target_date_not_found",
        "flag": CRITICAL_ANCHOR_FAILURE_FLAG,
        "risk_grade": "D",
        "trade_blocked": True,
        "url": url,
    }


def get_or_create_morning_anchor(
    icao: str,
    station_config: Mapping[str, Any],
    *,
    target_local_date: Optional[str] = None,
    now_utc: Optional[datetime] = None,
    fallback_tmax: Any = None,
    cache_path: Path = ANCHOR_CACHE_PATH,
    freeze: bool = True,
) -> dict[str, Any]:
    """Return a frozen station/day anchor, creating it if needed.

    The function is intentionally broad-except around I/O/network because it is
    called from user-facing card paths. A missing anchor is visible, not fatal.
    """
    code = str(icao or "").upper()
    tz_name = str(station_config.get("tz") or station_config.get("timezone") or "UTC")
    local_now = _local_now(tz_name, now_utc)
    local_date = target_local_date or local_now.date().isoformat()
    key = _cache_key(code, local_date)
    cache = load_anchor_cache(cache_path)
    cached = cache.get(key)
    if isinstance(cached, Mapping) and cached.get("anchor_tmax") is not None:
        if cached.get("anchor_source") != "fallback_forecast" and cached.get("anchor_status") != "fallback_forecast":
            return dict(cached)

    in_morning_window = MORNING_ANCHOR_START_HOUR <= local_now.hour <= MORNING_ANCHOR_END_HOUR
    lat = _safe_float(station_config.get("lat"))
    lon = _safe_float(station_config.get("lon"))
    result: dict[str, Any]
    if lat is not None and lon is not None:
        result = fetch_open_meteo_anchor(
            latitude=lat,
            longitude=lon,
            timezone_name=tz_name,
            target_date=local_date,
        )
    else:
        result = {
            "anchor_tmax": None,
            "anchor_source": "station_config",
            "anchor_status": "missing_coordinates",
            "flag": CRITICAL_ANCHOR_FAILURE_FLAG,
            "risk_grade": "D",
            "trade_blocked": True,
        }

    if result.get("anchor_tmax") is not None and not in_morning_window:
        result["anchor_status"] = "late_provisional"

    anchor = {
        "icao": code,
        "target_local_date": local_date,
        "station_tz": tz_name,
        "anchor_tmax": result.get("anchor_tmax"),
        "anchor_source": result.get("anchor_source") or "unknown",
        "anchor_status": result.get("anchor_status") or "unknown",
        "flag": result.get("flag"),
        "risk_grade": result.get("risk_grade"),
        "trade_blocked": bool(result.get("trade_blocked")),
        "created_at_utc": _utc_now().isoformat(timespec="seconds"),
        "local_hour_at_creation": local_now.hour,
        "morning_window": in_morning_window,
    }
    if result.get("error"):
        anchor["error"] = result.get("error")

    if freeze and anchor.get("anchor_tmax") is not None:
        cache[key] = anchor
        save_anchor_cache(cache, cache_path)
    return anchor


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch/freeze a Gamma Anchor forecast.")
    parser.add_argument("--icao", required=True)
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    parser.add_argument("--tz", default="UTC")
    parser.add_argument("--fallback-tmax", type=float, default=None)
    args = parser.parse_args()
    result = get_or_create_morning_anchor(
        args.icao,
        {"lat": args.lat, "lon": args.lon, "tz": args.tz},
        fallback_tmax=args.fallback_tmax,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
