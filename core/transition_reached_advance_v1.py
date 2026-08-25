"""Auditable native-unit semantics for one reached maximum advance.

The contract describes what the observation proved. It never expands a
multi-degree observation into synthetic intermediate reached events and it
never grants economic authority.
"""

from __future__ import annotations

import math
from typing import Any


SCHEMA_VERSION = "transition_reached_advance_v1"
MULTI_DEGREE_REASON = "REACHED_MULTI_DEGREE_ADVANCE"
SINGLE_DEGREE_REASON = "REACHED_SINGLE_DEGREE_ADVANCE"
_EPSILON = 1e-9


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_reached_advance(
    *,
    station: Any,
    local_date: Any,
    previous_reached: Any,
    new_reached: Any,
    native_unit: Any,
    observation_time_utc: Any,
    source: Any,
    generation: Any = None,
) -> dict[str, Any] | None:
    """Return a fail-closed diagnostic for one proven positive advance."""

    previous = _finite(previous_reached)
    new = _finite(new_reached)
    unit = str(native_unit or "").upper()
    if previous is None or new is None or new <= previous or unit not in {"C", "F"}:
        return None
    delta = new - previous
    integral = (
        abs(previous - round(previous)) <= _EPSILON
        and abs(new - round(new)) <= _EPSILON
        and abs(delta - round(delta)) <= _EPSILON
    )
    is_multi = bool(integral and round(delta) >= 2)
    intermediate_levels = (
        [float(value) for value in range(round(previous) + 1, round(new))]
        if is_multi else []
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "reason_code": MULTI_DEGREE_REASON if is_multi else SINGLE_DEGREE_REASON,
        "station": str(station or "").upper(),
        "local_date": str(local_date or ""),
        "previous_reached": previous,
        "new_reached": new,
        "delta": round(delta, 6),
        "native_unit": unit,
        "observation_time_utc": observation_time_utc,
        "source": source,
        "generation": generation,
        "intermediate_levels": intermediate_levels,
        "intermediate_events_created": False,
        "exact_next_target": new + 1.0,
        "decision_influence": False,
    }
