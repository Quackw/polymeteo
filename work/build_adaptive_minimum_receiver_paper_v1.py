#!/usr/bin/env python3
"""Forward-only paper portfolio for proven adaptive-minimum receiver rows."""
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

from core import paper_execution_engine_v1 as execution
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine

CONTRACT_SCHEMA = "adaptive_minimum_receiver_paper_contract_v1"
STATE_SCHEMA = "adaptive_minimum_receiver_paper_state_v1"
REPORT_SCHEMA = "adaptive_minimum_receiver_paper_report_v1"
COHORT_ID = "adaptive_minimum_receiver_paper_v1"
SAFETY = dict(engine.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("adaptive minimum contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("adaptive minimum safety mismatch")
    entry = value.get("entry") or {}
    if entry.get("source_family") != "ADAPTIVE_MINIMUM_RECEIVER":
        raise ValueError("adaptive minimum source family mismatch")
    base = engine.number(entry.get("base_cash_usd"))
    cap = engine.number(entry.get("maximum_total_cost_usd"))
    if base is None or cap is None or not 0 < base < cap <= 5.25:
        raise ValueError("adaptive minimum capital bounds invalid")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("adaptive minimum automatic promotion forbidden")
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
        raise ValueError("adaptive minimum state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("adaptive minimum frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("adaptive minimum state integrity mismatch")
    if engine.parse_time(state.get("activation_boundary_utc")) is None or state.get("safety") != SAFETY:
        raise ValueError("adaptive minimum state boundary or safety mismatch")
    return dict(state)


def event_index(atomic: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    result: dict[tuple[str, str], Mapping[str, Any]] = {}
    duplicates: set[tuple[str, str]] = set()
    for row in atomic.get("events") or []:
        if not isinstance(row, Mapping):
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        if not all(key) or key in result:
            duplicates.add(key)
        else:
            result[key] = row
    for key in duplicates:
        result.pop(key, None)
    return result


def candidate_from_observation(
    row: Mapping[str, Any], event: Mapping[str, Any] | None,
    contract: Mapping[str, Any], boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    if row.get("family") != contract["entry"]["source_family"]:
        return None, "not_adaptive_minimum_receiver"
    observed = engine.parse_time(row.get("observed_at_utc"))
    if observed is None or observed <= boundary:
        return None, "pre_boundary_or_invalid_clock"
    if row.get("status") != "PROVEN" or (row.get("execution_receipt") or {}).get("receipt_status") != "PROVEN":
        return None, "source_observation_not_proven"
    if not engine.clean_authority(row):
        return None, "settlement_authority_not_clean"
    if row.get("reasons"):
        return None, "source_observation_has_reasons"
    if event is None or str(event.get("capture_generation_id") or "") != str(row.get("capture_generation_id") or ""):
        return None, "atomic_event_generation_missing_or_mismatch"
    receipt = row.get("execution_receipt") or {}
    candidate = row.get("candidate") or {}
    token = str(receipt.get("token_id") or "")
    quote = engine.all_current_quotes({"events": [event]}).get(token)
    if not quote or str(quote.get("book_hash") or "") != str(receipt.get("book_hash") or ""):
        return None, "exact_causal_book_missing_or_mismatch"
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
    station = str(row.get("station") or "").upper(); local_date = str(row.get("local_date") or "")
    return {
        "economic_opportunity_id": f"{station}|{local_date}",
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "capture_generation_id": row.get("capture_generation_id"),
        "signal_observation_id": row.get("observation_id"),
        "signal_at_utc": observed.isoformat(),
        "target_bucket_label": candidate.get("bucket_label"),
        "target_bucket_market_unit": candidate.get("bucket_market_unit"),
        "target_bucket_interval_c": dict(candidate.get("bucket_interval_c") or {}),
        "target_token_id": token,
        "weather_probability": probability,
        "expected_official_hold_pnl_usd": expected,
        "source_authority_receipt": dict(row.get("source_authority_receipt") or {}),
        "entry_fill": fill,
        "entry_book_hash": quote.get("book_hash"),
        "entry_quote_captured_at_utc": quote.get("captured_at_utc"),
    }, "eligible"


def make_opportunity(candidate: Mapping[str, Any]) -> dict[str, Any]:
    fill = candidate["entry_fill"]
    policy = {
        "policy": "MARKET_TAKER_BASE_1USD_OR_EXACT_MINIMUM",
        "status": "FILLED",
        "reasons": [],
        "entered_at_utc": candidate["signal_at_utc"],
        "shares": fill["shares"],
        "average_price": fill["average_ask"],
        "entry_cash_usd": fill["cost_usd"],
        "entry_fee_usd": fill["entry_fee_usd"],
        "entry_total_cost_usd": fill["entry_total_cost_usd"],
        "fill_mode": fill["mode"],
        "maximum_total_cost_usd": fill["maximum_total_cost_usd"],
        "expected_official_hold_pnl_usd": candidate["expected_official_hold_pnl_usd"],
        "book_hash": candidate["entry_book_hash"],
        "quote_captured_at_utc": candidate["entry_quote_captured_at_utc"],
        "exit_lanes": engine.make_exit_lanes(),
    }
    return {
        "schema_version": "adaptive_minimum_receiver_opportunity_v1",
        **{key: value for key, value in candidate.items() if key != "entry_fill"},
        "cohort_id": COHORT_ID,
        "status": "OPEN",
        "target_reached_at_utc": None,
        "target_invalidated_at_utc": None,
        "execution_policies": {"ADAPTIVE_MINIMUM_MARKET": policy},
        "safety": dict(SAFETY),
    }


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, "ADAPTIVE_MINIMUM_MARKET")
    official = line["HOLD_OFFICIAL"]
    required = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    reasons = []
    if official["closed"] < required:
        reasons.append("minimum_independent_official_closes_not_reached")
    if official["pnl_without_largest_positive_case_usd"] <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(),
        "economic_opportunities": len(rows),
        "execution_line": line,
        "official_settlement": official,
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "review": {"status": "COLLECTING" if reasons else "REVIEWABLE_NOT_PROMOTED", "profit_proven": False, "reasons": reasons},
        "aggregation_contract": {
            "exit_lanes_are_alternatives": True,
            "official_settlement_realized_paper_tp_and_open_mark_are_separate": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
        },
        "last_generation_diagnostics": state.get("last_generation_diagnostics"),
        "recent_opportunities": sorted(rows, key=lambda row: str(row.get("signal_at_utc") or ""), reverse=True)[:50],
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
    indexes = event_index(atomic)
    new_count = 0
    if new_entries_allowed and generation != current.get("last_processed_capture_generation_id"):
        for row in architecture.get("observations") or []:
            if not isinstance(row, Mapping):
                continue
            key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
            candidate, reason = candidate_from_observation(row, indexes.get(key), contract, boundary)
            if candidate is None:
                if reason != "not_adaptive_minimum_receiver":
                    rejections[reason] += 1
                continue
            opportunity_id = candidate["economic_opportunity_id"]
            if opportunity_id in opportunities:
                rejections["station_day_opportunity_already_exists"] += 1
                continue
            opportunities[opportunity_id] = make_opportunity(candidate)
            new_count += 1
            events.append({"event": "adaptive_minimum_receiver_entry_frozen", "economic_opportunity_id": opportunity_id, "at_utc": candidate["signal_at_utc"], "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    highs = engine.authority_highs(architecture)
    passports = engine.passport_index(closeouts)
    for opportunity_id, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        event = engine.update_target_status(opportunity, high, reference)
        if event:
            events.append({**event, "economic_opportunity_id": opportunity_id, "cohort_id": COHORT_ID})
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        policy = opportunity["execution_policies"]["ADAPTIVE_MINIMUM_MARKET"]
        for event in engine.update_tp_lanes(policy, quote, contract):
            events.append({**event, "economic_opportunity_id": opportunity_id, "cohort_id": COHORT_ID})
        for event in engine.apply_official(opportunity, passports.get(opportunity_id) or {}, reference):
            events.append({**event, "economic_opportunity_id": opportunity_id, "cohort_id": COHORT_ID})
        hold = policy["exit_lanes"]["HOLD_OFFICIAL"]
        if hold.get("status") == "CLOSED_OFFICIAL":
            opportunity["status"] = "CLOSED_OFFICIAL"
    next_state = seal({
        **unsigned(current),
        "opportunities": opportunities,
        "last_processed_capture_generation_id": generation,
        "last_generation_diagnostics": {"status": "PROCESSED", "capture_generation_id": generation, "new_opportunities": new_count, "rejection_counts": dict(sorted(rejections.items()))},
        "updated_at_utc": reference.isoformat(),
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY",
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/adaptive_minimum_receiver_paper_v1.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/adaptive_minimum_receiver_paper_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture = engine.read_json(args.architecture)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite adaptive minimum state")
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
    print(engine.canonical({"journal_events": len(events), "economic_opportunities": report["economic_opportunities"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
