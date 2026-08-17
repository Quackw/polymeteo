#!/usr/bin/env python3
"""Forward-only paper receiver for station jumps before market rotation.

The target is exactly the settlement-authorized reached bucket.  An entry is
frozen only while a different old leader still leads the causal atomic book;
therefore a later reprice can be measured without using it to select the row.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as paper_execution
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine
from work import build_weather_confirmed_rotation_cycle6_v1 as rotation
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as evidence

CONTRACT_SCHEMA = "pre_rotation_market_lag_receiver_contract_v1"
STATE_SCHEMA = "pre_rotation_market_lag_receiver_state_v1"
REPORT_SCHEMA = "pre_rotation_market_lag_receiver_report_v1"
COHORT_ID = "pre_rotation_market_lag_receiver_v1"
SAFETY = dict(rotation.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = engine.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("cohort_id") != COHORT_ID:
        raise ValueError("pre-rotation lag receiver contract identity mismatch")
    if contract.get("safety") != SAFETY:
        raise ValueError("pre-rotation lag receiver safety mismatch")
    entry = contract.get("entry") or {}
    if entry.get("target_degree_offset_from_authorized_max") != 0:
        raise ValueError("receiver must target exactly the reached bucket")
    if float(entry.get("stake_usd") or 0) != 10.0:
        raise ValueError("receiver paper stake must remain $10")
    if not 0 < float(entry["minimum_entry_price"]) <= float(entry["maximum_entry_price"]) < 1:
        raise ValueError("receiver price lane invalid")
    if sorted(float(v) for v in (contract.get("exit") or {}).get("take_profit_returns") or []) != [0.25, 0.5, 0.9]:
        raise ValueError("receiver TP contract mismatch")
    if (contract.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("automatic receiver promotion forbidden")
    return contract, engine.digest(contract)


def _unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "state_integrity_sha256"}


def _seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = _unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("pre-rotation lag receiver state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("pre-rotation lag receiver frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(_unsigned(state)):
        raise ValueError("pre-rotation lag receiver state integrity mismatch")
    if state.get("safety") != SAFETY or engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("pre-rotation lag receiver state safety or clock mismatch")
    return dict(state)


def initialize_state(architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract_sha256: str, *, reference: datetime) -> dict[str, Any]:
    generation, _ = engine.validate_inputs(architecture, atomic, reference=reference, fresh=True)
    return _seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "baseline_capture_generation_id": generation,
        "last_processed_capture_generation_id": generation,
        "previous_event_books": rotation.capture_book_state(atomic),
        "opportunities": {},
        "last_generation_diagnostics": {"capture_generation_id": generation, "status": "BASELINED_NO_BACKFILL"},
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def _reached_quote(event: Mapping[str, Any], authorized: float) -> Mapping[str, Any] | None:
    matches = [q for q in engine.sorted_unique_yes_quotes(event) if engine.contains(q.get("bucket_interval_c") or {}, authorized)]
    return matches[0] if len(matches) == 1 else None


def lag_candidate(row: Mapping[str, Any], event: Mapping[str, Any], previous: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[dict[str, Any] | None, Counter[str]]:
    reasons: Counter[str] = Counter()
    current_at = engine.parse_time(event.get("captured_at_utc"))
    if current_at is None:
        current_at = max(
            (engine.parse_time(quote.get("captured_at_utc")) for quote in engine.yes_quotes(event)),
            default=None,
        )
    previous_at = engine.parse_time(previous.get("captured_at_utc"))
    if current_at is None or previous_at is None or previous_at >= current_at:
        return None, Counter({"previous_book_not_causal": 1})
    authorized = evidence.number((row.get("source_authority_receipt") or {}).get("authorized_max_c"))
    if authorized is None:
        return None, Counter({"authorized_max_missing": 1})
    target = _reached_quote(event, authorized)
    if target is None:
        return None, Counter({"reached_bucket_missing_or_ambiguous": 1})
    target_token = str(target.get("token_id") or "")
    prior_target = (previous.get("quotes") or {}).get(target_token)
    leader = rotation.previous_leader(previous)
    if not target_token or not isinstance(prior_target, Mapping) or leader is None:
        return None, Counter({"previous_target_or_leader_missing": 1})
    leader_token = str(leader.get("token_id") or "")
    current = rotation.quote_by_token(event)
    current_leader = max((q for q in current.values() if evidence.number(q.get("best_bid")) is not None), key=lambda q: float(evidence.number(q.get("best_bid")) or 0), default=None)
    if leader_token == target_token or current_leader is None or str(current_leader.get("token_id") or "") != leader_token:
        return None, Counter({"old_leader_does_not_still_lead": 1})
    previous_ask = evidence.number(prior_target.get("best_ask"))
    current_bid = evidence.number(target.get("best_bid"))
    if previous_ask is None or (current_bid is not None and current_bid + 1e-12 >= previous_ask):
        return None, Counter({"target_already_traded_through_previous_ask": 1})
    fill = rotation.ask_fill_cash(target, float(contract["entry"]["stake_usd"]))
    shares = evidence.number(fill.get("shares")); average = evidence.number(fill.get("average_ask")); cost = evidence.number(fill.get("cost_usd"))
    minimum = evidence.number(target.get("order_min_size"))
    if fill.get("fully_filled") is not True or shares is None or average is None or cost is None:
        return None, Counter({"ten_dollar_vwap_not_fully_filled": 1})
    if minimum is None or shares + 1e-9 < minimum:
        return None, Counter({"market_order_minimum_not_met": 1})
    entry = contract["entry"]
    if not float(entry["minimum_entry_price"]) <= average <= float(entry["maximum_entry_price"]):
        return None, Counter({"ten_dollar_vwap_outside_frozen_price_lane": 1})
    fee = engine.fee(shares, average, float(entry["fee_rate"])); total = cost + fee
    probability = rotation.probability_by_interval(event).get((evidence.number((target.get("bucket_interval_c") or {}).get("low")), evidence.number((target.get("bucket_interval_c") or {}).get("high"))))
    return {
        "economic_opportunity_id": f"{str(row.get('station') or '').upper()}|{row.get('local_date')}",
        "station": str(row.get("station") or "").upper(), "local_date": str(row.get("local_date") or ""), "event_slug": str(row.get("event_slug") or ""),
        "signal_at_utc": current_at.isoformat(), "capture_generation_id": event.get("capture_generation_id"),
        "settlement_authorized_max_c": authorized, "target_bucket_label": target.get("bucket_label"), "target_bucket_interval_c": dict(target.get("bucket_interval_c") or {}), "target_token_id": target_token,
        "final_tmax_probability_at_entry": probability,
        "selection_semantics": "settlement_authorized_reached_bucket_before_market_rotation_not_final_tmax_argmax",
        "lag_proof": {"old_leader_token_id": leader_token, "old_leader_bucket_label": leader.get("bucket_label"), "old_leader_previous_bid": leader.get("best_bid"), "old_leader_current_bid": (current.get(leader_token) or {}).get("best_bid"), "target_previous_ask": previous_ask, "target_current_bid": current_bid},
        "entry_quote": dict(target), "entry_fill": fill, "entry_fee_usd": fee, "entry_total_cost_usd": total,
        "source_authority_receipt": dict(row.get("source_authority_receipt") or {}),
    }, reasons


def _make_opportunity(candidate: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    fill = candidate["entry_fill"]
    return {
        "schema_version": "pre_rotation_market_lag_receiver_opportunity_v1",
        **{k: v for k, v in candidate.items() if k not in {"entry_quote", "entry_fill"}},
        "cohort_id": COHORT_ID, "status": "OPEN", "rotation_first_proven_at_utc": None,
        "execution": {"policy": "MARKET_TAKER_FIXED_10USD_VWAP", "shares": fill["shares"], "average_price": fill["average_ask"], "entry_cash_usd": fill["cost_usd"], "entry_fee_usd": candidate["entry_fee_usd"], "entry_total_cost_usd": candidate["entry_total_cost_usd"], "tp25": None, "tp50": None, "tp90": None, "official_settlement": None, "open_mark": None},
        "safety": dict(SAFETY),
    }


def _update(opportunity: dict[str, Any], quote: Mapping[str, Any] | None, closeout: Mapping[str, Any] | None, reference: datetime, contract: Mapping[str, Any]) -> None:
    execution = opportunity["execution"]
    if quote:
        mark = paper_execution.exit_mark(
            quote, float(execution["shares"]),
            float(execution["entry_total_cost_usd"]),
            float(contract["entry"]["fee_rate"]),
        )
        if mark:
            fill = mark["fill"]
            pnl = float(mark["pnl_after_all_costs_usd"])
            ret = float(mark["return_after_all_costs"])
            execution["open_mark"] = {"as_of_utc": reference.isoformat(), "executable_pnl_usd": pnl, "return": ret, "book_hash": quote.get("book_hash")}
            if opportunity.get("rotation_first_proven_at_utc") is None and evidence.number(quote.get("best_bid")) is not None and evidence.number(quote.get("best_bid")) + 1e-12 >= float(opportunity["lag_proof"]["target_previous_ask"]):
                opportunity["rotation_first_proven_at_utc"] = reference.isoformat()
                opportunity["lag_seconds_to_rotation_upper_bound"] = (reference - engine.parse_time(opportunity["signal_at_utc"])).total_seconds()
            for label, threshold in (("tp25", .25), ("tp50", .5), ("tp90", .9)):
                if execution[label] is None and ret >= threshold:
                    execution[label] = {"realized_at_utc": reference.isoformat(), "executable_return": ret, "book_hash": quote.get("book_hash")}
    if closeout and execution["official_settlement"] is None:
        collected = engine.parse_time(closeout.get("collected_at_utc"))
        maximum = evidence.number(closeout.get("official_daily_max_c"))
        aligned = (
            closeout.get("status") == "PROVEN"
            and closeout.get("source_finalized") is True
            and closeout.get("station_aligned") is True
            and closeout.get("date_aligned") is True
            and str(closeout.get("station") or "").upper() == opportunity["station"]
            and str(closeout.get("market_date") or "") == opportunity["local_date"]
            and collected is not None and collected <= reference and maximum is not None
        )
        if aligned:
            payout = 1.0 if engine.contains(opportunity["target_bucket_interval_c"], maximum) else 0.0
            pnl = payout * float(execution["shares"]) - float(execution["entry_total_cost_usd"])
            execution["official_settlement"] = {"status": "PROVEN", "payout": payout, "official_daily_max_c": maximum, "pnl_usd": pnl, "settled_at_utc": collected.isoformat(), "passport_sha256": closeout.get("passport_sha256")}
            opportunity["status"] = "OFFICIALLY_CLOSED"


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    closed = [r["execution"]["official_settlement"] for r in rows if r["execution"]["official_settlement"]]
    pnls = [float(r["pnl_usd"]) for r in closed]
    return {"schema_version": REPORT_SCHEMA, "generated_at_utc": reference.isoformat(), "cohort_id": COHORT_ID, "activation_boundary_utc": state.get("activation_boundary_utc"), "economic_opportunities": len(rows), "causal_pre_rotation_windows": sum(r.get("rotation_first_proven_at_utc") is not None for r in rows), "official_settlement": {"closed": len(closed), "pnl_usd": sum(pnls), "pnl_without_largest_winner_usd": sum(pnls) - max([p for p in pnls if p > 0], default=0.0)}, "realized_paper_tp": {k: sum(r["execution"][k] is not None for r in rows) for k in ("tp25", "tp50", "tp90")}, "open_mark": {"positions": sum(r["status"] == "OPEN" for r in rows), "not_added_to_official_or_tp": True}, "last_generation_diagnostics": state.get("last_generation_diagnostics"), "review": {"status": "COLLECTING", "profit_proven": False, "automatic_promotion": False}, "aggregation_contract": {"official_settlement_realized_paper_tp_and_open_mark_are_separate": True, "cross_strategy_totals_forbidden": True, "not_additive_with": contract["reporting"]["not_additive_with"]}, "recent_opportunities": sorted(rows, key=lambda r: r["signal_at_utc"], reverse=True)[:50], "safety": dict(SAFETY)}


def process_cycle(architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime, new_entries_allowed: bool = True) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256); boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary
    try: generation, _ = engine.validate_inputs(architecture, atomic, reference=reference, fresh=False)
    except engine.GenerationAlignmentPending: return current, build_report(current, contract, reference), []
    opportunities = {k: dict(v) for k, v in current["opportunities"].items()}; journal = []
    if generation != current.get("last_processed_capture_generation_id"):
        gates, rejects = rotation.clean_gate_rows(architecture, {"entry": {**contract["entry"], "minimum_one_more_or_hotter_probability": 0.0}}, boundary)
        indexed = engine.event_index(atomic)
        if new_entries_allowed:
            for key, row in gates.items():
                identity = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("event_slug") or "")); event = indexed.get(identity); previous = current["previous_event_books"].get(key)
                if event is None or not isinstance(previous, Mapping): rejects["atomic_event_or_previous_book_missing"] += 1; continue
                candidate, reasons = lag_candidate(row, event, previous, contract); rejects.update(reasons)
                oid = f"{identity[0]}|{identity[1]}"
                if candidate and oid not in opportunities:
                    opportunities[oid] = _make_opportunity(candidate, contract); journal.append({"event": "pre_rotation_lag_entry_frozen", "opportunity": opportunities[oid]})
        current["previous_event_books"] = rotation.capture_book_state(atomic); current["last_processed_capture_generation_id"] = generation
        current["last_generation_diagnostics"] = {"capture_generation_id": generation, "clean_heating_gate_rows": len(gates), "new_opportunities": len(journal), "rejection_counts": dict(sorted(rejects.items()))}
    quotes = engine.all_current_quotes(atomic); passports = engine.passport_index(closeouts)
    for oid, opportunity in opportunities.items(): _update(opportunity, quotes.get(opportunity["target_token_id"]), passports.get(oid), reference, contract)
    next_state = _seal({**_unsigned(current), "opportunities": opportunities, "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, build_report(next_state, contract, reference), journal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/pre_rotation_market_lag_receiver_v1.json"); parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json"); parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json"); parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json"); parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/pre_rotation_market_lag_receiver_v1"); parser.add_argument("--initialize", action="store_true"); parser.add_argument("--closeout-only", action="store_true"); args = parser.parse_args()
    now = datetime.now(timezone.utc); contract, sha = load_contract(args.contract); architecture = engine.read_json(args.architecture); atomic = engine.read_json(args.atomic); state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite pre-rotation lag receiver state")
        state = initialize_state(architecture, atomic, sha, reference=now); engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now)); return 0
    state, report, events = process_cycle(architecture, atomic, engine.read_json(args.official_closeouts), engine.read_json(state_path), contract, sha, reference=now, new_entries_allowed=not args.closeout_only)
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events); engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", report); print(engine.canonical({"economic_opportunities": report["economic_opportunities"], "profit_proven": False, **SAFETY})); return 0


if __name__ == "__main__": raise SystemExit(main())
