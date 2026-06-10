"""Small status helpers for weather brain pre-flip alert board.

Pure classification helpers only. They do not read files, write outputs,
publish Telegram messages, or touch live/risk/order state.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from scripts.weather_brain_pre_flip_io import safe_float


LOW_CORE_BRIDGE_PREFIXES = (
    "aligned_upper_no_low_core_bridge:",
    "directional_upper_no_low_core_bridge:",
)
SOFT_UPPER_NO_PREFIX = "upper_no_soft_gate:"
BUCKET_HOLD_WAITING_STATUS = "bucket_hold_waiting_near_peak"
ENTRY_WINDOW_PHASES = {"morning_build", "late_morning", "afternoon_build", "pre_peak"}
ENTRY_WINDOW_PATHS = {"building", "accelerating"}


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


def entry_timing_state(
    *,
    status: str,
    heat: Mapping[str, Any],
    brain: Mapping[str, Any],
) -> str:
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))

    if status == BUCKET_HOLD_WAITING_STATUS:
        return "waiting_near_peak_confirmation"

    if status not in {"pre_flip_watch", "pre_flip_strong"} and not status.startswith("bucket_hold"):
        if heating_path in {"peak_locked", "stalling"}:
            if phase in {"late_night", "overnight", "morning_build", "pre_peak"}:
                return "too_early_preheat"
            return "late_hold"
        return "watch_only"

    if status.startswith("bucket_hold"):
        if phase in {"late_night", "overnight"}:
            return "too_early_preheat"
        if phase in {"past_peak", "closeout"}:
            return "late_hold"
        if heating_path not in ENTRY_WINDOW_PATHS:
            return "late_hold"
        if hours_to_peak is not None:
            if hours_to_peak > 1.5:
                return "too_early_preheat"
            if hours_to_peak < 0.5:
                return "late_hold"
        if phase in ENTRY_WINDOW_PHASES:
            return "entry_window"
        return "watch_only"

    if heating_path not in ENTRY_WINDOW_PATHS:
        return "timing_not_active"

    if phase in {"late_night", "overnight"}:
        return "too_early_preheat"
    if phase in {"past_peak", "closeout"}:
        return "too_late_context"

    if hours_to_peak is not None:
        if hours_to_peak > 6.0:
            return "too_early_preheat"
        if hours_to_peak < 1.5:
            return "too_late_entry"
        if hours_to_peak <= 4.5 and phase in ENTRY_WINDOW_PHASES:
            return "entry_window"

    if phase in ENTRY_WINDOW_PHASES:
        return "entry_window"
    return "watch_only"
