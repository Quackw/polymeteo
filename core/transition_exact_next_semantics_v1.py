"""Fail-closed semantic identity for one-degree Transition V2 targets."""

from __future__ import annotations

import math
import re
from typing import Any, Mapping

from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    bucket_identity_matches,
)


_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
_EPSILON = 1e-9


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _label_first_number(label: Any) -> float | None:
    if not isinstance(label, str):
        return None
    normalized = label.replace("−", "-").replace("–", "-")
    match = _NUMBER.search(normalized)
    return _finite(match.group(0)) if match else None


def exact_next_is_adjacent(
    reached_value: Any, exact_next: Mapping[str, Any] | None,
) -> bool:
    """Return true only when the market bucket is the next native degree.

    Bounds are authoritative when present. The expected next native value
    must be inside the bucket while the already reached value must be outside
    it. This accepts an adjacent upper-tail bucket but rejects an already-won
    lower tail. Older exact-degree fixtures without bounds fall back to the
    first numeric value in the immutable bucket label.
    """

    reached = _finite(reached_value)
    if reached is None or not isinstance(exact_next, Mapping):
        return False
    expected = reached + 1.0
    # Atomic passports keep the market's native degree separately from
    # Celsius-normalized interval bounds. Prefer it so F markets are never
    # compared against C bounds.
    native_value = _finite(exact_next.get("bucket_native_value"))
    if native_value is not None:
        label_value = _label_first_number(exact_next.get("bucket_label"))
        if label_value is not None and abs(label_value - native_value) > _EPSILON:
            return False
        return abs(native_value - expected) <= _EPSILON
    bounds = exact_next.get("bucket_bounds")
    if isinstance(bounds, Mapping):
        low = _finite(bounds.get("low"))
        high = _finite(bounds.get("high"))
        if low is not None or high is not None:
            expected_inside = (
                (low is None or expected >= low - _EPSILON)
                and (high is None or expected <= high + _EPSILON)
            )
            reached_inside = (
                (low is None or reached >= low - _EPSILON)
                and (high is None or reached <= high + _EPSILON)
            )
            return expected_inside and not reached_inside
    label_value = _label_first_number(exact_next.get("bucket_label"))
    return label_value is not None and abs(label_value - expected) <= _EPSILON


def exact_next_matches_request(
    request: Mapping[str, Any], exact_next: Mapping[str, Any] | None,
) -> bool:
    """Validate exact-next using the request's explicit transition semantics."""

    if (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    ):
        return bucket_identity_matches(request.get("target_bucket"), exact_next)
    return exact_next_is_adjacent(request.get("new_max_native"), exact_next)
