"""Keep entry-time weather proof separate from later confirmation.

The fast observer is allowed to discover a useful provisional fact.  A later
history row may confirm that fact, but it must never rewrite what was known at
entry.  This module is deliberately small so server observers and paper
executors can share the same immutable lifecycle.
"""
from __future__ import annotations

from typing import Any


def initialize_entry_fact(
    case: dict[str, Any],
    fact: dict[str, Any],
    *,
    physically_determined_lane: bool,
) -> None:
    confirmed = bool(fact.get("history_confirmed"))
    status = str(
        fact.get("fact_status")
        or (
            "confirmed_by_wu_history"
            if confirmed
            else "prospective_provisional_until_history_confirmation"
        )
    )
    case.setdefault("entry_fact_status", status)
    case.setdefault("history_confirmed_at_entry", confirmed)
    case.setdefault(
        "settlement_guaranteed_at_entry",
        bool(confirmed and physically_determined_lane),
    )
    update_current_fact(case, fact)


def update_current_fact(case: dict[str, Any], fact: dict[str, Any]) -> None:
    """Refresh current proof without mutating the entry-time snapshot."""

    confirmed = bool(fact.get("history_confirmed"))
    case["current_fact_status"] = str(
        fact.get("fact_status")
        or (
            "confirmed_by_wu_history"
            if confirmed
            else "prospective_provisional_until_history_confirmation"
        )
    )
    case["history_confirmation_status_current"] = fact.get(
        "history_confirmation_status"
    )
    case["history_confirmed_current"] = confirmed
    case["settlement_confirmed_local_day_max_native"] = fact.get(
        "settlement_confirmed_local_day_max_native"
    )
    case["fact_became_confirmed_after_entry"] = bool(
        confirmed and not case.get("history_confirmed_at_entry")
    )
