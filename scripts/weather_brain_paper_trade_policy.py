"""Policy predicates for weather-brain paper simulation.

The functions here only classify existing alignment rows for source/gate
context. They do not assign paper permissions, score outcomes, or touch
TG/live/risk behavior.
"""

from __future__ import annotations

from typing import Any, Mapping


def has_source_block(row: Mapping[str, Any]) -> bool:
    text = "|".join(
        str(item)
        for item in (
            [
                row.get("weather_brain_gate"),
                row.get("strategy"),
                row.get("alignment_reason"),
                row.get("strategy_decision"),
            ]
            + list(row.get("strategy_blockers") or [])
        )
        if item
    ).lower()
    return any(
        token in text
        for token in (
            "source_conflict",
            "source_block",
            "source_repair_required",
            "blocked_by_source",
            "blocked_by_weather_brain_repair",
        )
    )


def current_decision_clears_source_repair(
    row: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None,
) -> bool:
    if not isinstance(current_decision, Mapping) or not current_decision:
        return False
    current_brain = str(current_decision.get("brain_verdict") or "")
    current_source = str(current_decision.get("source_trust") or "")
    current_gate_repaired = (
        current_brain != "brain_blocked_source"
        and current_source != "source_repair_required"
    )
    return has_source_block(row) and current_gate_repaired


def has_active_p0_p1(row: Mapping[str, Any]) -> bool:
    return str(row.get("gap_priority") or "").upper() in {"P0", "P1"}


def is_pre_peak_upper_no(row: Mapping[str, Any]) -> bool:
    return str(row.get("strategy") or "") == "pre_peak_stall_upper_NO" and str(row.get("side") or "").upper() == "NO"
