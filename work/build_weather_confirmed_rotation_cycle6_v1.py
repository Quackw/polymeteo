#!/usr/bin/env python3
"""Forward-only Cycle 6 sibling for confirmed market-leadership rotation.

The cohort does not import prior opportunities.  It evaluates only +1/+2/+3
finite buckets after the settlement-authorized running maximum, requires a
causal two-generation line rotation, and proves a complete $10 VWAP.  Final
Tmax probability is used honestly as a terminal-outcome prior; it is not
mislabelled as a next-station-print distribution.  The 1-5 cent band remains a
non-monetary observation lane and is never included in PnL.
"""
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

from core import paper_execution_engine_v1 as paper_execution
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as evidence


CONTRACT_SCHEMA = "weather_confirmed_rotation_cycle6_contract_v1"
STATE_SCHEMA = "weather_confirmed_rotation_cycle6_state_v1"
REPORT_SCHEMA = "weather_confirmed_rotation_cycle6_report_v1"
COHORT_ID = "weather_confirmed_rotation_cycle6_v1"
SAFETY = dict(engine.SAFETY)
EXECUTION_ONLY_REASONS = set(engine.EXECUTION_ONLY_REASONS)


def number(value: Any) -> float | None:
    return evidence.number(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = engine.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("confirmed rotation contract schema mismatch")
    if contract.get("cohort_id") != COHORT_ID or contract.get("safety") != SAFETY:
        raise ValueError("confirmed rotation identity or safety mismatch")
    entry = contract.get("entry") or {}
    if entry.get("candidate_degree_offsets") != [1, 2, 3]:
        raise ValueError("confirmed rotation candidate offsets changed")
    if entry.get("requires_two_distinct_aligned_generations") is not True:
        raise ValueError("confirmed rotation causal generation proof missing")
    if entry.get("requires_target_bid_trade_through_previous_ask") is not True:
        raise ValueError("confirmed rotation target trade-through proof missing")
    if entry.get("requires_previous_leader_bid_weakening") is not True:
        raise ValueError("confirmed rotation former-leader weakening proof missing")
    if float(entry.get("stake_usd") or 0) != 10.0:
        raise ValueError("confirmed rotation stake must remain $10")
    if not 0 < float(entry["bottom_shadow_minimum_price"]) <= float(entry["bottom_shadow_maximum_price"]) < float(entry["minimum_entry_price"]) <= float(entry["maximum_entry_price"]) < 1:
        raise ValueError("confirmed rotation price lanes overlap or are invalid")
    exit_contract = contract.get("exit") or {}
    if sorted(number(value) for value in exit_contract.get("take_profit_returns") or []) != [0.25, 0.5, 0.9]:
        raise ValueError("confirmed rotation TP contract mismatch")
    fractions = [number(value) for value in exit_contract.get("split_position_fractions") or []]
    if fractions != [0.25, 0.25, 0.25] or number(exit_contract.get("official_residual_fraction")) != 0.25:
        raise ValueError("confirmed rotation split contract mismatch")
    reporting = contract.get("reporting") or {}
    required = {
        "weather_reprice_strategy_lab_cycle4",
        "weather_exact_next_degree_cycle5",
        "weather_exact_next_degree_cycle5_evidence_v2",
        "weather_confirmed_transition_cycle6_v1",
    }
    if not required.issubset(set(reporting.get("not_additive_with") or [])):
        raise ValueError("confirmed rotation economic overlap contract incomplete")
    if reporting.get("model_promotion_allowed") is not False:
        raise ValueError("confirmed rotation automatic promotion forbidden")
    return contract, engine.digest(contract)


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("confirmed rotation state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("confirmed rotation frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("confirmed rotation state integrity mismatch")
    if engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("confirmed rotation activation boundary invalid")
    if not isinstance(state.get("opportunities"), Mapping) or not isinstance(state.get("previous_event_books"), Mapping):
        raise ValueError("confirmed rotation state payload invalid")
    if state.get("safety") != SAFETY:
        raise ValueError("confirmed rotation state safety mismatch")
    return dict(state)


def event_key(station: str, local_date: str, event_slug: str) -> str:
    return f"{station.upper()}|{local_date}|{event_slug}"


def capture_book_state(atomic: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        station = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        slug = str(event.get("event_slug") or "")
        if not station or not local_date or not slug:
            continue
        quotes = {}
        for quote in engine.yes_quotes(event):
            token = str(quote.get("token_id") or "")
            if not token:
                continue
            quotes[token] = {
                "token_id": token,
                "bucket_label": quote.get("bucket_label"),
                "bucket_market_unit": quote.get("bucket_market_unit"),
                "bucket_interval_c": dict(quote.get("bucket_interval_c") or {}),
                "best_bid": number(quote.get("best_bid")),
                "best_ask": number(quote.get("best_ask")),
                "min_tick": number(quote.get("min_tick")),
                "book_hash": quote.get("book_hash"),
            }
        result[event_key(station, local_date, slug)] = {
            "capture_generation_id": event.get("capture_generation_id"),
            "captured_at_utc": event.get("captured_at_utc") or atomic.get("captured_at_utc"),
            "quotes": quotes,
        }
    return result


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime,
) -> dict[str, Any]:
    generation, _ = engine.validate_inputs(architecture, atomic, reference=reference, fresh=True)
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "baseline_capture_generation_id": generation,
        "last_processed_capture_generation_id": generation,
        "previous_event_books": capture_book_state(atomic),
        "opportunities": {},
        "bottom_shadow_observations": {},
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "BASELINED_NO_BACKFILL",
        },
        "entry_mode": "CONFIRMED_ROTATION_FORWARD_ONLY",
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def clean_gate_rows(
    architecture: Mapping[str, Any], contract: Mapping[str, Any], boundary: datetime,
) -> tuple[dict[str, Mapping[str, Any]], Counter[str]]:
    entry = contract["entry"]
    result: dict[str, Mapping[str, Any]] = {}
    reasons: Counter[str] = Counter()
    for row in architecture.get("observations") or []:
        if not isinstance(row, Mapping) or row.get("family") != "CONDITIONAL_OVERSHOOT":
            continue
        observed = engine.parse_time(row.get("observed_at_utc"))
        if observed is None or observed <= boundary:
            reasons["pre_boundary_or_invalid_clock"] += 1
            continue
        if row.get("phase") not in set(entry["allowed_phases"]):
            reasons["phase_not_allowed"] += 1
            continue
        if row.get("fifth_layer_verdict") != entry["required_fifth_layer_verdict"]:
            reasons["heating_not_proven"] += 1
            continue
        if not engine.clean_authority(row):
            reasons["settlement_authority_not_clean"] += 1
            continue
        probability = number(row.get("one_more_or_hotter_probability_given_snapshot"))
        if probability is None or probability < float(entry["minimum_one_more_or_hotter_probability"]):
            reasons["continuation_probability_below_floor"] += 1
            continue
        upstream = sorted(set(str(value) for value in row.get("reasons") or []) - EXECUTION_ONLY_REASONS)
        if upstream:
            reasons["non_execution_upstream_rejection"] += 1
            continue
        key = event_key(str(row.get("station") or ""), str(row.get("local_date") or ""), str(row.get("event_slug") or ""))
        result.setdefault(key, row)
    return result, reasons


def probability_by_interval(event: Mapping[str, Any]) -> dict[tuple[float | None, float | None], float]:
    surface = event.get("probability_surface") or {}
    if surface.get("status") != "available":
        return {}
    result = {}
    for row in surface.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        interval = row.get("interval_c") or {}
        probability = number(row.get("probability"))
        if probability is not None:
            result[(number(interval.get("low")), number(interval.get("high")))] = probability
    return result


def ask_fill_cash(quote: Mapping[str, Any], cash_usd: float) -> dict[str, Any]:
    return paper_execution.ask_fill_cash(quote, cash_usd)


def quote_by_token(event: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("token_id")): row for row in engine.yes_quotes(event) if row.get("token_id")}


def previous_leader(previous: Mapping[str, Any]) -> Mapping[str, Any] | None:
    rows = [row for row in (previous.get("quotes") or {}).values() if number(row.get("best_bid")) is not None]
    return max(rows, key=lambda row: float(number(row.get("best_bid")) or 0), default=None)


def candidate_offsets(event: Mapping[str, Any], authorized_max_c: float, offsets: Iterable[int]) -> list[tuple[int, Mapping[str, Any]]]:
    rows = engine.sorted_unique_yes_quotes(event)
    indexes = [index for index, row in enumerate(rows) if engine.contains(row.get("bucket_interval_c") or {}, authorized_max_c)]
    if len(indexes) != 1:
        return []
    result = []
    for offset in offsets:
        index = indexes[0] + int(offset)
        if index >= len(rows):
            continue
        interval = rows[index].get("bucket_interval_c") or {}
        if number(interval.get("low")) is None or number(interval.get("high")) is None:
            continue
        result.append((int(offset), rows[index]))
    return result


def rotation_candidate(
    row: Mapping[str, Any], event: Mapping[str, Any], previous: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, Counter[str]]:
    reasons: Counter[str] = Counter()
    entry = contract["entry"]
    current_generation = str(event.get("capture_generation_id") or "")
    previous_generation = str(previous.get("capture_generation_id") or "")
    if not current_generation or not previous_generation or current_generation == previous_generation:
        return None, None, Counter({"two_distinct_generations_not_proven": 1})
    previous_at = engine.parse_time(previous.get("captured_at_utc"))
    current_at = engine.parse_time(event.get("captured_at_utc"))
    if current_at is None:
        current_at = max(
            (engine.parse_time(quote.get("captured_at_utc")) for quote in engine.yes_quotes(event)),
            default=None,
        )
    if previous_at is None or current_at is None or previous_at >= current_at:
        return None, None, Counter({"previous_book_not_causal": 1})
    leader = previous_leader(previous)
    if leader is None:
        return None, None, Counter({"previous_market_leader_missing": 1})
    current_by_token = quote_by_token(event)
    leader_token = str(leader.get("token_id") or "")
    current_leader = current_by_token.get(leader_token)
    if current_leader is None:
        return None, None, Counter({"previous_market_leader_current_book_missing": 1})
    leader_previous_bid = number(leader.get("best_bid"))
    leader_current_bid = number(current_leader.get("best_bid"))
    leader_tick = number(current_leader.get("min_tick")) or number(leader.get("min_tick"))
    leader_weakened = None not in (leader_previous_bid, leader_current_bid, leader_tick) and leader_current_bid <= leader_previous_bid - leader_tick + 1e-12
    if not leader_weakened:
        return None, None, Counter({"previous_leader_bid_not_weaker": 1})
    authorized = number((row.get("source_authority_receipt") or {}).get("authorized_max_c"))
    if authorized is None:
        return None, None, Counter({"authorized_max_missing": 1})
    probabilities = probability_by_interval(event)
    core: list[dict[str, Any]] = []
    bottom: list[dict[str, Any]] = []
    for offset, quote in candidate_offsets(event, authorized, entry["candidate_degree_offsets"]):
        token = str(quote.get("token_id") or "")
        prior_quote = (previous.get("quotes") or {}).get(token) or {}
        previous_ask = number(prior_quote.get("best_ask"))
        current_bid = number(quote.get("best_bid"))
        if token == leader_token:
            reasons["target_was_already_previous_leader"] += 1
            continue
        if previous_ask is None or current_bid is None or current_bid + 1e-12 < previous_ask:
            reasons["target_bid_did_not_trade_through_previous_ask"] += 1
            continue
        interval = quote.get("bucket_interval_c") or {}
        probability = probabilities.get((number(interval.get("low")), number(interval.get("high"))))
        if probability is None or probability < float(entry["minimum_final_tmax_probability"]):
            reasons["final_tmax_probability_below_floor"] += 1
            continue
        fill = ask_fill_cash(quote, float(entry["stake_usd"]))
        shares, average, cost = number(fill.get("shares")), number(fill.get("average_ask")), number(fill.get("cost_usd"))
        minimum = number(quote.get("order_min_size"))
        if fill.get("fully_filled") is not True or shares is None or cost is None:
            reasons["ten_dollar_vwap_not_fully_filled"] += 1
            continue
        if minimum is None or shares + 1e-9 < minimum:
            reasons["market_order_minimum_not_met"] += 1
            continue
        entry_fee = engine.fee(shares, average, float(entry["fee_rate"])) if average is not None else None
        total = cost + entry_fee if entry_fee is not None else None
        expected = probability * shares - total if total is not None else None
        if expected is None or expected <= 0:
            reasons["after_cost_edge_not_positive"] += 1
            continue
        candidate = {
            "economic_opportunity_id": f"{str(row.get('station') or '').upper()}|{row.get('local_date')}",
            "station": str(row.get("station") or "").upper(),
            "local_date": str(row.get("local_date") or ""),
            "event_slug": str(row.get("event_slug") or ""),
            "signal_at_utc": current_at.isoformat(),
            "capture_generation_id": current_generation,
            "previous_capture_generation_id": previous_generation,
            "phase": row.get("phase"),
            "fifth_layer_verdict": row.get("fifth_layer_verdict"),
            "settlement_authorized_max_c": authorized,
            "target_degree_offset": offset,
            "target_bucket_label": quote.get("bucket_label"),
            "target_bucket_market_unit": quote.get("bucket_market_unit"),
            "target_bucket_interval_c": dict(interval),
            "target_token_id": token,
            "final_tmax_probability": probability,
            "probability_semantics": "conditioned_final_daily_tmax_not_next_station_print",
            "rotation_proof": {
                "previous_leader_token_id": leader_token,
                "previous_leader_bucket_label": leader.get("bucket_label"),
                "previous_leader_bid": leader_previous_bid,
                "current_former_leader_bid": leader_current_bid,
                "leader_min_tick": leader_tick,
                "target_previous_ask": previous_ask,
                "target_current_bid": current_bid,
                "previous_book_hash": prior_quote.get("book_hash"),
                "current_book_hash": quote.get("book_hash"),
            },
            "entry_quote": dict(quote),
            "entry_fill": fill,
            "entry_fee_usd": entry_fee,
            "entry_total_cost_usd": total,
            "expected_official_hold_pnl_usd": expected,
            "expected_return_after_costs": expected / total,
            "source_authority_receipt": dict(row.get("source_authority_receipt") or {}),
        }
        if float(entry["minimum_entry_price"]) <= average <= float(entry["maximum_entry_price"]):
            core.append(candidate)
        elif float(entry["bottom_shadow_minimum_price"]) <= average <= float(entry["bottom_shadow_maximum_price"]):
            bottom.append(candidate)
        else:
            reasons["ten_dollar_vwap_outside_frozen_price_lanes"] += 1
    rank = lambda candidate: (float(candidate["expected_return_after_costs"]), float(candidate["final_tmax_probability"]), -int(candidate["target_degree_offset"]))
    return (max(core, key=rank) if core else None), (max(bottom, key=rank) if bottom else None), reasons


def market_policy(candidate: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    fill = candidate["entry_fill"]
    return {
        "policy": contract["entry"]["market_policy"],
        "status": "FILLED",
        "reasons": [],
        "entered_at_utc": candidate["signal_at_utc"],
        "shares": fill["shares"],
        "average_price": fill["average_ask"],
        "entry_cash_usd": fill["cost_usd"],
        "entry_fee_usd": candidate["entry_fee_usd"],
        "entry_total_cost_usd": candidate["entry_total_cost_usd"],
        "expected_official_hold_pnl_usd": candidate["expected_official_hold_pnl_usd"],
        "book_hash": candidate["entry_quote"].get("book_hash"),
        "quote_captured_at_utc": candidate["entry_quote"].get("captured_at_utc"),
        "exit_lanes": engine.make_exit_lanes(),
    }


def engine_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    entry = contract["entry"]
    return {
        "entry": {
            "minimum_entry_price": entry["minimum_entry_price"],
            "maximum_entry_price": entry["maximum_entry_price"],
            "stake_usd": entry["stake_usd"],
            "fee_rate": entry["fee_rate"],
            "market_policy": entry["market_policy"],
            "limit_policy": entry["limit_policy"],
            "limit_ttl_seconds": entry["limit_ttl_seconds"],
        },
        "pre_reprice_proof": dict(contract["pre_reprice_proof"]),
        "exit": dict(contract["exit"]),
    }


def make_opportunity(candidate: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    observed = engine.parse_time(candidate.get("signal_at_utc"))
    assert observed is not None
    adapted = engine_contract(contract)
    limit = engine.limit_entry(candidate["entry_quote"], float(candidate["final_tmax_probability"]), adapted, observed_at=observed)
    market = market_policy(candidate, contract)
    opportunity = {
        "schema_version": "weather_confirmed_rotation_cycle6_opportunity_v1",
        **{key: value for key, value in candidate.items() if key not in {"entry_quote", "entry_fill", "entry_fee_usd", "entry_total_cost_usd", "expected_official_hold_pnl_usd"}},
        "cycle_id": "cycle6_rotation",
        "cohort_id": COHORT_ID,
        "selection_contract": "confirmed_market_rotation_plus_1_to_3_v1",
        "status": "ENTRY_POLICIES_OPEN",
        "target_reached_at_utc": None,
        "target_invalidated_at_utc": None,
        "execution_policies": {"MARKET_TAKER": market, "LIMIT_IMPROVE_ONE_TICK": limit},
        "economic_aggregation": {
            "execution_policies_are_alternatives": True,
            "full_position_and_split_position_are_alternatives": True,
            "cross_strategy_totals_forbidden": True,
        },
        "safety": dict(SAFETY),
    }
    for policy in opportunity["execution_policies"].values():
        evidence.ensure_ledgers(policy, contract)
    return opportunity


def bottom_observation(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **{key: value for key, value in candidate.items() if key not in {"entry_quote", "entry_fill"}},
        "observation_lane": "BOTTOM_1_TO_5_CENTS_NON_MONETARY",
        "position_created": False,
        "included_in_pnl": False,
        "monetary_permission": False,
    }


def report_review(opportunities: list[Mapping[str, Any]], contract: Mapping[str, Any]) -> dict[str, Any]:
    market = engine.lane_summary(opportunities, "MARKET_TAKER")
    official = market["HOLD_OFFICIAL"]
    proven = {
        row.get("economic_opportunity_id") for row in opportunities
        if ((row.get("execution_policies") or {}).get("MARKET_TAKER") or {}).get("pre_reprice_proof", {}).get("status") == "PROVEN"
    }
    reasons = []
    if official["closed"] < int(contract["reporting"]["minimum_independent_official_closes_for_review"]):
        reasons.append("minimum_independent_official_closes_not_reached")
    if len(proven) < int(contract["reporting"]["minimum_proven_pre_reprice_windows_for_review"]):
        reasons.append("minimum_causal_pre_reprice_windows_not_reached")
    if float(official["pnl_without_largest_positive_case_usd"]) <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    return {"status": "REVIEWABLE_NOT_PROMOTED" if not reasons else "COLLECTING", "reasons": reasons, "profit_proven": False}


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    opportunities = list((state.get("opportunities") or {}).values())
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle6_rotation",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "economic_opportunities": len(opportunities),
        "bottom_shadow_observations": len(state.get("bottom_shadow_observations") or {}),
        "target_reached": sum(row.get("target_reached_at_utc") is not None for row in opportunities),
        "target_invalidated": sum(row.get("target_invalidated_at_utc") is not None for row in opportunities),
        "execution_lines": {
            "MARKET_TAKER": engine.lane_summary(opportunities, "MARKET_TAKER"),
            "LIMIT_IMPROVE_ONE_TICK": engine.lane_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
        },
        "split_position_lines": {
            "MARKET_TAKER": evidence.split_summary(opportunities, "MARKET_TAKER"),
            "LIMIT_IMPROVE_ONE_TICK": evidence.split_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
        },
        "review": report_review(opportunities, contract),
        "aggregation_contract": {
            "official_settlement_realized_paper_tp_and_open_mark_are_separate": True,
            "market_and_limit_are_alternatives": True,
            "full_position_and_split_position_are_alternatives": True,
            "bottom_shadow_excluded_from_all_pnl": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
        },
        "probability_semantics": "conditioned final daily Tmax; no next-station-print model is claimed",
        "recent_opportunities": sorted(opportunities, key=lambda row: str(row.get("signal_at_utc") or ""), reverse=True)[:50],
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    try:
        generation, _ = engine.validate_inputs(architecture, atomic, reference=reference, fresh=False)
    except engine.GenerationAlignmentPending:
        waiting = seal({
            **unsigned(current),
            "last_generation_diagnostics": {
                "status": "WAITING_FOR_ALIGNED_GENERATION",
                "architecture_capture_generation_id": architecture.get("capture_generation_id"),
                "atomic_capture_generation_id": atomic.get("capture_generation_id"),
            },
            "updated_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        })
        return waiting, build_report(waiting, contract, reference), []
    boundary = engine.parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    opportunities = {str(key): dict(value) for key, value in current["opportunities"].items() if isinstance(value, Mapping)}
    bottoms = {str(key): dict(value) for key, value in (current.get("bottom_shadow_observations") or {}).items() if isinstance(value, Mapping)}
    events: list[dict[str, Any]] = []
    if generation != current.get("last_processed_capture_generation_id"):
        indexed = engine.event_index(atomic)
        gates, rejections = clean_gate_rows(architecture, contract, boundary)
        previous_books = current.get("previous_event_books") or {}
        eligible_core = eligible_bottom = 0
        if new_entries_allowed:
            for key, row in gates.items():
                identity = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("event_slug") or ""))
                event = indexed.get(identity)
                previous = previous_books.get(key)
                if event is None:
                    rejections["exact_atomic_event_missing_or_duplicate"] += 1
                    continue
                if not isinstance(previous, Mapping):
                    rejections["previous_event_book_missing"] += 1
                    continue
                core, bottom, reasons = rotation_candidate(row, event, previous, contract)
                rejections.update(reasons)
                opportunity_id = f"{identity[0]}|{identity[1]}"
                if core is not None:
                    eligible_core += 1
                    if opportunity_id in opportunities:
                        rejections["station_day_opportunity_already_exists"] += 1
                    else:
                        opportunity = make_opportunity(core, contract)
                        opportunities[opportunity_id] = opportunity
                        events.append({"event": "confirmed_rotation_opportunity_frozen", "opportunity": opportunity})
                if bottom is not None:
                    eligible_bottom += 1
                    if opportunity_id not in bottoms:
                        observation = bottom_observation(bottom)
                        bottoms[opportunity_id] = observation
                        events.append({"event": "bottom_rotation_observation_frozen", "observation": observation})
        current["last_generation_diagnostics"] = {
            "capture_generation_id": generation,
            "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY",
            "clean_heating_gate_rows": len(gates),
            "eligible_core_rotations": eligible_core,
            "eligible_bottom_shadow_rotations": eligible_bottom,
            "new_core_opportunities": sum(row.get("event") == "confirmed_rotation_opportunity_frozen" for row in events),
            "new_bottom_observations": sum(row.get("event") == "bottom_rotation_observation_frozen" for row in events),
            "rejection_counts": dict(sorted(rejections.items())),
        }
        current["last_processed_capture_generation_id"] = generation
        current["previous_event_books"] = capture_book_state(atomic)
    adapted = engine_contract(contract)
    quotes = engine.all_current_quotes(atomic)
    highs = engine.authority_highs(architecture)
    passports = engine.passport_index(closeouts)
    for opportunity in opportunities.values():
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        limit = (opportunity.get("execution_policies") or {}).get("LIMIT_IMPROVE_ONE_TICK")
        if isinstance(limit, dict):
            event = engine.update_limit(limit, quote, adapted, reference)
            if event:
                evidence.ensure_ledgers(limit, contract)
                events.append({**event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        target_event = engine.update_target_status(opportunity, highs.get((opportunity["station"], opportunity["local_date"])), reference)
        if target_event:
            events.append({**target_event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        target_reached = bool(opportunity.get("target_reached_at_utc")) and not bool(opportunity.get("target_invalidated_at_utc"))
        for name, policy in (opportunity.get("execution_policies") or {}).items():
            if not isinstance(policy, dict):
                continue
            proof_event = evidence.update_pre_reprice(policy, quote, contract, opportunity["economic_opportunity_id"])
            if proof_event:
                events.append({**proof_event, "execution_policy": name})
            if target_reached:
                for event in engine.update_tp_lanes(policy, quote, adapted):
                    events.append({**event, "execution_policy": name, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
            for event in evidence.update_split(policy, quote, contract, target_reached=target_reached, opportunity_id=opportunity["economic_opportunity_id"]):
                events.append({**event, "execution_policy": name})
        for event in engine.apply_official(opportunity, passports.get(opportunity["economic_opportunity_id"]) or {}, reference):
            events.append({**event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        for name, policy in (opportunity.get("execution_policies") or {}).items():
            if isinstance(policy, dict):
                event = evidence.apply_split_official(policy)
                if event:
                    events.append({**event, "economic_opportunity_id": opportunity["economic_opportunity_id"], "execution_policy": name})
    next_state = seal({
        **unsigned(current),
        "opportunities": opportunities,
        "bottom_shadow_observations": bottoms,
        "entry_mode": "CONFIRMED_ROTATION_FORWARD_ONLY" if new_entries_allowed else "CLOSEOUT_ONLY",
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    wrapped = [{**row, "cycle_id": "cycle6_rotation", "cohort_id": COHORT_ID} for row in events]
    return next_state, build_report(next_state, contract, reference), wrapped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_confirmed_rotation_cycle6_v1.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_confirmed_rotation_cycle6_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture, atomic = engine.read_json(args.architecture), engine.read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite confirmed rotation state")
        state = initialize_state(architecture, atomic, contract_sha256, reference=now)
        engine.atomic_json(state_path, state)
        engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, engine.read_json(args.official_closeouts), engine.read_json(state_path),
        contract, contract_sha256, reference=now, new_entries_allowed=not args.closeout_only,
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state)
    engine.atomic_json(args.output_dir / "latest.json", report)
    print(engine.canonical({"journal_events": len(events), "economic_opportunities": report["economic_opportunities"], "review": report["review"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
