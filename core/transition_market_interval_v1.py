"""Fail-closed identities for Transition V2 market-interval steps.

The Celsius markets currently use one-degree exact buckets.  Fahrenheit
markets can use two-degree ranges (for example 82-83 F).  A transition is
therefore adjacent when the target market interval shares a boundary with the
current interval, not merely when the first number in its label is X + 1.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "transition_market_interval_identity_v1"
BOUNDARY_TOLERANCE_C = 1e-3


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _interval(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    value = row.get("bucket_interval_c")
    if not isinstance(value, Mapping):
        return None, None
    return _number(value.get("low")), _number(value.get("high"))


def _inside(value_c: float, row: Mapping[str, Any]) -> bool:
    low, high = _interval(row)
    return (low is None or value_c >= low) and (high is None or value_c < high)


def value_in_bucket_interval(
    value_c: Any, bucket: Mapping[str, Any] | None,
) -> bool:
    value = _number(value_c)
    return bool(value is not None and isinstance(bucket, Mapping) and _inside(value, bucket))


def _bucket_identity(row: Mapping[str, Any]) -> dict[str, Any]:
    low, high = _interval(row)
    return {
        "bucket_label": str(row.get("bucket_label") or ""),
        "bucket_market_unit": _number(
            row.get("bucket_market_unit", row.get("bucket_c"))
        ),
        "bucket_interval_c": {"low": low, "high": high},
        "token_id": str(row.get("token_id") or ""),
        "condition_id": str(row.get("condition_id") or ""),
        "market_slug": str(row.get("market_slug") or ""),
        "side": str(row.get("side") or "").upper(),
    }


def adjacent_market_interval_transition(
    rows: Sequence[Mapping[str, Any]],
    *,
    previous_max_c: float,
    new_max_c: float,
) -> tuple[dict[str, Any] | None, str]:
    """Return the newly reached interval and its exact contiguous successor.

    Rows must already belong to one immutable station/event roster.  Only YES
    rows participate.  If the observed maximum remains inside the same market
    interval there is no new Transition request.
    """

    yes_rows = [
        row for row in rows
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == "YES"
        and str(row.get("token_id") or "")
    ]
    previous = [row for row in yes_rows if _inside(previous_max_c, row)]
    current = [row for row in yes_rows if _inside(new_max_c, row)]
    if len(previous) != 1 or len(current) != 1:
        return None, "market_interval_current_or_previous_missing_or_duplicate"
    previous_identity = _bucket_identity(previous[0])
    current_identity = _bucket_identity(current[0])
    if previous_identity["token_id"] == current_identity["token_id"]:
        return None, "market_interval_did_not_advance"
    _, current_high = _interval(current[0])
    if current_high is None:
        return None, "market_interval_has_no_higher_target"
    successors = []
    for row in yes_rows:
        low, _ = _interval(row)
        if low is not None and abs(low - current_high) <= BOUNDARY_TOLERANCE_C:
            successors.append(row)
    if len(successors) != 1:
        return None, "market_interval_next_missing_or_duplicate"
    target_identity = _bucket_identity(successors[0])
    return {
        "schema_version": SCHEMA_VERSION,
        "previous_bucket": previous_identity,
        "reached_bucket": current_identity,
        "target_bucket": target_identity,
    }, "market_interval_transition_proven"


def transition_event_identity(
    *,
    station: str,
    local_date: str,
    source_event_id: str,
    reached_bucket: Mapping[str, Any],
    target_bucket: Mapping[str, Any],
) -> tuple[dict[str, Any], str]:
    identity = {
        "station": str(station).upper(),
        "local_date": str(local_date),
        "source_event_id": str(source_event_id),
        "reached_bucket": dict(reached_bucket),
        "target_bucket": dict(target_bucket),
    }
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return identity, digest


def bucket_identity_matches(
    expected: Mapping[str, Any] | None,
    actual: Mapping[str, Any] | None,
) -> bool:
    if not isinstance(expected, Mapping) or not isinstance(actual, Mapping):
        return False
    expected_interval = expected.get("bucket_interval_c")
    actual_interval = actual.get("bucket_interval_c", actual.get("bucket_bounds"))
    if not isinstance(expected_interval, Mapping) or not isinstance(actual_interval, Mapping):
        return False
    for key in ("low", "high"):
        left = _number(expected_interval.get(key))
        right = _number(actual_interval.get(key))
        if left is None or right is None:
            if left is not None or right is not None:
                return False
        elif abs(left - right) > BOUNDARY_TOLERANCE_C:
            return False
    expected_market_unit = _number(expected.get("bucket_market_unit"))
    actual_market_unit = _number(
        actual.get("bucket_market_unit", actual.get("bucket_native_value"))
    )
    return bool(
        str(expected.get("token_id") or "")
        and str(expected.get("token_id") or "") == str(actual.get("token_id") or "")
        and str(expected.get("bucket_label") or "")
        == str(actual.get("bucket_label") or "")
        and expected_market_unit is not None
        and actual_market_unit is not None
        and abs(expected_market_unit - actual_market_unit) <= 1e-9
    )
