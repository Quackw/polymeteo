#!/usr/bin/env python3
"""Forward-only lag receiver requiring causal two-sided market rotation.

V2 keeps the reached-bucket weather premise from v1, but it refuses a new
paper entry unless the old leader is weakening, the target bid is improving,
and the target ask has not already repriced beyond a frozen chase limit.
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

from work import build_pre_rotation_market_lag_receiver_v1 as v1
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine
from work import build_weather_confirmed_rotation_cycle6_v1 as rotation
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as evidence

CONTRACT_SCHEMA = "pre_rotation_market_lag_receiver_contract_v2"
STATE_SCHEMA = "pre_rotation_market_lag_receiver_state_v2"
REPORT_SCHEMA = "pre_rotation_market_lag_receiver_report_v2"
OPPORTUNITY_SCHEMA = "pre_rotation_market_lag_receiver_opportunity_v2"
COHORT_ID = "pre_rotation_market_lag_receiver_v2"
SAFETY = dict(rotation.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = engine.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("cohort_id") != COHORT_ID:
        raise ValueError("pre-rotation lag receiver v2 contract identity mismatch")
    if contract.get("safety") != SAFETY:
        raise ValueError("pre-rotation lag receiver v2 safety mismatch")
    entry = contract.get("entry") or {}
    required_true = (
        "requires_old_market_leader_to_weaken",
        "requires_target_bid_improvement",
        "requires_target_not_to_have_traded_through_previous_ask",
    )
    if any(entry.get(key) is not True for key in required_true):
        raise ValueError("v2 causal rotation guards must remain enabled")
    if entry.get("target_degree_offset_from_authorized_max") != 0:
        raise ValueError("v2 must target exactly the reached bucket")
    if float(entry.get("stake_usd") or 0) != 10.0:
        raise ValueError("v2 paper stake must remain $10")
    if float(entry.get("minimum_old_leader_bid_drop") or 0) <= 0:
        raise ValueError("v2 old-leader weakening threshold invalid")
    if float(entry.get("minimum_target_bid_improvement") or 0) <= 0:
        raise ValueError("v2 target-bid improvement threshold invalid")
    if not 0 <= float(entry.get("maximum_target_ask_increase_ratio") or -1) <= 1:
        raise ValueError("v2 chase ratio invalid")
    if (contract.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("automatic v2 promotion forbidden")
    return contract, engine.digest(contract)


def _unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def _seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = _unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("pre-rotation lag receiver v2 state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("pre-rotation lag receiver v2 frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(_unsigned(state)):
        raise ValueError("pre-rotation lag receiver v2 state integrity mismatch")
    if state.get("safety") != SAFETY or engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("pre-rotation lag receiver v2 state safety or clock mismatch")
    return dict(state)


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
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
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "BASELINED_NO_BACKFILL",
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def lag_candidate(
    row: Mapping[str, Any], event: Mapping[str, Any], previous: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, Counter[str]]:
    candidate, reasons = v1.lag_candidate(row, event, previous, contract)
    if candidate is None:
        return None, reasons
    entry = contract["entry"]
    proof = candidate["lag_proof"]
    old_previous = evidence.number(proof.get("old_leader_previous_bid"))
    old_current = evidence.number(proof.get("old_leader_current_bid"))
    if old_previous is None or old_current is None:
        return None, Counter({"old_leader_bid_pair_missing": 1})
    old_drop = old_previous - old_current
    if old_drop + 1e-12 < float(entry["minimum_old_leader_bid_drop"]):
        return None, Counter({"old_leader_not_weakening_enough": 1})

    token = str(candidate["target_token_id"])
    prior_target = (previous.get("quotes") or {}).get(token) or {}
    current_target = rotation.quote_by_token(event).get(token) or {}
    target_previous_bid = evidence.number(prior_target.get("best_bid"))
    target_current_bid = evidence.number(current_target.get("best_bid"))
    if target_previous_bid is None or target_current_bid is None:
        return None, Counter({"target_bid_pair_missing": 1})
    target_bid_gain = target_current_bid - target_previous_bid
    if target_bid_gain + 1e-12 < float(entry["minimum_target_bid_improvement"]):
        return None, Counter({"target_bid_not_improving_enough": 1})

    previous_ask = evidence.number(prior_target.get("best_ask"))
    current_ask = evidence.number(current_target.get("best_ask"))
    if previous_ask is None or current_ask is None or previous_ask <= 0:
        return None, Counter({"target_ask_pair_missing": 1})
    ask_gain = current_ask - previous_ask
    ask_gain_ratio = ask_gain / previous_ask
    if (
        ask_gain > float(entry["maximum_target_ask_increase_absolute"]) + 1e-12
        or ask_gain_ratio > float(entry["maximum_target_ask_increase_ratio"]) + 1e-12
    ):
        return None, Counter({"target_reprice_already_too_late": 1})

    candidate["selection_semantics"] = (
        "settlement_authorized_reached_bucket_with_two_sided_causal_rotation_v2"
    )
    candidate["lag_proof"] = {
        **proof,
        "old_leader_bid_drop": old_drop,
        "target_previous_bid": target_previous_bid,
        "target_bid_improvement": target_bid_gain,
        "target_current_ask": current_ask,
        "target_ask_increase": ask_gain,
        "target_ask_increase_ratio": ask_gain_ratio,
    }
    return candidate, reasons


def _make_opportunity(candidate: Mapping[str, Any]) -> dict[str, Any]:
    opportunity = v1._make_opportunity(candidate, {})
    opportunity["schema_version"] = OPPORTUNITY_SCHEMA
    opportunity["cohort_id"] = COHORT_ID
    return opportunity


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    closed = [row["execution"]["official_settlement"] for row in rows if row["execution"]["official_settlement"]]
    pnls = [float(row["pnl_usd"]) for row in closed]
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "cohort_id": COHORT_ID,
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "economic_opportunities": len(rows),
        "causal_pre_rotation_windows": sum(row.get("rotation_first_proven_at_utc") is not None for row in rows),
        "official_settlement": {
            "closed": len(closed),
            "pnl_usd": sum(pnls),
            "pnl_without_largest_winner_usd": sum(pnls) - max([p for p in pnls if p > 0], default=0.0),
        },
        "realized_paper_tp": {key: sum(row["execution"][key] is not None for row in rows) for key in ("tp25", "tp50", "tp90")},
        "open_mark": {"positions": sum(row["status"] == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "last_generation_diagnostics": state.get("last_generation_diagnostics"),
        "review": {"status": "COLLECTING", "profit_proven": False, "automatic_promotion": False},
        "aggregation_contract": {
            "official_settlement_realized_paper_tp_and_open_mark_are_separate": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": contract["reporting"]["not_additive_with"],
        },
        "recent_opportunities": sorted(rows, key=lambda row: row["signal_at_utc"], reverse=True)[:50],
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"])
    assert boundary
    try:
        generation, _ = engine.validate_inputs(architecture, atomic, reference=reference, fresh=False)
    except engine.GenerationAlignmentPending:
        return current, build_report(current, contract, reference), []
    opportunities = {key: dict(value) for key, value in current["opportunities"].items()}
    journal: list[dict[str, Any]] = []
    if generation != current.get("last_processed_capture_generation_id"):
        gates, rejects = rotation.clean_gate_rows(
            architecture,
            {"entry": {**contract["entry"], "minimum_one_more_or_hotter_probability": 0.0}},
            boundary,
        )
        indexed = engine.event_index(atomic)
        if new_entries_allowed:
            for key, row in gates.items():
                identity = (
                    str(row.get("station") or "").upper(),
                    str(row.get("local_date") or ""),
                    str(row.get("event_slug") or ""),
                )
                event = indexed.get(identity)
                previous = current["previous_event_books"].get(key)
                if event is None or not isinstance(previous, Mapping):
                    rejects["atomic_event_or_previous_book_missing"] += 1
                    continue
                candidate, reasons = lag_candidate(row, event, previous, contract)
                rejects.update(reasons)
                opportunity_id = f"{identity[0]}|{identity[1]}"
                if candidate and opportunity_id not in opportunities:
                    opportunities[opportunity_id] = _make_opportunity(candidate)
                    journal.append({"event": "pre_rotation_lag_v2_entry_frozen", "opportunity": opportunities[opportunity_id]})
        current["previous_event_books"] = rotation.capture_book_state(atomic)
        current["last_processed_capture_generation_id"] = generation
        current["last_generation_diagnostics"] = {
            "capture_generation_id": generation,
            "clean_heating_gate_rows": len(gates),
            "new_opportunities": len(journal),
            "rejection_counts": dict(sorted(rejects.items())),
        }
    quotes = engine.all_current_quotes(atomic)
    passports = engine.passport_index(closeouts)
    for opportunity_id, opportunity in opportunities.items():
        v1._update(
            opportunity, quotes.get(opportunity["target_token_id"]),
            passports.get(opportunity_id), reference, contract,
        )
    next_state = _seal({
        **_unsigned(current),
        "opportunities": opportunities,
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference), journal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/pre_rotation_market_lag_receiver_v2.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/pre_rotation_market_lag_receiver_v2")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha = load_contract(args.contract)
    architecture = engine.read_json(args.architecture)
    atomic = engine.read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite pre-rotation lag receiver v2 state")
        state = initialize_state(architecture, atomic, contract_sha, reference=now)
        engine.atomic_json(state_path, state)
        engine.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, engine.read_json(args.official_closeouts),
        engine.read_json(state_path), contract, contract_sha, reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    engine.atomic_json(state_path, state)
    engine.atomic_json(args.output_dir / "latest.json", report)
    print(engine.canonical({
        "economic_opportunities": report["economic_opportunities"],
        "profit_proven": False,
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
