#!/usr/bin/env python3
"""Cycle 5: forward-only exact next-listed-degree paper lifecycle.

Cycle 5 deliberately reuses the already tested market/limit and TP lifecycle
engine from PRE_REACHED v1, but owns a new state, activation boundary and
stricter causal settlement-high-water gate.  No legacy opportunity is imported.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_pre_reached_next_degree_flip_shadow_v1 as engine


CONTRACT_SCHEMA = "weather_exact_next_degree_cycle5_contract_v1"
STATE_SCHEMA = "weather_exact_next_degree_cycle5_state_v1"
REPORT_SCHEMA = "weather_exact_next_degree_cycle5_report_v1"
COHORT_ID = "weather_exact_next_degree_cycle5"
SAFETY = dict(engine.SAFETY)


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any):
    return engine.parse_time(value)


def read_json(path: Path) -> dict[str, Any]:
    return engine.read_json(path)


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    engine.atomic_json(path, value)


def append_jsonl(path: Path, rows) -> int:
    return engine.append_jsonl(path, rows)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": digest(value)}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("safety") != SAFETY:
        raise ValueError("cycle5 contract mismatch")
    entry = contract.get("entry") or {}
    if entry.get("requires_exact_next_listed_bucket") is not True:
        raise ValueError("cycle5 exact-next contract mismatch")
    if entry.get("requires_proven_same_generation_settlement_high_water") is not True:
        raise ValueError("cycle5 settlement high-water contract mismatch")
    if entry.get("required_fifth_layer_verdict") != "HEATING_CONTINUES":
        raise ValueError("cycle5 heating contract mismatch")
    if sorted(number(value) for value in (contract.get("exit") or {}).get("take_profit_returns") or []) != [0.25, 0.5, 0.9]:
        raise ValueError("cycle5 TP contract mismatch")
    reporting = contract.get("reporting") or {}
    if reporting.get("execution_policies_are_alternatives") is not True:
        raise ValueError("cycle5 execution aggregation mismatch")
    if reporting.get("exit_policies_are_alternatives") is not True:
        raise ValueError("cycle5 exit aggregation mismatch")
    if "weather_reprice_strategy_lab_cycle4" not in set(reporting.get("not_additive_with") or []):
        raise ValueError("cycle5 overlap contract mismatch")
    return contract, digest(contract)


def engine_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    entry = contract["entry"]
    return {
        "schema_version": engine.CONTRACT_SCHEMA,
        "cohort_id": "cycle5_engine_adapter",
        "entry": {
            "allowed_phases": list(entry["allowed_phases"]),
            "required_fifth_layer_verdict": entry["required_fifth_layer_verdict"],
            "minimum_weather_probability": entry["minimum_weather_probability"],
            "minimum_entry_price": entry["minimum_entry_price"],
            "maximum_entry_price": entry["maximum_entry_price"],
            "stake_usd": entry["stake_usd"],
            "fee_rate": entry["fee_rate"],
            "market_policy": entry["market_policy"],
            "limit_policy": entry["limit_policy"],
            "limit_ttl_seconds": entry["limit_ttl_seconds"],
            "maximum_open_station_day_opportunities": 1,
            "requires_exact_next_listed_bucket": True,
            "requires_clean_settlement_authority": True,
            "requires_generation_aligned_atomic_book": True,
        },
        "exit": dict(contract["exit"]),
        "reporting": {
            "execution_policies_are_alternatives": True,
            "exit_policies_are_alternatives": True,
            "not_additive_with": [
                "weather_reprice_strategy_lab_cycle4",
                "terminal_reached_receiver_shadow_v1",
            ],
            "minimum_independent_official_closes_for_review": contract["reporting"]["minimum_independent_official_closes_for_review"],
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def _validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("cycle5 state schema mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("cycle5 contract changed after activation")
    if state.get("state_integrity_sha256") != digest(unsigned(state)):
        raise ValueError("cycle5 state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("cycle5 activation boundary invalid")
    if not isinstance(state.get("opportunities"), Mapping) or state.get("safety") != SAFETY:
        raise ValueError("cycle5 state contract mismatch")
    return dict(state)


def _to_engine_state(state: Mapping[str, Any], engine_sha: str) -> dict[str, Any]:
    return engine.seal({
        **unsigned(state),
        "schema_version": engine.STATE_SCHEMA,
        "cohort_id": "cycle5_engine_adapter",
        "contract_sha256": engine_sha,
        "safety": dict(SAFETY),
    })


def _from_engine_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    opportunities = {}
    for key, original in (state.get("opportunities") or {}).items():
        if not isinstance(original, Mapping):
            continue
        row = dict(original)
        row["cycle_id"] = "cycle5"
        row["selection_contract"] = "exact_next_listed_bucket_after_authorized_high_v1"
        opportunities[str(key)] = row
    return seal({
        **engine.unsigned(state),
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "opportunities": opportunities,
        "entry_mode": state.get("entry_mode") or "CYCLE5_FORWARD_ONLY",
        "safety": dict(SAFETY),
    })


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    translated = engine_contract(contract)
    base = engine.initialize_state(
        architecture, atomic, engine.digest(translated), reference=reference,
    )
    return _from_engine_state(base, contract_sha256)


def _event_index(atomic: Mapping[str, Any]):
    return engine.event_index(atomic)


def settlement_high_water_gate(
    row: Mapping[str, Any], event: Mapping[str, Any] | None, generation: str,
) -> str:
    if event is None:
        return "atomic_event_missing_or_duplicate"
    if str(row.get("capture_generation_id") or "") != generation:
        return "architecture_row_generation_mismatch"
    if str(event.get("capture_generation_id") or "") != generation:
        return "atomic_event_generation_mismatch"
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    proof = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(proof, Mapping):
        return "settlement_high_water_proof_missing"
    if str(proof.get("capture_generation_id") or "") != generation:
        return "settlement_high_water_generation_mismatch"
    if proof.get("status") != "PROVEN" or proof.get("rejection_reasons") not in (None, []):
        return "settlement_high_water_not_proven"
    evidence = proof.get("station_day_high_water_evidence")
    if not isinstance(evidence, Mapping):
        return "settlement_high_water_evidence_missing"
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    if not (
        proof.get("settlement_source_identity_status") == "PROVEN"
        and proof.get("all_observations_retained") is True
        and str(proof.get("station") or "").upper() == station
        and str(proof.get("local_date") or "") == local_date
        and str(evidence.get("station") or "").upper() == station
        and str(evidence.get("local_date") or "") == local_date
    ):
        return "settlement_high_water_identity_not_proven"
    authorized = number((row.get("source_authority_receipt") or {}).get("authorized_max_c"))
    native_high = number(proof.get("station_day_max_native"))
    unit = str(proof.get("native_unit") or evidence.get("native_unit") or "")
    high_c = native_high if unit == "C" else ((native_high - 32.0) * 5.0 / 9.0 if unit == "F" and native_high is not None else None)
    if authorized is None or high_c is None or abs(authorized - high_c) > 0.51:
        return "settlement_high_water_authority_mismatch"
    return "PROVEN"


def gate_architecture(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], generation: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    events = _event_index(atomic)
    retained = []
    reasons: Counter[str] = Counter()
    conditional_seen = 0
    high_water_proven = 0
    for original in architecture.get("observations") or []:
        if not isinstance(original, Mapping):
            continue
        if original.get("family") != "CONDITIONAL_OVERSHOOT":
            retained.append(dict(original))
            continue
        conditional_seen += 1
        key = (
            str(original.get("station") or "").upper(),
            str(original.get("local_date") or ""),
            str(original.get("event_slug") or ""),
        )
        reason = settlement_high_water_gate(original, events.get(key), generation)
        if reason != "PROVEN":
            reasons[reason] += 1
            continue
        if original.get("status") != "PROVEN":
            reasons["architecture_signal_not_proven"] += 1
            continue
        high_water_proven += 1
        retained.append(dict(original))
    return {
        **dict(architecture),
        "observations": retained,
    }, {
        "conditional_overshoot_rows_seen_before_cycle5_gate": conditional_seen,
        "same_generation_settlement_high_water_proven": high_water_proven,
        "cycle5_gate_rejection_counts": dict(sorted(reasons.items())),
    }


def build_report(
    state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime,
    *, engine_report: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    translated = engine_contract(contract)
    legacy_state = _to_engine_state(state, engine.digest(translated))
    base = dict(engine_report or engine.build_report(legacy_state, translated, reference))
    opportunities = list((state.get("opportunities") or {}).values())
    reached_delays = []
    for row in opportunities:
        signal_at = parse_time(row.get("signal_at_utc"))
        reached_at = parse_time(row.get("target_reached_at_utc"))
        if signal_at is not None and reached_at is not None and reached_at >= signal_at:
            reached_delays.append((reached_at - signal_at).total_seconds() / 60.0)
    market = (base.get("execution_lines") or {}).get("MARKET_TAKER") or {}
    official = market.get("HOLD_OFFICIAL") or {}
    minimum_closes = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    minimum_windows = int(contract["reporting"]["minimum_executable_pre_reprice_windows_for_review"])
    closed = int(official.get("closed") or 0)
    filled = int(market.get("filled_entries") or 0)
    pnl_without_largest = number(official.get("pnl_without_largest_positive_case_usd")) or 0.0
    reasons = []
    if closed < minimum_closes:
        reasons.append("minimum_independent_official_closes_not_reached")
    if filled < minimum_windows:
        reasons.append("minimum_executable_pre_reprice_windows_not_reached")
    if pnl_without_largest <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    base.update({
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle5",
        "entry_mode": state.get("entry_mode") or "CYCLE5_FORWARD_ONLY",
        "selection_contract": "exact_next_listed_bucket_after_authorized_high_v1",
        "time_to_target_reached_minutes": {
            "count": len(reached_delays),
            "minimum": round(min(reached_delays), 3) if reached_delays else None,
            "maximum": round(max(reached_delays), 3) if reached_delays else None,
            "mean": round(sum(reached_delays) / len(reached_delays), 3) if reached_delays else None,
        },
        "cycle5_review": {
            "status": "REVIEWABLE_NOT_PROMOTED" if not reasons else "COLLECTING",
            "reasons": reasons,
            "profit_proven": False,
        },
        "aggregation_contract": {
            "market_and_limit_are_alternatives": True,
            "tp25_tp50_tp90_and_hold_are_alternatives": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
        },
        "safety": dict(SAFETY),
    })
    return base


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
):
    current = _validate_state(state, contract_sha256)
    generation = str(atomic.get("capture_generation_id") or "")
    gated, diagnostics = gate_architecture(architecture, atomic, generation)
    translated = engine_contract(contract)
    engine_sha = engine.digest(translated)
    legacy_state = _to_engine_state(current, engine_sha)
    next_legacy, _legacy_report, events = engine.process_cycle(
        gated, atomic, closeouts, legacy_state, translated, engine_sha,
        reference=reference, new_entries_allowed=new_entries_allowed,
    )
    next_state = _from_engine_state(next_legacy, contract_sha256)
    combined = dict(next_state.get("last_generation_diagnostics") or {})
    combined.update(diagnostics)
    combined["entry_mode"] = (
        "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY_CYCLE5_V1_CUTOFF"
    )
    next_state = seal({
        **unsigned(next_state),
        "last_generation_diagnostics": combined,
        "updated_at_utc": reference.isoformat(),
        "entry_mode": (
            "CYCLE5_FORWARD_ONLY" if new_entries_allowed else "CLOSEOUT_ONLY_CYCLE5_V1_CUTOFF"
        ),
        "safety": dict(SAFETY),
    })
    wrapped_events = [{**dict(row), "cycle_id": "cycle5", "cohort_id": COHORT_ID} for row in events]
    return next_state, build_report(next_state, contract, reference), wrapped_events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_exact_next_degree_cycle5.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_exact_next_degree_cycle5")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture, atomic = read_json(args.architecture), read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite Cycle 5 state")
        state = initialize_state(architecture, atomic, contract, contract_sha256, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, read_json(args.official_closeouts), read_json(state_path),
        contract, contract_sha256, reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({
        "journal_events": len(events),
        "economic_opportunities": report.get("economic_opportunities"),
        "cycle5_review": report.get("cycle5_review"),
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
