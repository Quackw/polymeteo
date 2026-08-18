#!/usr/bin/env python3
"""Frozen forward-only paper cohort for same-epoch fast heating receipts."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.fast_causal_heating_v1 import bucket_reachability  # noqa: E402
from core import paper_execution_engine_v1 as execution  # noqa: E402
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine  # noqa: E402
from work import build_weather_first_adaptive_bridge_v1 as bridge  # noqa: E402


CONTRACT_SCHEMA = "fast_causal_heating_forward_contract_v1"
STATE_SCHEMA = "fast_causal_heating_forward_state_v1"
REPORT_SCHEMA = "fast_causal_heating_forward_report_v1"
COHORT_ID = "FAST_CAUSAL_HEATING_V1"
POLICY = "FAST_CAUSAL_HEATING"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("fast heating forward contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("fast heating safety mismatch")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("automatic model promotion forbidden")
    return value, engine.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def initialize_state(contract_sha256: str, baseline_ids: set[str], *, reference: datetime) -> dict[str, Any]:
    return seal({
        "schema_version": STATE_SCHEMA, "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_observation_ids": sorted(baseline_ids),
        "processed_observation_ids": sorted(baseline_ids),
        "opportunities": {},
        "last_diagnostics": {"status": "INITIALIZED_FORWARD_ONLY", "baseline_observations": len(baseline_ids)},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], digest: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("fast heating state identity mismatch")
    if state.get("contract_sha256") != digest:
        raise ValueError("fast heating frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("fast heating state integrity mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("fast heating state safety mismatch")
    return dict(state)


def candidate_from_group(
    rows: list[Mapping[str, Any]], assessment: Mapping[str, Any] | None,
    contract: Mapping[str, Any], boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    by_role = {str(row.get("role") or ""): row for row in rows}
    anchor = by_role.get("current_yes"); selected = by_role.get("higher_step_1_yes")
    if anchor is None or selected is None:
        return None, "required_adjacent_roles_missing"
    signal = engine.parse_time(anchor.get("trigger_observed_at_utc"))
    if signal is None or signal <= boundary:
        return None, "pre_boundary_or_invalid_signal_clock"
    if not isinstance(assessment, Mapping):
        return None, "fast_heating_assessment_missing"
    if str(assessment.get("station") or "").upper() != str(anchor.get("station") or "").upper() or str(assessment.get("local_date") or "") != str(anchor.get("local_date") or ""):
        return None, "fast_heating_station_day_mismatch"
    if str(assessment.get("station_observed_at_utc") or "") != str(anchor.get("trigger_observed_at_utc") or ""):
        return None, "fast_heating_station_epoch_mismatch"
    if (assessment.get("causal_clock") or {}).get("status") != "PROVEN":
        return None, "fast_heating_causal_clock_not_proven"
    if assessment.get("verdict") != contract["selection"]["required_heating_verdict"]:
        return None, "fast_heating_continuation_not_proven"
    gain = assessment.get("remaining_gain") if isinstance(assessment.get("remaining_gain"), Mapping) else {}
    if gain.get("status") != "PROVEN" or gain.get("source_observed_at_utc") != anchor.get("trigger_observed_at_utc"):
        return None, "timestamped_remaining_gain_not_proven"
    current_native = engine.number(anchor.get("new_max_native"))
    if current_native is None:
        return None, "station_max_missing"
    current_c = (current_native - 32) * 5 / 9 if str(anchor.get("market_unit") or "") == "F" else current_native
    current_interval = anchor.get("bucket_interval_c") or {}
    selected_interval = selected.get("bucket_interval_c") or {}
    if not engine.contains(current_interval, current_c):
        return None, "current_bucket_does_not_contain_station_max"
    current_high = engine.number(current_interval.get("high")); selected_low = engine.number(selected_interval.get("low"))
    adjacent = current_high is not None and selected_low is not None and abs(current_high - selected_low) <= 1e-6
    reachability = bucket_reachability(
        observed_max_c=current_c, bucket_interval_c=selected_interval,
        remaining_gain=gain, adjacent_to_reached=adjacent,
    )
    if reachability["status"] != contract["selection"]["required_reachability_status"]:
        return None, f"bucket_{str(reachability['status']).lower()}"
    actual_reasons = set(selected.get("entry_reasons") or [])
    if actual_reasons - {"order_minimum_not_met"}:
        return None, "selected_role_has_non_sizing_rejection"
    quote = bridge.quote_from_receipt(selected)
    if not quote["asks_top"] or engine.number(quote.get("best_bid")) is None or not quote["bids_top"]:
        return None, "two_sided_causal_book_missing"
    minimum = engine.number(quote.get("order_min_size"))
    if minimum is None or minimum <= 0:
        return None, "order_minimum_missing"
    cfg = contract["execution"]
    fill = execution.adaptive_minimum_ask_fill(
        quote, base_cash_usd=float(cfg["base_cash_usd"]), order_min_size=minimum,
        fee_rate=float(cfg["fee_rate"]), maximum_total_cost_usd=float(cfg["maximum_total_cost_usd"]),
    )
    average = engine.number(fill.get("average_ask"))
    if fill.get("fully_filled") is not True or fill.get("within_total_cost_cap") is not True:
        return None, "adaptive_execution_not_fillable"
    if average is None or average > float(cfg["maximum_entry_average_ask_for_tp25_feasibility"]):
        return None, "entry_price_cannot_support_tp25"
    return {
        "economic_opportunity_id": f"{anchor['station']}|{anchor['local_date']}",
        "station": anchor["station"], "local_date": anchor["local_date"],
        "event_slug": selected.get("event_slug"), "signal_at_utc": signal.isoformat(),
        "heating_observation_id": assessment.get("observation_id"),
        "heating_verdict": assessment.get("verdict"),
        "climatological_phase": assessment.get("climatological_phase"),
        "remaining_gain": dict(gain), "bucket_reachability": reachability,
        "selected_role": "higher_step_1_yes",
        "target_bucket_market_unit": selected.get("bucket_market_unit"),
        "target_bucket_label": selected.get("bucket_label"),
        "target_token_id": selected.get("token_id"),
        "entry_book_hash": selected.get("book_hash"),
        "entry_quote_captured_at_utc": selected.get("quote_captured_at_utc"),
        "entry_fill": fill,
    }, "eligible"


def make_opportunity(candidate: Mapping[str, Any]) -> dict[str, Any]:
    fill = candidate["entry_fill"]
    policy = {
        "policy": POLICY, "status": "FILLED", "entered_at_utc": candidate["entry_quote_captured_at_utc"],
        "shares": fill["shares"], "average_price": fill["average_ask"],
        "entry_cash_usd": fill["cost_usd"], "entry_fee_usd": fill["entry_fee_usd"],
        "entry_total_cost_usd": fill["entry_total_cost_usd"], "fill_mode": fill["mode"],
        "book_hash": candidate["entry_book_hash"],
        "quote_captured_at_utc": candidate["entry_quote_captured_at_utc"],
        "exit_lanes": engine.make_exit_lanes(),
    }
    return {
        "schema_version": "fast_causal_heating_opportunity_v1",
        **{key: value for key, value in candidate.items() if key != "entry_fill"},
        "cohort_id": COHORT_ID, "status": "OPEN", "target_reached_at_utc": None,
        "execution_policies": {POLICY: policy}, "safety": dict(SAFETY),
    }


def report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, POLICY); official = line["HOLD_OFFICIAL"]
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["closed"] < required: reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_case_usd"] <= 0: reasons.append("official_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": reference.isoformat(),
        "economic_opportunities": len(rows), "execution_line": line,
        "official_settlement": official,
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "review": {"status": "COLLECTING", "profit_proven": False, "reasons": reasons},
        "aggregation_contract": {"cross_strategy_totals_forbidden": True, "not_additive_with": contract["reporting"]["not_additive_with"]},
        "last_diagnostics": state.get("last_diagnostics"), "safety": dict(SAFETY),
    }


def process_cycle(
    jump_state: Mapping[str, Any], heating_state: Mapping[str, Any], atomic: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
    token_settlements: Mapping[str, tuple[float, str | None]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary
    observations = jump_state.get("observations_by_id") or {}
    processed = set(current.get("processed_observation_ids") or [])
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for oid, row in observations.items():
        if oid not in processed and isinstance(row, Mapping):
            groups[str(row.get("request_id") or "")].append(row)
    assessments = heating_state.get("latest_assessments") or {}
    opportunities = {k: dict(v) for k, v in (current.get("opportunities") or {}).items()}
    events: list[dict[str, Any]] = []; rejections: Counter[str] = Counter(); created = 0
    if new_entries_allowed:
        for request_id, rows in groups.items():
            anchor = next((row for row in rows if row.get("role") == "current_yes"), {})
            key = f"{str(anchor.get('station') or '').upper()}|{anchor.get('local_date') or ''}"
            candidate, reason = candidate_from_group(rows, assessments.get(key), contract, boundary)
            if candidate is None:
                rejections[reason] += 1; continue
            oid = candidate["economic_opportunity_id"]
            if oid in opportunities:
                rejections["station_day_opportunity_already_exists"] += 1; continue
            opportunities[oid] = make_opportunity(candidate); created += 1
            events.append({"event": "fast_causal_heating_entry_frozen", "economic_opportunity_id": oid, "at_utc": candidate["entry_quote_captured_at_utc"], "signal_at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    highs: dict[tuple[str, str], float] = {}
    for row in observations.values():
        if not isinstance(row, Mapping): continue
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        high = engine.number(row.get("new_max_native"))
        if all(key) and high is not None: highs[key] = max(highs.get(key, high), high)
    for oid, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        if high is not None and high >= float(opportunity["target_bucket_market_unit"]) and opportunity.get("target_reached_at_utc") is None:
            opportunity["target_reached_at_utc"] = reference.isoformat()
            for existing_policy in opportunity.get("execution_policies", {}).values():
                for lane in existing_policy.get("exit_lanes", {}).values():
                    if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                        lane["status"] = "ACTIVE"
            events.append({"event": "fast_causal_heating_target_reached", "economic_opportunity_id": oid, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
        policy = opportunity["execution_policies"][POLICY]
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        if opportunity.get("target_reached_at_utc"):
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                    lane["status"] = "ACTIVE"
            for event in engine.update_tp_lanes(policy, quote, bridge.exit_engine_contract(contract)):
                events.append({**event, "economic_opportunity_id": oid, "cohort_id": COHORT_ID})
        # Exact-token official closure is shared arithmetic; rename only the
        # emitted event while preserving this cohort's independent policy.
        settlement = (token_settlements or {}).get(str(opportunity.get("target_token_id") or ""))
        if settlement and opportunity.get("status") != "CLOSED_OFFICIAL":
            payout, closed_at = settlement; closed = engine.parse_time(closed_at)
            entered = engine.parse_time(policy.get("entered_at_utc"))
            if payout in {0.0, 1.0} and closed and entered and entered <= closed <= reference:
                shares = engine.number(policy.get("shares")); total = engine.number(policy.get("entry_total_cost_usd"))
                if shares is not None and total is not None:
                    pnl = shares * payout - total
                    policy["exit_lanes"]["HOLD_OFFICIAL"].update({
                        "status": "CLOSED_OFFICIAL", "closed_at_utc": closed.isoformat(),
                        "winner": payout == 1.0, "official_token_payout": payout,
                        "realized_pnl_usd": round(pnl, 8), "settlement_identity": "EXACT_TARGET_TOKEN",
                    })
                    opportunity["status"] = "CLOSED_OFFICIAL"
                    events.append({"event": "fast_causal_heating_official_hold_closed", "economic_opportunity_id": oid, "pnl_usd": round(pnl, 8), "closed_at_utc": closed.isoformat(), "cohort_id": COHORT_ID})
    next_state = seal({
        **unsigned(current),
        "processed_observation_ids": sorted(processed | {str(key) for key in observations}),
        "opportunities": opportunities,
        "last_diagnostics": {"status": "PROCESSED", "new_groups": len(groups), "new_opportunities": created, "rejection_counts": dict(sorted(rejections.items()))},
        "updated_at_utc": reference.isoformat(),
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY",
        "safety": dict(SAFETY),
    })
    return next_state, report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/fast_causal_heating_forward_v1.json")
    parser.add_argument("--jump-journal-dir", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1")
    parser.add_argument("--heating-state", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/fast_causal_heating_forward_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, digest = load_contract(args.contract); state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite fast heating state")
        state = initialize_state(digest, bridge.load_all_jump_journal_ids(args.jump_journal_dir), reference=now)
        engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY})); return 0
    current = engine.read_json(state_path); boundary = engine.parse_time(current.get("activation_boundary_utc"))
    if boundary is None: raise ValueError("fast heating activation boundary invalid")
    observations = bridge.load_jump_journal_rows(
        args.jump_journal_dir, boundary=boundary,
        processed_ids=set(current.get("processed_observation_ids") or []),
    )
    wanted = {str(row.get("target_token_id") or "") for row in (current.get("opportunities") or {}).values() if isinstance(row, Mapping) and row.get("status") != "CLOSED_OFFICIAL"}
    state, latest, events = process_cycle(
        {"observations_by_id": observations}, engine.read_json(args.heating_state),
        engine.read_json(args.atomic), current, contract, digest, reference=now,
        new_entries_allowed=not args.closeout_only,
        token_settlements=bridge.load_token_settlements(args.settlement_cache, wanted),
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", latest)
    print(engine.canonical({"journal_events": len(events), "economic_opportunities": latest["economic_opportunities"], **SAFETY})); return 0


if __name__ == "__main__":
    raise SystemExit(main())
