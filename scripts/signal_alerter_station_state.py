"""Station-state helpers for signal_alerter.

These helpers read station payload structure and derive local state/phase/peak
values. They do not send alerts, write state, or touch runtime permissions.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional


def state_for_station(station_payload: Mapping[str, Any]) -> str:
    day_info = station_payload.get("last_day_state_info")
    if isinstance(day_info, Mapping):
        state = str(day_info.get("state") or "").strip().upper()
        if state:
            return state
    return str(station_payload.get("temperature_phase") or "UNKNOWN").strip().upper() or "UNKNOWN"


def day_info(station_payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = station_payload.get("last_day_state_info")
    return value if isinstance(value, Mapping) else {}


def expected_peak(
    station_payload: Mapping[str, Any],
    *,
    safe_float: Callable[[Any], Optional[float]],
) -> Optional[float]:
    info = day_info(station_payload)
    day_max = safe_float(station_payload.get("day_max"))
    remaining_gain = safe_float(info.get("remaining_gain"))
    if day_max is not None and remaining_gain is not None:
        return day_max + remaining_gain

    for key in ("forecast_max", "predicted_max", "consensus_max", "model_consensus_max"):
        value = safe_float(station_payload.get(key))
        if value is not None:
            return value
    return None


def remaining_gain(
    station_payload: Mapping[str, Any],
    *,
    safe_float: Callable[[Any], Optional[float]],
) -> Optional[float]:
    return safe_float(day_info(station_payload).get("remaining_gain"))


def expected_peak_ceiling(
    station_payload: Mapping[str, Any],
    *,
    nested_values: Callable[[Mapping[str, Any]], list[Mapping[str, Any]]],
    safe_float: Callable[[Any], Optional[float]],
) -> Optional[float]:
    candidates = []
    info = day_info(station_payload)
    day_max = safe_float(station_payload.get("day_max"))
    gain = safe_float(info.get("remaining_gain"))
    if day_max is not None and gain is not None:
        candidates.append(day_max + gain)

    for source in nested_values(station_payload):
        for key in (
            "forecast_max",
            "predicted_max",
            "consensus_max",
            "model_consensus_max",
            "model_max_avg",
            "parallel_consensus_max_c",
            "range_ceiling_c",
            "model_range_high_c",
        ):
            value = safe_float(source.get(key))
            if value is not None:
                candidates.append(value)
        consensus_summary = source.get("consensus_summary")
        if isinstance(consensus_summary, Mapping):
            value = safe_float(consensus_summary.get("consensus_max"))
            if value is not None:
                candidates.append(value)

    return max(candidates) if candidates else None


def time_of_day_phase(station_payload: Mapping[str, Any]) -> str:
    info = day_info(station_payload)
    time_info = station_payload.get("last_time_of_day_info")
    if not isinstance(time_info, Mapping):
        time_info = {}
    phase = (
        info.get("time_of_day_phase")
        or station_payload.get("time_of_day_phase")
        or time_info.get("phase")
    )
    return str(phase or "").strip().lower()


def suppress_morning_momentum_loss(
    station_payload: Mapping[str, Any],
    *,
    suppressed_phases: set[str],
) -> bool:
    return time_of_day_phase(station_payload) in suppressed_phases
