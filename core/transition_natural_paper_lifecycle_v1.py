"""Exact-token lifecycle evaluation for Transition V2 natural paper positions.

This module never selects a market, token, bucket, entry, or owner.  It only
turns a fresh book for the position's already frozen token into either an
executable open mark or the frozen TP25 paper exit.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Mapping

from core.degree_transition_shadow_contract import taker_fee


CONTRACT_SCHEMA = "transition_natural_paper_lifecycle_contract_v1"
REPORT_SCHEMA = "transition_natural_paper_lifecycle_evaluation_v1"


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


def validate_contract(contract: Mapping[str, Any]) -> tuple[datetime, float, float]:
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("LIFECYCLE_CONTRACT_SCHEMA_INVALID")
    safety = _mapping(contract.get("safety"))
    if not (
        contract.get("status") == "ACTIVE_EXACT_TOKEN_PAPER_LIFECYCLE"
        and contract.get("paper_only") is True
        and contract.get("book_policy") == "FETCH_CURRENT_EXACT_POSITION_TOKEN_ONLY_NO_FALLBACK"
        and contract.get("exit_policy") == "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1"
        and safety.get("entry_influence") is False
        and safety.get("owner_influence") is False
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("production_risk_enabled") is False
        and safety.get("telegram_decision_influence") is False
    ):
        raise ValueError("LIFECYCLE_CONTRACT_SAFETY_INVALID")
    boundary = _time(contract.get("activated_at_utc"))
    fee_rate = _number(contract.get("fee_rate"))
    tp_return = _number(contract.get("take_profit_return_fraction"))
    if boundary is None or fee_rate is None or not 0 <= fee_rate <= 1:
        raise ValueError("LIFECYCLE_CONTRACT_ECONOMICS_INVALID")
    if tp_return is None or tp_return != 0.25:
        raise ValueError("LIFECYCLE_TP_POLICY_CHANGED")
    return boundary, fee_rate, tp_return


def _levels(raw: Any) -> list[tuple[float, float]]:
    levels = []
    for row in raw if isinstance(raw, list) else []:
        price = _number(_mapping(row).get("price"))
        size = _number(_mapping(row).get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append((price, size))
    return sorted(levels, key=lambda row: row[0], reverse=True)


def _fill_bids(raw: Any, shares: float) -> dict[str, Any] | None:
    remaining = shares
    gross = 0.0
    used = []
    for price, available in _levels(raw):
        taken = min(remaining, available)
        gross += taken * price
        remaining -= taken
        used.append({"price": price, "shares": taken})
        if remaining <= 1e-9:
            break
    if shares <= 0 or remaining > 1e-9:
        return None
    return {
        "shares": shares,
        "gross_proceeds_usd": gross,
        "average_bid": gross / shares,
        "levels_used": used,
    }


def evaluate_book(
    position: Mapping[str, Any], book: Mapping[str, Any],
    contract: Mapping[str, Any], *, observed_at_utc: str,
) -> dict[str, Any]:
    """Evaluate one fresh exact-token book without mutating paper state."""
    boundary, fee_rate, tp_return = validate_contract(contract)
    position_id = str(position.get("position_id") or "")
    token = str(position.get("token_id") or "")
    observed = _time(observed_at_utc)
    captured = _time(book.get("captured_at_utc"))
    base = {
        "schema_version": REPORT_SCHEMA,
        "position_id": position_id,
        "station": position.get("station"),
        "local_date": position.get("local_date"),
        "generation_id": position.get("generation_id"),
        "token_id": token,
        "observed_at_utc": observed_at_utc,
        "live_order_mutations": 0,
        "entry_mutations": 0,
        "owner_mutations": 0,
    }
    reason = None
    if not position_id or not token or position.get("status") not in {"PAPER_FILLED", "OPEN"}:
        reason = "POSITION_NOT_OPEN_OR_IDENTITY_MISSING"
    elif observed is None or captured is None or captured < boundary or captured > observed:
        reason = "CURRENT_BOOK_CLOCK_INVALID"
    elif str(book.get("token_id") or "") != token:
        reason = "CURRENT_BOOK_TOKEN_MISMATCH"
    elif str(book.get("asset_id") or "") != token:
        reason = "CURRENT_BOOK_ASSET_ID_MISMATCH"
    elif not str(book.get("book_hash") or ""):
        reason = "CURRENT_BOOK_HASH_MISSING"
    elif _number(book.get("min_order_size")) is None:
        reason = "CURRENT_BOOK_MIN_ORDER_SIZE_MISSING"
    elif _number(book.get("tick_size")) is None:
        reason = "CURRENT_BOOK_TICK_SIZE_MISSING"
    shares = _number(position.get("shares"))
    entry_cost = _number(position.get("entry_total_cost_usd"))
    if reason is None and (shares is None or shares <= 0 or entry_cost is None or entry_cost <= 0):
        reason = "POSITION_EXECUTION_IDENTITY_MISSING"
    fill = _fill_bids(book.get("bids"), float(shares or 0)) if reason is None else None
    if reason is None and fill is None:
        reason = "CURRENT_BOOK_FULL_BID_DEPTH_INSUFFICIENT"
    if reason is not None:
        return {**base, "status": "NEEDS_EVIDENCE", "reason_code": reason,
                "book_hash": book.get("book_hash"), "book_captured_at_utc": book.get("captured_at_utc")}

    assert fill is not None and shares is not None and entry_cost is not None
    fee = taker_fee(shares, float(fill["average_bid"]), fee_rate)
    net = float(fill["gross_proceeds_usd"]) - fee
    pnl = net - entry_cost
    return_fraction = pnl / entry_cost
    event_type = "TP_EXIT" if return_fraction + 1e-9 >= tp_return else "MARK"
    evidence = {
        "book_hash": book.get("book_hash"),
        "book_captured_at_utc": book.get("captured_at_utc"),
        "book_age_seconds": (observed - captured).total_seconds(),
        "best_bid": _levels(book.get("bids"))[0][0],
        "bids": book.get("bids"),
        "min_order_size": _number(book.get("min_order_size")),
        "tick_size": _number(book.get("tick_size")),
        **fill,
        "exit_fee_usd": fee,
        "net_executable_proceeds_usd": net,
        "paper_pnl_usd": pnl,
        "return_fraction_after_costs": return_fraction,
        "exit_policy": "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1",
    }
    event_id = _digest({"position_id": position_id, "event_type": event_type,
                        "book_hash": book.get("book_hash")})
    return {
        **base, "status": "PROVEN", "reason_code": (
            "EXECUTABLE_TP25_REACHED" if event_type == "TP_EXIT"
            else "OPEN_EXECUTABLE_MARK_AVAILABLE"
        ),
        "lifecycle_event": {
            "event_id": event_id,
            "event_type": event_type,
            "position_id": position_id,
            "owner_id": position.get("owner_id"),
            "token_id": token,
            "at_utc": observed_at_utc,
            "proof_status": "PROVEN_EXISTING_PAPER_LIFECYCLE",
            "net_executable_proceeds_usd": net,
            "evidence": evidence,
        },
    }
