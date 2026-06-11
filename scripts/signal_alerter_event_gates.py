"""Event-gate predicates for signal_alerter.

These helpers evaluate cooldown and weather-blocking predicates. They do not
send alerts, write state, fetch network data, or change Telegram/runtime
permissions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional, Sequence


def city_alert_cooldown_open(
    icao: str,
    last_city_alerts: Mapping[str, Any],
    *,
    parse_iso_datetime: Callable[[Any], Optional[datetime]],
    now: Optional[datetime] = None,
    cooldown_min: int,
) -> bool:
    timestamp = parse_iso_datetime(last_city_alerts.get(str(icao or "").strip().upper()))
    if timestamp is None:
        return True
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (now_utc - timestamp).total_seconds() >= float(cooldown_min) * 60.0


def local_day_key(
    icao: str,
    *,
    local_time_for_icao: Callable[[str], datetime],
    fallback_now: Optional[datetime] = None,
) -> str:
    try:
        return local_time_for_icao(icao).date().isoformat()
    except Exception:
        return (fallback_now or datetime.now(timezone.utc)).date().isoformat()


def _metar_raw(station_payload: Mapping[str, Any]) -> str:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    return str((metar or {}).get("raw") or station_payload.get("last_good_metar_raw") or "").upper()


def _phenomena_text(station_payload: Mapping[str, Any]) -> str:
    return " ".join(str(item).upper() for item in (station_payload.get("phenomena") or []))


def has_blocking_weather(
    station_payload: Mapping[str, Any],
    observation: Mapping[str, Any],
    *,
    blocking_clouds: set[str],
    blocking_weather: Sequence[str],
) -> bool:
    raw = _metar_raw(station_payload)
    phenomena = _phenomena_text(station_payload)
    cloud_category = str(observation.get("cloud_category") or "").strip().upper()
    if cloud_category in blocking_clouds:
        return True
    return any(token in raw or token in phenomena for token in blocking_weather)


def has_padded_blocking_weather(
    station_payload: Mapping[str, Any],
    *,
    blocking_weather: Sequence[str],
) -> bool:
    raw = f" {_metar_raw(station_payload)} "
    phenomena = f" {_phenomena_text(station_payload)} "
    return any(token in raw or token in phenomena for token in blocking_weather)


def has_thermal_watch_blocking_weather(
    station_payload: Mapping[str, Any],
    observation: Mapping[str, Any],
    *,
    blocking_clouds: set[str],
    blocking_weather: Sequence[str],
) -> bool:
    cloud_category = str(observation.get("cloud_category") or "").strip().upper()
    if cloud_category in blocking_clouds:
        return True
    return has_padded_blocking_weather(station_payload, blocking_weather=blocking_weather)
