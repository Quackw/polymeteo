"""Isolated, paper-only lifecycle proof for Transition Trading V2 Canary 2.

The builder consumes explicit synthetic books and produces deterministic proof
receipts.  It has no journal, owner, order, Telegram, or runtime side effects.
It verifies mechanics only; it cannot authorize a model or an activation.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Iterable, Mapping

from core.degree_transition_shadow_contract import taker_fee
from core.paper_entry_normalization_v1 import normalize_paper_entry


PATH_SCHEMA = "transition_v2_canary2_path_receipt_v1"
SUITE_SCHEMA = "transition_v2_canary2_receipt_v1"
SCENARIO_SCHEMA = "transition_v2_canary2_scenario_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "isolated_fixture_only": True,
    "decision_influence": False,
    "economic_eligible": False,
    "owner_creation_allowed": False,
    "paper_entry_allowed": False,
    "activation_allowed": False,
    "live_trading_enabled": False,
    "real_orders_enabled": False,
    "production_risk_enabled": False,
    "telegram_decision_influence": False,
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
    if not isinstance(value, str):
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


def _levels(raw: Any) -> list[tuple[float, float]]:
    result = []
    for row in raw if isinstance(raw, list) else []:
        price = _number(_mapping(row).get("price"))
        size = _number(_mapping(row).get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            result.append((price, size))
    return result


def _fill_shares(raw: Any, shares: float, *, asks: bool) -> dict[str, Any] | None:
    levels = sorted(_levels(raw), key=lambda row: row[0], reverse=not asks)
    remaining = shares
    total = 0.0
    used = []
    for price, available in levels:
        taken = min(remaining, available)
        if taken <= 0:
            continue
        total += taken * price
        remaining -= taken
        used.append({"price": price, "shares": taken})
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or shares <= 0:
        return None
    return {
        "shares": shares,
        "gross_usd": total,
        "average_price": total / shares,
        "levels": used,
    }


def _book_identity(book: Mapping[str, Any], *, token: str) -> str | None:
    if str(book.get("token_id") or "") != token:
        return "TOKEN_MISMATCH"
    if not book.get("book_hash") or not book.get("capture_generation_id"):
        return "BOOK_IDENTITY_INCOMPLETE"
    if _time(book.get("captured_at_utc")) is None:
        return "BOOK_CLOCK_MISSING"
    return None


def _entry(book: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    asks = _levels(book.get("asks_top"))
    minimum = _number(book.get("order_min_size"))
    if not asks or minimum is None or minimum <= 0:
        raise ValueError("ENTRY_BOOK_NOT_EXECUTABLE")
    first_price = min(price for price, _ in asks)
    initial_shares = 1.0 / first_price
    normalized = normalize_paper_entry(
        price=first_price, shares=initial_shares, venue_min_shares=minimum,
        fee_rate=float(contract["fee_rate"]),
        maximum_total_cost_usd=float(contract["maximum_total_cost_usd"]),
    )
    if normalized.get("status") not in {"UNCHANGED", "NORMALIZED"}:
        raise ValueError(f"ENTRY_NORMALIZATION_REJECTED:{normalized.get('reason')}")
    shares = float(normalized["final_shares"])
    fill = _fill_shares(book.get("asks_top"), shares, asks=True)
    if fill is None:
        raise ValueError("ENTRY_ASK_DEPTH_INSUFFICIENT")
    fee = taker_fee(shares, float(fill["average_price"]), float(contract["fee_rate"]))
    total = float(fill["gross_usd"]) + fee
    if total > float(contract["maximum_total_cost_usd"]) + 1e-9:
        raise ValueError("ENTRY_HARD_COST_CAP_EXCEEDED")
    return {
        "status": "PAPER_FILLED_ISOLATED",
        "captured_at_utc": book.get("captured_at_utc"),
        "capture_generation_id": book.get("capture_generation_id"),
        "book_hash": book.get("book_hash"), "shares": shares,
        "average_ask": fill["average_price"], "gross_book_cost_usd": fill["gross_usd"],
        "entry_fee_usd": fee, "entry_total_cost_usd": total,
        "normalization_status": normalized["status"],
    }


def _exit(book: Mapping[str, Any], shares: float, fee_rate: float) -> dict[str, Any]:
    fill = _fill_shares(book.get("bids_top"), shares, asks=False)
    if fill is None:
        raise ValueError("EXIT_BID_DEPTH_INSUFFICIENT")
    fee = taker_fee(shares, float(fill["average_price"]), fee_rate)
    return {
        "captured_at_utc": book.get("captured_at_utc"),
        "capture_generation_id": book.get("capture_generation_id"),
        "book_hash": book.get("book_hash"), "shares": shares,
        "average_bid": fill["average_price"], "gross_proceeds_usd": fill["gross_usd"],
        "exit_fee_usd": fee, "net_proceeds_usd": float(fill["gross_usd"]) - fee,
    }


def _base(scenario: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str]:
    if scenario.get("schema_version") != SCENARIO_SCHEMA:
        raise ValueError("CANARY2_SCENARIO_SCHEMA_INVALID")
    if scenario.get("fixture_only") is not True:
        raise ValueError("CANARY2_FIXTURE_ONLY_REQUIRED")
    station = str(scenario.get("station") or "").upper()
    local_date = str(scenario.get("market_date") or "")
    proposal = _mapping(scenario.get("proposal"))
    token = str(proposal.get("token_id") or "")
    if not station or not local_date or not token:
        raise ValueError("CANARY2_ECONOMIC_IDENTITY_INCOMPLETE")
    if proposal.get("status") != "ISOLATED_VALUE_AUTHORIZED_FIXTURE_ONLY":
        raise ValueError("CANARY2_PROPOSAL_NOT_PREAUTHORIZED_FIXTURE")
    proposed = _time(proposal.get("at_utc"))
    entry_book = _mapping(scenario.get("entry_book"))
    error = _book_identity(entry_book, token=token)
    if error:
        raise ValueError(f"CANARY2_ENTRY_{error}")
    entered = _time(entry_book.get("captured_at_utc"))
    if proposed is None or entered is None or entered < proposed:
        raise ValueError("CANARY2_ENTRY_CHRONOLOGY_INVALID")
    generation = str(proposal.get("capture_generation_id") or "")
    if not generation or generation != str(entry_book.get("capture_generation_id") or ""):
        raise ValueError("CANARY2_ENTRY_GENERATION_MISMATCH")
    economic_event_id = f"{station}|{local_date}"
    owner_id = _digest({"suite": contract.get("contract_id"), "economic_event_id": economic_event_id})
    entry = _entry(entry_book, contract)
    return dict(proposal), entry, owner_id


def build_isolated_canary2_path(
    scenario: Mapping[str, Any], contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Exercise one TP or replacement/official path without external state."""
    if contract.get("schema_version") != "transition_v2_canary2_contract_v1":
        raise ValueError("CANARY2_CONTRACT_SCHEMA_INVALID")
    if contract.get("status") != "ISOLATED_TEST_ONLY":
        raise ValueError("CANARY2_CONTRACT_NOT_ISOLATED")
    proposal, entry, owner_id = _base(scenario, contract)
    station = str(scenario["station"]).upper()
    local_date = str(scenario["market_date"])
    token = str(proposal["token_id"])
    entry_time = _time(entry["captured_at_utc"])
    mark_book = _mapping(scenario.get("mark_book"))
    error = _book_identity(mark_book, token=token)
    if error:
        raise ValueError(f"CANARY2_MARK_{error}")
    mark_time = _time(mark_book.get("captured_at_utc"))
    if entry_time is None or mark_time is None or mark_time <= entry_time:
        raise ValueError("CANARY2_MARK_CHRONOLOGY_INVALID")
    mark_exit = _exit(mark_book, float(entry["shares"]), float(contract["fee_rate"]))
    mark = {
        **mark_exit, "status": "OPEN_MARK_EXECUTABLE_NOT_REALIZED",
        "open_mark_pnl_usd": mark_exit["net_proceeds_usd"] - float(entry["entry_total_cost_usd"]),
    }
    path = str(scenario.get("path") or "")
    stages = {
        "owner_assignment": "PROVEN", "paper_entry": "PROVEN", "mark": "PROVEN",
        "tp_path": "NOT_APPLICABLE", "replacement_path": "NOT_APPLICABLE",
        "closeout_compatibility": "NOT_APPLICABLE",
    }
    realized_paper_tp = None
    replacement_economics = None
    official_settlement = None
    if path == "TP25":
        tp_book = _mapping(scenario.get("tp_book"))
        error = _book_identity(tp_book, token=token)
        if error:
            raise ValueError(f"CANARY2_TP_{error}")
        tp_time = _time(tp_book.get("captured_at_utc"))
        if tp_time is None or tp_time <= mark_time:
            raise ValueError("CANARY2_TP_CHRONOLOGY_INVALID")
        tp_exit = _exit(tp_book, float(entry["shares"]), float(contract["fee_rate"]))
        pnl = tp_exit["net_proceeds_usd"] - float(entry["entry_total_cost_usd"])
        return_fraction = pnl / float(entry["entry_total_cost_usd"])
        if return_fraction + 1e-9 < float(contract["tp25_return_fraction"]):
            raise ValueError("CANARY2_EXECUTABLE_TP25_NOT_REACHED_AFTER_COSTS")
        realized_paper_tp = {**tp_exit, "status": "CLOSED_TP25", "realized_pnl_usd": pnl,
                             "return_fraction_after_costs": return_fraction}
        stages["tp_path"] = "PROVEN"
    elif path == "REPLACEMENT_OFFICIAL":
        replacement = _mapping(scenario.get("replacement"))
        replaced_at = _time(replacement.get("at_utc"))
        new_token = str(replacement.get("new_token_id") or "")
        old_book = _mapping(replacement.get("old_exit_book"))
        new_book = _mapping(replacement.get("new_entry_book"))
        if replaced_at is None or replaced_at <= mark_time or not new_token or new_token == token:
            raise ValueError("CANARY2_REPLACEMENT_IDENTITY_OR_CHRONOLOGY_INVALID")
        if _book_identity(old_book, token=token) or _book_identity(new_book, token=new_token):
            raise ValueError("CANARY2_REPLACEMENT_BOOK_IDENTITY_INVALID")
        generation = str(replacement.get("capture_generation_id") or "")
        if not generation or any(str(book.get("capture_generation_id") or "") != generation for book in (old_book, new_book)):
            raise ValueError("CANARY2_REPLACEMENT_GENERATION_MISMATCH")
        if any(_time(book.get("captured_at_utc")) != replaced_at for book in (old_book, new_book)):
            raise ValueError("CANARY2_REPLACEMENT_ATOMIC_CLOCK_MISMATCH")
        old_exit = _exit(old_book, float(entry["shares"]), float(contract["fee_rate"]))
        new_entry = _entry(new_book, contract)
        replacement_economics = {
            "status": "REPLACED_ATOMICALLY_ISOLATED",
            "old_token_id": token, "new_token_id": new_token,
            "owner_id_before": owner_id, "owner_id_after": owner_id,
            "old_exit": old_exit, "new_entry": new_entry,
            "replacement_realized_pnl_usd": old_exit["net_proceeds_usd"] - float(entry["entry_total_cost_usd"]),
        }
        closeout = _mapping(scenario.get("official_closeout"))
        closed_at = _time(closeout.get("collected_at_utc"))
        if (
            closeout.get("status") != "PROVEN" or closeout.get("source_finalized") is not True
            or closed_at is None or closed_at <= replaced_at
            or str(closeout.get("winner_token_id") or "") not in {new_token, "OTHER"}
        ):
            raise ValueError("CANARY2_OFFICIAL_CLOSEOUT_NOT_PROVEN")
        winner = str(closeout.get("winner_token_id")) == new_token
        payout = float(new_entry["shares"]) if winner else 0.0
        official_settlement = {
            "status": "CLOSED_OFFICIAL", "winner": winner,
            "winner_token_id": closeout.get("winner_token_id"),
            "official_daily_max": closeout.get("official_daily_max"),
            "collected_at_utc": closeout.get("collected_at_utc"),
            "official_hold_pnl_usd": payout - float(new_entry["entry_total_cost_usd"]),
        }
        stages["replacement_path"] = "PROVEN"
        stages["closeout_compatibility"] = "PROVEN"
    else:
        raise ValueError("CANARY2_PATH_UNSUPPORTED")
    identity = {
        "scenario_id": scenario.get("scenario_id"), "path": path,
        "station": station, "market_date": local_date, "owner_id": owner_id,
    }
    return {
        "schema_version": PATH_SCHEMA, "path_receipt_id": _digest(identity),
        "scenario_id": scenario.get("scenario_id"), "path": path,
        "economic_event_id": f"{station}|{local_date}", "owner_id": owner_id,
        "status": "PROVEN", "stages": stages, "proposal": proposal, "entry": entry,
        "open_mark": mark, "realized_paper_tp": realized_paper_tp,
        "replacement_economics": replacement_economics,
        "official_settlement": official_settlement,
        "economic_action": "ISOLATED_PAPER_ONLY", "safety": dict(SAFETY),
    }


def build_isolated_canary2_suite(receipts: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    rows = [dict(row) for row in receipts]
    paths = {row.get("path") for row in rows if row.get("status") == "PROVEN"}
    events = [str(row.get("economic_event_id") or "") for row in rows]
    owners_proven = all(
        row.get("owner_id") and row.get("stages", {}).get("owner_assignment") == "PROVEN"
        and _mapping(row.get("safety")).get("owner_creation_allowed") is False
        for row in rows
    )
    unique_events = len(events) == len(set(events)) and all(events)
    tp_proven = any(row.get("stages", {}).get("tp_path") == "PROVEN" for row in rows)
    replacement_proven = any(row.get("stages", {}).get("replacement_path") == "PROVEN" for row in rows)
    closeout_proven = any(row.get("stages", {}).get("closeout_compatibility") == "PROVEN" for row in rows)
    complete = bool(
        rows and paths == {"TP25", "REPLACEMENT_OFFICIAL"} and owners_proven
        and unique_events and tp_proven and replacement_proven and closeout_proven
    )
    return {
        "schema_version": SUITE_SCHEMA,
        "canary2_receipt_id": _digest([row.get("path_receipt_id") for row in rows]),
        "status": "PROVEN" if complete else "PARTIAL",
        "reason_code": "CANARY2_FULL_ISOLATED_LIFECYCLE_PROVEN" if complete else "CANARY2_LIFECYCLE_INCOMPLETE",
        "path_receipt_count": len(rows), "path_receipts": rows,
        "single_owner_invariant": "PROVEN" if owners_proven and unique_events else "CONTRADICTED",
        "paper_entry": "PROVEN" if all(row.get("stages", {}).get("paper_entry") == "PROVEN" for row in rows) else "PARTIAL",
        "mark": "PROVEN" if all(row.get("stages", {}).get("mark") == "PROVEN" for row in rows) else "PARTIAL",
        "tp_path": "PROVEN" if tp_proven else "NO_EVIDENCE",
        "replacement_path": "PROVEN" if replacement_proven else "NO_EVIDENCE",
        "closeout_compatibility": "PROVEN" if closeout_proven else "NO_EVIDENCE",
        "economic_action": "ISOLATED_PAPER_ONLY", "safety": dict(SAFETY),
    }
