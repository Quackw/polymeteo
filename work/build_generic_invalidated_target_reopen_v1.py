#!/usr/bin/env python3
"""Forward-only generic exact-next paper legs with invalidation replacement."""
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

from work import build_exact_bucket_boundary_remaining_heat_v1 as base  # noqa: E402
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine  # noqa: E402
from work import build_weather_first_adaptive_bridge_v1 as bridge  # noqa: E402

CONTRACT_SCHEMA = "generic_invalidated_target_reopen_contract_v1"
STATE_SCHEMA = "generic_invalidated_target_reopen_state_v1"
REPORT_SCHEMA = "generic_invalidated_target_reopen_report_v1"
OPPORTUNITY_SCHEMA = "generic_invalidated_target_reopen_opportunity_v1"
COHORT_ID = "GENERIC_INVALIDATED_TARGET_REOPEN_V1"
POLICY = base.POLICY
SAFETY = dict(base.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("generic reopen contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("generic reopen safety mismatch")
    selection = value.get("selection") or {}
    if selection.get("selected_role") != "higher_step_1_yes" or selection.get("replacement_requires_prior_target_consumption") is not True:
        raise ValueError("generic reopen selection guards missing")
    if selection.get("target_consumption_states") != ["TARGET_REACHED", "TARGET_INVALIDATED"]:
        raise ValueError("generic reopen consumption states missing")
    if selection.get("price_used_for_selection") is not False:
        raise ValueError("price cannot select generic reopen basket")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("generic reopen automatic promotion forbidden")
    return value, engine.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def initialize_state(contract_sha256: str, baseline_ids: set[str], *, reference: datetime) -> dict[str, Any]:
    return seal({
        "schema_version": STATE_SCHEMA, "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256, "activation_boundary_utc": reference.isoformat(),
        "baseline_observation_ids": sorted(baseline_ids), "processed_observation_ids": sorted(baseline_ids),
        "opportunities": {}, "last_diagnostics": {"status": "INITIALIZED_FORWARD_ONLY"},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("generic reopen state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("generic reopen frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("generic reopen state integrity mismatch")
    if state.get("safety") != SAFETY or engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("generic reopen state boundary or safety mismatch")
    return dict(state)


def make_leg(candidate: Mapping[str, Any], predecessor: str | None) -> dict[str, Any]:
    row = base.make_opportunity(candidate)
    leg_id = f"{candidate['economic_opportunity_id']}|{candidate['target_token_id']}"
    row.update({
        "schema_version": OPPORTUNITY_SCHEMA, "cohort_id": COHORT_ID, "leg_id": leg_id,
        "replacement_of_leg_id": predecessor, "selection_status": "ACTIVE_SELECTION",
        "target_invalidated_at_utc": None,
    })
    return row


def station_day_rows(opportunities: Mapping[str, Mapping[str, Any]], economic_id: str) -> list[Mapping[str, Any]]:
    return [row for row in opportunities.values() if row.get("economic_opportunity_id") == economic_id]


def replacement_predecessor(rows: list[Mapping[str, Any]], candidate: Mapping[str, Any]) -> tuple[str | None, str]:
    if not rows:
        return None, "initial_leg"
    if any(row.get("target_token_id") == candidate.get("target_token_id") for row in rows):
        return None, "target_leg_already_exists"
    active = [row for row in rows if row.get("selection_status") == "ACTIVE_SELECTION"]
    if active:
        return None, "previous_leg_not_invalidated"
    latest = max(rows, key=lambda row: str(row.get("signal_at_utc") or ""))
    if latest.get("target_invalidated_at_utc") is None and latest.get("target_reached_at_utc") is None:
        return None, "previous_leg_not_consumed"
    if float(candidate["target_bucket_market_unit"]) <= float(latest["target_bucket_market_unit"]):
        return None, "replacement_target_not_higher"
    return str(latest["leg_id"]), "replacement_allowed"


def update_target_consumption(
    opportunity: dict[str, Any], high: float, *, reference: datetime,
) -> str | None:
    """Record reach and invalidation separately without selecting a new basket."""
    target = float(opportunity["target_bucket_market_unit"])
    event: str | None = None
    if high >= target and opportunity.get("target_reached_at_utc") is None:
        opportunity["target_reached_at_utc"] = reference.isoformat()
        opportunity["selection_status"] = "TARGET_REACHED_AVAILABLE_FOR_REOPEN"
        event = "generic_target_reached"
    high_c = (high - 32) * 5 / 9 if opportunity.get("market_unit") == "F" else high
    interval = opportunity.get("target_bucket_interval_c") or {}
    upper_c = engine.number(interval.get("high"))
    invalidated = upper_c is not None and high_c >= upper_c
    if invalidated and opportunity.get("target_invalidated_at_utc") is None:
        opportunity["target_invalidated_at_utc"] = reference.isoformat()
        opportunity["selection_status"] = "TARGET_INVALIDATED_AVAILABLE_FOR_REOPEN"
        event = "generic_target_invalidated"
    return event


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, POLICY)
    risks = {str(row.get("economic_opportunity_id") or "") for row in rows}
    official = line["HOLD_OFFICIAL"]
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["closed"] < required:
        reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_case_usd"] <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": reference.isoformat(),
        "economic_station_day_risks": len(risks), "paper_legs": len(rows),
        "replacement_legs": sum(bool(row.get("replacement_of_leg_id")) for row in rows),
        "execution_line": line, "official_settlement": official,
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "review": {"status": "COLLECTING", "profit_proven": False, "reasons": reasons},
        "aggregation_contract": {"legs_share_station_day_economic_risk": True, "cross_strategy_totals_forbidden": True, "not_additive_with": contract["reporting"]["not_additive_with"]},
        "last_diagnostics": state.get("last_diagnostics"), "safety": dict(SAFETY),
    }


def process_cycle(jump_state: Mapping[str, Any], heating_state: Mapping[str, Any], atomic: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime, new_entries_allowed: bool = True, token_settlements: Mapping[str, tuple[float, str | None]] | None = None) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary
    observations = jump_state.get("observations_by_id") or {}
    processed = set(current.get("processed_observation_ids") or [])
    opportunities = {key: dict(value) for key, value in (current.get("opportunities") or {}).items()}
    events: list[dict[str, Any]] = []
    rejections: Counter[str] = Counter()
    highs: dict[tuple[str, str], float] = {}
    for row in observations.values():
        if not isinstance(row, Mapping):
            continue
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        high = engine.number(row.get("new_max_native"))
        if all(key) and high is not None:
            highs[key] = max(highs.get(key, high), high)
    for leg_id, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        consumption_event = update_target_consumption(opportunity, high, reference=reference) if high is not None else None
        if consumption_event:
            events.append({"event": consumption_event, "leg_id": leg_id, "economic_opportunity_id": opportunity["economic_opportunity_id"], "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for oid, row in observations.items():
        if oid not in processed and isinstance(row, Mapping):
            groups[str(row.get("request_id") or "")].append(row)
    created = 0
    if new_entries_allowed:
        assessments = heating_state.get("latest_assessments") or {}
        for rows in groups.values():
            anchor = next((row for row in rows if row.get("role") == "current_yes"), {})
            key = f"{str(anchor.get('station') or '').upper()}|{anchor.get('local_date') or ''}"
            candidate, reason = base.candidate_from_group(rows, assessments.get(key), contract, boundary)
            if candidate is None:
                rejections[reason] += 1
                continue
            prior = station_day_rows(opportunities, candidate["economic_opportunity_id"])
            predecessor, reason = replacement_predecessor(prior, candidate)
            if reason not in {"initial_leg", "replacement_allowed"}:
                rejections[reason] += 1
                continue
            if predecessor:
                previous = opportunities[predecessor]
                previous["selection_status"] = (
                    "SUPERSEDED_INVALIDATED"
                    if previous.get("target_invalidated_at_utc")
                    else "SUPERSEDED_REACHED"
                )
                opportunities[predecessor]["superseded_by_leg_id"] = f"{candidate['economic_opportunity_id']}|{candidate['target_token_id']}"
            leg = make_leg(candidate, predecessor)
            opportunities[leg["leg_id"]] = leg
            created += 1
            events.append({"event": "generic_reopen_entry_frozen", "leg_id": leg["leg_id"], "replacement_of_leg_id": predecessor, "economic_opportunity_id": candidate["economic_opportunity_id"], "at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    for leg_id, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        if high is not None and high >= float(opportunity["target_bucket_market_unit"]) and opportunity.get("target_reached_at_utc") is None:
            opportunity["target_reached_at_utc"] = reference.isoformat()
        policy = opportunity["execution_policies"][POLICY]
        if opportunity.get("target_reached_at_utc"):
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                    lane["status"] = "ACTIVE"
            for event in engine.update_tp_lanes(policy, quotes.get(str(opportunity.get("target_token_id") or "")), bridge.exit_engine_contract(contract)):
                events.append({**event, "leg_id": leg_id, "economic_opportunity_id": opportunity["economic_opportunity_id"], "cohort_id": COHORT_ID})
        settlement = (token_settlements or {}).get(str(opportunity.get("target_token_id") or ""))
        if settlement and opportunity.get("status") != "CLOSED_OFFICIAL":
            payout, closed_at = settlement
            closed = engine.parse_time(closed_at); entered = engine.parse_time(policy.get("entered_at_utc"))
            if payout in {0.0, 1.0} and closed and entered and entered <= closed <= reference:
                shares = engine.number(policy.get("shares")); total = engine.number(policy.get("entry_total_cost_usd"))
                if shares is not None and total is not None:
                    pnl = shares * payout - total
                    policy["exit_lanes"]["HOLD_OFFICIAL"].update({"status": "CLOSED_OFFICIAL", "closed_at_utc": closed.isoformat(), "winner": payout == 1.0, "official_token_payout": payout, "realized_pnl_usd": round(pnl, 8), "settlement_identity": "EXACT_TARGET_TOKEN"})
                    opportunity["status"] = "CLOSED_OFFICIAL"
    next_state = seal({**unsigned(current), "processed_observation_ids": sorted(processed | {str(key) for key in observations}), "opportunities": opportunities, "last_diagnostics": {"status": "PROCESSED", "new_groups": len(groups), "new_legs": created, "rejection_counts": dict(sorted(rejections.items()))}, "updated_at_utc": reference.isoformat(), "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY", "safety": dict(SAFETY)})
    return next_state, build_report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/generic_invalidated_target_reopen_v1.json")
    parser.add_argument("--jump-journal-dir", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1")
    parser.add_argument("--heating-state", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/generic_invalidated_target_reopen_v1")
    parser.add_argument("--initialize", action="store_true"); parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, digest = load_contract(args.contract); state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite generic reopen state")
        state = initialize_state(digest, bridge.load_all_jump_journal_ids(args.jump_journal_dir), reference=now)
        engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY})); return 0
    current = engine.read_json(state_path); boundary = engine.parse_time(current.get("activation_boundary_utc"))
    if boundary is None: raise ValueError("generic reopen activation boundary invalid")
    observations = bridge.load_jump_journal_rows(args.jump_journal_dir, boundary=boundary, processed_ids=set(current.get("processed_observation_ids") or []))
    wanted = {str(row.get("target_token_id") or "") for row in (current.get("opportunities") or {}).values() if isinstance(row, Mapping) and row.get("status") != "CLOSED_OFFICIAL"}
    state, latest, events = process_cycle({"observations_by_id": observations}, engine.read_json(args.heating_state), engine.read_json(args.atomic), current, contract, digest, reference=now, new_entries_allowed=not args.closeout_only, token_settlements=bridge.load_token_settlements(args.settlement_cache, wanted))
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events); engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", latest)
    print(engine.canonical({"journal_events": len(events), "paper_legs": latest["paper_legs"], **SAFETY})); return 0


if __name__ == "__main__":
    raise SystemExit(main())
