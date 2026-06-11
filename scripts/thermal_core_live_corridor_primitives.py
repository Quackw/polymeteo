"""Primitive value helpers for ``thermal_core_live_corridor``.

These helpers normalize values and prices only. They do not classify corridor
rows, change gates, write files, or touch live/order state.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def lower(value: Any) -> str:
    return str(value or "").strip().lower()


def has_token_for_side(row: Mapping[str, Any], side: str) -> bool:
    if side == "NO":
        return bool(row.get("no_token_id"))
    if side == "YES":
        return bool(row.get("yes_token_id"))
    return False


def side_price(row: Mapping[str, Any], side: str) -> Optional[float]:
    if side == "NO":
        return safe_float(row.get("fresh_no_price"), safe_float(row.get("fresh_price"), safe_float(row.get("price"))))
    if side == "YES":
        return safe_float(row.get("fresh_yes_price"), safe_float(row.get("fresh_price"), safe_float(row.get("price"))))
    return safe_float(row.get("fresh_price"), safe_float(row.get("price")))


def same_bucket(left: Any, right: Any) -> bool:
    left_value = safe_float(left)
    right_value = safe_float(right)
    if left_value is None or right_value is None:
        return False
    return round(left_value) == round(right_value)


def parse_local_hour(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour_text, minute_text = text.split(":", 1)
        return int(hour_text) + int(minute_text[:2]) / 60.0
    except (TypeError, ValueError):
        return None
