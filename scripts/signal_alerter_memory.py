"""Memory-state helpers for signal_alerter.

These helpers normalize persisted alerter memory and check memory age. They do
not send alerts, write state, or touch Telegram/runtime permissions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional


MEMORY_DICT_FIELDS = (
    "previous_states",
    "last_alerts",
    "previous_observations",
    "last_breakout_alerts",
    "last_false_cap_alerts",
    "last_buy_dip_alerts",
    "last_thermal_watch_alerts",
    "last_exact_bucket_watch_alerts",
    "last_city_alerts",
    "last_alerted_temps",
    "last_temp_step_alerts",
)


def normalize_memory_payload(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"updated_at": None, **{field: {} for field in MEMORY_DICT_FIELDS}}
    normalized = {"updated_at": payload.get("updated_at")}
    for field in MEMORY_DICT_FIELDS:
        value = payload.get(field)
        normalized[field] = value if isinstance(value, dict) else {}
    return normalized


def load_signal_memory(path: Path, read_json: Callable[[Path], Any]) -> Dict[str, Any]:
    return normalize_memory_payload(read_json(path))


def memory_is_stale(
    memory: Mapping[str, Any],
    *,
    max_age_sec: int,
    parse_iso_datetime: Callable[[Any], Optional[datetime]],
    now_utc: datetime | None = None,
) -> bool:
    updated_at = parse_iso_datetime(memory.get("updated_at"))
    if updated_at is None:
        return False
    now = now_utc or datetime.now(timezone.utc)
    age_sec = (now - updated_at).total_seconds()
    return age_sec > max_age_sec
