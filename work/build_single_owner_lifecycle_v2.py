#!/usr/bin/env python3
"""Forward-only, paper-only single owner for one station-day position chain."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from core import paper_execution_engine_v1 as execution
from core import owner_replacement_retry_v1 as replacement_retry
from work import build_opportunity_lifecycle_v1 as board
from work import build_pre_reached_next_degree_flip_shadow_v1 as weather

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "single_owner_lifecycle_contract_v2"
STATE_SCHEMA = "single_owner_lifecycle_state_v2"
REPORT_SCHEMA = "single_owner_lifecycle_report_v2"
COHORT_ID = "SINGLE_OWNER_LIFECYCLE_V2"
SAFETY = dict(board.SAFETY)
OWNER_PROPOSAL_STATUS = "OWNER_PROPOSAL_READY"
WAITING_OWNER_ENTRY_REASONS = {
    "owner_entry_book_missing", "owner_entry_side_mismatch", "owner_entry_chronology_missing",
    "owner_entry_not_after_proposal_ready", "owner_entry_book_stale",
}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = board.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("single owner lifecycle v2 identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("single owner lifecycle v2 safety mismatch")
    if (value.get("accounting") or {}).get("economic_event_identity") != "station|local_date":
        raise ValueError("single owner lifecycle v2 economic identity mismatch")
    tranches = (value.get("exit") or {}).get("tranches") or {}
    if set(tranches) != {"TP25", "TP50", "TP90", "HOLD_OFFICIAL"}:
        raise ValueError("single owner lifecycle v2 tranche contract mismatch")
    if abs(sum(float(row["fraction_of_entry_shares"]) for row in tranches.values()) - 1.0) > 1e-9:
        raise ValueError("single owner lifecycle v2 tranche fractions must total one")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("single owner lifecycle v2 automatic promotion forbidden")
    return value, board.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": board.digest(value)}


def _time(value: Any) -> datetime | None:
    return weather.parse_time(value)


def _policy_receipts(source_board: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Preserve every authority-complete proposal before the owner creates any paper fill."""
    result: list[dict[str, Any]] = []
    for card in source_board.get("cards") or []:
        if not isinstance(card, Mapping):
            continue
        selection = card.get("selection") if isinstance(card.get("selection"), Mapping) else {}
        authority = selection.get("source_authority_receipt") if isinstance(selection.get("source_authority_receipt"), Mapping) else {}
        for policy_id, raw_policy in (card.get("execution_policies") or {}).items():
            if not isinstance(raw_policy, Mapping) or raw_policy.get("status") != OWNER_PROPOSAL_STATUS:
                continue
            entry = raw_policy.get("entry") if isinstance(raw_policy.get("entry"), Mapping) else {}
            stable = {
                "source": card.get("strategy_id"), "contract": card.get("source_contract_version"),
                "lifecycle": card.get("lifecycle_id"), "policy": policy_id,
                "station": card.get("station"), "date": card.get("local_date"),
                "token": card.get("token_id"),
                "book": entry.get("book_hash"), "generation": selection.get("capture_generation_id"),
            }
            rid = board.digest(stable)
            station = str(card.get("station") or "").upper()
            local_date = str(card.get("local_date") or "")
            result.append({
                "receipt_id": rid, "economic_event_id": f"{station}|{local_date}",
                "source_strategy_id": card.get("strategy_id"),
                "source_contract_version": card.get("source_contract_version"),
                "source_activation_boundary_utc": card.get("source_activation_boundary_utc"),
                "source_lifecycle_id": card.get("lifecycle_id"), "source_policy_id": str(policy_id),
                "station": station, "local_date": local_date, "event_slug": card.get("event_slug"),
                "token_id": str(card.get("token_id") or ""), "side": card.get("side"),
                "bucket_label": card.get("target_bucket_label"),
                "bucket_interval_c": dict(card.get("target_bucket_interval_c") or {}),
                "proposal_class": selection.get("proposal_class"),
                "weather_observed_at_utc": selection.get("weather_observed_at_utc"),
                "source_received_at_utc": selection.get("source_received_at_utc"),
                "source_proposed_at_utc": selection.get("source_proposed_at_utc"),
                "selected_at_utc": selection.get("selected_at_utc"),
                "causal_state_id": selection.get("causal_state_id"),
                "formula_version": selection.get("formula_version"),
                "probability": selection.get("probability"),
                "after_cost_edge": selection.get("after_cost_edge"),
                "weather_selected_before_sizing": selection.get("weather_selected_before_sizing"),
                "capture_generation_id": selection.get("capture_generation_id"),
                "proposal_capture_generation_id": selection.get("capture_generation_id"),
                "authority_capture_generation_id": authority.get("capture_generation_id"),
                "authority_receipt": dict(authority),
                "entry": {
                    "at_utc": entry.get("at_utc"), "quote_captured_at_utc": entry.get("quote_captured_at_utc"),
                    "book_hash": entry.get("book_hash"), "capture_generation_id": entry.get("capture_generation_id") or selection.get("capture_generation_id"),
                    "asks_top": list(entry.get("asks_top") or []), "average_price": entry.get("average_price"),
                    "shares": entry.get("shares"), "order_min_size": entry.get("order_min_size"),
                    "fee_usd": entry.get("fee_usd"), "total_cost_usd": entry.get("total_cost_usd"),
                },
                "safety": dict(card.get("safety") or {}),
            })
    return sorted(result, key=lambda row: (str(row.get("selected_at_utc") or ""), row["receipt_id"]))


def initialize_state(contract_sha256: str, source_board: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    baseline = [row["receipt_id"] for row in _policy_receipts(source_board)]
    return seal({
        "schema_version": STATE_SCHEMA, "cohort_id": COHORT_ID, "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(), "baseline_receipt_ids": baseline,
        "receipts": {}, "positions": {}, "capital_ledger": [], "economic_history": {},
        "cumulative_diagnostics": {
            "proposals_seen": 0, "new_positions_accepted": 0, "replacements_accepted": 0,
            "rejection_counts": {}, "paper_exits_realized": 0, "official_events_closed": 0,
            "duplicate_or_opposite_attempts": 0, "correct_candidate_blocked_by_owner": 0,
        },
        "last_diagnostics": {"status": "BASELINED_NO_BACKFILL", "baseline_receipts": len(baseline)},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("single owner lifecycle v2 state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("single owner lifecycle v2 frozen contract changed")
    if state.get("state_integrity_sha256") != board.digest(unsigned(state)):
        raise ValueError("single owner lifecycle v2 state integrity mismatch")
    if state.get("safety") != SAFETY or _time(state.get("activation_boundary_utc")) is None:
        raise ValueError("single owner lifecycle v2 safety or boundary mismatch")
    return dict(state)


def _required(receipt: Mapping[str, Any], contract: Mapping[str, Any]) -> str | None:
    if receipt.get("source_strategy_id") != contract["input"]["canonical_new_entry_source"]:
        return "unregistered_new_entry_source"
    if receipt.get("source_contract_version") != contract["input"]["canonical_source_contract_version"]:
        return "source_contract_version_mismatch"
    if receipt.get("safety") != SAFETY:
        return "safety_contract_mismatch"
    station, local_date = str(receipt.get("station") or ""), str(receipt.get("local_date") or "")
    if not station or not local_date or receipt.get("economic_event_id") != f"{station}|{local_date}":
        return "economic_event_identity_incomplete"
    if not receipt.get("event_slug") or not receipt.get("token_id") or receipt.get("side") not in {"YES", "NO"}:
        return "market_identity_incomplete"
    if receipt.get("side") not in contract["input"]["allowed_sides"]:
        return "market_side_not_enabled"
    interval = receipt.get("bucket_interval_c") or {}
    if board.number(interval.get("low")) is None or board.number(interval.get("high")) is None:
        return "bucket_interval_missing"
    proposal_class = receipt.get("proposal_class")
    if proposal_class not in contract["input"]["allowed_proposal_classes"]:
        return "proposal_class_not_enabled"
    if board.number(receipt.get("probability")) is None:
        return "probability_missing"
    if not receipt.get("formula_version") or not receipt.get("causal_state_id"):
        return "selection_provenance_missing"
    source_boundary = _time(receipt.get("source_activation_boundary_utc"))
    observed, received, proposed, selected = (_time(receipt.get(key)) for key in (
        "weather_observed_at_utc", "source_received_at_utc", "source_proposed_at_utc", "selected_at_utc"))
    quote_at = _time((receipt.get("entry") or {}).get("quote_captured_at_utc"))
    if None in {source_boundary, observed, received, proposed, selected, quote_at}:
        return "causal_chronology_missing"
    if not (source_boundary <= observed <= quote_at <= proposed <= selected and observed <= received <= selected):
        return "causal_chronology_invalid"
    if receipt.get("weather_selected_before_sizing") is not True:
        return "weather_selection_before_sizing_not_proven"
    authority = receipt.get("authority_receipt") or {}
    if authority.get("audit_verdict") not in {"GREEN", "PROVEN"}:
        return "settlement_authority_not_clean"
    if authority.get("new_positive_paper_entry_allowed") is not True:
        return "settlement_authority_positive_entry_not_allowed"
    if str(authority.get("source_role") or "").upper() != "SETTLEMENT":
        return "operational_source_cannot_settle"
    if authority.get("source_conflict", False) is not False or authority.get("potential_stale_source_conflict", False) is not False:
        return "settlement_authority_conflict"
    if str(authority.get("station") or "").upper() != station or str(authority.get("local_date") or "") != local_date:
        return "settlement_station_or_date_mismatch"
    if str(authority.get("event_slug") or "") != str(receipt.get("event_slug") or ""):
        return "settlement_event_mismatch"
    if str(authority.get("unit") or "").upper() != "C":
        return "settlement_unit_mismatch"
    if board.number(authority.get("authorized_max_c")) is None:
        return "authorized_max_missing"
    if proposal_class == "REACHED_EXACT" and not weather.contains(interval, float(authority["authorized_max_c"])):
        return "reached_exact_not_confirmed_by_authority"
    entry = receipt.get("entry") or {}
    generation = str(receipt.get("proposal_capture_generation_id") or receipt.get("capture_generation_id") or "")
    if not generation or generation != str(entry.get("capture_generation_id") or "") or not entry.get("book_hash"):
        return "generation_aligned_proposal_book_missing"
    authority_generation = str(receipt.get("authority_capture_generation_id") or authority.get("capture_generation_id") or "")
    if not authority_generation or authority_generation != str(authority.get("capture_generation_id") or ""):
        return "settlement_authority_generation_missing"
    return None


def _owner_entry(receipt: Mapping[str, Any], quote: Mapping[str, Any] | None,
                 contract: Mapping[str, Any], reference: datetime) -> tuple[dict[str, Any] | None, str | None]:
    """Create the first economic paper fill only after authority and owner selection."""
    if not quote:
        return None, "owner_entry_book_missing"
    if str(quote.get("token_id") or "") != str(receipt.get("token_id") or ""):
        return None, "owner_entry_token_mismatch"
    if str(quote.get("side") or "") != str(receipt.get("side") or ""):
        return None, "owner_entry_side_mismatch"
    generation = str(quote.get("capture_generation_id") or "")
    if not generation or not quote.get("book_hash"):
        return None, "owner_entry_book_missing"
    captured = _time(quote.get("captured_at_utc"))
    observed = _time(receipt.get("weather_observed_at_utc"))
    selected = _time(receipt.get("selected_at_utc"))
    if None in {captured, observed, selected}:
        return None, "owner_entry_chronology_missing"
    age = (reference - captured).total_seconds()
    if not (observed <= selected <= captured <= reference):
        return None, "owner_entry_not_after_proposal_ready"
    if age < 0 or age > float(contract["execution"]["maximum_quote_age_seconds"]):
        return None, "owner_entry_book_stale"
    minimum = board.number(quote.get("order_min_size"))
    if minimum is None or minimum <= 0:
        return None, "owner_entry_order_minimum_missing"
    fill = execution.adaptive_minimum_ask_fill(
        quote, base_cash_usd=float(contract["execution"]["base_cash_usd"]),
        order_min_size=minimum, fee_rate=float(contract["execution"]["fee_rate"]),
        maximum_total_cost_usd=float(contract["execution"]["maximum_total_cost_usd"]),
    )
    if fill.get("fully_filled") is not True or fill.get("within_total_cost_cap") is not True:
        return None, "owner_entry_not_fully_executable_within_cap"
    shares = board.number(fill.get("shares")); total = board.number(fill.get("entry_total_cost_usd"))
    probability = board.number(receipt.get("probability"))
    if shares is None or total is None or probability is None or shares <= 0:
        return None, "owner_entry_economics_missing"
    edge = probability - total / shares
    if edge < float(contract["selection"]["minimum_after_cost_edge"]):
        return None, "after_cost_edge_below_policy"
    return {
        "at_utc": reference.isoformat(), "quote_captured_at_utc": captured.isoformat(),
        "book_hash": quote.get("book_hash"), "capture_generation_id": generation,
        "asks_top": list(quote.get("asks_top") or []), "average_price": fill.get("average_ask"),
        "shares": shares, "order_min_size": minimum, "fee_usd": fill.get("entry_fee_usd"),
        "total_cost_usd": total, "fill_mode": fill.get("mode"), "after_cost_edge": edge,
    }, None


def _quote_index(atomic: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return weather.all_current_quotes(atomic)


def _position(receipt: Mapping[str, Any], contract: Mapping[str, Any], history: Mapping[str, Any] | None = None) -> dict[str, Any]:
    shares = float(receipt["entry"]["shares"])
    history = history or {}
    return {
        "economic_event_id": receipt["economic_event_id"], "station": receipt["station"],
        "local_date": receipt["local_date"], "event_slug": receipt["event_slug"], "status": "OPEN",
        "active_receipt_id": receipt["receipt_id"], "token_id": receipt["token_id"], "side": receipt["side"],
        "bucket_label": receipt.get("bucket_label"), "bucket_interval_c": dict(receipt.get("bucket_interval_c") or {}),
        "entry_at_utc": receipt["entry"]["at_utc"], "causal_observed_at_utc": receipt["weather_observed_at_utc"],
        "entry_shares": shares, "remaining_shares": shares,
        "entry_total_cost_usd": float(receipt["entry"]["total_cost_usd"]),
        "realized_paper_tp_usd": float(history.get("realized_paper_tp_usd") or 0),
        "realized_upgrade_exit_usd": float(history.get("realized_upgrade_exit_usd") or 0),
        "tranches": {name: {"status": "OPEN", "shares": shares * float(spec["fraction_of_entry_shares"]),
                              "target_return": spec.get("return")} for name, spec in contract["exit"]["tranches"].items()},
        "upgrade_history": list(history.get("upgrade_history") or []), "official_settlement": None,
    }


def _full_bid_exit(quote: Mapping[str, Any] | None, shares: float, fee: float) -> dict[str, Any] | None:
    return execution.bid_fill_shares(quote or {}, shares, fee) if quote else None


def _fresh_exit_quote(quote: Mapping[str, Any] | None, receipt: Mapping[str, Any], reference: datetime,
                      contract: Mapping[str, Any]) -> str | None:
    captured = _time((quote or {}).get("captured_at_utc"))
    causal = _time(receipt.get("weather_observed_at_utc"))
    if captured is None:
        return "upgrade_old_position_bid_time_missing"
    if causal is None or captured < causal:
        return "upgrade_old_position_bid_precedes_new_causal_observation"
    age = (reference - captured).total_seconds()
    if age < 0 or age > float(contract["execution"]["maximum_quote_age_seconds"]):
        return "upgrade_old_position_bid_stale"
    return None


def _tranche_updates(position: dict[str, Any], quote: Mapping[str, Any] | None,
                     contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    captured = _time((quote or {}).get("captured_at_utc"))
    if captured is None or captured <= _time(position["entry_at_utc"]):
        return []
    events = []
    unit_cost = float(position["entry_total_cost_usd"]) / float(position["entry_shares"])
    for name in ("TP25", "TP50", "TP90"):
        lane = position["tranches"][name]
        if lane["status"] != "OPEN":
            continue
        shares = min(float(lane["shares"]), float(position["remaining_shares"]))
        fill = _full_bid_exit(quote, shares, float(contract["exit"]["fee_rate"]))
        if fill is None:
            continue
        pnl = float(fill["net_proceeds_usd"]) - shares * unit_cost
        if pnl + 1e-9 < shares * unit_cost * float(lane["target_return"]):
            continue
        lane.update({"status": "CLOSED_TP_DEPTH_PROVEN", "closed_at_utc": captured.isoformat(),
                     "realized_pnl_usd": pnl, "exit_fill": fill})
        position["remaining_shares"] = max(0.0, float(position["remaining_shares"]) - shares)
        position["realized_paper_tp_usd"] += pnl
        events.append({"event": "TRANCHE_CLOSED", "lane": name, "shares": shares, "pnl_usd": pnl,
                       "book_hash": quote.get("book_hash"), "at_utc": captured.isoformat()})
    if 0 < position["remaining_shares"] < position["entry_shares"]:
        position["status"] = "PARTIALLY_REALIZED"
    return events


def _official_close(position: dict[str, Any], passport: Mapping[str, Any], reference: datetime) -> dict[str, Any] | None:
    if position.get("status") == "CLOSED_OFFICIAL":
        return None
    if not passport or passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True:
        return None
    if passport.get("station_aligned") is not True or passport.get("date_aligned") is not True:
        return None
    if str(passport.get("station") or "").upper() != position["station"]:
        return None
    if str(passport.get("market_date") or "") != position["local_date"]:
        return None
    collected = _time(passport.get("collected_at_utc"))
    if collected is None or collected > reference:
        return None
    maximum = board.number(passport.get("official_daily_max_c"))
    if maximum is None:
        return None
    shares = float(position["remaining_shares"])
    if shares <= 1e-9:
        return None
    winner = weather.contains(position["bucket_interval_c"], maximum)
    unit_cost = float(position["entry_total_cost_usd"]) / float(position["entry_shares"])
    pnl = shares * (1.0 if winner else 0.0) - shares * unit_cost
    for lane in position["tranches"].values():
        if lane["status"] == "OPEN":
            lane.update({"status": "CLOSED_OFFICIAL", "winner": winner,
                         "official_daily_max_c": maximum, "passport_sha256": passport.get("passport_sha256")})
    position["remaining_shares"] = 0.0
    position["status"] = "CLOSED_OFFICIAL"
    position["official_settlement"] = {"status": "CLOSED_OFFICIAL", "shares": shares, "winner": winner,
        "official_daily_max_c": maximum, "realized_pnl_usd": pnl, "passport_sha256": passport.get("passport_sha256")}
    return {"event": "OFFICIAL_REMAINDER_CLOSED", "shares": shares, "pnl_usd": pnl}


def _record_rejection(receipts: dict[str, dict[str, Any]], rid: str, reason: str,
                      cycle: Counter[str], cumulative: dict[str, Any]) -> None:
    receipts[rid]["decision"] = "REJECTED"
    receipts[rid]["reason"] = reason
    cycle[reason] += 1
    totals = cumulative.setdefault("rejection_counts", {})
    totals[reason] = int(totals.get(reason) or 0) + 1


def _record_replacement_wait(receipts: dict[str, dict[str, Any]], rid: str, reason: str,
                             cumulative: dict[str, Any], reference: datetime) -> None:
    """Keep a causally valid replacement retryable until a full old-position exit is evidenced."""
    row = receipts[rid]
    replacement_retry.mark_replacement_wait(row, reason, reference=reference)
    waits = cumulative.setdefault("replacement_wait_counts", {})
    waits[reason] = int(waits.get(reason) or 0) + 1


def process_cycle(source_board: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
                  state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
                  *, reference: datetime, new_entries_allowed: bool = True) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    if source_board.get("schema_version") != contract["input"]["source_board_schema"] or source_board.get("safety") != SAFETY:
        raise ValueError("single owner lifecycle v2 source board mismatch")
    boundary = _time(current["activation_boundary_utc"]); assert boundary
    receipts = {key: dict(value) for key, value in (current.get("receipts") or {}).items()}
    positions = {key: dict(value) for key, value in (current.get("positions") or {}).items()}
    ledger = list(current.get("capital_ledger") or [])
    history = {key: dict(value) for key, value in (current.get("economic_history") or {}).items()}
    cumulative = dict(current.get("cumulative_diagnostics") or {})
    cumulative["rejection_counts"] = dict(cumulative.get("rejection_counts") or {})
    baseline = set(current.get("baseline_receipt_ids") or [])
    quotes = _quote_index(atomic); emitted: list[dict[str, Any]] = []; rejected: Counter[str] = Counter()
    candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for receipt in _policy_receipts(source_board):
        rid = receipt["receipt_id"]
        if rid in baseline:
            continue
        existing = receipts.get(rid)
        if existing and not replacement_retry.should_process_existing(existing.get("decision")):
            continue
        if existing is None:
            receipts[rid] = {**receipt, "recorded_at_utc": reference.isoformat(), "decision": "PENDING"}
            cumulative["proposals_seen"] = int(cumulative.get("proposals_seen") or 0) + 1
        else:
            receipts[rid] = {**existing, **receipt, "decision": "PENDING"}
        selected = _time(receipt.get("selected_at_utc"))
        if selected is None or selected <= boundary:
            _record_rejection(receipts, rid, "proposal_not_after_owner_boundary", rejected, cumulative); continue
        observed = _time(receipt.get("weather_observed_at_utc"))
        if observed is None or observed <= boundary:
            _record_rejection(receipts, rid, "proposal_weather_observation_not_after_owner_boundary", rejected, cumulative); continue
        if not new_entries_allowed:
            _record_rejection(receipts, rid, "owner_closeout_only", rejected, cumulative); continue
        reason = _required(receipt, contract)
        if reason:
            _record_rejection(receipts, rid, reason, rejected, cumulative); continue
        entry, reason = _owner_entry(receipt, quotes.get(str(receipt.get("token_id") or "")), contract, reference)
        if reason:
            if reason in WAITING_OWNER_ENTRY_REASONS:
                receipts[rid]["decision"] = "WAITING_OWNER_ENTRY"
                receipts[rid]["reason"] = reason
                continue
            _record_rejection(receipts, rid, reason, rejected, cumulative); continue
        assert entry is not None
        receipts[rid].pop("reason", None)
        receipts[rid]["proposal_ready_at_utc"] = receipt.get("selected_at_utc")
        receipts[rid]["selected_at_utc"] = reference.isoformat()
        receipts[rid]["entry"] = entry
        receipts[rid]["after_cost_edge"] = entry["after_cost_edge"]
        receipt = receipts[rid]
        candidates[receipt["economic_event_id"]].append(receipt)
    class_rank = {"REACHED_EXACT": 0, "EXACT_NEXT_CAUSAL": 1}
    for event_id, rows in candidates.items():
        rows.sort(key=lambda row: (class_rank[row["proposal_class"]], -float(row["after_cost_edge"]),
                                   str(row["weather_observed_at_utc"]), row["receipt_id"]))
        winner, alternatives = rows[0], rows[1:]
        for row in alternatives:
            _record_rejection(receipts, row["receipt_id"], "alternative_proposal_not_selected", rejected, cumulative)
        rid = winner["receipt_id"]
        active = positions.get(event_id)
        if active is None:
            positions[event_id] = _position(winner, contract, history.get(event_id))
            receipts[rid]["decision"] = "ACCEPTED_NEW_POSITION"
            cumulative["new_positions_accepted"] = int(cumulative.get("new_positions_accepted") or 0) + 1
            ledger.append({"event": "CAPITAL_OPENED", "economic_event_id": event_id, "receipt_id": rid,
                           "at_utc": winner["entry"]["at_utc"], "capital_usd": winner["entry"]["total_cost_usd"]})
            emitted.append({"event": "POSITION_OPENED", "economic_event_id": event_id, "receipt_id": rid})
            continue
        if active.get("status") == "CLOSED_OFFICIAL":
            _record_rejection(receipts, rid, "economic_event_already_closed_official", rejected, cumulative); continue
        if active.get("token_id") == winner.get("token_id") and active.get("side") == winner.get("side"):
            cumulative["duplicate_or_opposite_attempts"] = int(cumulative.get("duplicate_or_opposite_attempts") or 0) + 1
            _record_rejection(receipts, rid, "economic_event_already_owned_same_contract", rejected, cumulative); continue
        old_causal = _time(active.get("causal_observed_at_utc")); new_causal = _time(winner.get("weather_observed_at_utc"))
        if old_causal is None or new_causal is None or new_causal <= old_causal:
            _record_rejection(receipts, rid, "replacement_receipt_not_causally_later", rejected, cumulative); continue
        old_quote = quotes.get(str(active.get("token_id") or ""))
        receipts[rid]["atomic_replacement_receipt"] = replacement_retry.atomic_replacement_receipt(
            active,
            winner,
            old_quote=dict(old_quote) if old_quote else None,
            new_quote=dict(quotes.get(str(winner.get("token_id") or "")) or {}),
            reference=reference,
        )
        freshness = _fresh_exit_quote(old_quote, winner, reference, contract)
        if freshness:
            cumulative["correct_candidate_blocked_by_owner"] = int(cumulative.get("correct_candidate_blocked_by_owner") or 0) + 1
            _record_replacement_wait(receipts, rid, freshness, cumulative, reference); continue
        exit_fill = _full_bid_exit(old_quote, float(active["remaining_shares"]), float(contract["exit"]["fee_rate"]))
        if exit_fill is None:
            cumulative["correct_candidate_blocked_by_owner"] = int(cumulative.get("correct_candidate_blocked_by_owner") or 0) + 1
            _record_replacement_wait(receipts, rid, "upgrade_old_position_full_exit_not_proven", cumulative, reference); continue
        unit_cost = float(active["entry_total_cost_usd"]) / float(active["entry_shares"])
        exit_pnl = float(exit_fill["net_proceeds_usd"]) - float(active["remaining_shares"]) * unit_cost
        chain = {
            "realized_paper_tp_usd": float(active.get("realized_paper_tp_usd") or 0),
            "realized_upgrade_exit_usd": float(active.get("realized_upgrade_exit_usd") or 0) + exit_pnl,
            "upgrade_history": list(active.get("upgrade_history") or []) + [{
                "from_receipt_id": active["active_receipt_id"], "to_receipt_id": rid,
                "old_token_id": active["token_id"], "old_remaining_shares": active["remaining_shares"],
                "old_exit_fill": exit_fill, "old_exit_pnl_usd": exit_pnl, "at_utc": old_quote.get("captured_at_utc"),
            }],
        }
        history[event_id] = dict(chain)
        ledger.append({"event": "CAPITAL_CLOSED_FOR_REPLACEMENT", "economic_event_id": event_id,
                       "receipt_id": active["active_receipt_id"], "at_utc": old_quote.get("captured_at_utc"),
                       "realized_pnl_usd": exit_pnl})
        positions[event_id] = _position(winner, contract, chain)
        ledger.append({"event": "CAPITAL_OPENED_AFTER_REPLACEMENT", "economic_event_id": event_id,
                       "receipt_id": rid, "at_utc": winner["entry"]["at_utc"],
                       "capital_usd": winner["entry"]["total_cost_usd"]})
        receipts[rid]["decision"] = "ACCEPTED_REPLACEMENT"
        cumulative["replacements_accepted"] = int(cumulative.get("replacements_accepted") or 0) + 1
        emitted.append({"event": "POSITION_REPLACED", "economic_event_id": event_id, "receipt_id": rid})
    passports = weather.passport_index(closeouts)
    for event_id, position in positions.items():
        if position.get("status") != "CLOSED_OFFICIAL":
            for event in _tranche_updates(position, quotes.get(str(position.get("token_id") or "")), contract):
                cumulative["paper_exits_realized"] = int(cumulative.get("paper_exits_realized") or 0) + 1
                emitted.append({**event, "economic_event_id": event_id})
                ledger.append({**event, "economic_event_id": event_id})
            official = _official_close(position, passports.get(f"{position['station']}|{position['local_date']}") or {}, reference)
            if official:
                cumulative["official_events_closed"] = int(cumulative.get("official_events_closed") or 0) + 1
                emitted.append({**official, "economic_event_id": event_id})
                ledger.append({**official, "economic_event_id": event_id, "at_utc": reference.isoformat()})
        history[event_id] = {"realized_paper_tp_usd": position.get("realized_paper_tp_usd", 0),
                             "realized_upgrade_exit_usd": position.get("realized_upgrade_exit_usd", 0),
                             "upgrade_history": list(position.get("upgrade_history") or [])}
    next_state = seal({**unsigned(current), "receipts": receipts, "positions": positions,
        "capital_ledger": ledger, "economic_history": history, "cumulative_diagnostics": cumulative,
        "last_diagnostics": {"status": "PROCESSED", "new_receipts": sum(r.get("recorded_at_utc") == reference.isoformat() for r in receipts.values()),
            "active_owners": sum(p.get("status") != "CLOSED_OFFICIAL" for p in positions.values()),
            "rejection_counts": dict(sorted(rejected.items()))},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, emitted


def _open_mark(position: Mapping[str, Any], quote: Mapping[str, Any] | None, reference: datetime,
               contract: Mapping[str, Any]) -> dict[str, Any]:
    if position.get("status") == "CLOSED_OFFICIAL":
        return {"status": "NOT_APPLICABLE", "reason": "position_closed"}
    captured = _time((quote or {}).get("captured_at_utc"))
    if captured is None:
        return {"status": "NO_EVIDENCE", "reason": "bid_book_missing"}
    age = (reference - captured).total_seconds()
    if age < 0 or age > float(contract["execution"]["maximum_quote_age_seconds"]):
        return {"status": "NO_EVIDENCE", "reason": "bid_book_stale"}
    shares = float(position.get("remaining_shares") or 0)
    fill = _full_bid_exit(quote, shares, float(contract["exit"]["fee_rate"]))
    if fill is None:
        return {"status": "NO_EVIDENCE", "reason": "insufficient_bid_depth"}
    unit_cost = float(position["entry_total_cost_usd"]) / float(position["entry_shares"])
    return {"status": "EXECUTABLE", "remaining_shares": shares, "net_proceeds_usd": fill["net_proceeds_usd"],
            "unrealized_pnl_usd": float(fill["net_proceeds_usd"]) - shares * unit_cost,
            "captured_at_utc": captured.isoformat(), "book_hash": quote.get("book_hash")}


def build_report(state: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
                 *, reference: datetime) -> dict[str, Any]:
    positions = list((state.get("positions") or {}).values()); quotes = _quote_index(atomic)
    marks = {p["economic_event_id"]: _open_mark(p, quotes.get(str(p.get("token_id") or "")), reference, contract) for p in positions}
    official = [p["official_settlement"] for p in positions if p.get("official_settlement")]
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": reference.isoformat(),
        "economic_events": len(positions), "open_positions": sum(p.get("status") != "CLOSED_OFFICIAL" for p in positions),
        "accepted_receipts": sum(str(r.get("decision") or "").startswith("ACCEPTED") for r in (state.get("receipts") or {}).values()),
        "official_settlement": {"closed": len(official), "pnl_usd": sum(float(x.get("realized_pnl_usd") or 0) for x in official)},
        "realized_paper_tp": {"pnl_usd": sum(float(p.get("realized_paper_tp_usd") or 0) for p in positions), "not_added_to_official": True},
        "realized_replacement_exit": {"pnl_usd": sum(float(p.get("realized_upgrade_exit_usd") or 0) for p in positions), "not_added_to_other_lines": True},
        "open_mark": {"positions": marks, "not_added_to_official_or_realized": True,
                      "unpriceable_positions": sum(m.get("status") == "NO_EVIDENCE" for m in marks.values())},
        "positions": positions, "cumulative_diagnostics": state.get("cumulative_diagnostics"),
        "last_diagnostics": state.get("last_diagnostics"), "profit_proven": False, "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/single_owner_lifecycle_v2.json")
    parser.add_argument("--source-board", type=Path, default=ROOT / "outputs/opportunity_lifecycle_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/single_owner_lifecycle_v2")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, sha = load_contract(args.contract); source = board.read_json(args.source_board)
    atomic = board.read_json(args.atomic); state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite single owner lifecycle v2 state")
        state = initialize_state(sha, source, reference=now); events = []
    else:
        state, events = process_cycle(source, atomic, board.read_json(args.official_closeouts),
                                      board.read_json(state_path), contract, sha, reference=now,
                                      new_entries_allowed=not args.closeout_only)
    board.atomic_json(state_path, state)
    board.atomic_json(args.output_dir / "latest.json", build_report(state, atomic, contract, reference=now))
    print(board.canonical({"events": len(events), "economic_events": len(state["positions"]), **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
