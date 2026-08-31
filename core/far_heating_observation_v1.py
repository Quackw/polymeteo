"""Read-only evidence layer for multi-degree continued heating.

The layer evaluates every supplied farther YES bucket after the weather source
has already established a monotonic sequence of reached temperatures.  It does
not choose the canonical bucket, create a proposal, own a station-day, size a
canonical position, or block the existing paper lifecycle.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "far_heating_observation_v1"
BOARD_SCHEMA_VERSION = "far_heating_board_v1"
FINAL_STATUSES = {"OBSERVATION_ONLY", "RECEIPT_ERROR"}


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _identity(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _heating_path_status(
    path: Sequence[Mapping[str, Any]], reached_bucket: float
) -> tuple[str, list[str], float | None]:
    reasons: list[str] = []
    parsed: list[tuple[datetime, float]] = []
    for row in path:
        observed_at = _time(row.get("observed_at_utc"))
        temperature = _num(row.get("temperature_c"))
        if observed_at is None or temperature is None:
            reasons.append("heating_path_row_incomplete")
            continue
        parsed.append((observed_at, temperature))

    parsed.sort(key=lambda item: item[0])
    if len(parsed) < 3:
        reasons.append("fewer_than_three_causal_observations")
    if parsed and abs(parsed[-1][1] - reached_bucket) > 1e-9:
        reasons.append("latest_path_temperature_differs_from_reached_bucket")
    if any(right[1] <= left[1] for left, right in zip(parsed, parsed[1:])):
        reasons.append("heating_path_not_strictly_increasing")
    if any(right[0] <= left[0] for left, right in zip(parsed, parsed[1:])):
        reasons.append("heating_path_not_causal")

    rate = None
    if len(parsed) >= 2:
        elapsed_hours = (parsed[-1][0] - parsed[0][0]).total_seconds() / 3600.0
        if elapsed_hours > 0:
            rate = (parsed[-1][1] - parsed[0][1]) / elapsed_hours
    return ("PROVEN" if not reasons else "NO_EVIDENCE", sorted(set(reasons)), rate)


def observe_far_bucket(
    event: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    minimum_distance_degrees: float = 2.0,
) -> dict[str, Any]:
    """Build one immutable, non-monetary observation for a farther YES bucket."""

    station = str(event.get("station") or event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    event_slug = str(event.get("event_slug") or "")
    generation = str(event.get("signal_generation_id") or event.get("capture_generation_id") or "")
    target_token_id = str(candidate.get("target_token_id") or candidate.get("token_id") or "")
    reached = _num(event.get("reached_bucket_c"))
    target = _num(candidate.get("bucket_c"))
    side = str(candidate.get("side") or "YES").upper()
    immutable_identity = {
        "station": station,
        "local_date": local_date,
        "event_slug": event_slug,
        "signal_generation_id": generation,
        "target_token_id": target_token_id,
    }

    errors: list[str] = []
    for field, value in immutable_identity.items():
        if not value:
            errors.append(f"missing_{field}")
    if reached is None:
        errors.append("missing_reached_bucket_c")
    if target is None:
        errors.append("missing_target_bucket_c")
    if side != "YES":
        errors.append("far_heating_v1_accepts_yes_observations_only")

    distance = target - reached if reached is not None and target is not None else None
    if distance is not None and distance < minimum_distance_degrees:
        errors.append("candidate_is_not_farther_than_exact_next")

    path = event.get("heating_path")
    path = path if isinstance(path, list) else []
    path_status, path_reasons, heating_rate = _heating_path_status(path, reached or 0.0)

    quote = candidate.get("quote") if isinstance(candidate.get("quote"), Mapping) else {}
    execution = candidate.get("execution") if isinstance(candidate.get("execution"), Mapping) else {}
    probability = _num(candidate.get("weather_probability"))
    average_ask = _num(execution.get("average_executable_ask"))
    shares = _num(execution.get("shares"))
    total_cost = _num(execution.get("total_paper_cost_usd"))
    if total_cost is None:
        total_cost = _num(execution.get("stake_usd"))
    fee = _num(execution.get("entry_fee_usd")) or 0.0
    break_even = None
    if shares is not None and shares > 0 and total_cost is not None:
        break_even = (total_cost + fee) / shares
    point_edge = (
        probability - break_even
        if probability is not None and break_even is not None
        else None
    )
    market_evidence_status = "PROVEN" if (
        execution.get("entry_execution_status") == "executable"
        and shares is not None
        and shares >= 5.0
        and average_ask is not None
        and quote.get("capture_generation_id") == generation
    ) else "NO_EVIDENCE"

    evidence_grade = "PROVEN" if (
        not errors
        and path_status == "PROVEN"
        and market_evidence_status == "PROVEN"
    ) else "PARTIAL" if immutable_identity["station"] and immutable_identity["local_date"] else "NO_EVIDENCE"
    cohort_type = str(event.get("cohort_type") or "HISTORICAL_DIAGNOSTIC")
    eligible_for_profit_proof = bool(
        cohort_type == "FORWARD" and event.get("after_activation_boundary") is True
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "observation_id": _identity(immutable_identity),
        **immutable_identity,
        "signal_observed_at_utc": event.get("signal_observed_at_utc"),
        "authority_generation_id": event.get("authority_generation_id"),
        "book_generation_id": quote.get("capture_generation_id"),
        "reached_bucket_c": reached,
        "target_bucket_c": target,
        "distance_degrees": distance,
        "heating_path": [dict(row) for row in path],
        "heating_path_status": path_status,
        "heating_path_reasons": path_reasons,
        "heating_rate_c_per_hour": round(heating_rate, 6) if heating_rate is not None else None,
        "local_day_phase": event.get("local_day_phase"),
        "minutes_to_expected_peak": event.get("minutes_to_expected_peak"),
        "remaining_heat_low_c": event.get("remaining_heat_low_c"),
        "remaining_heat_median_c": event.get("remaining_heat_median_c"),
        "remaining_heat_high_c": event.get("remaining_heat_high_c"),
        "weather_probability": probability,
        "price_used_for_selection": False,
        "quote": dict(quote),
        "execution": dict(execution),
        "break_even_win_probability": round(break_even, 8) if break_even is not None else None,
        "point_estimate_edge": round(point_edge, 8) if point_edge is not None else None,
        "market_evidence_status": market_evidence_status,
        "status": "RECEIPT_ERROR" if errors else "OBSERVATION_ONLY",
        "errors": sorted(set(errors)),
        "evidence_grade": evidence_grade,
        "cohort_type": cohort_type,
        "eligible_for_profit_proof": eligible_for_profit_proof,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "fail_open_for_paper_entry": True,
        "canonical_owner": False,
        "new_economic_entries": False,
        "monetary_permission": False,
    }


def build_far_heating_board(
    event: Mapping[str, Any], candidates: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Retain every candidate; never collapse observations into one selection."""

    observations = [observe_far_bucket(event, candidate) for candidate in candidates]
    ids = [row["observation_id"] for row in observations]
    return {
        "schema_version": BOARD_SCHEMA_VERSION,
        "observations": observations,
        "summary": {
            "candidates_seen": len(candidates),
            "observations_retained": len(observations),
            "unique_observations": len(set(ids)),
            "receipt_errors": sum(row["status"] == "RECEIPT_ERROR" for row in observations),
            "proven_observations": sum(row["evidence_grade"] == "PROVEN" for row in observations),
        },
        "canonical_selection": None,
        "economic_owner": None,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "fail_open_for_paper_entry": True,
    }
