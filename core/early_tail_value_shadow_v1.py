"""Evidence-only classifier for cheap exact-temperature bucket tails.

The classifier consumes an already frozen source-aligned v12 event.  It does
not choose a monetary position.  Every alternative is retained and labelled
so a rare winner cannot silently become a new trading rule after the outcome
is known.
"""

from __future__ import annotations

from typing import Any


SCHEMA_VERSION = "early_tail_value_shadow_observation_v1"
BOARD_SCHEMA_VERSION = "early_tail_value_shadow_board_v1"


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first_num(*values: Any) -> float | None:
    for value in values:
        parsed = _num(value)
        if parsed is not None:
            return parsed
    return None


def _decision_evidence(event: dict[str, Any]) -> dict[str, Any]:
    nested = event.get("decision_evidence")
    if isinstance(nested, dict):
        return nested
    scored_event = event.get("event")
    if isinstance(scored_event, dict):
        scored_evidence = scored_event.get("decision_evidence")
        if isinstance(scored_evidence, dict):
            return scored_evidence
        return scored_event
    return event


def _break_even_probability(execution: dict[str, Any]) -> float | None:
    explicit = _num(execution.get("break_even_win_probability"))
    if explicit is not None:
        return explicit
    stake = _num(execution.get("stake_usd"))
    fee = _num(execution.get("entry_fee_usd")) or 0.0
    shares = _num(execution.get("shares"))
    if stake is None or shares is None or shares <= 0.0:
        return None
    return (stake + fee) / shares


def classify_alternative(
    event: dict[str, Any],
    role: str,
    contract: dict[str, Any],
    *,
    probability_lower_bound: float | None = None,
) -> dict[str, Any]:
    """Classify one alternative without granting decision influence."""

    evidence = _decision_evidence(event)
    alternatives = evidence.get("alternatives")
    alternatives = alternatives if isinstance(alternatives, dict) else {}
    alternative = alternatives.get(role)
    alternative = alternative if isinstance(alternative, dict) else {}
    execution = alternative.get("execution")
    execution = execution if isinstance(execution, dict) else {}
    quote = alternative.get("quote")
    quote = quote if isinstance(quote, dict) else {}
    definition = contract.get("cohort_definition") or {}
    strong = contract.get("strong_candidate_evidence") or {}

    probability = _num(alternative.get("weather_probability"))
    ask = _first_num(execution.get("average_executable_ask"), quote.get("best_ask"))
    break_even = _break_even_probability(execution)
    point_edge = (
        probability - break_even
        if probability is not None and break_even is not None
        else None
    )
    max_ask = _num(definition.get("maximum_average_executable_ask"))
    max_probability = _num(definition.get("maximum_weather_probability"))
    eligible_sides = {
        str(side).upper() for side in definition.get("eligible_sides") or []
    }
    side_eligible = (
        not eligible_sides
        or str(alternative.get("side") or "").upper() in eligible_sides
    )
    tail_definition_matched = bool(
        side_eligible
        and ask is not None
        and probability is not None
        and max_ask is not None
        and max_probability is not None
        and ask <= max_ask
        and probability <= max_probability
    )
    executable = execution.get("entry_execution_status") == "executable"
    two_sided = execution.get("two_sided_book_status") == "executable"
    source = evidence.get("source_integrity") or {}
    timing = evidence.get("timing_passport") or {}
    alternative_same_generation = bool(
        evidence.get("capture_generation_id")
        and quote.get("capture_generation_id") == evidence.get("capture_generation_id")
    )
    required_roles = {
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    }
    all_four_same_generation = bool(
        required_roles.issubset(alternatives)
        and evidence.get("capture_generation_id")
        and all(
            ((alternatives.get(required_role) or {}).get("quote") or {}).get(
                "capture_generation_id"
            )
            == evidence.get("capture_generation_id")
            for required_role in required_roles
        )
    )
    point_edge_positive = point_edge is not None and point_edge > 0.0
    research_ready = bool(
        tail_definition_matched
        and executable
        and (
            not definition.get("require_two_sided_entry_book_for_research_candidate")
            or two_sided
        )
        and (
            not definition.get("require_positive_point_estimate_edge_for_research_candidate")
            or point_edge_positive
        )
        and source.get("status") == "PROVEN"
        and timing.get("status") == "causal_available"
        and alternative_same_generation
        and (
            not strong.get("require_same_generation_four_books")
            or all_four_same_generation
        )
    )
    calibration = evidence.get("probability_calibration") or {}
    lower_bound_edge_positive = bool(
        probability_lower_bound is not None
        and break_even is not None
        and probability_lower_bound > break_even
    )
    strong_ready = bool(
        research_ready
        and (
            not strong.get("require_probability_lower_bound_above_break_even")
            or lower_bound_edge_positive
        )
        and (
            not strong.get("require_station_lead_time_calibration")
            or calibration.get("station_lead_time_status") == "PROVEN"
        )
    )

    if not tail_definition_matched:
        tier = "OUTSIDE_TAIL_COHORT"
    elif strong_ready:
        tier = "STRONG_RESEARCH_CANDIDATE"
    elif research_ready:
        tier = "RESEARCH_CANDIDATE"
    else:
        tier = "OBSERVATION_ONLY"

    missing_evidence: list[str] = []
    if tail_definition_matched and not executable:
        missing_evidence.append("entry_not_executable")
    if tail_definition_matched and not two_sided:
        missing_evidence.append("two_sided_book_not_proven")
    if tail_definition_matched and source.get("status") != "PROVEN":
        missing_evidence.append("source_integrity_not_proven")
    if tail_definition_matched and timing.get("status") != "causal_available":
        missing_evidence.append("causal_timing_not_proven")
    if tail_definition_matched and not alternative_same_generation:
        missing_evidence.append("same_generation_quote_not_proven")
    if (
        tail_definition_matched
        and strong.get("require_same_generation_four_books")
        and not all_four_same_generation
    ):
        missing_evidence.append("same_generation_four_books_not_proven")
    if tail_definition_matched and not point_edge_positive:
        missing_evidence.append("positive_point_estimate_edge_not_observed")
    if tail_definition_matched and not lower_bound_edge_positive:
        missing_evidence.append("probability_lower_bound_edge_not_proven")
    if (
        tail_definition_matched
        and calibration.get("station_lead_time_status") != "PROVEN"
    ):
        missing_evidence.append("station_lead_time_calibration_not_proven")

    return {
        "schema_version": SCHEMA_VERSION,
        "strategy_id": contract.get("strategy_id"),
        "station": evidence.get("station") or event.get("station") or event.get("icao"),
        "local_date": evidence.get("local_date") or event.get("market_date") or event.get("local_date"),
        "event_slug": evidence.get("event_slug") or event.get("event_slug"),
        "capture_generation_id": evidence.get("capture_generation_id"),
        "role": role,
        "side": alternative.get("side"),
        "bucket_label": alternative.get("bucket_label"),
        "weather_probability": probability,
        "probability_lower_bound": probability_lower_bound,
        "break_even_win_probability": (
            round(break_even, 8) if break_even is not None else None
        ),
        "point_estimate_edge": round(point_edge, 8) if point_edge is not None else None,
        "average_executable_ask": ask,
        "best_bid": _first_num(execution.get("best_bid"), quote.get("best_bid")),
        "spread": _first_num(execution.get("spread"), quote.get("spread")),
        "ask_depth_usd": _first_num(
            execution.get("ask_depth_usd"), quote.get("ask_depth_usd")
        ),
        "bid_depth_usd": _first_num(
            execution.get("bid_depth_usd"), quote.get("bid_depth_usd")
        ),
        "tail_definition_matched": tail_definition_matched,
        "research_candidate": research_ready,
        "strong_research_candidate": strong_ready,
        "tier": tier,
        "missing_evidence": sorted(set(missing_evidence)),
        "all_observations_retained": True,
        "monetary_permission": False,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
    }


def build_board(
    events: list[dict[str, Any]], contract: dict[str, Any]
) -> dict[str, Any]:
    """Retain and classify every v12 alternative in the supplied events."""

    observations: list[dict[str, Any]] = []
    for event in events:
        evidence = _decision_evidence(event)
        alternatives = evidence.get("alternatives") or {}
        for role in sorted(alternatives):
            observations.append(classify_alternative(event, role, contract))
    return {
        "schema_version": BOARD_SCHEMA_VERSION,
        "strategy_id": contract.get("strategy_id"),
        "observations": observations,
        "summary": {
            "events": len(events),
            "observations": len(observations),
            "tail_observations": sum(
                row["tail_definition_matched"] for row in observations
            ),
            "research_candidates": sum(
                row["research_candidate"] for row in observations
            ),
            "strong_research_candidates": sum(
                row["strong_research_candidate"] for row in observations
            ),
        },
        "all_observations_retained": True,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "safety": contract.get("safety") or {},
    }
