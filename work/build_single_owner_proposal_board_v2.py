#!/usr/bin/env python3
"""Map causal-orchestrator receipts into the strict single-owner v2 proposal board."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from work import build_opportunity_lifecycle_v1 as board

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "single_owner_proposal_board_v2"
SOURCE_SCHEMA = "causal_transaction_orchestrator_state_v1"
SOURCE_CONTRACT = "causal_transaction_orchestrator_opportunity_v1"
SOURCE_ID = "causal_transaction_orchestrator_v1"
REACHED_SOURCE_SCHEMA = "weather_architecture_repair_shadow_report_v4"
POLICY = "EXACT_BOUNDARY_ADAPTIVE"
SOURCE_PROPOSAL_STATUS = "OWNER_PROPOSAL_READY"
OWNER_READY_STATUS = "OWNER_PROPOSAL_READY"
WAITING_AUTHORITY_STATUS = "WAITING_SETTLEMENT_AUTHORITY"
EXPIRED_AUTHORITY_STATUS = "EXPIRED_SETTLEMENT_AUTHORITY"
MAX_AUTHORITY_WAIT_SECONDS = 600
SAFETY = dict(board.SAFETY)


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _authority_index(audit: Mapping[str, Any]) -> dict[tuple[str, str, str], list[Mapping[str, Any]]]:
    """Index immutable authority receipts by economic market identity.

    Proposal and authority producers intentionally have independent capture
    generations.  Causal lineage is therefore station/date/event plus time:
    the first clean authority receipt captured after the weather observation is
    the only receipt that may release it to the owner.
    """
    by_generation: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
    candidates: list[tuple[Mapping[str, Any], Any]] = [
        (row, audit.get("generated_at_utc")) for row in (audit.get("rows") or [])
        if isinstance(row, Mapping)
    ]
    replay = audit.get("authority_receipt_replay") if isinstance(audit.get("authority_receipt_replay"), Mapping) else {}
    for generation in replay.get("generations") or []:
        if not isinstance(generation, Mapping):
            continue
        generated = generation.get("generated_at_utc")
        candidates.extend(
            (row, generated) for row in (generation.get("rows") or [])
            if isinstance(row, Mapping)
        )
    for row, generated in candidates:
        if not isinstance(row, Mapping):
            continue
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""),
               str(row.get("event_slug") or ""), str(row.get("capture_generation_id") or ""))
        value = {**dict(row), "_authority_generated_at_utc": generated}
        if all(key) and key not in by_generation:
            by_generation[key] = value
        elif key in by_generation and dict(by_generation[key]) != value:
            by_generation[key] = {**value, "verdict": "DUPLICATE", "source_authority": {}}
    result: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for key, value in by_generation.items():
        result.setdefault(key[:3], []).append(value)
    for values in result.values():
        values.sort(key=lambda row: str(row.get("_authority_generated_at_utc") or ""))
    return result


def _first_clean_post_observation_authority(
    rows: list[Mapping[str, Any]], observed_at: datetime | None, reference: datetime,
) -> Mapping[str, Any] | None:
    if observed_at is None:
        return None
    for row in rows:
        captured = _time(row.get("_authority_generated_at_utc"))
        source = row.get("source_authority") if isinstance(row.get("source_authority"), Mapping) else {}
        clean = (
            row.get("verdict") in {"GREEN", "PROVEN"}
            and row.get("new_positive_paper_entry_allowed") is True
            and source.get("source_conflict") is not True
            and source.get("potential_stale_source_conflict") is not True
        )
        if clean and captured is not None and observed_at <= captured <= reference:
            return row
    return None


def _normalized_authority(row: Mapping[str, Any] | None, opportunity: Mapping[str, Any]) -> dict[str, Any]:
    row = row or {}
    source = row.get("source_authority") if isinstance(row.get("source_authority"), Mapping) else {}
    return {
        "audit_verdict": row.get("verdict"), "source_role": "SETTLEMENT",
        "source_conflict": source.get("source_conflict") is True,
        "potential_stale_source_conflict": source.get("potential_stale_source_conflict") is True,
        "station": str(opportunity.get("station") or "").upper(),
        "local_date": opportunity.get("local_date"),
        "event_slug": row.get("event_slug"), "unit": "C",
        "authorized_max_c": source.get("authorized_max_c"), "basis": source.get("basis"),
        "new_positive_paper_entry_allowed": row.get("new_positive_paper_entry_allowed") is True,
        "capture_generation_id": row.get("capture_generation_id"),
    }


def _card(opportunity: Mapping[str, Any], state: Mapping[str, Any], authority: Mapping[str, Any] | None,
          *, reference: datetime) -> dict[str, Any]:
    policy = (opportunity.get("execution_policies") or {}).get(POLICY) or {}
    crossing = opportunity.get("crossing_assessment") if isinstance(opportunity.get("crossing_assessment"), Mapping) else {}
    band = crossing.get("crossing_probability_band") if isinstance(crossing.get("crossing_probability_band"), Mapping) else {}
    probability = board.number(band.get("low"))
    station = str(opportunity.get("station") or "").upper(); local_date = str(opportunity.get("local_date") or "")
    generation = opportunity.get("capture_generation_id") or policy.get("capture_generation_id")
    normalized_authority = _normalized_authority(authority, opportunity)
    proposed_at = _time(opportunity.get("decision_at_utc"))
    authority_generated_at = (authority or {}).get("_authority_generated_at_utc")
    authority_at = _time(authority_generated_at)
    ready_at = max(value for value in (proposed_at, authority_at) if value is not None) if (
        proposed_at is not None or authority_at is not None) else None
    authority_age = (reference - proposed_at).total_seconds() if proposed_at is not None else None
    proposal_status = (OWNER_READY_STATUS if authority is not None else
                       EXPIRED_AUTHORITY_STATUS if authority_age is not None and authority_age > MAX_AUTHORITY_WAIT_SECONDS else
                       WAITING_AUTHORITY_STATUS)
    return {
        "lifecycle_id": str(opportunity.get("leg_id") or f"{station}|{local_date}|{opportunity.get('target_token_id')}"),
        "strategy_id": SOURCE_ID, "source_contract_version": SOURCE_CONTRACT,
        "source_activation_boundary_utc": state.get("activation_boundary_utc"),
        "station": station, "local_date": local_date, "event_slug": opportunity.get("event_slug"),
        "token_id": opportunity.get("target_token_id"), "side": opportunity.get("target_side"),
        "target_bucket_label": opportunity.get("target_bucket_label"),
        "target_bucket_interval_c": dict(opportunity.get("target_bucket_interval_c") or {}),
        "selection": {
            "proposal_class": "EXACT_NEXT_CAUSAL",
            "weather_observed_at_utc": opportunity.get("signal_at_utc"),
            "source_received_at_utc": authority_generated_at,
            "source_proposed_at_utc": opportunity.get("decision_at_utc"),
            "selected_at_utc": ready_at.isoformat() if ready_at else None,
            "causal_state_id": opportunity.get("heating_observation_id"),
            "formula_version": "exact_boundary_crossing_assessment_v1:lower_bound_after_cost_v1",
            "probability": probability, "probability_semantics": "conservative_transition_probability_lower_bound",
            "after_cost_edge": None,
            "after_cost_edge_semantics": "computed_by_owner_from_fresh_post_authority_entry_book",
            "weather_selected_before_sizing": crossing.get("price_used_for_selection") is False,
            "capture_generation_id": generation, "source_authority_receipt": normalized_authority,
        },
        "execution_policies": {POLICY: {
            "status": proposal_status,
            "entry": {
                "at_utc": None, "quote_captured_at_utc": policy.get("quote_captured_at_utc"),
                "capture_generation_id": policy.get("capture_generation_id") or generation,
                "book_hash": policy.get("book_hash"), "asks_top": list(policy.get("asks_top") or []),
                "bids_top": list(policy.get("bids_top") or []), "average_price": None,
                "shares": None, "order_min_size": policy.get("order_min_size"),
                "fee_usd": None, "total_cost_usd": None,
            },
        }},
        "proposal_evidence": {
            "crossing_assessment": dict(crossing),
            "authority_row_found": authority is not None,
            "authority_positive_entry_allowed": normalized_authority["new_positive_paper_entry_allowed"],
            "source_state_integrity_sha256": state.get("state_integrity_sha256"),
        },
        "safety": dict(SAFETY),
    }


def _reached_card(observation: Mapping[str, Any], report: Mapping[str, Any],
                  authority: Mapping[str, Any], *, reference: datetime,
                  source_activation_boundary_utc: Any) -> dict[str, Any] | None:
    """Promote a weather-selected, settlement-reached basket to the one owner.

    The reached receiver is allowed to propose a basket even when the earlier
    next-degree transition band was unavailable.  Price still cannot select the
    basket: identity and probability come from the atomic weather surface, the
    settlement receipt proves that the interval was physically reached, and the
    owner later obtains a new exact book and applies adaptive minimum sizing.
    """
    if observation.get("family") != "REACHED_BUCKET_RECEIVER":
        return None
    reasons = set(observation.get("reasons") or [])
    allowed_execution_only = {"fixed_one_dollar_order_minimum_not_met"}
    if observation.get("status") != "PROVEN" and not reasons.issubset(allowed_execution_only):
        return None
    candidate = observation.get("candidate") if isinstance(observation.get("candidate"), Mapping) else {}
    receipt = observation.get("execution_receipt") if isinstance(observation.get("execution_receipt"), Mapping) else {}
    interval = candidate.get("bucket_interval_c") if isinstance(candidate.get("bucket_interval_c"), Mapping) else {}
    probability = board.number(candidate.get("weather_probability"))
    authorized = board.number(((authority.get("source_authority") or {}).get("authorized_max_c")))
    if probability is None or authorized is None or not interval:
        return None
    low, high = board.number(interval.get("low")), board.number(interval.get("high"))
    if low is None or high is None or not (low <= authorized < high):
        return None
    station = str(observation.get("station") or "").upper()
    local_date = str(observation.get("local_date") or "")
    token = str(receipt.get("token_id") or "")
    generation = str(observation.get("capture_generation_id") or "")
    captured_at = _time(observation.get("captured_at_utc"))
    authority_at = _time(authority.get("_authority_generated_at_utc"))
    if not station or not local_date or not token or not generation or captured_at is None or authority_at is None:
        return None
    selected_at = max(captured_at, authority_at)
    normalized_authority = _normalized_authority(authority, observation)
    lifecycle_id = f"reached|{station}|{local_date}|{token}|{generation}"
    return {
        "lifecycle_id": lifecycle_id,
        "strategy_id": SOURCE_ID,
        "source_contract_version": SOURCE_CONTRACT,
        "source_activation_boundary_utc": source_activation_boundary_utc,
        "station": station, "local_date": local_date, "event_slug": observation.get("event_slug"),
        "token_id": token, "side": receipt.get("side") or candidate.get("side"),
        "target_bucket_label": candidate.get("bucket_label"),
        "target_bucket_interval_c": dict(interval),
        "selection": {
            "proposal_class": "REACHED_EXACT",
            "weather_observed_at_utc": captured_at.isoformat(),
            "source_received_at_utc": authority_at.isoformat(),
            "source_proposed_at_utc": selected_at.isoformat(),
            "selected_at_utc": selected_at.isoformat(),
            "causal_state_id": observation.get("observation_id"),
            "formula_version": "atomic_reached_bucket_probability_v1:owner_handoff_v1",
            "probability": probability,
            "probability_semantics": "atomic_surface_probability_conditioned_on_settlement_running_max",
            "after_cost_edge": None,
            "after_cost_edge_semantics": "computed_by_owner_from_fresh_post_authority_entry_book",
            "weather_selected_before_sizing": True,
            "capture_generation_id": generation,
            "source_authority_receipt": normalized_authority,
        },
        "execution_policies": {POLICY: {
            "status": OWNER_READY_STATUS,
            "entry": {
                "at_utc": None,
                "quote_captured_at_utc": receipt.get("quote_captured_at_utc"),
                "capture_generation_id": generation,
                "book_hash": receipt.get("book_hash"),
                "asks_top": list(receipt.get("asks_top") or []),
                "bids_top": list(receipt.get("bids_top") or []),
                "average_price": None, "shares": None,
                "order_min_size": receipt.get("order_min_size"),
                "fee_usd": None, "total_cost_usd": None,
            },
        }},
        "proposal_evidence": {
            "source_family": "REACHED_BUCKET_RECEIVER",
            "source_observation_status": observation.get("status"),
            "source_observation_reasons": sorted(reasons),
            "fixed_one_dollar_minimum_was_only_blocker": reasons == allowed_execution_only,
            "authority_row_found": True,
            "authority_positive_entry_allowed": normalized_authority["new_positive_paper_entry_allowed"],
            "source_report_generation": report.get("capture_generation_id"),
        },
        "safety": dict(SAFETY),
    }


def build(state: Mapping[str, Any], authority_audit: Mapping[str, Any], *, reference: datetime,
          reached_report: Mapping[str, Any] | None = None,
          reached_activation_boundary_utc: Any = None,
          proposal_activation_boundary_utc: Any = None) -> dict[str, Any]:
    if state.get("schema_version") != SOURCE_SCHEMA:
        raise ValueError("single owner proposal source schema mismatch")
    if state.get("safety") and {**SAFETY, **dict(state.get("safety") or {})} != SAFETY:
        raise ValueError("single owner proposal source safety mismatch")
    if authority_audit.get("schema_version") != "weather_source_authority_audit_v1":
        raise ValueError("single owner proposal authority schema mismatch")
    if {**SAFETY, **dict(authority_audit.get("safety") or {})} != SAFETY:
        raise ValueError("single owner proposal authority safety mismatch")
    index = _authority_index(authority_audit)
    proposal_boundary = _time(proposal_activation_boundary_utc)
    cards = []
    for opportunity in (state.get("opportunities") or {}).values():
        if not isinstance(opportunity, Mapping):
            continue
        policy = (opportunity.get("execution_policies") or {}).get(POLICY) or {}
        if policy.get("status") != SOURCE_PROPOSAL_STATUS:
            continue
        proposed_at = _time(opportunity.get("decision_at_utc"))
        if proposal_boundary is not None and (
            proposed_at is None or proposed_at <= proposal_boundary
        ):
            continue
        key = (str(opportunity.get("station") or "").upper(), str(opportunity.get("local_date") or ""),
               str(opportunity.get("event_slug") or ""))
        authority = _first_clean_post_observation_authority(
            index.get(key, []), _time(opportunity.get("signal_at_utc")), reference)
        cards.append(_card(opportunity, state, authority, reference=reference))
    if reached_report is not None:
        if reached_report.get("schema_version") != REACHED_SOURCE_SCHEMA:
            raise ValueError("single owner reached proposal source schema mismatch")
        if {**SAFETY, **dict(reached_report.get("safety") or {})} != SAFETY:
            raise ValueError("single owner reached proposal safety mismatch")
        reached_boundary = _time(reached_activation_boundary_utc)
        for observation in reached_report.get("observations") or []:
            if not isinstance(observation, Mapping):
                continue
            observed_at = _time(observation.get("captured_at_utc"))
            if reached_boundary is None or observed_at is None or observed_at <= reached_boundary:
                continue
            key = (str(observation.get("station") or "").upper(), str(observation.get("local_date") or ""),
                   str(observation.get("event_slug") or ""))
            authority = _first_clean_post_observation_authority(
                index.get(key, []), _time(observation.get("captured_at_utc")), reference)
            if authority is None:
                continue
            card = _reached_card(
                observation, reached_report, authority, reference=reference,
                source_activation_boundary_utc=state.get("activation_boundary_utc"),
            )
            if card is not None:
                cards.append(card)
    unique = {}
    for card in cards:
        identity = (card["station"], card["local_date"], card["token_id"],
                    (card.get("selection") or {}).get("proposal_class"))
        unique.setdefault(identity, card)
    cards = list(unique.values())
    cards.sort(key=lambda row: (str((row.get("selection") or {}).get("selected_at_utc") or ""), row["lifecycle_id"]))
    return {
        "schema_version": SCHEMA, "generated_at_utc": reference.isoformat(), "source_strategy_id": SOURCE_ID,
        "source_state_integrity_sha256": state.get("state_integrity_sha256"), "cards": cards,
        "reached_activation_boundary_utc": (
            _time(reached_activation_boundary_utc).isoformat()
            if _time(reached_activation_boundary_utc) is not None else None
        ),
        "proposal_activation_boundary_utc": (
            proposal_boundary.isoformat() if proposal_boundary is not None else None
        ),
        "summary": {"proposal_cards": len(cards), "complete_authority_receipts": sum(
            bool((card.get("proposal_evidence") or {}).get("authority_row_found")) for card in cards),
            "owner_ready_cards": sum(next(iter(card.get("execution_policies", {}).values()), {}).get("status") == OWNER_READY_STATUS for card in cards),
            "waiting_authority_cards": sum(next(iter(card.get("execution_policies", {}).values()), {}).get("status") == WAITING_AUTHORITY_STATUS for card in cards),
            "expired_authority_cards": sum(next(iter(card.get("execution_policies", {}).values()), {}).get("status") == EXPIRED_AUTHORITY_STATUS for card in cards)},
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--causal-state", type=Path, default=ROOT / "outputs/causal_transaction_orchestrator_v1/proposal_hot_state.json")
    parser.add_argument("--source-authority", type=Path, default=ROOT / "outputs/weather_source_authority_audit_v1/latest.json")
    parser.add_argument("--reached-report", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--reached-boundary", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/reached_activation_boundary.json")
    parser.add_argument("--proposal-boundary", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/proposal_activation_boundary.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/latest.json")
    args = parser.parse_args()
    reached = board.read_json(args.reached_report) if args.reached_report.exists() else None
    reached_boundary = board.read_json(args.reached_boundary).get("activation_boundary_utc") if args.reached_boundary.exists() else None
    proposal_boundary = board.read_json(args.proposal_boundary).get("activation_boundary_utc") if args.proposal_boundary.exists() else None
    report = build(board.read_json(args.causal_state), board.read_json(args.source_authority),
                   reference=datetime.now(timezone.utc), reached_report=reached,
                   reached_activation_boundary_utc=reached_boundary,
                   proposal_activation_boundary_utc=proposal_boundary)
    board.atomic_json(args.output, report)
    print(board.canonical({"proposal_cards": report["summary"]["proposal_cards"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
