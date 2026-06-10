"""Small status helpers for weather brain pre-flip alert board.

Pure classification helpers only. They do not read files, write outputs,
publish Telegram messages, or touch live/risk/order state.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence


LOW_CORE_BRIDGE_PREFIXES = (
    "aligned_upper_no_low_core_bridge:",
    "directional_upper_no_low_core_bridge:",
)
SOFT_UPPER_NO_PREFIX = "upper_no_soft_gate:"


def has_low_core_bridge(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(LOW_CORE_BRIDGE_PREFIXES)
        for reason in reasons
    )


def has_soft_upper_no_gate(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(SOFT_UPPER_NO_PREFIX)
        for reason in reasons
    )


def status_for(score: int, blockers: Sequence[str], candidate: Mapping[str, Any] | None) -> str:
    hard_blockers = [
        item
        for item in blockers
        if item.startswith("active_brain_repair")
        or item
        in {
            "no_next_threshold_runner",
            "precip_brake",
            "humid_weather_brake",
            "city_profile_upper_chase_brake",
        }
        or item.startswith("heating_path_not_active")
        or item.startswith("weather_not_supportive:late_weather_context_only")
        or item == "brain_context:brain_late_context"
        or item == "brain_context:brain_pre_peak_runner_watch"
    ]
    if hard_blockers or candidate is None:
        return "observe_only"
    if score >= 78:
        return "pre_flip_strong"
    if score >= 62:
        return "pre_flip_watch"
    if score >= 45:
        return "weather_watch"
    return "observe_only"


def cancel_conditions(blockers: Sequence[str], brake: str) -> list[str]:
    out = ["temperature stalls for 30m", "runner bucket stops being next_threshold"]
    if brake != "no_hard_weather_brake":
        out.append(f"weather brake persists: {brake}")
    if any("distance_to_next" in item for item in blockers):
        out.append("distance to next bucket stays wide")
    if any("warm_rate" in item for item in blockers):
        out.append("warm rate stays below required threshold")
    return out[:5]
