"""Read-only causal market/edge contract for Transition V2 V1.

The module deliberately has no owner, portfolio, position, order, sizing, TP,
or risk imports.  It converts one already-frozen two-model probability receipt
and one explicitly causal market response into an immutable research record.
Missing evidence remains visible as WAITING/REJECTED/INVALID; it is never
filled from a later quote.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_DOWN
import hashlib
import json
import math
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time


SCHEMA = "transition_calibration_edge_observation_v1"
SAFETY = {
    "shadow_only": True,
    "economic_authority": False,
    "decision_influence": False,
    "paper_entry_allowed": False,
    "owner_creation_allowed": False,
    "position_creation_allowed": False,
    "order_path_allowed": False,
    "portfolio_mutation_allowed": False,
    "risk_mutation_allowed": False,
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _probability(value: Any) -> Decimal | None:
    result = _decimal(value)
    return result if result is not None and Decimal("0") <= result <= Decimal("1") else None


def _record(*, status: str, reason_code: str, identity: Mapping[str, Any], **fields: Any) -> dict[str, Any]:
    observation_id = _digest({"schema": SCHEMA, **dict(identity)})
    return {
        "schema_version": SCHEMA,
        "observation_id": observation_id,
        "status": status,
        "reason_code": reason_code,
        **dict(identity),
        **fields,
        "safety": dict(SAFETY),
    }


def _levels(value: Any) -> list[tuple[Decimal, Decimal]] | None:
    if not isinstance(value, list):
        return None
    result: list[tuple[Decimal, Decimal]] = []
    for raw in value:
        if not isinstance(raw, Mapping):
            return None
        price = _decimal(raw.get("price"))
        size = _decimal(raw.get("size", raw.get("shares")))
        if price is None or size is None or not Decimal("0") < price < Decimal("1") or size <= 0:
            return None
        result.append((price, size))
    return result


def _vwap(asks: list[tuple[Decimal, Decimal]], quantity: Decimal) -> tuple[dict[str, Any] | None, str]:
    remaining = quantity
    cost = Decimal("0")
    used = []
    for price, available in sorted(asks):
        take = min(remaining, available)
        if take > 0:
            used.append({"price": str(price), "quantity": str(take)})
            cost += price * take
            remaining -= take
        if remaining == 0:
            break
    if remaining > 0:
        return {
            "requested_quantity": str(quantity),
            "filled_quantity": str(quantity - remaining),
            "unfilled_quantity": str(remaining),
            "fill_ratio": str((quantity - remaining) / quantity),
            "used_ask_levels": used,
        }, "NON_EXECUTABLE_DEPTH"
    average = cost / quantity
    return {
        "requested_quantity": str(quantity),
        "filled_quantity": str(quantity),
        "unfilled_quantity": "0",
        "fill_ratio": "1",
        "gross_cost": str(cost),
        "vwap_per_1_payout": str(average),
        "used_ask_levels": used,
    }, "EXECUTABLE_FULL_DEPTH"


def build_edge_observation(
    probability_receipt: Mapping[str, Any],
    market_evidence: Mapping[str, Any] | None,
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Build one deterministic, non-economic research observation."""

    outputs = probability_receipt.get("probability_outputs")
    outputs = outputs if isinstance(outputs, list) else []
    identity = {
        "probability_observation_id": probability_receipt.get("shadow_observation_id"),
        "dataset_row_id": probability_receipt.get("dataset_row_id"),
        "station": probability_receipt.get("station"),
        "station_local_date": probability_receipt.get("market_date"),
        "generation_id": probability_receipt.get("capture_generation_id")
        or probability_receipt.get("source_generation_id")
        or probability_receipt.get("shadow_observation_id"),
        "target_token_id": (probability_receipt.get("exact_next") or {}).get("token_id"),
        "contract_version": contract.get("contract_version"),
    }
    if probability_receipt.get("status") != "SCORED" or len(outputs) != 2:
        return _record(status="REJECTED", reason_code="PAIRED_PROBABILITY_RECEIPT_INVALID", identity=identity)
    by_role = {str(row.get("model_role")): row for row in outputs if isinstance(row, Mapping)}
    if set(by_role) != {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}:
        return _record(status="REJECTED", reason_code="PAIRED_MODEL_ROLES_INVALID", identity=identity)
    probabilities: dict[str, dict[str, str | None]] = {}
    for role, row in by_role.items():
        raw = _probability(row.get("transition_probability_raw"))
        calibrated = _probability(row.get("calibrated_p_next"))
        if raw is None or calibrated is None:
            return _record(status="INVALID", reason_code="PROBABILITY_OUT_OF_RANGE", identity=identity)
        probabilities[role] = {"raw": str(raw), "calibrated": str(calibrated)}

    decision = parse_time(probability_receipt.get("decision_at_utc"))
    if decision is None:
        return _record(status="INVALID", reason_code="DECISION_TIME_INVALID", identity=identity)
    if not isinstance(market_evidence, Mapping):
        return _record(
            status="WAITING", reason_code="CAUSAL_MARKET_EVIDENCE_MISSING", identity=identity,
            probabilities=probabilities,
        )
    requested = parse_time(market_evidence.get("book_requested_at"))
    snapshot = parse_time(market_evidence.get("market_snapshot_time"))
    received = parse_time(market_evidence.get("book_received_at"))
    atomic_book = market_evidence.get("evidence_role") == "ATOMIC_REACHED_CAUSAL_BOOK"
    if snapshot is None or received is None or (not atomic_book and requested is None):
        return _record(status="WAITING", reason_code="CAUSAL_MARKET_TIMELINE_MISSING", identity=identity, probabilities=probabilities)
    atomic_clock_invalid = atomic_book and (
        received > decision or snapshot > received
        or (requested is not None and requested > received)
    )
    post_decision_clock_invalid = not atomic_book and (
        requested < decision or snapshot > received or received < requested
    )
    if atomic_clock_invalid or post_decision_clock_invalid:
        return _record(status="INVALID", reason_code="CAUSAL_MARKET_CLOCK_INVALID", identity=identity, probabilities=probabilities)
    max_latency = _decimal(contract.get("max_market_latency_seconds"))
    latency = Decimal(str(
        (decision - received).total_seconds() if atomic_book
        else (received - decision).total_seconds()
    ))
    if max_latency is None or max_latency <= 0:
        return _record(status="INVALID", reason_code="EXECUTION_CONTRACT_LATENCY_INVALID", identity=identity, probabilities=probabilities)
    if latency > max_latency:
        return _record(status="REJECTED", reason_code="NON_EXECUTABLE_LATENCY", identity=identity, probabilities=probabilities, probability_to_book_received_seconds=str(latency))

    exact_next = probability_receipt.get("exact_next") or {}
    checks = {
        "token": str(market_evidence.get("token_id") or "") == str(exact_next.get("token_id") or ""),
        "station": str(market_evidence.get("station") or "").upper() == str(identity["station"] or "").upper(),
        "date": str(market_evidence.get("station_local_date") or "") == str(identity["station_local_date"] or ""),
        "side": str(market_evidence.get("side") or "").upper() == str(exact_next.get("side") or "").upper(),
        "bucket": str(market_evidence.get("bucket_label") or "") == str(exact_next.get("bucket_label") or ""),
        "asset": str(market_evidence.get("asset_id") or "") == str(exact_next.get("token_id") or ""),
        "condition": str(market_evidence.get("condition_id") or "").lower() == str(exact_next.get("condition_id") or "").lower(),
        "book_market": str(market_evidence.get("book_market") or "").lower() == str(exact_next.get("condition_id") or "").lower(),
        "market": str(market_evidence.get("market_id") or "") == str(exact_next.get("market_id") or ""),
        "generation": str(market_evidence.get("generation_id") or "") == str(
            probability_receipt.get("capture_generation_id")
            if atomic_book else probability_receipt.get("shadow_observation_id")
        ),
    }
    if not all(checks.values()):
        return _record(status="REJECTED", reason_code="CAUSAL_MARKET_IDENTITY_MISMATCH", identity=identity, probabilities=probabilities, identity_checks=checks)
    if market_evidence.get("first_valid_causal_result") is not True:
        return _record(status="REJECTED", reason_code="FIRST_CAUSAL_VALID_RESULT_NOT_PROVEN", identity=identity, probabilities=probabilities)

    bids = _levels(market_evidence.get("bids"))
    asks = _levels(market_evidence.get("asks"))
    if not bids or not asks:
        return _record(status="REJECTED", reason_code="MARKET_BOOK_NOT_TWO_SIDED", identity=identity, probabilities=probabilities)
    best_bid = max(price for price, _ in bids)
    best_ask = min(price for price, _ in asks)
    if best_bid >= best_ask:
        return _record(status="INVALID", reason_code="MARKET_BOOK_CROSSED", identity=identity, probabilities=probabilities)

    quantity = _decimal(contract.get("research_quantity_shares"))
    if quantity is None or quantity <= 0:
        return _record(status="INVALID", reason_code="RESEARCH_SIZE_INVALID", identity=identity, probabilities=probabilities)
    min_shares = _decimal(market_evidence.get("minimum_order_shares"))
    min_notional = _decimal(market_evidence.get("minimum_order_notional"))
    if min_shares is None and min_notional is None:
        return _record(status="WAITING", reason_code="MARKET_MIN_ORDER_EVIDENCE_MISSING", identity=identity, probabilities=probabilities)
    if min_shares is not None and quantity < min_shares:
        return _record(status="REJECTED", reason_code="NON_EXECUTABLE_MIN_ORDER", identity=identity, probabilities=probabilities)

    execution, execution_reason = _vwap(asks, quantity)
    if execution_reason != "EXECUTABLE_FULL_DEPTH":
        return _record(status="REJECTED", reason_code=execution_reason, identity=identity, probabilities=probabilities, execution=execution)
    vwap = Decimal(str(execution["vwap_per_1_payout"]))
    if min_notional is not None and Decimal(str(execution["gross_cost"])) < min_notional:
        return _record(status="REJECTED", reason_code="NON_EXECUTABLE_MIN_ORDER", identity=identity, probabilities=probabilities, execution=execution)

    midpoint = (best_bid + best_ask) / Decimal("2")
    raw_edges = {
        role: str(Decimal(str(values["raw"])) - vwap)
        for role, values in probabilities.items()
    }
    fee = contract.get("fee_contract") or {}
    fee_proven = (
        fee.get("status") == "PROVEN"
        and fee.get("source")
        and fee.get("version")
        and fee.get("formula")
    )
    result = _record(
        status="ACCEPTED", reason_code="CAUSAL_EXECUTABLE_RAW_EDGE_PROVEN", identity=identity,
        probabilities=probabilities,
        market={
            "evidence_role": market_evidence.get("evidence_role") or "POST_DECISION_CAUSAL_BOOK",
            "book_requested_at": None if requested is None else requested.isoformat(),
            "market_snapshot_time": snapshot.isoformat(),
            "book_received_at": received.isoformat(),
            "causal_attempt": market_evidence.get("causal_attempt"),
            "best_bid": str(best_bid), "best_ask": str(best_ask),
            "midpoint_reference_probability": str(midpoint),
            "spread": str(best_ask - best_bid),
            "book_sha256": _digest({"bids": market_evidence.get("bids"), "asks": market_evidence.get("asks")}),
            "causal_book_hash": market_evidence.get("book_hash"),
            "book_age_at_evaluation_seconds": market_evidence.get("book_age_at_evaluation_seconds"),
            "reached_event_id": market_evidence.get("reached_event_id"),
            "atomic_capture_id": market_evidence.get("atomic_capture_id"),
            "transition_evaluation_id": market_evidence.get("transition_evaluation_id"),
        },
        execution=execution,
        raw_edge=raw_edges,
        fee_status="PROVEN" if fee_proven else "UNKNOWN",
        net_edge_status="AVAILABLE" if fee_proven else "NET_EDGE_UNKNOWN",
        probability_to_book_received_seconds=str(latency),
        economic_action="NONE",
    )
    if fee_proven:
        # V1 stores the proven contract identity here.  Formula execution is a
        # separate adapter so an unverified fee can never silently become zero.
        result["fee_contract"] = dict(fee)
    return result
