"""Calendar helpers for Paris dual-readiness report builders."""

from __future__ import annotations

from datetime import datetime

from legacy.paris_dual_readiness.paths import DAY_END_HOUR_UTC, DAY_START_HOUR_UTC


def season_for_month(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def in_day_window(timestamp_utc: datetime) -> bool:
    if timestamp_utc.hour < DAY_START_HOUR_UTC or timestamp_utc.hour > DAY_END_HOUR_UTC:
        return False
    return True
