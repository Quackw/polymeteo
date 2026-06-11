"""Primitive value and bucket-visibility helpers for gap repair board.

These helpers only normalize values and inspect existing brain/ladder rows.
They do not assign repair priority, change gap classification, or touch
TG/live/order state.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def runner_gap(row: Mapping[str, Any]) -> float | None:
    best = safe_float(row.get("best_probability"))
    runners = row.get("runner_up_buckets")
    if best is None or not isinstance(runners, list) or not runners:
        return None
    runner = safe_float((runners[0] if isinstance(runners[0], Mapping) else {}).get("probability"))
    return None if runner is None else round(best - runner, 6)


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def visible_buckets(row: Mapping[str, Any]) -> set[int]:
    out: set[int] = set()
    primary = bucket_int(row.get("primary_bucket"))
    if primary is not None:
        out.add(primary)
    runners = row.get("runner_up_buckets")
    if isinstance(runners, list):
        for runner in runners:
            if not isinstance(runner, Mapping):
                continue
            bucket = bucket_int(runner.get("bucket"))
            if bucket is not None:
                out.add(bucket)
    return out


def market_gap_visible_in_brain(brain: Mapping[str, Any], ladder: Mapping[str, Any]) -> bool:
    gap_buckets = {bucket for item in listify(ladder.get("market_gap_buckets")) if (bucket := bucket_int(item)) is not None}
    if not gap_buckets:
        return False
    return gap_buckets.issubset(visible_buckets(brain))
