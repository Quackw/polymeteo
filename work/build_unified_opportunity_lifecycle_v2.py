#!/usr/bin/env python3
"""Forward-only owner for accepted Polymeteo paper receipts and capital."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as execution
from work import build_opportunity_lifecycle_v1 as board
from work import build_pre_reached_next_degree_flip_shadow_v1 as weather

CONTRACT_SCHEMA = "unified_opportunity_lifecycle_contract_v2"
STATE_SCHEMA = "unified_opportunity_lifecycle_state_v2"
REPORT_SCHEMA = "unified_opportunity_lifecycle_report_v2"
COHORT_ID = "unified_opportunity_lifecycle_v2"
SAFETY = dict(board.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = board.read_json(path)
    supported = {
        CONTRACT_SCHEMA: COHORT_ID,
        "single_owner_replacement_contract_v1": "SINGLE_OWNER_REPLACEMENT_V1",
    }
    if supported.get(str(value.get("schema_version") or "")) != value.get("cohort_id"):
        raise ValueError("unified lifecycle v2 identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("unified lifecycle v2 safety mismatch")
    accounting = value.get("accounting") or {}
    if accounting.get("economic_event_identity") not in {
        "station|local_date|event_slug", "station|local_date",
    }:
        raise ValueError("unified lifecycle v2 economic identity mismatch")
    tranches = (value.get("exit") or {}).get("tranches") or {}
    if set(tranches) != {"TP25", "TP50", "TP90", "HOLD_OFFICIAL"}:
        raise ValueError("unified lifecycle v2 tranche contract mismatch")
    if abs(sum(float(row["fraction_of_entry_shares"]) for row in tranches.values()) - 1.0) > 1e-9:
        raise ValueError("unified lifecycle v2 tranche fractions must total one")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("unified lifecycle v2 automatic promotion forbidden")
    return value, board.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": board.digest(value)}


def policy_receipts(
    source_board: Mapping[str, Any],
    economic_event_identity: str = "station|local_date|event_slug",
) -> list[dict[str, Any]]:
    result = []
    for card in source_board.get("cards") or []:
        if not isinstance(card, Mapping):
            continue
        for policy_id, policy in (card.get("execution_policies") or {}).items():
            if not isinstance(policy, Mapping) or policy.get("status") != "FILLED":
                continue
            entry = policy.get("entry") or {}
            at = weather.parse_time(entry.get("at_utc"))
            shares = board.number(entry.get("shares")); total = board.number(entry.get("total_cost_usd"))
            price = board.number(entry.get("average_price"))
            token = str(card.get("token_id") or "")
            if at is None or shares is None or total is None or price is None or not token:
                continue
            event_slug = str(card.get("event_slug") or "")
            event_id = f"{card.get('station')}|{card.get('local_date')}"
            if economic_event_identity == "station|local_date|event_slug":
                event_id = f"{event_id}|{event_slug}"
            receipt_id = board.digest({
                "source": card.get("strategy_id"), "lifecycle": card.get("lifecycle_id"),
                "policy": policy_id, "token": token, "at": at.isoformat(),
                "book": entry.get("book_hash"), "shares": shares, "total": total,
            })
            result.append({
                "receipt_id": receipt_id, "economic_event_id": event_id,
                "source_strategy_id": card.get("strategy_id"), "source_lifecycle_id": card.get("lifecycle_id"),
                "source_policy_id": policy_id, "station": str(card.get("station") or "").upper(),
                "local_date": str(card.get("local_date") or ""), "event_slug": event_slug,
                "token_id": token, "bucket_label": card.get("target_bucket_label"),
                "bucket_interval_c": dict(card.get("target_bucket_interval_c") or {}),
                "accepted_at_utc": at.isoformat(), "capture_generation_id": (card.get("selection") or {}).get("capture_generation_id"),
                "authority_receipt": dict((card.get("selection") or {}).get("source_authority_receipt") or {}),
                "entry": {"shares": shares, "average_price": price, "total_cost_usd": total,
                          "book_hash": entry.get("book_hash"), "quote_captured_at_utc": entry.get("quote_captured_at_utc")},
            })
    return sorted(result, key=lambda row: (row["accepted_at_utc"], row["receipt_id"]))


def _runtime_identity(contract: Mapping[str, Any] | None) -> tuple[str, str, str]:
    if (contract or {}).get("cohort_id") == "SINGLE_OWNER_REPLACEMENT_V1":
        return "single_owner_replacement_state_v1", "single_owner_replacement_report_v1", "SINGLE_OWNER_REPLACEMENT_V1"
    return STATE_SCHEMA, REPORT_SCHEMA, COHORT_ID


def initialize_state(
    contract_sha256: str, source_board: Mapping[str, Any], *, reference: datetime,
    contract: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    state_schema, _, cohort_id = _runtime_identity(contract)
    identity = str(((contract or {}).get("accounting") or {}).get("economic_event_identity") or "station|local_date|event_slug")
    baseline = [row["receipt_id"] for row in policy_receipts(source_board, identity)]
    return seal({
        "schema_version": state_schema, "cohort_id": cohort_id,
        "contract_sha256": contract_sha256, "activation_boundary_utc": reference.isoformat(),
        "baseline_receipt_ids": baseline, "receipts": {}, "events": {}, "capital_ledger": [],
        "last_diagnostics": {"status": "BASELINED_NO_BACKFILL", "baseline_receipts": len(baseline)},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def validate_state(
    state: Mapping[str, Any], contract_sha256: str,
    contract: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    state_schema, _, cohort_id = _runtime_identity(contract)
    if state.get("schema_version") != state_schema or state.get("cohort_id") != cohort_id:
        raise ValueError("unified lifecycle v2 state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("unified lifecycle v2 frozen contract changed")
    if state.get("state_integrity_sha256") != board.digest(unsigned(state)):
        raise ValueError("unified lifecycle v2 state integrity mismatch")
    if state.get("safety") != SAFETY or weather.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("unified lifecycle v2 safety or boundary mismatch")
    return dict(state)


def authority_clean(receipt: Mapping[str, Any]) -> bool:
    verdict = receipt.get("audit_verdict") or receipt.get("status")
    role = str(receipt.get("source_role") or receipt.get("role") or "SETTLEMENT").upper()
    return (
        verdict in {"GREEN", "PROVEN"} and role not in {"OPERATIONAL", "FAST", "MOVEMENT_ONLY"}
        and receipt.get("source_conflict", False) is False
        and receipt.get("potential_stale_source_conflict", False) is False
        and board.number(receipt.get("authorized_max_c")) is not None
    )


def contains(interval: Mapping[str, Any], value: float) -> bool:
    return weather.contains(interval, value)


def arrival_guard(receipt: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[bool, str]:
    price = float(receipt["entry"]["average_price"])
    guard = contract["arrival_lag_guard"]
    if not guard["enabled"] or price > float(guard["applies_at_or_below_entry_price"]):
        return True, "not_bottom_price"
    authority = receipt["authority_receipt"]
    observed = weather.parse_time(authority.get("authorized_max_observed_at_utc"))
    received = weather.parse_time(authority.get("authorized_max_received_at_utc"))
    quote = weather.parse_time(receipt["entry"].get("quote_captured_at_utc"))
    if observed is None or received is None:
        return False, "arrival_lag_proof_missing"
    lag = (received - observed).total_seconds()
    if lag < 0 or lag > float(guard["maximum_authority_arrival_lag_seconds"]):
        return False, "authority_arrival_lag_outside_guard"
    if quote is None or quote < received:
        return False, "quote_precedes_authority_arrival"
    return True, "arrival_lag_proven"


def quote_index(atomic: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return weather.all_current_quotes(atomic)


def exact_entry_book(receipt: Mapping[str, Any], quotes: Mapping[str, Mapping[str, Any]]) -> bool:
    quote = quotes.get(str(receipt.get("token_id") or ""))
    if not quote or str(quote.get("book_hash") or "") != str(receipt["entry"].get("book_hash") or ""):
        return False
    receipt_generation = str(receipt.get("capture_generation_id") or "")
    quote_generation = str(quote.get("capture_generation_id") or "")
    return bool(receipt_generation and quote_generation and receipt_generation == quote_generation)


def make_position(receipt: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    shares = float(receipt["entry"]["shares"])
    tranches = contract["exit"]["tranches"]
    return {
        "position_id": f"{receipt['economic_event_id']}|{receipt['receipt_id'][:12]}",
        "economic_event_id": receipt["economic_event_id"], "station": receipt["station"],
        "local_date": receipt["local_date"], "event_slug": receipt["event_slug"],
        "status": "OPEN", "active_receipt_id": receipt["receipt_id"], "token_id": receipt["token_id"],
        "bucket_label": receipt.get("bucket_label"), "bucket_interval_c": dict(receipt.get("bucket_interval_c") or {}),
        "entry_at_utc": receipt["accepted_at_utc"], "entry_shares": shares, "remaining_shares": shares,
        "entry_total_cost_usd": float(receipt["entry"]["total_cost_usd"]), "realized_paper_tp_usd": 0.0,
        "realized_upgrade_exit_usd": 0.0,
        "tranches": {name: {"status": "OPEN", "shares": shares * float(spec["fraction_of_entry_shares"]),
                             "target_return": spec.get("return")} for name, spec in tranches.items()},
        "official_settlement": None, "upgrade_history": [],
    }


def full_exit(quote: Mapping[str, Any] | None, shares: float, fee_rate: float) -> dict[str, Any] | None:
    return execution.bid_fill_shares(quote or {}, shares, fee_rate) if quote else None


def tranche_updates(position: dict[str, Any], quote: Mapping[str, Any] | None, contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    captured = weather.parse_time((quote or {}).get("captured_at_utc"))
    if quote is None or captured is None or captured <= weather.parse_time(position["entry_at_utc"]):
        return []
    events = []
    entry_shares = float(position["entry_shares"]); entry_total = float(position["entry_total_cost_usd"])
    cost_per_share = entry_total / entry_shares
    for name in ("TP25", "TP50", "TP90"):
        lane = position["tranches"][name]
        if lane["status"] != "OPEN":
            continue
        shares = min(float(lane["shares"]), float(position["remaining_shares"]))
        fill = full_exit(quote, shares, float(contract["exit"]["fee_rate"]))
        if fill is None:
            continue
        pnl = float(fill["net_proceeds_usd"]) - shares * cost_per_share
        if pnl + 1e-9 < shares * cost_per_share * float(lane["target_return"]):
            continue
        lane.update({"status": "CLOSED_TP_DEPTH_PROVEN", "closed_at_utc": captured.isoformat(),
                     "realized_pnl_usd": pnl, "exit_fill": fill})
        position["remaining_shares"] = max(0.0, float(position["remaining_shares"]) - shares)
        position["realized_paper_tp_usd"] += pnl
        events.append({"event": "tranche_closed", "lane": name, "shares": shares, "pnl_usd": pnl})
    return events


def official_close(position: dict[str, Any], passport: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any] | None:
    if not passport or passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True:
        return None
    maximum = board.number(passport.get("official_daily_max_c"))
    if maximum is None:
        return None
    lane = position["tranches"]["HOLD_OFFICIAL"]
    if lane["status"] != "OPEN":
        return None
    shares = min(float(lane["shares"]), float(position["remaining_shares"]))
    cost = shares * float(position["entry_total_cost_usd"]) / float(position["entry_shares"])
    winner = contains(position["bucket_interval_c"], maximum)
    pnl = shares * (1.0 if winner else 0.0) - cost
    lane.update({"status": "CLOSED_OFFICIAL", "winner": winner, "realized_pnl_usd": pnl,
                 "official_daily_max_c": maximum, "passport_sha256": passport.get("passport_sha256")})
    position["remaining_shares"] = max(0.0, float(position["remaining_shares"]) - shares)
    position["official_settlement"] = dict(lane)
    if position["remaining_shares"] <= 1e-9:
        position["status"] = "CLOSED"
    return {"event": "official_hold_closed", "shares": shares, "pnl_usd": pnl}


def process_cycle(source_board: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
                  state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
                  *, reference: datetime, new_entries_allowed: bool = True) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256, contract)
    if source_board.get("schema_version") != contract["input"]["source_board_schema"]:
        raise ValueError("unified lifecycle v2 source board schema mismatch")
    if source_board.get("safety") != SAFETY:
        raise ValueError("unified lifecycle v2 source board safety mismatch")
    boundary = weather.parse_time(current["activation_boundary_utc"]); assert boundary is not None
    receipts = {key: dict(value) for key, value in (current.get("receipts") or {}).items()}
    positions = {key: dict(value) for key, value in (current.get("events") or {}).items()}
    ledger = list(current.get("capital_ledger") or [])
    baseline = set(current.get("baseline_receipt_ids") or [])
    quotes = quote_index(atomic); emitted = []; rejected: Counter[str] = Counter()
    identity = str((contract.get("accounting") or {}).get("economic_event_identity") or "station|local_date|event_slug")
    for receipt in policy_receipts(source_board, identity):
        rid = receipt["receipt_id"]
        accepted = weather.parse_time(receipt["accepted_at_utc"])
        if rid in baseline or rid in receipts or accepted is None or accepted <= boundary:
            continue
        if not new_entries_allowed:
            continue
        receipts[rid] = {**receipt, "recorded_at_utc": reference.isoformat(), "decision": "REJECTED"}
        if not authority_clean(receipt["authority_receipt"]):
            rejected["settlement_authority_or_source_role_not_clean"] += 1; continue
        if not exact_entry_book(receipt, quotes):
            rejected["generation_aligned_exact_entry_book_missing"] += 1; continue
        allowed, reason = arrival_guard(receipt, contract)
        if not allowed:
            rejected[reason] += 1; continue
        event_id = receipt["economic_event_id"]
        active = positions.get(event_id)
        if active is None:
            positions[event_id] = make_position(receipt, contract)
            receipts[rid]["decision"] = "ACCEPTED_NEW_POSITION"
            ledger.append({"event": "CAPITAL_OPENED", "economic_event_id": event_id, "receipt_id": rid,
                           "at_utc": receipt["accepted_at_utc"], "capital_usd": receipt["entry"]["total_cost_usd"]})
            emitted.append({"event": "position_opened", "economic_event_id": event_id, "receipt_id": rid})
            continue
        if active.get("status") != "OPEN" or active.get("token_id") == receipt["token_id"]:
            rejected["economic_event_already_owned"] += 1; continue
        high = board.number(receipt["authority_receipt"].get("authorized_max_c"))
        if high is None or not contains(receipt["bucket_interval_c"], high):
            rejected["upgrade_not_exact_settlement_reached_bucket"] += 1; continue
        quote = quotes.get(str(active["token_id"]))
        exit_fill = full_exit(quote, float(active["remaining_shares"]), float(contract["exit"]["fee_rate"]))
        if exit_fill is None:
            rejected["upgrade_old_position_full_exit_not_proven"] += 1; continue
        old_cost = float(active["entry_total_cost_usd"]) * float(active["remaining_shares"]) / float(active["entry_shares"])
        exit_pnl = float(exit_fill["net_proceeds_usd"]) - old_cost
        old_id = active["active_receipt_id"]
        replacement = make_position(receipt, contract)
        replacement["upgrade_history"] = list(active.get("upgrade_history") or []) + [{
            "from_receipt_id": old_id, "to_receipt_id": rid, "at_utc": receipt["accepted_at_utc"],
            "old_token_id": active["token_id"], "old_exit_fill": exit_fill, "old_exit_pnl_usd": exit_pnl,
        }]
        replacement["realized_upgrade_exit_usd"] = float(active.get("realized_upgrade_exit_usd") or 0.0) + exit_pnl
        positions[event_id] = replacement; receipts[rid]["decision"] = "ACCEPTED_CAUSAL_UPGRADE"
        ledger.extend([
            {"event": "CAPITAL_CLOSED_FOR_UPGRADE", "economic_event_id": event_id, "receipt_id": old_id,
             "at_utc": receipt["accepted_at_utc"], "realized_pnl_usd": exit_pnl},
            {"event": "CAPITAL_OPENED_AFTER_UPGRADE", "economic_event_id": event_id, "receipt_id": rid,
             "at_utc": receipt["accepted_at_utc"], "capital_usd": receipt["entry"]["total_cost_usd"]},
        ])
        emitted.append({"event": "position_causally_upgraded", "economic_event_id": event_id,
                        "from_receipt_id": old_id, "to_receipt_id": rid})
    passports = weather.passport_index(closeouts)
    for event_id, position in positions.items():
        for event in tranche_updates(position, quotes.get(str(position.get("token_id") or "")), contract):
            emitted.append({**event, "economic_event_id": event_id})
            ledger.append({**event, "economic_event_id": event_id, "at_utc": reference.isoformat()})
        official = official_close(position, passports.get(f"{position.get('station', '')}|{position.get('local_date', '')}") or passports.get(event_id) or {}, contract)
        if official:
            emitted.append({**official, "economic_event_id": event_id})
            ledger.append({**official, "economic_event_id": event_id, "at_utc": reference.isoformat()})
    next_state = seal({**unsigned(current), "receipts": receipts, "events": positions, "capital_ledger": ledger,
                       "last_diagnostics": {"status": "PROCESSED", "receipt_count": len(receipts),
                                            "active_economic_events": sum(p.get("status") == "OPEN" for p in positions.values()),
                                            "rejection_counts": dict(sorted(rejected.items()))},
                       "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, emitted


def build_report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    positions = list((state.get("events") or {}).values())
    official = [p.get("official_settlement") for p in positions if p.get("official_settlement")]
    tp = sum(float(p.get("realized_paper_tp_usd") or 0.0) for p in positions)
    report_schema = "single_owner_replacement_report_v1" if state.get("cohort_id") == "SINGLE_OWNER_REPLACEMENT_V1" else REPORT_SCHEMA
    return {"schema_version": report_schema, "cohort_id": state.get("cohort_id") or COHORT_ID,
            "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": reference.isoformat(),
            "economic_events": len(positions), "open_positions": sum(p.get("status") == "OPEN" for p in positions),
            "accepted_receipts": sum(str(r.get("decision") or "").startswith("ACCEPTED") for r in (state.get("receipts") or {}).values()),
            "official_settlement": {"closed": len(official), "pnl_usd": sum(float(x.get("realized_pnl_usd") or 0.0) for x in official)},
            "realized_paper_tp": {"pnl_usd": tp, "not_added_to_official": True},
            "open_mark": {"pnl_usd": None, "not_added_to_official_or_tp": True},
            "positions": positions, "last_diagnostics": state.get("last_diagnostics"),
            "profit_proven": False, "safety": dict(SAFETY)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/unified_opportunity_lifecycle_v2.json")
    parser.add_argument("--source-board", type=Path, default=ROOT / "outputs/opportunity_lifecycle_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/unified_opportunity_lifecycle_v2")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, sha = load_contract(args.contract); source = board.read_json(args.source_board)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite unified lifecycle v2 state")
        state = initialize_state(sha, source, reference=now, contract=contract); events = []
    else:
        state, events = process_cycle(source, board.read_json(args.atomic), board.read_json(args.official_closeouts),
                                      board.read_json(state_path), contract, sha, reference=now,
                                      new_entries_allowed=not args.closeout_only)
    board.atomic_json(state_path, state); board.atomic_json(args.output_dir / "latest.json", build_report(state, reference=now))
    print(board.canonical({"events": len(events), "economic_events": len(state["events"]), **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
