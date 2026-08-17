#!/usr/bin/env python3
"""Cycle 6: forward-only confirmed exact-next transition paper cohort.

Cycle 5 proved that an exact-next candidate and a positive probability edge
alone still admit cheap upper-tail lotteries.  Cycle 6 keeps the same causal
execution and exit accounting, but requires two independent confirmations:
strong probability of at least one further degree and non-trivial market
confirmation.  It owns a new activation boundary and imports no Cycle 5 rows.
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

from work import build_weather_exact_next_degree_cycle5_evidence_v2 as v2


CONTRACT_SCHEMA = "weather_confirmed_transition_cycle6_contract_v1"
STATE_SCHEMA = "weather_confirmed_transition_cycle6_state_v1"
REPORT_SCHEMA = "weather_confirmed_transition_cycle6_report_v1"
COHORT_ID = "weather_confirmed_transition_cycle6_v1"
SAFETY = dict(v2.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = v2.base.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("Cycle 6 contract schema mismatch")
    if contract.get("cohort_id") != COHORT_ID or contract.get("safety") != SAFETY:
        raise ValueError("Cycle 6 identity or safety mismatch")
    entry = contract.get("entry") or {}
    if entry.get("requires_exact_next_listed_bucket") is not True:
        raise ValueError("Cycle 6 exact-next mismatch")
    continuation = v2.number(entry.get("minimum_one_more_or_hotter_probability"))
    minimum_price = v2.number(entry.get("minimum_entry_price"))
    maximum_price = v2.number(entry.get("maximum_entry_price"))
    if continuation is None or not 0.5 < continuation < 1.0:
        raise ValueError("Cycle 6 continuation threshold invalid")
    if minimum_price is None or maximum_price is None or not 0 < minimum_price <= maximum_price < 1:
        raise ValueError("Cycle 6 market confirmation band invalid")
    reporting = contract.get("reporting") or {}
    if reporting.get("development_cohort_is_not_validation_evidence") is not True:
        raise ValueError("Cycle 6 forward validation boundary missing")
    if reporting.get("model_promotion_allowed") is not False:
        raise ValueError("Cycle 6 automatic promotion must remain disabled")
    return contract, v2.base.digest(contract)


def v2_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    entry = dict(contract["entry"])
    entry.pop("minimum_one_more_or_hotter_probability", None)
    return {
        "schema_version": v2.CONTRACT_SCHEMA,
        "cohort_id": v2.COHORT_ID,
        "entry": entry,
        "pre_reprice_proof": dict(contract["pre_reprice_proof"]),
        "exit": dict(contract["exit"]),
        "reporting": {
            "execution_policies_are_alternatives": True,
            "full_position_comparison_and_split_position_are_alternatives": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
            "minimum_independent_official_closes_for_review": contract["reporting"]["minimum_independent_official_closes_for_review"],
            "minimum_proven_pre_reprice_windows_for_review": contract["reporting"]["minimum_proven_pre_reprice_windows_for_review"],
            "require_positive_official_pnl_without_largest_winner": True,
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": v2.base.digest(value)}


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("Cycle 6 state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("Cycle 6 frozen contract changed")
    if state.get("state_integrity_sha256") != v2.base.digest(unsigned(state)):
        raise ValueError("Cycle 6 state integrity mismatch")
    if v2.base.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("Cycle 6 activation boundary invalid")
    if not isinstance(state.get("opportunities"), Mapping) or state.get("safety") != SAFETY:
        raise ValueError("Cycle 6 state contract mismatch")
    return dict(state)


def to_v2_state(state: Mapping[str, Any], translated_sha: str) -> dict[str, Any]:
    return v2.seal({
        **unsigned(state),
        "schema_version": v2.STATE_SCHEMA,
        "cohort_id": v2.COHORT_ID,
        "contract_sha256": translated_sha,
        "safety": dict(SAFETY),
    })


def from_v2_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    opportunities = {}
    for key, original in (state.get("opportunities") or {}).items():
        if not isinstance(original, Mapping):
            continue
        row = dict(original)
        row["cycle_id"] = "cycle6"
        row["cohort_id"] = COHORT_ID
        row["selection_contract"] = "confirmed_exact_next_transition_v1"
        opportunities[str(key)] = row
    return seal({
        **v2.unsigned(state),
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "opportunities": opportunities,
        "entry_mode": "CYCLE6_FORWARD_ONLY",
        "safety": dict(SAFETY),
    })


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    translated = v2_contract(contract)
    state = v2.initialize_state(
        architecture, atomic, translated, v2.base.digest(translated), reference=reference,
    )
    return from_v2_state(state, contract_sha256)


def gate_architecture(
    architecture: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    threshold = float(contract["entry"]["minimum_one_more_or_hotter_probability"])
    retained = []
    reasons: Counter[str] = Counter()
    seen = 0
    confirmed = 0
    for original in architecture.get("observations") or []:
        if not isinstance(original, Mapping):
            continue
        if original.get("family") != "CONDITIONAL_OVERSHOOT":
            retained.append(dict(original))
            continue
        seen += 1
        probability = v2.number(original.get("one_more_or_hotter_probability_given_snapshot"))
        if probability is None:
            reasons["one_more_or_hotter_probability_missing"] += 1
            continue
        if probability + 1e-12 < threshold:
            reasons["continuation_probability_below_confirmation_floor"] += 1
            continue
        confirmed += 1
        retained.append(dict(original))
    return {**dict(architecture), "observations": retained}, {
        "conditional_overshoot_rows_seen_before_cycle6_gate": seen,
        "continuation_probability_confirmed": confirmed,
        "cycle6_confirmation_rejection_counts": dict(sorted(reasons.items())),
        "minimum_one_more_or_hotter_probability": threshold,
        "minimum_entry_price": contract["entry"]["minimum_entry_price"],
    }


def build_report(
    state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime,
) -> dict[str, Any]:
    translated = v2_contract(contract)
    report = dict(v2.build_report(
        to_v2_state(state, v2.base.digest(translated)), translated, reference,
    ))
    review = report.pop("cycle5_review")
    report.update({
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle6",
        "entry_mode": state.get("entry_mode"),
        "selection_contract": "confirmed_exact_next_transition_v1",
        "confirmation_gate": {
            "minimum_one_more_or_hotter_probability": contract["entry"]["minimum_one_more_or_hotter_probability"],
            "minimum_entry_price": contract["entry"]["minimum_entry_price"],
            "maximum_entry_price": contract["entry"]["maximum_entry_price"],
            "development_cohort_is_not_validation_evidence": True,
        },
        "cycle6_review": review,
        "development_evidence_warning": (
            "Thresholds were defined after Cycle 5 observations; only post-activation "
            "Cycle 6 rows may validate them."
        ),
        "safety": dict(SAFETY),
    })
    return report


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
):
    current = validate_state(state, contract_sha256)
    gated, diagnostics = gate_architecture(architecture, contract)
    translated = v2_contract(contract)
    translated_sha = v2.base.digest(translated)
    next_v2, _report, events = v2.process_cycle(
        gated, atomic, closeouts, to_v2_state(current, translated_sha),
        translated, translated_sha, reference=reference,
        new_entries_allowed=new_entries_allowed,
    )
    next_state = from_v2_state(next_v2, contract_sha256)
    combined = dict(next_state.get("last_generation_diagnostics") or {})
    combined.update(diagnostics)
    next_state = seal({
        **unsigned(next_state),
        "last_generation_diagnostics": combined,
        "entry_mode": "CYCLE6_FORWARD_ONLY" if new_entries_allowed else "CLOSEOUT_ONLY",
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    wrapped = [
        {**dict(row), "cycle_id": "cycle6", "cohort_id": COHORT_ID}
        for row in events
    ]
    return next_state, build_report(next_state, contract, reference), wrapped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_confirmed_transition_cycle6_v1.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_confirmed_transition_cycle6_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture = v2.base.read_json(args.architecture)
    atomic = v2.base.read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite Cycle 6 state")
        state = initialize_state(architecture, atomic, contract, contract_sha256, reference=now)
        v2.base.atomic_json(state_path, state)
        v2.base.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(v2.base.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, v2.base.read_json(args.official_closeouts),
        v2.base.read_json(state_path), contract, contract_sha256,
        reference=now, new_entries_allowed=not args.closeout_only,
    )
    v2.base.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    v2.base.atomic_json(state_path, state)
    v2.base.atomic_json(args.output_dir / "latest.json", report)
    print(v2.base.canonical({
        "journal_events": len(events),
        "economic_opportunities": report["economic_opportunities"],
        "cycle6_review": report["cycle6_review"],
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
