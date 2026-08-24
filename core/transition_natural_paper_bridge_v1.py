"""Prepared, fail-closed bridge from proven Transition V2 cards to paper state.

The repository contract is deliberately disabled.  An explicit, separately
versioned activation contract is required before this module may create one
natural paper owner.  It never fetches or substitutes a market book: the
entry is copied from the already proven causal card.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Iterable, Mapping


SCHEMA_VERSION = "transition_natural_paper_bridge_v1"
STATE_SCHEMA = "transition_natural_paper_bridge_state_v1"
RECEIPT_SCHEMA = "transition_natural_paper_bridge_receipt_v1"
CONTRACT_SCHEMA = "transition_natural_paper_bridge_contract_v1"
CARD_SCHEMA = "transition_v2_canary1_card_v2"
REQUIRED_STAGES = {
    "source", "heating", "reached", "p_next", "exact_next", "book",
    "execution", "fee", "value", "candidate_journal", "operator_card",
}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def new_state(*, baseline_card_ids: Iterable[str] = ()) -> dict[str, Any]:
    """Create empty state while freezing all already observed cards as baseline."""
    state = {
        "schema_version": STATE_SCHEMA,
        "baseline_card_ids": sorted({str(value) for value in baseline_card_ids if value}),
        "processed_card_ids": [],
        "owners": {},
        "positions": {},
        "receipts": [],
    }
    state["integrity_sha256"] = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    return state


def _validate_state(state: Mapping[str, Any]) -> None:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("BRIDGE_STATE_SCHEMA_INVALID")
    expected = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    if state.get("integrity_sha256") != expected:
        raise ValueError("BRIDGE_STATE_INTEGRITY_INVALID")


def _contract_mode(contract: Mapping[str, Any]) -> tuple[str, datetime | None]:
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("BRIDGE_CONTRACT_SCHEMA_INVALID")
    safety = _mapping(contract.get("safety"))
    common = (
        contract.get("paper_only") is True
        and contract.get("economic_model_role") == "FULL_CONTROL"
        and contract.get("comparison_model_role") == "SIMPLIFIED_SHADOW"
        and contract.get("models_summed") is False
        and int(contract.get("maximum_new_positions") or 0) == 1
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("production_risk_enabled") is False
        and safety.get("telegram_decision_influence") is False
    )
    if not common:
        raise ValueError("BRIDGE_CONTRACT_SAFETY_INVALID")
    status = str(contract.get("status") or "")
    if status == "PREPARED_DISABLED":
        if any(safety.get(key) is not False for key in (
            "activation_allowed", "owner_creation_allowed", "paper_entry_allowed",
        )):
            raise ValueError("BRIDGE_DISABLED_CONTRACT_CAN_MUTATE")
        return "DISABLED", None
    if status == "ACTIVE_SINGLE_NATURAL_CANARY":
        boundary = _time(contract.get("activated_at_utc"))
        if (
            boundary is None
            or safety.get("activation_allowed") is not True
            or safety.get("owner_creation_allowed") is not True
            or safety.get("paper_entry_allowed") is not True
        ):
            raise ValueError("BRIDGE_ACTIVE_CONTRACT_INCOMPLETE")
        return "ACTIVE", boundary
    raise ValueError("BRIDGE_CONTRACT_STATUS_INVALID")


def _card_candidate(card: Mapping[str, Any], boundary: datetime | None) -> tuple[dict[str, Any] | None, str]:
    if card.get("schema_version") != CARD_SCHEMA or card.get("status") != "PROVEN":
        return None, "CARD_NOT_PROVEN"
    stages = _mapping(card.get("stages"))
    if not REQUIRED_STAGES.issubset(stages) or any(
        _mapping(stages.get(name)).get("status") != "PROVEN" for name in REQUIRED_STAGES
    ):
        return None, "CARD_STAGE_NOT_PROVEN"
    station = str(card.get("station") or "").upper()
    local_date = str(card.get("market_date") or "")
    card_id = str(card.get("canary_card_id") or "")
    exact = _mapping(_mapping(stages.get("exact_next")).get("evidence"))
    book = _mapping(_mapping(stages.get("book")).get("evidence"))
    execution = _mapping(_mapping(stages.get("execution")).get("evidence"))
    fee = _mapping(_mapping(stages.get("fee")).get("evidence"))
    value = _mapping(_mapping(stages.get("value")).get("evidence"))
    token = str(exact.get("token_id") or "")
    generation = str(exact.get("capture_generation_id") or "")
    captured = _time(book.get("captured_at_utc"))
    if not station or not local_date or not card_id or not token or not generation:
        return None, "ECONOMIC_IDENTITY_INCOMPLETE"
    operator = _mapping(_mapping(stages.get("operator_card")).get("evidence"))
    reached = _mapping(_mapping(stages.get("reached")).get("evidence"))
    source = _mapping(_mapping(stages.get("source")).get("evidence"))
    if (
        str(operator.get("station") or "").upper() != station
        or str(operator.get("market_date") or "") != local_date
        or str(source.get("source_request_id") or "") != str(card.get("source_request_id") or "")
        or str(reached.get("reached_event_id") or "") != str(card.get("source_request_id") or "")
    ):
        return None, "CARD_ECONOMIC_IDENTITY_MISMATCH"
    if (
        generation != str(book.get("capture_generation_id") or "")
        or not book.get("book_hash")
        or captured is None
    ):
        return None, "CAUSAL_BOOK_IDENTITY_MISMATCH"
    if boundary is not None and captured <= boundary:
        return None, "CARD_NOT_AFTER_ACTIVATION_BOUNDARY"
    observations = [
        dict(row) for row in value.get("observations") or []
        if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
    ]
    if len(observations) != 1:
        return None, "FULL_CONTROL_VALUE_MISSING_OR_DUPLICATED"
    full = observations[0]
    if full.get("value_status") != "VALUE_PASS":
        return None, "FULL_CONTROL_VALUE_REJECTED"
    shares = _number(execution.get("shares"))
    gross = _number(execution.get("gross_book_cost_usd"))
    average = _number(execution.get("average_ask"))
    fee_usd = _number(fee.get("fee_usd"))
    total = _number(fee.get("total_cost_after_fee_usd"))
    if None in {shares, gross, average, fee_usd, total} or min(shares, gross, average, total) <= 0:
        return None, "FROZEN_EXECUTION_INCOMPLETE"
    if abs(float(gross) + float(fee_usd) - float(total)) > 1e-8:
        return None, "FROZEN_EXECUTION_ARITHMETIC_INVALID"
    economic_event_id = f"{station}|{local_date}"
    return {
        "card_id": card_id,
        "economic_event_id": economic_event_id,
        "station": station,
        "local_date": local_date,
        "source_request_id": card.get("source_request_id"),
        "reached_event_id": reached.get("reached_event_id"),
        "generation_id": generation,
        "token_id": token,
        "book_hash": book.get("book_hash"),
        "book_captured_at_utc": captured.isoformat(),
        "best_bid": book.get("best_bid"),
        "best_ask": book.get("best_ask"),
        "shares": shares,
        "average_ask": average,
        "gross_book_cost_usd": gross,
        "entry_fee_usd": fee_usd,
        "entry_total_cost_usd": total,
        "full_control": full,
    }, "ELIGIBLE_FULL_CONTROL_CARD"


def process_card(
    card: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process one card deterministically; never performs external IO."""
    _validate_state(state)
    mode, boundary = _contract_mode(contract)
    updated = deepcopy(dict(state))
    card_id = str(card.get("canary_card_id") or "")
    candidate, reason = _card_candidate(card, boundary if mode == "ACTIVE" else None)
    status = "OBSERVATION_ONLY"
    economic_action = "NONE"
    if card_id in set(updated["baseline_card_ids"]):
        reason = "PRE_ACTIVATION_BASELINE_CARD"
    elif card_id in set(updated["processed_card_ids"]):
        reason = "IDEMPOTENT_DUPLICATE"
    elif mode == "DISABLED":
        reason = "ACTIVATION_DISABLED" if candidate is not None else reason
    elif candidate is None:
        status = "REJECTED"
    elif candidate["economic_event_id"] in updated["owners"]:
        status, reason = "REJECTED", "STATION_DAY_OWNER_ALREADY_EXISTS"
    elif len(updated["positions"]) >= int(contract["maximum_new_positions"]):
        status, reason = "REJECTED", "SINGLE_NATURAL_CANARY_CAP_REACHED"
    else:
        owner_id = _digest({
            "contract_id": contract.get("contract_id"),
            "economic_event_id": candidate["economic_event_id"],
        })
        position_id = _digest({"owner_id": owner_id, "card_id": candidate["card_id"]})
        updated["owners"][candidate["economic_event_id"]] = owner_id
        updated["positions"][position_id] = {
            "position_id": position_id,
            "owner_id": owner_id,
            "status": "PAPER_FILLED",
            "model_role": "FULL_CONTROL",
            "comparison_model_role": "SIMPLIFIED_SHADOW",
            "comparison_economic_influence": False,
            **candidate,
            "realized_paper_tp_usd": None,
            "open_mark_usd": None,
            "official_settlement": None,
        }
        status, reason, economic_action = "ENTRY", "ONE_NATURAL_PAPER_CANARY_FILLED", "PAPER_ONLY"
    if card_id and card_id not in updated["processed_card_ids"]:
        updated["processed_card_ids"].append(card_id)
        updated["processed_card_ids"].sort()
    receipt = {
        "schema_version": RECEIPT_SCHEMA,
        "receipt_id": _digest({
            "contract_id": contract.get("contract_id"), "card_id": card_id,
            "reason": reason, "receipt_index": len(updated["receipts"]),
        }),
        "card_id": card_id, "status": status, "reason_code": reason,
        "economic_action": economic_action,
        "model_role": "FULL_CONTROL",
        "simplified_shadow_economic_influence": False,
    }
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _digest({k: v for k, v in updated.items() if k != "integrity_sha256"})
    return updated, receipt


def run_disabled_canaries(
    cards: Iterable[Mapping[str, Any]], contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Prove that prepared bridge observes two cards without economic mutation."""
    selected = list(cards)
    state = new_state()
    receipts = []
    for card in selected:
        state, receipt = process_card(card, state, contract)
        receipts.append(receipt)
    proven = (
        len(selected) == 2
        and len(state["owners"]) == 0
        and len(state["positions"]) == 0
        and all(row["economic_action"] == "NONE" for row in receipts)
    )
    return {
        "schema_version": "transition_natural_paper_bridge_disabled_canary_v1",
        "status": "PROVEN" if proven else "CONTRADICTED",
        "canary_count": len(selected),
        "owner_mutations": len(state["owners"]),
        "paper_position_mutations": len(state["positions"]),
        "receipts": receipts,
    }
