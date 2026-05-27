"""Normalization helpers for shadow strategy/report rows.

These helpers are intentionally read-side only. They do not change live trading
decisions; they let report/replay scripts understand old and new row schemas.
"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Optional, Tuple


TIMESTAMP_KEYS: Tuple[str, ...] = (
    "timestamp_utc",
    "generated_at_utc",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "timestamp",
    "ts",
)

LOCAL_DATE_KEYS: Tuple[str, ...] = (
    "local_date",
    "target_local_date",
    "date_local",
    "trade_date",
)

BUCKET_KEYS: Tuple[str, ...] = (
    "bucket_c",
    "market_strike",
    "strike",
    "target_bucket",
    "bot_target",
    "contract_bucket_c",
)


def first_text(row: Mapping[str, Any], keys: Tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def normalize_timestamp_utc(row: Mapping[str, Any]) -> str:
    return first_text(row, TIMESTAMP_KEYS)


def normalize_local_date(row: Mapping[str, Any]) -> str:
    return first_text(row, LOCAL_DATE_KEYS)


def normalize_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("city_id") or row.get("station") or "").strip().upper()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def _number_from_text(value: Any) -> Optional[float]:
    text = str(value or "")
    match = re.search(r"(-?\d+(?:\.\d+)?)", text)
    if not match:
        return None
    return safe_float(match.group(1))


def normalize_bucket_c(row: Mapping[str, Any]) -> Optional[int]:
    for key in BUCKET_KEYS:
        if row.get(key) not in (None, ""):
            parsed = round_half_up(row.get(key))
            if parsed is not None:
                return parsed
    for key in ("market_label", "contract_label", "label", "title"):
        parsed = _number_from_text(row.get(key))
        if parsed is not None:
            return round_half_up(parsed)
    return None


def normalized_contract_key(row: Mapping[str, Any], *, include_action: bool = False) -> Tuple[str, ...]:
    bucket = normalize_bucket_c(row)
    base = (
        normalize_icao(row),
        normalize_local_date(row),
        str(bucket if bucket is not None else first_text(row, ("market_label", "contract_label", "label"))),
    )
    if include_action:
        return (*base, str(row.get("action") or row.get("battle_side") or row.get("side") or ""))
    return base
