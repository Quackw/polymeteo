"""Shadow-only alternatives rejected solely by the station-day owner rule."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Mapping

from core.transition_natural_paper_bridge_v1 import (
    RECEIPT_SCHEMA as BRIDGE_RECEIPT_SCHEMA,
    card_candidate,
    validate_state as validate_bridge_state,
)
from core.transition_natural_paper_lifecycle_v1 import evaluate_book


SCHEMA_VERSION = "transition_owner_blocked_shadow_state_v1"
CONTRACT_SCHEMA = "transition_owner_blocked_shadow_contract_v1"
POSITION_SCHEMA = "transition_owner_blocked_shadow_position_v1"
REPORT_SCHEMA = "owner_rule_opportunity_cost_v1"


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
    return hashlib.sha256(payload.encode()).hexdigest()


def new_state() -> dict[str, Any]:
    state = {
        "schema_version": SCHEMA_VERSION,
        "processed_bridge_receipt_ids": [],
        "positions": {},
        "receipts": [],
    }
    state["integrity_sha256"] = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    return state


def validate_state(state: Mapping[str, Any]) -> None:
    if state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("OWNER_BLOCKED_SHADOW_STATE_SCHEMA_INVALID")
    expected = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    if state.get("integrity_sha256") != expected:
        raise ValueError("OWNER_BLOCKED_SHADOW_STATE_INTEGRITY_INVALID")


def validate_contract(contract: Mapping[str, Any]) -> datetime:
    safety = _mapping(contract.get("safety"))
    boundary = _time(contract.get("activated_at_utc"))
    if not (
        contract.get("schema_version") == CONTRACT_SCHEMA
        and contract.get("status") == "ACTIVE_OWNER_BLOCKED_SHADOW"
        and contract.get("owner_rule") == "ONE_STATION_DAY_ONE_ECONOMIC_OWNER_UNCHANGED"
        and contract.get("paper_entry_allowed") is False
        and contract.get("shadow_only") is True
        and boundary is not None
        and safety.get("main_owner_mutations") is False
        and safety.get("main_position_mutations") is False
        and safety.get("main_pnl_influence") is False
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("production_risk_enabled") is False
        and safety.get("telegram_sent") is False
    ):
        raise ValueError("OWNER_BLOCKED_SHADOW_CONTRACT_INVALID")
    return boundary


def _models(card: Mapping[str, Any]) -> dict[str, Any]:
    rows = _mapping(_mapping(_mapping(card.get("stages")).get("value")).get("evidence")).get("observations") or []
    return {
        str(row.get("model_role")): dict(row)
        for row in rows if isinstance(row, Mapping) and row.get("model_role")
    }


def process_blocked_card(
    card: Mapping[str, Any], bridge_receipt: Mapping[str, Any],
    main_state: Mapping[str, Any], shadow_state: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create an alternative only from an owner-only main bridge rejection."""
    boundary = validate_contract(contract)
    validate_bridge_state(main_state)
    validate_state(shadow_state)
    updated = deepcopy(dict(shadow_state))
    receipt_id = str(bridge_receipt.get("receipt_id") or "")
    card_id = str(card.get("canary_card_id") or "")
    status, reason = "OBSERVATION_ONLY", "NOT_OWNER_ONLY_BLOCKED"
    candidate = None
    if receipt_id and receipt_id in set(updated["processed_bridge_receipt_ids"]):
        reason = "IDEMPOTENT_BRIDGE_RECEIPT"
    elif not (
        bridge_receipt.get("schema_version") == BRIDGE_RECEIPT_SCHEMA
        and bridge_receipt.get("status") == "REJECTED"
        and bridge_receipt.get("reason_code") == "STATION_DAY_OWNER_ALREADY_EXISTS"
        and bridge_receipt.get("economic_action") == "NONE"
        and str(bridge_receipt.get("card_id") or "") == card_id
    ):
        reason = "NOT_OWNER_ONLY_BLOCKED"
    else:
        candidate, candidate_reason = card_candidate(card, boundary)
        if candidate is None:
            status, reason = "REJECTED", candidate_reason
        elif (
            str(bridge_receipt.get("source_request_id") or "") != str(candidate["source_request_id"])
            or str(bridge_receipt.get("economic_event_id") or "") != candidate["economic_event_id"]
        ):
            status, reason = "REJECTED", "BRIDGE_RECEIPT_CANDIDATE_IDENTITY_MISMATCH"
        else:
            owner_id = str(_mapping(main_state.get("owners")).get(candidate["economic_event_id"]) or "")
            owners = [
                dict(row) for row in _mapping(main_state.get("positions")).values()
                if isinstance(row, Mapping) and str(row.get("owner_id") or "") == owner_id
            ]
            if not owner_id or len(owners) != 1 or str(bridge_receipt.get("blocked_owner_id") or "") != owner_id:
                status, reason = "REJECTED", "ACTUAL_OWNER_IDENTITY_NOT_PROVEN"
            else:
                event_positions = [
                    row for row in updated["positions"].values()
                    if row.get("economic_event_id") == candidate["economic_event_id"]
                ]
                rank = len(event_positions) + 1
                stages = _mapping(card.get("stages"))
                reached = _mapping(_mapping(stages.get("reached")).get("evidence"))
                exact = _mapping(_mapping(stages.get("exact_next")).get("evidence"))
                position_id = _digest({"contract_id": contract.get("contract_id"), "bridge_receipt_id": receipt_id})
                updated["positions"][position_id] = {
                    "schema_version": POSITION_SCHEMA,
                    "position_id": position_id,
                    "status": "SHADOW_FILLED",
                    "blocked_rank": rank,
                    "actual_owner_id": owner_id,
                    "actual_owner_position_id": owners[0].get("position_id"),
                    "bridge_receipt_id": receipt_id,
                    **candidate,
                    "reached_value": reached.get("reached_value"),
                    "target_bucket_label": exact.get("bucket_label"),
                    "target_bucket_native_value": exact.get("bucket_native_value"),
                    "model_observations": _models(card),
                    "realized_shadow_tp_usd": None,
                    "open_shadow_mark_usd": None,
                    "official_settlement": None,
                    "next_reached": None,
                    "exact_bucket_settled": None,
                    "eligible_for_main_proof_pnl": False,
                }
                status, reason = "SHADOW_ENTRY", "OWNER_BLOCKED_SHADOW_CREATED"
    if receipt_id and receipt_id not in updated["processed_bridge_receipt_ids"]:
        updated["processed_bridge_receipt_ids"].append(receipt_id)
        updated["processed_bridge_receipt_ids"].sort()
    shadow_receipt = {
        "schema_version": "transition_owner_blocked_shadow_receipt_v1",
        "receipt_id": _digest({"source_receipt": receipt_id, "reason": reason}),
        "source_bridge_receipt_id": receipt_id,
        "card_id": card_id,
        "status": status,
        "reason_code": reason,
        "economic_action": "NONE",
        "main_owner_mutations": 0,
        "main_position_mutations": 0,
        "live_order_mutations": 0,
    }
    updated["receipts"].append(shadow_receipt)
    updated["integrity_sha256"] = _digest({k: v for k, v in updated.items() if k != "integrity_sha256"})
    return updated, shadow_receipt


def evaluate_shadow_book(
    position: Mapping[str, Any], book: Mapping[str, Any], lifecycle_contract: Mapping[str, Any],
    *, observed_at_utc: str,
) -> dict[str, Any]:
    """Use the ordinary exact-token paper lifecycle without granting main authority."""
    adapted = dict(position)
    adapted["status"] = "OPEN" if position.get("status") == "SHADOW_OPEN" else "PAPER_FILLED"
    adapted["owner_id"] = position.get("actual_owner_id")
    result = evaluate_book(adapted, book, lifecycle_contract, observed_at_utc=observed_at_utc)
    result.update({
        "schema_version": "transition_owner_blocked_shadow_lifecycle_evaluation_v1",
        "shadow_only": True,
        "economic_action": "NONE",
        "main_pnl_influence": False,
    })
    event = result.get("lifecycle_event")
    if isinstance(event, dict):
        event["proof_status"] = "PROVEN_OWNER_BLOCKED_SHADOW_LIFECYCLE"
        event["economic_action"] = "NONE"
    return result


def process_lifecycle_event(
    event: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_contract(contract)
    validate_state(state)
    updated = deepcopy(dict(state))
    position_id = str(event.get("position_id") or "")
    event_id = str(event.get("event_id") or "")
    position = _mapping(updated["positions"].get(position_id))
    event_type = str(event.get("event_type") or "")
    status, reason = "REJECTED", "SHADOW_LIFECYCLE_REJECTED"
    known = {eid for row in updated["positions"].values() for eid in row.get("lifecycle_event_ids", [])}
    if event_id in known:
        status, reason = "OBSERVATION_ONLY", "IDEMPOTENT_SHADOW_LIFECYCLE_EVENT"
    elif not event_id or not position:
        reason = "SHADOW_POSITION_OR_EVENT_MISSING"
    elif str(event.get("token_id") or "") != str(position.get("token_id") or ""):
        reason = "SHADOW_LIFECYCLE_TOKEN_MISMATCH"
    elif event_type in {"MARK", "TP_EXIT"} and event.get("proof_status") != "PROVEN_OWNER_BLOCKED_SHADOW_LIFECYCLE":
        reason = "SHADOW_EXECUTION_NOT_PROVEN"
    elif event_type in {"MARK", "TP_EXIT"}:
        proceeds = _number(event.get("net_executable_proceeds_usd"))
        if proceeds is None or proceeds < 0:
            reason = "SHADOW_EXECUTABLE_PROCEEDS_MISSING"
        else:
            mutable = updated["positions"][position_id]
            pnl = proceeds - float(mutable["entry_total_cost_usd"])
            mutable.setdefault("lifecycle_event_ids", []).append(event_id)
            if event_type == "MARK":
                mutable["status"] = "SHADOW_OPEN"
                mutable["open_shadow_mark_usd"] = pnl
                reason = "SHADOW_OPEN_EXECUTABLE_MARK_RECORDED"
            else:
                mutable["status"] = "SHADOW_CLOSED_TP"
                mutable["open_shadow_mark_usd"] = None
                mutable["realized_shadow_tp_usd"] = pnl
                reason = "SHADOW_EXECUTABLE_TP_RECORDED"
            status = "PROVEN"
    elif event_type == "NEXT_REACHED":
        if event.get("source_proven") is not True:
            reason = "NEXT_REACHED_SOURCE_NOT_PROVEN"
        else:
            mutable = updated["positions"][position_id]
            mutable.setdefault("lifecycle_event_ids", []).append(event_id)
            mutable["next_reached"] = True
            status, reason = "PROVEN", "SHADOW_NEXT_REACHED_RECORDED"
    elif event_type == "OFFICIAL_CLOSEOUT":
        winner = str(event.get("winner_token_id") or "")
        if not winner or event.get("source_finalized") is not True:
            reason = "SHADOW_OFFICIAL_RESULT_NOT_FINALIZED"
        else:
            mutable = updated["positions"][position_id]
            exact = winner == mutable["token_id"]
            payout = float(mutable["shares"]) if exact else 0.0
            mutable.setdefault("lifecycle_event_ids", []).append(event_id)
            mutable["exact_bucket_settled"] = exact
            mutable["official_settlement"] = {
                "winner_token_id": winner,
                "source_finalized": True,
                "official_hold_result_usd": payout - float(mutable["entry_total_cost_usd"]),
                "at_utc": event.get("at_utc"),
            }
            if mutable.get("realized_shadow_tp_usd") is None:
                mutable["status"] = "SHADOW_CLOSED_OFFICIAL"
                mutable["open_shadow_mark_usd"] = None
            status, reason = "PROVEN", "SHADOW_OFFICIAL_CLOSEOUT_RECORDED_SEPARATELY"
    else:
        reason = "SHADOW_LIFECYCLE_EVENT_TYPE_INVALID"
    receipt = {
        "schema_version": "transition_owner_blocked_shadow_lifecycle_receipt_v1",
        "event_id": event_id,
        "position_id": position_id,
        "status": status,
        "reason_code": reason,
        "economic_action": "NONE",
        "main_pnl_influence": False,
        "live_order_mutations": 0,
    }
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _digest({k: v for k, v in updated.items() if k != "integrity_sha256"})
    return updated, receipt


def build_opportunity_cost(main_state: Mapping[str, Any], shadow_state: Mapping[str, Any]) -> dict[str, Any]:
    validate_bridge_state(main_state)
    validate_state(shadow_state)
    main = list(_mapping(main_state.get("positions")).values())
    shadow = list(_mapping(shadow_state.get("positions")).values())

    def metrics(rows: list[Mapping[str, Any]], realized_key: str, mark_key: str) -> dict[str, Any]:
        realized = [v for row in rows if (v := _number(row.get(realized_key))) is not None]
        marks = [v for row in rows if (v := _number(row.get(mark_key))) is not None]
        official = [
            v for row in rows
            if (v := _number(_mapping(row.get("official_settlement")).get("official_hold_result_usd"))) is not None
        ]
        return {
            "count": len(rows),
            "realized_tp_count": len(realized), "realized_tp_usd": sum(realized),
            "open_mark_count": len(marks), "open_mark_usd": sum(marks),
            "official_settlement_count": len(official), "official_hold_result_usd": sum(official),
        }

    first = [row for row in shadow if int(row.get("blocked_rank") or 0) == 1]
    later = [row for row in shadow if int(row.get("blocked_rank") or 0) >= 2]
    return {
        "schema_version": REPORT_SCHEMA,
        "station_days_with_owner": len(_mapping(main_state.get("owners"))),
        "station_days_with_blocked_shadow": len({row.get("economic_event_id") for row in shadow}),
        "blocked_shadow_count": len(shadow),
        "executable_tp_count": sum(row.get("realized_shadow_tp_usd") is not None for row in shadow),
        "next_reached_count": sum(row.get("next_reached") is True for row in shadow),
        "exact_bucket_settled_count": sum(row.get("exact_bucket_settled") is True for row in shadow),
        "owner": metrics(main, "realized_paper_tp_usd", "open_mark_usd"),
        "blocked_1": metrics(first, "realized_shadow_tp_usd", "open_shadow_mark_usd"),
        "blocked_2_plus": metrics(later, "realized_shadow_tp_usd", "open_shadow_mark_usd"),
        "overlapping_shadow_included_in_strategy_profit": False,
        "main_proof_pnl_changed": False,
        "live_order_mutations": 0,
    }
