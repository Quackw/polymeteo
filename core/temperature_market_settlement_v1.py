"""Contract-aware temperature bucket settlement semantics.

The helper deliberately accepts an explicit market type.  Callers must not
infer threshold semantics from an exact temperature target.
"""
from __future__ import annotations

import math
from typing import Final


EXACT: Final = "EXACT"
OR_ABOVE: Final = "OR_ABOVE"
OR_BELOW: Final = "OR_BELOW"
RANGE: Final = "RANGE"
SUPPORTED_MARKET_TYPES: Final = frozenset({EXACT, OR_ABOVE, OR_BELOW, RANGE})
_EPSILON: Final = 1e-9


def _finite(value: float | int | None, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field}_INVALID")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_INVALID") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field}_INVALID")
    return parsed


def temperature_bucket_wins(
    official_result: float | int,
    *,
    market_type: str,
    exact_value: float | int | None = None,
    lower_bound: float | int | None = None,
    upper_bound: float | int | None = None,
) -> bool:
    """Return whether ``official_result`` wins the explicitly typed bucket.

    Bounds are inclusive, matching labels such as ``X or above``, ``X or
    below`` and ``X-Y``.  Exact markets only win on equality.  Invalid or
    incomplete contracts fail closed with ``ValueError``.
    """

    result = _finite(official_result, "OFFICIAL_RESULT")
    kind = str(market_type or "").upper()
    if kind not in SUPPORTED_MARKET_TYPES:
        raise ValueError("TEMPERATURE_MARKET_TYPE_INVALID")
    if kind == EXACT:
        exact = _finite(exact_value, "EXACT_VALUE")
        return abs(result - exact) <= _EPSILON
    if kind == OR_ABOVE:
        lower = _finite(lower_bound, "LOWER_BOUND")
        return result >= lower - _EPSILON
    if kind == OR_BELOW:
        upper = _finite(upper_bound, "UPPER_BOUND")
        return result <= upper + _EPSILON
    lower = _finite(lower_bound, "LOWER_BOUND")
    upper = _finite(upper_bound, "UPPER_BOUND")
    if lower > upper + _EPSILON:
        raise ValueError("TEMPERATURE_RANGE_INVALID")
    return lower - _EPSILON <= result <= upper + _EPSILON
