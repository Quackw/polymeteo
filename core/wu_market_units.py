"""Unit-safe helpers for Weather Underground settlement evidence.

Weather Underground can return the same daily summary in metric or imperial
units.  Fahrenheit Polymarket contracts must retain the imperial value that
the resolution page displays; converting a whole-degree Celsius summary back
to Fahrenheit destroys the source precision at bucket boundaries.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def wu_market_unit(
    station: str,
    config: Mapping[str, Any] | None = None,
    explicit: Any = None,
) -> str:
    requested = str(explicit or "").upper()
    if requested in {"C", "F"}:
        return requested
    configured = str((config or {}).get("market_temperature_unit") or "").upper()
    if configured in {"C", "F"}:
        return configured
    # Current Polymarket airport contracts in the United States are quoted
    # and resolved in Fahrenheit.  CYYZ and the other non-US WU stations use C.
    return "F" if str(station or "").upper().startswith("K") else "C"


def api_units_for_market_unit(unit: Any) -> str:
    return "e" if str(unit or "C").upper() == "F" else "m"


def native_to_c(value: Any, unit: Any) -> float | None:
    parsed = number(value)
    if parsed is None:
        return None
    if str(unit or "C").upper() == "F":
        return round((parsed - 32.0) * 5.0 / 9.0, 6)
    return parsed


def normalize_history_entry(
    entry: Mapping[str, Any], *, market_unit: Any
) -> dict[str, Any]:
    """Preserve WU's native whole-degree maximum and add a Celsius value."""

    unit = "F" if str(market_unit or "C").upper() == "F" else "C"
    maximum_native = number(entry.get("source_summary_max_c"))
    minimum_native = number(entry.get("source_summary_min_c"))
    normalized = dict(entry)
    normalized.update(
        {
            "source_query_units": api_units_for_market_unit(unit),
            "source_summary_unit": unit,
            "source_summary_max_native": maximum_native,
            "source_summary_min_native": minimum_native,
            "source_summary_max_market_unit": maximum_native,
            "source_summary_min_market_unit": minimum_native,
            "source_summary_max_c": native_to_c(maximum_native, unit),
            "source_summary_min_c": native_to_c(minimum_native, unit),
            "source_summary_bucket_market_unit": (
                int(math.floor(maximum_native + 0.5))
                if maximum_native is not None
                else None
            ),
            "native_market_unit_preserved": True,
        }
    )
    # This legacy field is explicitly a Celsius bucket.  It remains available
    # for old readers, while new consumers use the market-unit field above.
    maximum_c = normalized["source_summary_max_c"]
    normalized["source_summary_bucket"] = (
        int(math.floor(maximum_c + 0.5)) if maximum_c is not None else None
    )
    return normalized
