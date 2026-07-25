#!/usr/bin/env python3
"""Fail-closed local-day gate for weather-market settlement."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from wu_registry import WU_META


EXTRA_STATION_TIMEZONES = {
    "HKO": "Asia/Hong_Kong",
    "LTFM": "Europe/Istanbul",
    "UUWW": "Europe/Moscow",
}


def station_timezone(station: str) -> str | None:
    station = str(station or "").upper()
    meta = WU_META.get(station, {})
    return str(meta.get("timezone") or EXTRA_STATION_TIMEZONES.get(station) or "") or None


def settlement_time_gate(
    station: str,
    market_date: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Allow settlement only after the market's complete local calendar day."""
    station = str(station or "").upper()
    timezone_name = station_timezone(station)
    if not timezone_name:
        return {
            "allowed": False,
            "reason": "station_timezone_missing",
            "station": station,
            "market_date": str(market_date or ""),
            "timezone": None,
            "local_now": None,
        }
    try:
        target_date = date.fromisoformat(str(market_date))
        zone = ZoneInfo(timezone_name)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return {
            "allowed": False,
            "reason": "invalid_market_date_or_timezone",
            "station": station,
            "market_date": str(market_date or ""),
            "timezone": timezone_name,
            "local_now": None,
        }

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local_now = current.astimezone(zone)
    allowed = local_now.date() > target_date
    return {
        "allowed": allowed,
        "reason": "local_day_complete" if allowed else "local_day_not_complete",
        "station": station,
        "market_date": target_date.isoformat(),
        "timezone": timezone_name,
        "local_now": local_now.replace(microsecond=0).isoformat(),
    }
