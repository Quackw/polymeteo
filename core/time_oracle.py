from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Single source of truth for station-local clocks and temporal gates.

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

try:  # pragma: no cover - zoneinfo is preferred on modern Python.
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None


ICAO_TIMEZONES: Dict[str, str] = {
    "LLBG": "Asia/Jerusalem",
    "LTFM": "Europe/Istanbul",
    "UUWW": "Europe/Moscow",
    "LTAC": "Europe/Istanbul",
    "EGLC": "Europe/London",
    "ZSPD": "Asia/Shanghai",
    "RJTT": "Asia/Tokyo",
    "EDDM": "Europe/Berlin",
    "LFPG": "Europe/Paris",
    "LFPB": "Europe/Paris",
    "EPWA": "Europe/Warsaw",
    "EHAM": "Europe/Amsterdam",
    "LEMD": "Europe/Madrid",
    "EFHK": "Europe/Helsinki",
    "NZWN": "Pacific/Auckland",
    "HKO": "Asia/Hong_Kong",
    "VHHH": "Asia/Hong_Kong",
    "KLGA": "America/New_York",
    "KLAX": "America/Los_Angeles",
    "KSEA": "America/Los_Angeles",
    "KAUS": "America/Chicago",
    "KDAL": "America/Chicago",
    "KATL": "America/New_York",
    "KHOU": "America/Chicago",
    "KORD": "America/Chicago",
    "KMIA": "America/New_York",
    "LIMC": "Europe/Rome",
    "RKSI": "Asia/Seoul",
    "RKPK": "Asia/Seoul",
    "RCSS": "Asia/Taipei",
    "ZGSZ": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
    "OMDB": "Asia/Dubai",
    "WSSS": "Asia/Singapore",
    "VTBS": "Asia/Bangkok",
    "LIRF": "Europe/Rome",
    "EDDB": "Europe/Berlin",
    "KDEN": "America/Denver",
    "KBKF": "America/Denver",
    "MMMX": "America/Mexico_City",
    "ZBAA": "Asia/Shanghai",
    "SAEZ": "America/Argentina/Buenos_Aires",
    "WMKK": "Asia/Kuala_Lumpur",
    "RPLL": "Asia/Manila",
    "OEJN": "Asia/Riyadh",
    "VILK": "Asia/Kolkata",
    "ZHHH": "Asia/Shanghai",
    "KSFO": "America/Los_Angeles",
    "ZUCK": "Asia/Shanghai",
    "SBGR": "America/Sao_Paulo",
    "FACT": "Africa/Johannesburg",
    "OPKC": "Asia/Karachi",
    "CYYZ": "America/Toronto",
}

TRADING_WINDOW_OPEN_HOUR = 8.0
TRADING_WINDOW_CLOSE_HOUR = 16.5
SNIPER_CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sniper_windows.json"
SNIPER_WINDOW_DEFAULTS: Dict[str, Dict[str, object]] = {
    "ZUUU": {
        "timezone": "Asia/Shanghai",
        "average_peak_time": "15:00",
        "median_peak_time": "15:00",
        "watch_phase_end": "11:30",
        "temporal_gate_close": "16:30",
        "operator_override": "chengdu_basin_shadow_collect",
    },
    "KATL": {
        "timezone": "America/New_York",
        "average_peak_time": "15:00",
        "median_peak_time": "15:00",
        "watch_phase_end": "12:30",
        "temporal_gate_close": "17:00",
        "operator_override": "southeast_us_shadow_collect",
    },
    "KHOU": {
        "timezone": "America/Chicago",
        "average_peak_time": "15:00",
        "median_peak_time": "15:00",
        "watch_phase_end": "12:30",
        "temporal_gate_close": "17:00",
        "operator_override": "gulf_range_bucket_shadow_collect",
    },
    "KORD": {
        "timezone": "America/Chicago",
        "average_peak_time": "15:00",
        "median_peak_time": "15:00",
        "watch_phase_end": "12:30",
        "temporal_gate_close": "17:00",
        "operator_override": "midwest_lake_breeze_shadow_collect",
    },
    "KMIA": {
        "timezone": "America/New_York",
        "average_peak_time": "14:00",
        "median_peak_time": "14:30",
        "watch_phase_end": "11:30",
        "temporal_gate_close": "16:30",
        "operator_override": "tropical_marine_shadow_collect",
    },
    "RCSS": {
        "timezone": "Asia/Taipei",
        "average_peak_time": "14:00",
        "median_peak_time": "14:30",
        "watch_phase_end": "11:30",
        "temporal_gate_close": "16:30",
        "operator_override": "taipei_basin_shadow_collect",
    },
}


def _clock_to_hour(value: object) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hh, mm = text.split(":", 1)
        return float(int(hh)) + float(int(mm[:2])) / 60.0
    except Exception:
        return None


def _load_sniper_windows() -> Dict[str, Dict[str, object]]:
    defaults = {key: dict(value) for key, value in SNIPER_WINDOW_DEFAULTS.items()}
    try:
        payload = json.loads(SNIPER_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return defaults
    stations = payload.get("stations") if isinstance(payload, dict) else None
    if not isinstance(stations, dict):
        return defaults
    merged = defaults
    for key, value in stations.items():
        if isinstance(value, dict):
            merged[str(key).upper()] = dict(value)
    return merged


SNIPER_WINDOWS: Dict[str, Dict[str, object]] = _load_sniper_windows()


def _normalize_utc(value: Optional[datetime]) -> datetime:
    if value is None:
        return TimeOracle.now_utc()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class TimeOracle:
    """Central station-clock service for trading-window and regime logic."""

    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @classmethod
    def get_local_time(
        cls,
        icao_code: str,
        *,
        now_utc: Optional[datetime] = None,
        timezone_name: Optional[str] = None,
        fallback_utc_offset: Optional[float] = None,
    ) -> datetime:
        utc_now = _normalize_utc(now_utc)
        icao = str(icao_code or "").upper()
        tz_name = timezone_name or ICAO_TIMEZONES.get(icao)

        if tz_name and ZoneInfo is not None:
            try:
                return utc_now.astimezone(ZoneInfo(tz_name))
            except Exception:
                pass

        if fallback_utc_offset is None:
            fallback_utc_offset = 0.0
        return utc_now + timedelta(hours=float(fallback_utc_offset))

    @classmethod
    def get_local_hour(
        cls,
        icao_code: str,
        *,
        now_utc: Optional[datetime] = None,
        timezone_name: Optional[str] = None,
        fallback_utc_offset: Optional[float] = None,
    ) -> float:
        local_time = cls.get_local_time(
            icao_code,
            now_utc=now_utc,
            timezone_name=timezone_name,
            fallback_utc_offset=fallback_utc_offset,
        )
        return local_time.hour + local_time.minute / 60.0 + local_time.second / 3600.0

    @classmethod
    def temporal_gate(
        cls,
        icao_code: str,
        *,
        now_utc: Optional[datetime] = None,
        timezone_name: Optional[str] = None,
        fallback_utc_offset: Optional[float] = None,
        open_hour: float = TRADING_WINDOW_OPEN_HOUR,
        close_hour: float = TRADING_WINDOW_CLOSE_HOUR,
    ) -> Dict[str, object]:
        icao = str(icao_code or "").upper()
        sniper = SNIPER_WINDOWS.get(icao) or (SNIPER_WINDOWS.get("LFPG") if icao == "LFPB" else {}) or {}
        if sniper:
            timezone_name = timezone_name or str(sniper.get("timezone") or "")
            open_hour = _clock_to_hour(sniper.get("watch_phase_end")) or open_hour
            close_hour = _clock_to_hour(sniper.get("temporal_gate_close")) or close_hour

        local_time = cls.get_local_time(
            icao,
            now_utc=now_utc,
            timezone_name=timezone_name,
            fallback_utc_offset=fallback_utc_offset,
        )
        local_hour = local_time.hour + local_time.minute / 60.0 + local_time.second / 3600.0
        open_hour = float(open_hour)
        close_hour = float(close_hour)
        if local_hour < open_hour:
            phase = "PRE_MARKET"
            status = "WATCH"
            label = "🟡 PRE-MARKET (WATCH)"
            reason = "PRE-MARKET (Sniper Window)"
            passed = False
        elif local_hour <= close_hour:
            phase = "SNIPER_WINDOW"
            status = "OPEN"
            label = "🟢 OPEN (SNIPER WINDOW)"
            reason = "PASS"
            passed = True
        else:
            phase = "POST_CLOSE"
            status = "BLOCKED"
            label = "🔴 BLOCKED"
            reason = "BLOCKED (Temporal Gate)"
            passed = False

        minutes_until_open = max(0, int(round((open_hour - local_hour) * 60))) if phase == "PRE_MARKET" else 0
        minutes_until_close = max(0, int(round((close_hour - local_hour) * 60))) if phase == "SNIPER_WINDOW" else 0
        return {
            "icao": icao,
            "passed": passed,
            "status": status,
            "phase": phase,
            "label": label,
            "reason": reason,
            "local_time": local_time,
            "local_hour": round(local_hour, 4),
            "open_hour": open_hour,
            "close_hour": close_hour,
            "watch_phase_end": sniper.get("watch_phase_end"),
            "temporal_gate_close": sniper.get("temporal_gate_close"),
            "minutes_until_open": minutes_until_open,
            "minutes_until_close": minutes_until_close,
            "sniper_configured": bool(sniper),
        }


def get_local_time(icao_code: str, **kwargs) -> datetime:
    return TimeOracle.get_local_time(icao_code, **kwargs)


def get_local_hour(icao_code: str, **kwargs) -> float:
    return TimeOracle.get_local_hour(icao_code, **kwargs)


def temporal_gate(icao_code: str, **kwargs) -> Dict[str, object]:
    return TimeOracle.temporal_gate(icao_code, **kwargs)


def is_trading_window_open(icao_code: str, **kwargs) -> bool:
    return bool(temporal_gate(icao_code, **kwargs).get("passed"))
