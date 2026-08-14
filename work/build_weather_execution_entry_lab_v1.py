#!/usr/bin/env python3
"""Prospective paper execution laboratory for selected weather exposures.

The laboratory compares three entry mechanics over the same frozen selector:
an immediate taker sweep, one post-only maker limit, and a three-level post-only
ladder.  It never submits an order.  Maker fills require a later order-book
snapshot that either trades through the limit or proves enough executable ask
size to clear the frozen queue ahead.  Existing selector rows are seeded on
explicit initialization and are never backfilled.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Mapping

from core.degree_transition_shadow_contract import taker_fee


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "weather_execution_entry_lab_contract_v1"
STATE_SCHEMA = "weather_execution_entry_lab_state_v1"
REPORT_SCHEMA = "weather_execution_entry_lab_report_v1"
SELECTOR_SCHEMA = "weather_reprice_selector_report_v2"
ATOMIC_SCHEMA = "atomic_probability_passport_v1"
POLICIES = ("TAKER_NOW", "MAKER_JOIN_BID", "LIMIT_LADDER")
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def sha256_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(incoming, path)


def read_contract(path: Path) -> dict[str, Any]:
    value = read_json(path)
    if not isinstance(value, dict) or value.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("execution contract schema mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("execution safety contract mismatch")
    if tuple(value.get("policies") or ()) != POLICIES:
        raise ValueError("execution policies mismatch")
    for key in (
        "stake_usd", "fee_rate", "maximum_selection_age_seconds",
        "maximum_book_age_seconds", "maker_ttl_seconds",
    ):
        parsed = number(value.get(key))
        if parsed is None or parsed <= 0:
            raise ValueError(f"{key} invalid")
    if float(value["fee_rate"]) != 0.05:
        raise ValueError("canonical fee rate must remain 0.05")
    weights = (value.get("ladder") or {}).get("cash_weights") or []
    levels = (value.get("ladder") or {}).get("levels") or []
    if len(weights) != 3 or len(levels) != 3 or abs(sum(map(float, weights)) - 1.0) > 1e-9:
        raise ValueError("ladder contract invalid")
    return value


def selector_id(selection: Mapping[str, Any]) -> str:
    return sha256_json({
        "entry_group_id": selection.get("entry_group_id"),
        "exposure_key": selection.get("exposure_key"),
        "selector_lane": selection.get("selector_lane"),
    })


def initialize_state(
    selector: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    processed = [selector_id(row) for row in selector.get("selections") or []]
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": contract["cohort_id"],
        "contract_sha256": sha256_json(contract),
        "activation_boundary_utc": reference.isoformat(),
        "initialized_at_utc": reference.isoformat(),
        "updated_at_utc": reference.isoformat(),
        "processed_selector_ids": sorted(set(processed)),
        "evaluations": [],
        "policy_groups": {},
        "safety": dict(SAFETY),
    }


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("execution state schema mismatch; initialize explicitly")
    if state.get("cohort_id") != contract.get("cohort_id"):
        raise ValueError("execution cohort mismatch")
    if state.get("contract_sha256") != sha256_json(contract):
        raise ValueError("execution contract changed; start a new cohort")
    if state.get("safety") != SAFETY:
        raise ValueError("execution state safety mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("execution activation boundary missing")
    if not isinstance(state.get("processed_selector_ids"), list):
        raise ValueError("processed selector ids invalid")
    if not isinstance(state.get("policy_groups"), Mapping):
        raise ValueError("policy groups invalid")


def _event_identity(event: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(event.get("icao") or "").upper(),
        str(event.get("local_date") or ""),
        str(event.get("event_slug") or ""),
    )


def _exact_event(atomic: Mapping[str, Any], selection: Mapping[str, Any]) -> Mapping[str, Any] | None:
    wanted = (
        str(selection.get("station") or "").upper(),
        str(selection.get("local_date") or ""),
        str(selection.get("event_slug") or ""),
    )
    rows = [
        row for row in atomic.get("events") or []
        if isinstance(row, Mapping) and _event_identity(row) == wanted
    ]
    return rows[0] if len(rows) == 1 else None


def _exact_quote(
    event: Mapping[str, Any], selection: Mapping[str, Any], generation: str,
) -> Mapping[str, Any] | None:
    wanted_token = str(selection.get("token_id") or "")
    wanted_side = str(selection.get("side") or "").upper()
    matches: dict[tuple[str, str], Mapping[str, Any]] = {}
    for section in ("market_ladder", "retained_position_quotes"):
        for row in event.get(section) or []:
            if not isinstance(row, Mapping):
                continue
            if str(row.get("token_id") or "") != wanted_token:
                continue
            if str(row.get("side") or "").upper() != wanted_side:
                continue
            if str(row.get("capture_generation_id") or "") != generation:
                continue
            key = (str(row.get("book_hash") or ""), str(row.get("captured_at_utc") or ""))
            matches[key] = row
    return next(iter(matches.values())) if len(matches) == 1 else None


def _book_context(
    atomic: Mapping[str, Any], selection: Mapping[str, Any], *, reference: datetime,
    maximum_age_seconds: float,
) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    generation = str(atomic.get("capture_generation_id") or "")
    captured = parse_time(atomic.get("captured_at_utc"))
    event = _exact_event(atomic, selection)
    if not generation or captured is None:
        reasons.append("atomic_identity_missing")
    elif captured > reference or (reference - captured).total_seconds() > maximum_age_seconds:
        reasons.append("atomic_snapshot_stale_or_future")
    if atomic.get("snapshot_status") != "complete":
        reasons.append("atomic_snapshot_incomplete")
    if event is None:
        reasons.append("exact_event_missing_or_duplicate")
    elif str(event.get("capture_generation_id") or "") != generation:
        reasons.append("event_generation_mismatch")
    elif event.get("source_status") != "complete":
        reasons.append("event_source_incomplete")
    quote = _exact_quote(event, selection, generation) if event is not None else None
    if quote is None:
        reasons.append("exact_quote_missing_or_duplicate")
    quote_time = parse_time(quote.get("captured_at_utc")) if quote else None
    entry_time = parse_time(selection.get("entry_at_utc"))
    if quote_time is None or entry_time is None or quote_time < entry_time:
        reasons.append("quote_not_causal_after_selection")
    elif quote_time > reference or (reference - quote_time).total_seconds() > maximum_age_seconds:
        reasons.append("quote_stale_or_future")
    if reasons:
        return None, sorted(set(reasons))
    assert quote is not None and event is not None and quote_time is not None
    return {
        "generation": generation,
        "captured_at_utc": quote_time.isoformat(),
        "event": event,
        "quote": quote,
    }, []


def _levels(rows: Any, *, reverse: bool) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for row in rows or []:
        if isinstance(row, Mapping):
            price = number(row.get("price"))
            size = number(row.get("size"))
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            price, size = number(row[0]), number(row[1])
        else:
            continue
        if price is not None and size is not None and 0 < price < 1 and size > 0:
            result.append((price, size))
    return sorted(result, key=lambda row: row[0], reverse=reverse)


def sweep_cash(asks: Any, cash: float) -> dict[str, Any] | None:
    remaining = cash
    shares = 0.0
    cost = 0.0
    for price, available in _levels(asks, reverse=False):
        take = min(available, remaining / price)
        shares += take
        spent = take * price
        cost += spent
        remaining -= spent
        if remaining <= 1e-9:
            break
    if remaining > 1e-6 or shares <= 0:
        return None
    average = cost / shares
    fee = taker_fee(shares, average, 0.05)
    return {"shares": shares, "cash_usd": cost, "average_price": average, "fee_usd": fee}


def sweep_shares(bids: Any, shares: float) -> dict[str, Any] | None:
    remaining = shares
    proceeds = 0.0
    for price, available in _levels(bids, reverse=True):
        take = min(available, remaining)
        proceeds += take * price
        remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-6:
        return None
    average = proceeds / shares
    fee = taker_fee(shares, average, 0.05)
    return {"gross_proceeds_usd": proceeds, "average_price": average, "fee_usd": fee}


def _minimum_order(quote: Mapping[str, Any]) -> float | None:
    value = number(quote.get("order_min_size"))
    return value if value is not None and value > 0 else None


def _tick(quote: Mapping[str, Any]) -> float | None:
    value = number(quote.get("min_tick"))
    return value if value is not None and 0 < value <= 0.1 else None


def _queue_ahead(quote: Mapping[str, Any], price: float) -> float:
    return sum(size for level, size in _levels(quote.get("bids_top"), reverse=True) if abs(level - price) <= 1e-9)


def _limit_leg(policy: str, cash: float, price: float, quote: Mapping[str, Any], reference: datetime, ttl: float) -> dict[str, Any]:
    shares = cash / price
    return {
        "leg_id": sha256_json({"policy": policy, "cash": cash, "price": price, "placed": reference.isoformat()}),
        "status": "RESTING",
        "placed_at_utc": reference.isoformat(),
        "expires_at_utc": (reference + timedelta(seconds=ttl)).isoformat(),
        "limit_price": price,
        "intended_cash_usd": cash,
        "requested_shares": shares,
        "queue_ahead_shares": _queue_ahead(quote, price),
        "fill": None,
        "fee_assumption": "conservative_taker_fee_until_maker_schedule_proven",
    }


def _ladder_prices(quote: Mapping[str, Any]) -> list[float] | None:
    bid = number(quote.get("best_bid"))
    ask = number(quote.get("best_ask"))
    tick = _tick(quote)
    if bid is None or ask is None or tick is None or not 0 < bid < ask < 1:
        return None
    cap = ask - tick
    midpoint = math.floor(((bid + ask) / 2) / tick + 1e-9) * tick
    prices = [bid, min(cap, bid + tick), min(cap, midpoint)]
    prices = [round(row, 10) for row in prices]
    return prices if len(set(prices)) == 3 and all(bid <= row < ask for row in prices) else None


def create_policy_group(
    selection: Mapping[str, Any], context: Mapping[str, Any], contract: Mapping[str, Any],
    *, reference: datetime,
) -> dict[str, Any]:
    quote = context["quote"]
    stake = float(contract["stake_usd"])
    minimum = _minimum_order(quote)
    policies: dict[str, Any] = {}
    taker = sweep_cash(quote.get("asks_top"), stake)
    if taker is None or minimum is None or taker["shares"] < minimum:
        policies["TAKER_NOW"] = {"status": "REJECTED", "reason": "taker_depth_or_minimum_not_proven", "legs": []}
    else:
        policies["TAKER_NOW"] = {
            "status": "FILLED", "reason": None,
            "legs": [{
                "status": "FILLED", "placed_at_utc": reference.isoformat(),
                "filled_at_utc": reference.isoformat(), "fill_proof": "same_snapshot_taker_sweep",
                "requested_shares": taker["shares"], "fill": taker,
            }],
        }
    bid = number(quote.get("best_bid"))
    if bid is None or minimum is None or stake / bid < minimum:
        policies["MAKER_JOIN_BID"] = {"status": "REJECTED", "reason": "two_sided_book_or_minimum_not_proven", "legs": []}
    else:
        policies["MAKER_JOIN_BID"] = {
            "status": "RESTING", "reason": None,
            "legs": [_limit_leg("MAKER_JOIN_BID", stake, bid, quote, reference, float(contract["maker_ttl_seconds"]))],
        }
    prices = _ladder_prices(quote)
    weights = list(map(float, contract["ladder"]["cash_weights"]))
    if prices is None or minimum is None or any(stake * weight / price < minimum for weight, price in zip(weights, prices)):
        policies["LIMIT_LADDER"] = {"status": "REJECTED", "reason": "three_post_only_levels_or_minimum_not_proven", "legs": []}
    else:
        policies["LIMIT_LADDER"] = {
            "status": "RESTING", "reason": None,
            "legs": [
                _limit_leg("LIMIT_LADDER", stake * weight, price, quote, reference, float(contract["maker_ttl_seconds"]))
                for weight, price in zip(weights, prices)
            ],
        }
    return {
        "execution_group_id": sha256_json({"cohort": contract["cohort_id"], "selector": selector_id(selection)}),
        "selector_id": selector_id(selection),
        "selection": dict(selection),
        "placed_generation_id": context["generation"],
        "placed_book_at_utc": context["captured_at_utc"],
        "created_at_utc": reference.isoformat(),
        "policies": policies,
        "safety": dict(SAFETY),
    }


def _ask_size_at_or_below(quote: Mapping[str, Any], limit: float) -> float:
    return sum(size for price, size in _levels(quote.get("asks_top"), reverse=False) if price <= limit + 1e-9)


def _update_limit_leg(leg: dict[str, Any], quote: Mapping[str, Any], *, reference: datetime) -> None:
    if leg.get("status") != "RESTING":
        return
    expires = parse_time(leg.get("expires_at_utc"))
    if expires is None or reference >= expires:
        leg["status"] = "EXPIRED_UNFILLED"
        leg["closed_at_utc"] = reference.isoformat()
        return
    limit = float(leg["limit_price"])
    best_ask = number(quote.get("best_ask"))
    requested = float(leg["requested_shares"])
    queue = float(leg["queue_ahead_shares"])
    proof = None
    if best_ask is not None and best_ask < limit - 1e-9:
        proof = "later_book_traded_through_limit"
    # A touch at the limit is not a fill: snapshots expose neither traded
    # volume nor our exact queue position.  Only a strict trade-through is
    # accepted as conservative maker-fill evidence.
    if proof:
        fee = taker_fee(requested, limit, 0.05)
        leg.update({
            "status": "FILLED", "filled_at_utc": reference.isoformat(),
            "fill_proof": proof,
            "fill": {
                "shares": requested, "cash_usd": requested * limit,
                "average_price": limit, "fee_usd": fee,
            },
        })


def _policy_status(legs: list[Mapping[str, Any]]) -> str:
    statuses = [str(row.get("status")) for row in legs]
    if not statuses:
        return "REJECTED"
    if all(row == "FILLED" for row in statuses):
        return "FILLED"
    if any(row == "RESTING" for row in statuses):
        return "PARTIAL_FILL_RESTING" if any(row == "FILLED" for row in statuses) else "RESTING"
    if any(row == "FILLED" for row in statuses):
        return "PARTIAL_FILL_EXPIRED"
    if statuses and all(row.startswith("CANCELLED_") for row in statuses):
        return statuses[0] if len(set(statuses)) == 1 else "CANCELLED"
    return "EXPIRED_UNFILLED"


def _official_receipt(selection: Mapping[str, Any]) -> Mapping[str, Any] | None:
    hold = (selection.get("policy_status") or {}).get("HOLD_OFFICIAL") or {}
    official = hold.get("official_settlement") if isinstance(hold, Mapping) else None
    return official if isinstance(official, Mapping) and official.get("status") == "PROVEN" else None


def _current_token_probability(event: Mapping[str, Any], selection: Mapping[str, Any]) -> float | None:
    surface = event.get("probability_surface")
    if not isinstance(surface, Mapping) or surface.get("status") != "available":
        return None
    label = str(selection.get("bucket_label") or "")
    matches = [row for row in surface.get("rows") or [] if isinstance(row, Mapping) and str(row.get("bucket_label") or "") == label]
    if len(matches) != 1:
        return None
    value = number(matches[0].get("probability"))
    if value is None or not 0 <= value <= 1:
        return None
    return 1.0 - value if str(selection.get("side") or "").upper() == "NO" else value


def _cancel_resting(policy: dict[str, Any], reason: str, reference: datetime) -> None:
    for leg in policy.get("legs") or []:
        if leg.get("status") == "RESTING":
            leg["status"] = reason
            leg["closed_at_utc"] = reference.isoformat()


def update_group(
    group: dict[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime,
) -> None:
    selection = group["selection"]
    context, reasons = _book_context(
        atomic, selection, reference=reference,
        maximum_age_seconds=float(contract["maximum_book_age_seconds"]),
    )
    official = _official_receipt(selection)
    current_probability = _current_token_probability(context["event"], selection) if context is not None else None
    frozen_probability = number(selection.get("raw_weather_probability"))
    probability_drift = (
        abs(current_probability - frozen_probability)
        if current_probability is not None and frozen_probability is not None else None
    )
    for policy in group["policies"].values():
        if policy.get("status") == "REJECTED":
            continue
        if context is None:
            _cancel_resting(policy, "CANCELLED_EVIDENCE_UNAVAILABLE", reference)
            policy["cancellation_reasons"] = reasons
        elif official is not None:
            _cancel_resting(policy, "CANCELLED_OFFICIAL_SETTLEMENT", reference)
        elif probability_drift is not None and probability_drift > float(contract["maximum_probability_drift_before_cancel"]):
            _cancel_resting(policy, "CANCELLED_MODEL_PROBABILITY_DRIFT", reference)
            policy["cancellation_probability"] = {
                "frozen": frozen_probability,
                "current": current_probability,
                "absolute_drift": probability_drift,
            }
        if context is not None:
            for leg in policy.get("legs") or []:
                _update_limit_leg(leg, context["quote"], reference=reference)
        policy["status"] = _policy_status(policy.get("legs") or [])
        fills = [row["fill"] for row in policy.get("legs") or [] if row.get("status") == "FILLED" and isinstance(row.get("fill"), Mapping)]
        shares = sum(float(row["shares"]) for row in fills)
        entry_cash = sum(float(row["cash_usd"]) + float(row["fee_usd"]) for row in fills)
        policy["filled_shares"] = shares
        policy["entry_cash_after_fee_usd"] = entry_cash
        if not fills:
            policy["mark"] = None
            continue
        if official is not None:
            payout = number(official.get("payout_usd_per_share"))
            if payout is None:
                hold_pnl = number(official.get("hold_pnl_after_entry_costs_usd"))
                selected_shares = number(selection.get("shares"))
                selected_cost = number(selection.get("entry_total_cost_usd"))
                payout = (hold_pnl + selected_cost) / selected_shares if hold_pnl is not None and selected_shares else None
            if payout is not None and 0 <= payout <= 1:
                policy["official_close"] = {
                    "status": "PROVEN", "payout_usd_per_share": payout,
                    "pnl_usd": shares * payout - entry_cash,
                    "source": dict(official),
                }
        if context is None:
            policy["mark"] = {"status": "NO_FRESH_BOOK", "reasons": reasons, "pnl_usd": None}
            continue
        exit_fill = sweep_shares(context["quote"].get("bids_top"), shares)
        if exit_fill is None:
            policy["mark"] = {
                "status": "NO_BUYER_CONSERVATIVE_ZERO",
                "pnl_usd": -entry_cash,
                "book_at_utc": context["captured_at_utc"],
            }
        else:
            net = exit_fill["gross_proceeds_usd"] - exit_fill["fee_usd"]
            policy["mark"] = {
                "status": "EXECUTABLE_BID", "pnl_usd": net - entry_cash,
                "exit": exit_fill, "book_at_utc": context["captured_at_utc"],
            }
    group["updated_at_utc"] = reference.isoformat()


def process_cycle(
    selector: Mapping[str, Any], atomic: Mapping[str, Any], state: Mapping[str, Any],
    contract: Mapping[str, Any], *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_state(state, contract)
    processed = set(map(str, state["processed_selector_ids"]))
    groups = {str(key): dict(value) for key, value in state["policy_groups"].items()}
    evaluations = list(state.get("evaluations") or [])
    current_selections = {
        selector_id(row): row for row in selector.get("selections") or []
        if isinstance(row, Mapping)
    }
    boundary = parse_time(state["activation_boundary_utc"])
    assert boundary is not None
    for selection in selector.get("selections") or []:
        if not isinstance(selection, Mapping):
            continue
        sid = selector_id(selection)
        if sid in processed:
            continue
        selected_at = parse_time(selection.get("entry_at_utc"))
        reasons: list[str] = []
        if selected_at is None or selected_at <= boundary:
            reasons.append("pre_activation_or_missing_selection_time")
        elif selected_at > reference or (reference - selected_at).total_seconds() > float(contract["maximum_selection_age_seconds"]):
            reasons.append("selection_not_fresh")
        context = None
        if not reasons:
            context, reasons = _book_context(
                atomic, selection, reference=reference,
                maximum_age_seconds=float(contract["maximum_book_age_seconds"]),
            )
        evaluation = {
            "selector_id": sid, "entry_group_id": selection.get("entry_group_id"),
            "evaluated_at_utc": reference.isoformat(),
            "status": "ORDER_GROUP_CREATED" if context is not None and not reasons else "REJECTED",
            "reasons": sorted(set(reasons)), "safety": dict(SAFETY),
        }
        if context is not None and not reasons:
            group = create_policy_group(selection, context, contract, reference=reference)
            groups[group["execution_group_id"]] = group
        evaluations.append(evaluation)
        processed.add(sid)
    for group in groups.values():
        current = current_selections.get(str(group.get("selector_id") or ""))
        if isinstance(current, Mapping):
            frozen = dict(group["selection"])
            frozen["policy_status"] = current.get("policy_status")
            group["selection"] = frozen
        update_group(group, atomic, contract, reference=reference)
    next_state = {
        **dict(state), "updated_at_utc": reference.isoformat(),
        "processed_selector_ids": sorted(processed),
        "policy_groups": groups, "evaluations": evaluations[-10000:],
    }
    report = build_report(next_state, reference=reference)
    return next_state, report


def build_report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    rows: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for group in state.get("policy_groups", {}).values():
        for policy, row in group.get("policies", {}).items():
            rows[str(policy)].append(row)
    metrics: dict[str, Any] = {}
    for policy in POLICIES:
        values = rows[policy]
        marks = [number((row.get("mark") or {}).get("pnl_usd")) for row in values]
        marks = [row for row in marks if row is not None]
        official = [number((row.get("official_close") or {}).get("pnl_usd")) for row in values]
        official = [row for row in official if row is not None]
        largest = max(official) if official else 0.0
        filled_groups = sum(number(row.get("filled_shares")) is not None and float(row.get("filled_shares") or 0) > 0 for row in values)
        metrics[policy] = {
            "groups": len(values),
            "filled": sum(row.get("status") == "FILLED" for row in values),
            "filled_groups": filled_groups,
            "fill_rate": (filled_groups / len(values)) if values else None,
            "partial_filled": sum(str(row.get("status", "")).startswith("PARTIAL_FILL") for row in values),
            "resting": sum(row.get("status") in {"RESTING", "PARTIAL_FILL_RESTING"} for row in values),
            "expired_unfilled": sum(row.get("status") == "EXPIRED_UNFILLED" for row in values),
            "rejected": sum(row.get("status") == "REJECTED" for row in values),
            "marked_positions": len(marks),
            "conservative_mark_pnl_usd": sum(marks),
            "official_closes": len(official),
            "official_wins": sum(row > 0 for row in official),
            "official_losses": sum(row <= 0 for row in official),
            "official_pnl_usd": sum(official),
            "official_pnl_without_largest_usd": sum(official) - largest,
        }
    return {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": state["cohort_id"],
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(),
        "summary": {
            "processed_selector_ids": len(state["processed_selector_ids"]),
            "execution_groups": len(state["policy_groups"]),
            "profit_proven": False,
            "reason": "entry policies require independent official closes; shared candidates are not additive",
        },
        "policy_metrics": metrics,
        "groups": sorted(state["policy_groups"].values(), key=lambda row: (str(row.get("created_at_utc")), str(row.get("execution_group_id")))),
        "recent_evaluations": list(state.get("evaluations") or [])[-200:],
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--selector", type=Path, required=True)
    parser.add_argument("--atomic", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    contract = read_contract(args.config)
    selector = read_json(args.selector)
    atomic = read_json(args.atomic)
    if not isinstance(selector, Mapping) or selector.get("schema_version") != SELECTOR_SCHEMA:
        raise ValueError("selector report schema mismatch")
    if not isinstance(atomic, Mapping) or atomic.get("schema_version") != ATOMIC_SCHEMA:
        raise ValueError("atomic snapshot schema mismatch")
    reference = utc_now()
    if args.initialize:
        state = initialize_state(selector, contract, reference=reference)
        report = build_report(state, reference=reference)
    else:
        state = read_json(args.state)
        state, report = process_cycle(selector, atomic, state, contract, reference=reference)
    atomic_json(args.state, state)
    atomic_json(args.output, report)
    print(json.dumps({**report["summary"], "decision_influence": False}, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
