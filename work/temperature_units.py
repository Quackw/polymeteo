"""Temperature unit helpers for settlement and market-facing data."""
from __future__ import annotations

from typing import Any


US_FAHRENHEIT_STATIONS = {
    "KATL", "KAUS", "KBKF", "KDAL", "KHOU", "KORD",
    "KLAX", "KLGA", "KMIA", "KSEA", "KSFO",
}


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def market_unit_for_station(station: Any, explicit_unit: Any = None) -> str:
    unit = str(explicit_unit or "").upper()
    if unit in {"C", "F"}:
        return unit
    return "F" if str(station or "").upper() in US_FAHRENHEIT_STATIONS else "C"


def to_celsius(value: Any, source_unit: Any) -> float | None:
    parsed = number(value)
    if parsed is None:
        return None
    unit = str(source_unit or "").upper()
    if unit == "F":
        return round((parsed - 32.0) * 5.0 / 9.0, 6)
    if unit == "C":
        return parsed
    return None


def to_market_unit(value_c: Any, market_unit: Any) -> float | None:
    parsed = number(value_c)
    if parsed is None:
        return None
    return round(parsed * 9.0 / 5.0 + 32.0, 6) if str(market_unit).upper() == "F" else parsed


def canonical_temperature(
    value: Any,
    *,
    station: Any,
    source_unit: Any = None,
    market_unit: Any = None,
) -> dict[str, Any]:
    """Return a typed native value plus a canonical Celsius projection."""
    native_unit = str(source_unit or market_unit_for_station(station, market_unit)).upper()
    native_value = number(value)
    value_c = to_celsius(native_value, native_unit)
    return {
        "native_value": native_value,
        "native_unit": native_unit,
        "value_c": value_c,
        "market_unit": market_unit_for_station(station, market_unit),
    }


def dimensional_integrity_reason(
    *,
    station: Any,
    market_unit: Any,
    current_c: Any,
    observed_c: Any,
    current_market: Any = None,
    observed_market: Any = None,
) -> str:
    """Describe a unit mismatch; an empty string means the dimensions agree."""
    unit = market_unit_for_station(station, market_unit)
    current = number(current_c)
    observed = number(observed_c)
    if current is not None and not -90 <= current <= 60:
        return "current_temp_c_outside_physical_celsius_range"
    if observed is not None and not -90 <= observed <= 60:
        return "observed_max_c_outside_physical_celsius_range"
    if unit != "F":
        return ""
    for name, value_c, value_f in (
        ("current", current, number(current_market)),
        ("observed_max", observed, number(observed_market)),
    ):
        if value_c is None or value_f is None:
            return f"{name}_native_fahrenheit_missing"
        expected = to_market_unit(value_c, "F")
        if expected is None or abs(expected - value_f) > 0.03:
            return f"{name}_fahrenheit_projection_mismatch"
    return ""
