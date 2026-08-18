#!/usr/bin/env python3
"""Forward-only HKO exact-next paper legs with invalidation replacement."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import math
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as execution
from work import build_adaptive_minimum_receiver_paper_v1 as adaptive
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine

CONTRACT_SCHEMA = "hko_transition_replacement_paper_contract_v1"
STATE_SCHEMA = "hko_transition_replacement_paper_state_v1"
REPORT_SCHEMA = "hko_transition_replacement_paper_report_v1"
OPPORTUNITY_SCHEMA = "hko_transition_replacement_opportunity_v1"
COHORT_ID = "hko_transition_replacement_paper_v1"
SOURCE_FAMILY = "CONDITIONAL_OVERSHOOT"
STATION = "HKO"
SAFETY = dict(engine.SAFETY)
ALLOWED_CONTROL_REASONS = {
    "fixed_one_dollar_not_fully_filled",
    "fixed_one_dollar_order_minimum_not_met",
}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("HKO replacement contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("HKO replacement safety mismatch")
    entry = value.get("entry") or {}
    if entry.get("source_family") != SOURCE_FAMILY or entry.get("station") != STATION:
        raise ValueError("HKO replacement source identity mismatch")
    base = engine.number(entry.get("base_cash_usd"))
    cap = engine.number(entry.get("maximum_total_cost_usd"))
    if base is None or cap is None or not 0 < base < cap <= 5.25:
        raise ValueError("HKO replacement capital bounds invalid")
    if entry.get("requires_exact_next_bucket") is not True:
        raise ValueError("HKO replacement exact-next guard missing")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("HKO replacement automatic promotion forbidden")
    return value, engine.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def initialize_state(contract_sha256: str, architecture: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": architecture.get("capture_generation_id"),
        "last_processed_capture_generation_id": architecture.get("capture_generation_id"),
        "opportunities": {},
        "last_generation_diagnostics": {"status": "INITIALIZED_FORWARD_ONLY"},
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("HKO replacement state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("HKO replacement frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("HKO replacement state integrity mismatch")
    if engine.parse_time(state.get("activation_boundary_utc")) is None or state.get("safety") != SAFETY:
        raise ValueError("HKO replacement state boundary or safety mismatch")
    return dict(state)


def event_index(atomic: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    return adaptive.event_index(atomic)


def exact_next(authorized_max_c: float, bucket_market_unit: float | None) -> bool:
    return bucket_market_unit is not None and abs(bucket_market_unit - (math.floor(authorized_max_c) + 1)) <= 1e-9


def candidate_from_observation(
    row: Mapping[str, Any], event: Mapping[str, Any] | None,
    contract: Mapping[str, Any], boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    if row.get("family") != SOURCE_FAMILY:
        return None, "not_hko_transition_source"
    station = str(row.get("station") or "").upper()
    if station != STATION:
        return None, "not_hko_station"
    observed = engine.parse_time(row.get("observed_at_utc"))
    if observed is None or observed <= boundary:
        return None, "pre_boundary_or_invalid_clock"
    if not engine.clean_authority(row):
        return None, "settlement_authority_not_clean"
    authority = row.get("source_authority_receipt") or {}
    if authority.get("basis") != "hko_official_live":
        return None, "hko_official_basis_missing"
    if row.get("fifth_layer_verdict") != "HEATING_CONTINUES" or row.get("phase") not in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
        return None, "causal_heating_not_proven"
    reasons = set(row.get("reasons") or [])
    if reasons - ALLOWED_CONTROL_REASONS:
        return None, "source_observation_has_non_execution_reasons"
    if event is None or str(event.get("capture_generation_id") or "") != str(row.get("capture_generation_id") or ""):
        return None, "atomic_event_generation_missing_or_mismatch"
    receipt = row.get("execution_receipt") or {}
    candidate = row.get("candidate") or {}
    token = str(receipt.get("token_id") or "")
    quote = engine.all_current_quotes({"events": [event]}).get(token)
    if not quote or str(quote.get("book_hash") or "") != str(receipt.get("book_hash") or ""):
        return None, "exact_causal_book_missing_or_mismatch"
    authorized = engine.number(authority.get("authorized_max_c"))
    target = engine.number(candidate.get("bucket_market_unit"))
    if authorized is None or not exact_next(authorized, target):
        return None, "target_is_not_exact_next_hko_bucket"
    minimum = engine.number(quote.get("order_min_size"))
    probability = engine.number(candidate.get("weather_probability"))
    if minimum is None or probability is None:
        return None, "minimum_or_probability_missing"
    fill = execution.adaptive_minimum_ask_fill(
        quote,
        base_cash_usd=float(contract["entry"]["base_cash_usd"]),
        order_min_size=minimum,
        fee_rate=float(contract["entry"]["fee_rate"]),
        maximum_total_cost_usd=float(contract["entry"]["maximum_total_cost_usd"]),
    )
    shares = engine.number(fill.get("shares")); total = engine.number(fill.get("entry_total_cost_usd"))
    expected = probability * shares - total if shares is not None and total is not None else None
    if fill.get("fully_filled") is not True:
        return None, "adaptive_minimum_not_fully_filled"
    if fill.get("within_total_cost_cap") is not True:
        return None, "adaptive_total_cost_above_cap"
    if expected is None or expected <= 0:
        return None, "adaptive_after_cost_edge_not_positive"
    local_date = str(row.get("local_date") or "")
    economic_id = f"{station}|{local_date}"
    leg_id = f"{economic_id}|{token}"
    return {
        "leg_id": leg_id,
        "economic_opportunity_id": economic_id,
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "capture_generation_id": row.get("capture_generation_id"),
        "signal_observation_id": row.get("observation_id"),
        "signal_at_utc": observed.isoformat(),
        "authorized_max_c_at_entry": authorized,
        "target_bucket_label": candidate.get("bucket_label"),
        "target_bucket_market_unit": target,
        "target_bucket_interval_c": dict(candidate.get("bucket_interval_c") or {}),
        "target_token_id": token,
        "weather_probability": probability,
        "expected_official_hold_pnl_usd": expected,
        "source_authority_receipt": dict(authority),
        "entry_fill": fill,
        "entry_book_hash": quote.get("book_hash"),
        "entry_quote_captured_at_utc": quote.get("captured_at_utc"),
    }, "eligible"


def make_opportunity(candidate: Mapping[str, Any], replacement_of: str | None) -> dict[str, Any]:
    row = adaptive.make_opportunity(candidate)
    row.update({
        "schema_version": OPPORTUNITY_SCHEMA,
        "cohort_id": COHORT_ID,
        "leg_id": candidate["leg_id"],
        "replacement_of_leg_id": replacement_of,
        "selection_status": "ACTIVE_SELECTION",
    })
    return row


def risk_rows(opportunities: Mapping[str, Mapping[str, Any]], economic_id: str) -> list[Mapping[str, Any]]:
    return [row for row in opportunities.values() if row.get("economic_opportunity_id") == economic_id]


def replacement_predecessor(rows: list[Mapping[str, Any]], candidate: Mapping[str, Any]) -> tuple[str | None, str]:
    if not rows:
        return None, "initial_leg"
    if any(row.get("target_token_id") == candidate.get("target_token_id") for row in rows):
        return None, "target_leg_already_exists"
    latest = max(rows, key=lambda row: float(row.get("target_bucket_market_unit") or -1))
    if latest.get("target_invalidated_at_utc") is None:
        return None, "previous_leg_not_invalidated"
    previous_target = engine.number(latest.get("target_bucket_market_unit"))
    next_target = engine.number(candidate.get("target_bucket_market_unit"))
    if previous_target is None or next_target is None or next_target <= previous_target:
        return None, "replacement_target_not_higher"
    return str(latest.get("leg_id") or ""), "replacement_allowed"


def official_risk_summary(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    by_risk: dict[str, float] = {}
    for row in rows:
        lane = (((row.get("execution_policies") or {}).get("ADAPTIVE_MINIMUM_MARKET") or {}).get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}
        if lane.get("status") != "CLOSED_OFFICIAL":
            continue
        risk = str(row.get("economic_opportunity_id") or "")
        by_risk[risk] = by_risk.get(risk, 0.0) + (engine.number(lane.get("realized_pnl_usd")) or 0.0)
    pnls = list(by_risk.values())
    largest = max([value for value in pnls if value > 0], default=0.0)
    return {
        "independent_closed_station_days": len(by_risk),
        "realized_pnl_usd": round(sum(pnls), 8),
        "largest_positive_station_day_usd": round(largest, 8),
        "pnl_without_largest_positive_station_day_usd": round(sum(pnls) - largest, 8),
    }


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, "ADAPTIVE_MINIMUM_MARKET")
    official = official_risk_summary(rows)
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["independent_closed_station_days"] < required:
        reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_station_day_usd"] <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    risks = {str(row.get("economic_opportunity_id") or "") for row in rows}
    return {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(),
        "economic_station_day_risks": len(risks),
        "paper_legs": len(rows),
        "replacement_legs": sum(bool(row.get("replacement_of_leg_id")) for row in rows),
        "execution_line": line,
        "official_settlement_by_station_day": official,
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "review": {"status": "COLLECTING" if reasons else "REVIEWABLE_NOT_PROMOTED", "profit_proven": False, "reasons": reasons},
        "aggregation_contract": {"legs_share_station_day_economic_risk": True, "exit_lanes_are_alternatives": True, "cross_strategy_totals_forbidden": True},
        "last_generation_diagnostics": state.get("last_generation_diagnostics"),
        "recent_legs": sorted(rows, key=lambda row: str(row.get("signal_at_utc") or ""), reverse=True)[:50],
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary is not None
    generation = str(architecture.get("capture_generation_id") or "")
    atomic_generation = str(atomic.get("capture_generation_id") or "")
    if not generation or generation != atomic_generation:
        next_state = seal({**unsigned(current), "last_generation_diagnostics": {"status": "WAITING_FOR_ALIGNED_GENERATION", "architecture_capture_generation_id": generation, "atomic_capture_generation_id": atomic_generation}, "updated_at_utc": reference.isoformat()})
        return next_state, build_report(next_state, contract, reference), []
    opportunities = {key: dict(value) for key, value in (current.get("opportunities") or {}).items()}
    events: list[dict[str, Any]] = []
    rejections: Counter[str] = Counter()
    highs = engine.authority_highs(architecture)
    passports = engine.passport_index(closeouts)
    quotes = engine.all_current_quotes(atomic)
    for leg_id, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        event = engine.update_target_status(opportunity, high, reference)
        if event:
            if event["event"] == "target_degree_invalidated_by_higher_authorized_max":
                opportunity["selection_status"] = "INVALIDATED_AVAILABLE_FOR_REPLACEMENT"
            events.append({**event, "leg_id": leg_id, "economic_opportunity_id": opportunity["economic_opportunity_id"], "cohort_id": COHORT_ID})
    new_count = 0
    indexes = event_index(atomic)
    if new_entries_allowed and generation != current.get("last_processed_capture_generation_id"):
        for row in architecture.get("observations") or []:
            if not isinstance(row, Mapping):
                continue
            key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
            candidate, reason = candidate_from_observation(row, indexes.get(key), contract, boundary)
            if candidate is None:
                if reason not in {"not_hko_transition_source", "not_hko_station"}:
                    rejections[reason] += 1
                continue
            prior = risk_rows(opportunities, candidate["economic_opportunity_id"])
            predecessor, replacement_reason = replacement_predecessor(prior, candidate)
            if replacement_reason not in {"initial_leg", "replacement_allowed"}:
                rejections[replacement_reason] += 1
                continue
            if predecessor:
                opportunities[predecessor]["selection_status"] = "SUPERSEDED_INVALIDATED"
                opportunities[predecessor]["superseded_at_utc"] = candidate["signal_at_utc"]
                opportunities[predecessor]["superseded_by_leg_id"] = candidate["leg_id"]
            opportunities[candidate["leg_id"]] = make_opportunity(candidate, predecessor)
            new_count += 1
            events.append({"event": "hko_transition_replacement_entry_frozen", "leg_id": candidate["leg_id"], "economic_opportunity_id": candidate["economic_opportunity_id"], "replacement_of_leg_id": predecessor, "at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    for leg_id, opportunity in opportunities.items():
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        policy = opportunity["execution_policies"]["ADAPTIVE_MINIMUM_MARKET"]
        for event in engine.update_tp_lanes(policy, quote, contract):
            events.append({**event, "leg_id": leg_id, "economic_opportunity_id": opportunity["economic_opportunity_id"], "cohort_id": COHORT_ID})
        for event in engine.apply_official(opportunity, passports.get(opportunity["economic_opportunity_id"]) or {}, reference):
            events.append({**event, "leg_id": leg_id, "economic_opportunity_id": opportunity["economic_opportunity_id"], "cohort_id": COHORT_ID})
        hold = policy["exit_lanes"]["HOLD_OFFICIAL"]
        if hold.get("status") == "CLOSED_OFFICIAL":
            opportunity["status"] = "CLOSED_OFFICIAL"
    next_state = seal({
        **unsigned(current),
        "opportunities": opportunities,
        "last_processed_capture_generation_id": generation,
        "last_generation_diagnostics": {"status": "PROCESSED", "capture_generation_id": generation, "new_legs": new_count, "rejection_counts": dict(sorted(rejections.items()))},
        "updated_at_utc": reference.isoformat(),
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY",
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/hko_transition_replacement_paper_v1.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/hko_transition_replacement_paper_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture = engine.read_json(args.architecture)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite HKO replacement state")
        state = initialize_state(contract_sha256, architecture, reference=now)
        engine.atomic_json(state_path, state)
        engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, engine.read_json(args.atomic), engine.read_json(args.official_closeouts),
        engine.read_json(state_path), contract, contract_sha256,
        reference=now, new_entries_allowed=not args.closeout_only,
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state)
    engine.atomic_json(args.output_dir / "latest.json", report)
    print(engine.canonical({"journal_events": len(events), "paper_legs": report["paper_legs"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
