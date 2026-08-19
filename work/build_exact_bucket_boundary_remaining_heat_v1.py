#!/usr/bin/env python3
"""Forward-only exact bucket-boundary remaining-heat paper cohort."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.fast_causal_heating_v1 import exact_boundary_crossing_assessment  # noqa: E402
from core import paper_execution_engine_v1 as execution  # noqa: E402
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine  # noqa: E402
from work import build_weather_first_adaptive_bridge_v1 as bridge  # noqa: E402

CONTRACT_SCHEMA = "exact_bucket_boundary_remaining_heat_contract_v1"
STATE_SCHEMA = "exact_bucket_boundary_remaining_heat_state_v1"
REPORT_SCHEMA = "exact_bucket_boundary_remaining_heat_report_v1"
OPPORTUNITY_SCHEMA = "exact_bucket_boundary_remaining_heat_opportunity_v1"
COHORT_ID = "EXACT_BUCKET_BOUNDARY_REMAINING_HEAT_V1"
POLICY = "EXACT_BOUNDARY_ADAPTIVE"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("exact boundary contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("exact boundary safety mismatch")
    selection = value.get("selection") or {}
    if selection.get("selected_role") != "higher_step_1_yes":
        raise ValueError("exact boundary must select exact-next YES")
    if set(selection.get("forbidden_roles") or []) != {"current_no", "higher_step_2_yes"}:
        raise ValueError("exact boundary forbidden roles mismatch")
    if selection.get("price_used_for_selection") is not False:
        raise ValueError("price cannot select exact boundary basket")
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


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("exact boundary state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("exact boundary frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("exact boundary state integrity mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("exact boundary state safety mismatch")
    if engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("exact boundary activation boundary invalid")
    return dict(state)


def candidate_from_group(
    rows: list[Mapping[str, Any]], assessment: Mapping[str, Any] | None,
    contract: Mapping[str, Any], boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    by_role = {str(row.get("role") or ""): row for row in rows}
    anchor = by_role.get("current_yes")
    selected = by_role.get("higher_step_1_yes")
    if anchor is None or selected is None:
        return None, "required_adjacent_roles_missing"
    signal = engine.parse_time(anchor.get("trigger_observed_at_utc"))
    if signal is None or signal <= boundary:
        return None, "pre_boundary_or_invalid_signal_clock"
    if not isinstance(assessment, Mapping):
        return None, "fast_heating_assessment_missing"
    station = str(anchor.get("station") or "").upper()
    local_date = str(anchor.get("local_date") or "")
    if str(assessment.get("station") or "").upper() != station or str(assessment.get("local_date") or "") != local_date:
        return None, "fast_heating_station_day_mismatch"
    same_epoch = str(assessment.get("station_observed_at_utc") or "") == str(anchor.get("trigger_observed_at_utc") or "")
    gain = assessment.get("remaining_gain") if isinstance(assessment.get("remaining_gain"), Mapping) else {}
    same_epoch = same_epoch and gain.get("source_observed_at_utc") == anchor.get("trigger_observed_at_utc")
    maximum_native = engine.number(anchor.get("new_max_native"))
    if maximum_native is None:
        return None, "station_max_missing"
    maximum_c = (maximum_native - 32) * 5 / 9 if str(anchor.get("market_unit") or "") == "F" else maximum_native
    crossing = exact_boundary_crossing_assessment(
        observed_max_c=maximum_c,
        current_bucket_interval_c=anchor.get("bucket_interval_c") or {},
        next_bucket_interval_c=selected.get("bucket_interval_c") or {},
        remaining_gain=gain,
        heating_verdict=assessment.get("verdict"),
        causal_clock=assessment.get("causal_clock") if isinstance(assessment.get("causal_clock"), Mapping) else {},
        same_observation_epoch=same_epoch,
    )
    if crossing["status"] != contract["selection"]["required_crossing_status"]:
        return None, f"crossing_{str(crossing['status']).lower()}"
    actual_reasons = set(selected.get("entry_reasons") or [])
    if actual_reasons - {"order_minimum_not_met"}:
        return None, "selected_role_has_non_sizing_rejection"
    quote = bridge.quote_from_receipt(selected)
    if not quote["asks_top"] or not quote["bids_top"] or engine.number(quote.get("best_bid")) is None:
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
        "economic_opportunity_id": f"{station}|{local_date}",
        "station": station, "local_date": local_date,
        "event_slug": selected.get("event_slug"), "signal_at_utc": signal.isoformat(),
        "heating_observation_id": assessment.get("observation_id"),
        "climatological_phase": assessment.get("climatological_phase"),
        "crossing_assessment": crossing,
        "selected_role": "higher_step_1_yes",
        "target_bucket_market_unit": selected.get("bucket_market_unit"),
        "target_bucket_label": selected.get("bucket_label"),
        "target_bucket_interval_c": dict(selected.get("bucket_interval_c") or {}),
        "market_unit": selected.get("market_unit"),
        "target_side": selected.get("side"),
        "target_token_id": selected.get("token_id"),
        "capture_generation_id": selected.get("capture_generation_id"),
        "entry_book_hash": selected.get("book_hash"),
        "entry_quote_captured_at_utc": selected.get("quote_captured_at_utc"),
        "entry_asks_top": list(selected.get("entry_asks_top") or []),
        "entry_bids_top": list(selected.get("entry_bids_top") or []),
        "entry_order_min_size": selected.get("order_min_size"),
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
        "capture_generation_id": candidate.get("capture_generation_id"),
        "quote_captured_at_utc": candidate["entry_quote_captured_at_utc"],
        "asks_top": list(candidate.get("entry_asks_top") or []),
        "bids_top": list(candidate.get("entry_bids_top") or []),
        "order_min_size": candidate.get("entry_order_min_size"),
        "exit_lanes": engine.make_exit_lanes(),
    }
    return {
        "schema_version": OPPORTUNITY_SCHEMA,
        **{key: value for key, value in candidate.items() if key != "entry_fill"},
        "cohort_id": COHORT_ID, "status": "OPEN", "target_reached_at_utc": None,
        "execution_policies": {POLICY: policy}, "safety": dict(SAFETY),
    }


def report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, POLICY)
    official = line["HOLD_OFFICIAL"]
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["closed"] < required:
        reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_case_usd"] <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(), "economic_opportunities": len(rows),
        "execution_line": line, "official_settlement": official,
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
    opportunities = {key: dict(value) for key, value in (current.get("opportunities") or {}).items()}
    events: list[dict[str, Any]] = []
    rejections: Counter[str] = Counter()
    created = 0
    if new_entries_allowed:
        for rows in groups.values():
            anchor = next((row for row in rows if row.get("role") == "current_yes"), {})
            key = f"{str(anchor.get('station') or '').upper()}|{anchor.get('local_date') or ''}"
            candidate, reason = candidate_from_group(rows, assessments.get(key), contract, boundary)
            if candidate is None:
                rejections[reason] += 1
                continue
            oid = candidate["economic_opportunity_id"]
            if oid in opportunities:
                rejections["station_day_opportunity_already_exists"] += 1
                continue
            opportunities[oid] = make_opportunity(candidate)
            created += 1
            events.append({"event": "exact_boundary_entry_frozen", "economic_opportunity_id": oid, "at_utc": candidate["entry_quote_captured_at_utc"], "signal_at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    highs: dict[tuple[str, str], float] = {}
    for row in observations.values():
        if not isinstance(row, Mapping):
            continue
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        high = engine.number(row.get("new_max_native"))
        if all(key) and high is not None:
            highs[key] = max(highs.get(key, high), high)
    for oid, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        if high is not None and high >= float(opportunity["target_bucket_market_unit"]) and opportunity.get("target_reached_at_utc") is None:
            opportunity["target_reached_at_utc"] = reference.isoformat()
            events.append({"event": "exact_boundary_target_reached", "economic_opportunity_id": oid, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
        policy = opportunity["execution_policies"][POLICY]
        if opportunity.get("target_reached_at_utc"):
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                    lane["status"] = "ACTIVE"
            for event in engine.update_tp_lanes(policy, quotes.get(str(opportunity.get("target_token_id") or "")), bridge.exit_engine_contract(contract)):
                events.append({**event, "economic_opportunity_id": oid, "cohort_id": COHORT_ID})
        settlement = (token_settlements or {}).get(str(opportunity.get("target_token_id") or ""))
        if settlement and opportunity.get("status") != "CLOSED_OFFICIAL":
            payout, closed_at = settlement
            closed = engine.parse_time(closed_at)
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
                    events.append({"event": "exact_boundary_official_hold_closed", "economic_opportunity_id": oid, "pnl_usd": round(pnl, 8), "closed_at_utc": closed.isoformat(), "cohort_id": COHORT_ID})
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
    parser.add_argument("--contract", type=Path, default=ROOT / "config/exact_bucket_boundary_remaining_heat_v1.json")
    parser.add_argument("--jump-journal-dir", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1")
    parser.add_argument("--heating-state", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/exact_bucket_boundary_remaining_heat_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, digest = load_contract(args.contract)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite exact boundary state")
        state = initialize_state(digest, bridge.load_all_jump_journal_ids(args.jump_journal_dir), reference=now)
        engine.atomic_json(state_path, state)
        engine.atomic_json(args.output_dir / "latest.json", report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    current = engine.read_json(state_path)
    boundary = engine.parse_time(current.get("activation_boundary_utc"))
    if boundary is None:
        raise ValueError("exact boundary activation boundary invalid")
    observations = bridge.load_jump_journal_rows(args.jump_journal_dir, boundary=boundary, processed_ids=set(current.get("processed_observation_ids") or []))
    wanted = {str(row.get("target_token_id") or "") for row in (current.get("opportunities") or {}).values() if isinstance(row, Mapping) and row.get("status") != "CLOSED_OFFICIAL"}
    state, latest, events = process_cycle(
        {"observations_by_id": observations}, engine.read_json(args.heating_state),
        engine.read_json(args.atomic), current, contract, digest, reference=now,
        new_entries_allowed=not args.closeout_only,
        token_settlements=bridge.load_token_settlements(args.settlement_cache, wanted),
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state)
    engine.atomic_json(args.output_dir / "latest.json", latest)
    print(engine.canonical({"journal_events": len(events), "economic_opportunities": latest["economic_opportunities"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
