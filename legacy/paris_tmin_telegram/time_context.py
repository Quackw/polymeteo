from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Tuple
from zoneinfo import ZoneInfo


FORECAST_CUTOFF_UTC = time(20, 45)
DAWN_CUTOFF_UTC = time(6, 20)
CLOSEOUT_CUTOFF_UTC = time(12, 0)
PARIS_TZ = ZoneInfo("Europe/Paris")
OPERATOR_TZ = ZoneInfo("Europe/Kyiv")


def determine_paris_tmin_card_context(now_utc: datetime) -> Tuple[str, str]:
    now = _as_utc(now_utc)
    current_time = now.time().replace(tzinfo=None)
    if current_time < DAWN_CUTOFF_UTC:
        return "in_progress", now.date().isoformat()
    if current_time < CLOSEOUT_CUTOFF_UTC:
        return "closeout", now.date().isoformat()
    if current_time < FORECAST_CUTOFF_UTC:
        return "forecast", (now.date() + timedelta(days=1)).isoformat()
    return "in_progress", (now.date() + timedelta(days=1)).isoformat()


def _night_window_utc(target_date: str) -> Tuple[datetime, datetime]:
    try:
        end_date = date.fromisoformat(target_date)
    except ValueError:
        end_date = datetime.now(timezone.utc).date()
    start = datetime.combine(end_date - timedelta(days=1), time(22, 0), tzinfo=timezone.utc)
    end = datetime.combine(end_date, time(6, 0), tzinfo=timezone.utc)
    return start, end


def _night_label(target_date: str, card_context: str) -> str:
    try:
        end_date = date.fromisoformat(target_date)
    except ValueError:
        return target_date
    start_date = end_date - timedelta(days=1)
    month = _ru_month_genitive(end_date.month)
    if start_date.month == end_date.month:
        core = f"Ночь {start_date.day}→{end_date.day} {month}"
    else:
        core = f"Ночь {start_date.day} {_ru_month_genitive(start_date.month)}→{end_date.day} {month}"
    return core


def _ru_month_genitive(month: int) -> str:
    months = {
        1: "января",
        2: "февраля",
        3: "марта",
        4: "апреля",
        5: "мая",
        6: "июня",
        7: "июля",
        8: "августа",
        9: "сентября",
        10: "октября",
        11: "ноября",
        12: "декабря",
    }
    return months.get(month, "")


def _fmt_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

