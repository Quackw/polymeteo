#!/usr/bin/env python3
"""Cycle 5 evidence v2: causal reprice proof and a real split-position paper ledger.

This is a new forward-only cohort.  It reuses the frozen Cycle 5 entry selector,
but never imports v1 opportunities.  Full-position TP/hold comparisons remain
visible; the split ledger is an alternative economic view and is never added to
them or to another strategy.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_exact_next_degree_cycle5 as base


CONTRACT_SCHEMA = "weather_exact_next_degree_cycle5_evidence_contract_v2"
STATE_SCHEMA = "weather_exact_next_degree_cycle5_evidence_state_v2"
REPORT_SCHEMA = "weather_exact_next_degree_cycle5_evidence_report_v2"
COHORT_ID = "weather_exact_next_degree_cycle5_evidence_v2"
SAFETY = dict(base.SAFETY)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = base.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("Cycle 5 evidence v2 contract schema mismatch")
    if contract.get("cohort_id") != COHORT_ID or contract.get("safety") != SAFETY:
        raise ValueError("Cycle 5 evidence v2 identity or safety mismatch")
    entry = contract.get("entry") or {}
    if entry.get("requires_exact_next_listed_bucket") is not True:
        raise ValueError("Cycle 5 evidence v2 exact-next mismatch")
    if entry.get("requires_proven_same_generation_settlement_high_water") is not True:
        raise ValueError("Cycle 5 evidence v2 high-water mismatch")
    proof = contract.get("pre_reprice_proof") or {}
    if proof.get("requires_later_causal_book") is not True or proof.get("requires_full_position_bid_depth") is not True:
        raise ValueError("Cycle 5 evidence v2 reprice proof mismatch")
    exits = contract.get("exit") or {}
    fractions = [number(value) for value in exits.get("split_position_fractions") or []]
    residual = number(exits.get("official_residual_fraction"))
    if fractions != [0.25, 0.25, 0.25] or residual != 0.25 or abs(sum(fractions) + residual - 1.0) > 1e-9:
        raise ValueError("Cycle 5 evidence v2 split fractions mismatch")
    reporting = contract.get("reporting") or {}
    if reporting.get("full_position_comparison_and_split_position_are_alternatives") is not True:
        raise ValueError("Cycle 5 evidence v2 aggregation mismatch")
    if "weather_exact_next_degree_cycle5" not in set(reporting.get("not_additive_with") or []):
        raise ValueError("Cycle 5 evidence v2 v1 overlap mismatch")
    return contract, base.digest(contract)


def base_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": base.CONTRACT_SCHEMA,
        "cohort_id": base.COHORT_ID,
        "entry": deepcopy(contract["entry"]),
        "exit": {
            "requires_settlement_authorized_target_reached": True,
            "take_profit_returns": list(contract["exit"]["take_profit_returns"]),
            "requires_full_executable_bid_depth": True,
            "official_hold_fallback": True,
        },
        "reporting": {
            "execution_policies_are_alternatives": True,
            "exit_policies_are_alternatives": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
            "minimum_independent_official_closes_for_review": contract["reporting"]["minimum_independent_official_closes_for_review"],
            "minimum_executable_pre_reprice_windows_for_review": contract["reporting"]["minimum_proven_pre_reprice_windows_for_review"],
            "require_positive_official_pnl_without_largest_winner": True,
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": base.digest(value)}


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("Cycle 5 evidence v2 state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("Cycle 5 evidence v2 frozen contract changed")
    if state.get("state_integrity_sha256") != base.digest(unsigned(state)):
        raise ValueError("Cycle 5 evidence v2 state integrity mismatch")
    if base.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("Cycle 5 evidence v2 activation boundary invalid")
    if not isinstance(state.get("opportunities"), Mapping) or state.get("safety") != SAFETY:
        raise ValueError("Cycle 5 evidence v2 state contract mismatch")
    return dict(state)


def to_base_state(state: Mapping[str, Any], translated_sha: str) -> dict[str, Any]:
    return base.seal({
        **unsigned(state),
        "schema_version": base.STATE_SCHEMA,
        "cohort_id": base.COHORT_ID,
        "contract_sha256": translated_sha,
        "safety": dict(SAFETY),
    })


def from_base_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    opportunities = {}
    for key, original in (state.get("opportunities") or {}).items():
        row = dict(original)
        row["cycle_id"] = "cycle5_evidence_v2"
        row["cohort_id"] = COHORT_ID
        row["selection_contract"] = "exact_next_listed_bucket_after_authorized_high_v1"
        opportunities[str(key)] = row
    return seal({
        **base.unsigned(state),
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256,
        "opportunities": opportunities,
        "entry_mode": "CYCLE5_EVIDENCE_V2_FORWARD_ONLY",
        "safety": dict(SAFETY),
    })


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    translated = base_contract(contract)
    state = base.initialize_state(
        architecture, atomic, translated, base.digest(translated), reference=reference,
    )
    return from_base_state(state, contract_sha256)


def ensure_ledgers(policy: dict[str, Any], contract: Mapping[str, Any]) -> None:
    if policy.get("status") != "FILLED":
        return
    policy.setdefault("pre_reprice_proof", {
        "status": "WAITING_LATER_CAUSAL_REPRICE",
        "minimum_return_after_all_costs": contract["pre_reprice_proof"]["minimum_executable_return_after_all_costs"],
    })
    if "split_position" not in policy:
        targets = list(contract["exit"]["take_profit_returns"])
        fractions = list(contract["exit"]["split_position_fractions"])
        policy["split_position"] = {
            "status": "WAITING_TARGET_REACHED",
            "tranches": [
                {"name": f"TP{int(target * 100)}", "target_return": target, "fraction": fraction, "status": "WAITING_TARGET_REACHED"}
                for target, fraction in zip(targets, fractions)
            ],
            "official_residual": {
                "fraction": contract["exit"]["official_residual_fraction"],
                "status": "PENDING_OFFICIAL_SETTLEMENT",
            },
            "realized_tp_pnl_usd": 0.0,
            "official_residual_pnl_usd": 0.0,
            "open_mark": None,
        }


def bid_levels(quote: Mapping[str, Any]) -> list[list[float]]:
    rows = []
    for level in quote.get("bids_top") or []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            rows.append([price, size])
    return sorted(rows, reverse=True)


def consume_fill(levels: list[list[float]], shares: float, fee_rate: float):
    trial = deepcopy(levels)
    remaining, gross = shares, 0.0
    for level in trial:
        sold = min(remaining, level[1])
        gross += sold * level[0]
        level[1] -= sold
        remaining -= sold
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None, levels
    average = gross / shares
    exit_fee = base.engine.fee(shares, average, fee_rate)
    return {
        "shares": shares,
        "average_bid": average,
        "gross_proceeds_usd": gross,
        "exit_fee_usd": exit_fee,
        "net_proceeds_usd": gross - exit_fee,
    }, [level for level in trial if level[1] > 1e-9]


def update_pre_reprice(
    policy: dict[str, Any], quote: Mapping[str, Any] | None, contract: Mapping[str, Any], opportunity_id: str,
) -> dict[str, Any] | None:
    ensure_ledgers(policy, contract)
    proof = policy.get("pre_reprice_proof")
    shares, total, entered = base.engine.entry_fill_view(policy)
    captured = base.parse_time((quote or {}).get("captured_at_utc"))
    if not isinstance(proof, dict) or proof.get("status") == "PROVEN" or None in (shares, total, entered, captured):
        return None
    if captured <= entered:
        return None
    fill = base.engine.full_bid_fill(quote, shares, float(contract["entry"]["fee_rate"]))
    if fill is None:
        return None
    pnl = float(fill["net_proceeds_usd"]) - total
    observed_return = pnl / total
    proof["latest_causal_executable_observation"] = {
        "captured_at_utc": captured.isoformat(),
        "observed_return_after_all_costs": observed_return,
        "book_hash": quote.get("book_hash"),
    }
    threshold = float(contract["pre_reprice_proof"]["minimum_executable_return_after_all_costs"])
    if observed_return + 1e-9 < threshold:
        return None
    proof.update({
        "status": "PROVEN",
        "entry_at_utc": entered.isoformat(),
        "reprice_at_utc": captured.isoformat(),
        "elapsed_seconds": (captured - entered).total_seconds(),
        "entry_total_cost_usd": total,
        "executable_exit": fill,
        "observed_return_after_all_costs": observed_return,
        "entry_book_hash": policy.get("book_hash") or policy.get("fill_book_hash"),
        "reprice_book_hash": quote.get("book_hash"),
    })
    return {"event": "causal_pre_reprice_window_proven", "economic_opportunity_id": opportunity_id, "return_after_all_costs": observed_return}


def update_split(
    policy: dict[str, Any], quote: Mapping[str, Any] | None, contract: Mapping[str, Any],
    *, target_reached: bool, opportunity_id: str,
) -> list[dict[str, Any]]:
    ensure_ledgers(policy, contract)
    ledger = policy.get("split_position")
    shares, total, entered = base.engine.entry_fill_view(policy)
    captured = base.parse_time((quote or {}).get("captured_at_utc"))
    if not isinstance(ledger, dict) or None in (shares, total, entered, captured) or captured <= entered:
        return []
    if target_reached and ledger.get("status") == "WAITING_TARGET_REACHED":
        ledger["status"] = "ACTIVE"
        for tranche in ledger["tranches"]:
            tranche["status"] = "ACTIVE"
    levels = bid_levels(quote or {})
    events = []
    for tranche in ledger["tranches"]:
        if tranche.get("status") != "ACTIVE":
            continue
        fraction = float(tranche["fraction"])
        fill, remaining_levels = consume_fill(levels, shares * fraction, float(contract["entry"]["fee_rate"]))
        if fill is None:
            continue
        allocated_cost = total * fraction
        pnl = fill["net_proceeds_usd"] - allocated_cost
        if pnl + 1e-9 < allocated_cost * float(tranche["target_return"]):
            continue
        levels = remaining_levels
        fill.update({"book_hash": quote.get("book_hash"), "quote_captured_at_utc": captured.isoformat()})
        tranche.update({
            "status": "CLOSED_TP_DEPTH_PROVEN",
            "closed_at_utc": captured.isoformat(),
            "allocated_entry_cost_usd": allocated_cost,
            "realized_pnl_usd": pnl,
            "exit_fill": fill,
        })
        events.append({
            "event": "split_tranche_closed",
            "economic_opportunity_id": opportunity_id,
            "tranche": tranche["name"],
            "pnl_usd": pnl,
        })
    ledger["realized_tp_pnl_usd"] = sum(number(row.get("realized_pnl_usd")) or 0.0 for row in ledger["tranches"])
    open_fraction = sum(float(row["fraction"]) for row in ledger["tranches"] if row.get("status") != "CLOSED_TP_DEPTH_PROVEN")
    residual = ledger["official_residual"]
    if residual.get("status") != "CLOSED_OFFICIAL":
        open_fraction += float(residual["fraction"])
    if open_fraction > 0:
        mark, _unused_levels = consume_fill(
            levels, shares * open_fraction, float(contract["entry"]["fee_rate"]),
        )
        ledger["open_mark"] = None if mark is None else {
            **mark,
            "book_hash": quote.get("book_hash"),
            "quote_captured_at_utc": captured.isoformat(),
            "captured_at_utc": captured.isoformat(),
            "open_fraction": open_fraction,
            "allocated_entry_cost_usd": total * open_fraction,
            "unrealized_pnl_usd": mark["net_proceeds_usd"] - total * open_fraction,
        }
    else:
        ledger["open_mark"] = None
        ledger["status"] = "CLOSED"
    return events


def apply_split_official(policy: dict[str, Any]) -> dict[str, Any] | None:
    ledger = policy.get("split_position")
    hold = (policy.get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}
    shares, total, _ = base.engine.entry_fill_view(policy)
    if not isinstance(ledger, dict) or shares is None or total is None or hold.get("status") != "CLOSED_OFFICIAL":
        return None
    residual = ledger.get("official_residual") or {}
    if residual.get("status") == "CLOSED_OFFICIAL":
        return None
    fraction = float(residual["fraction"])
    pnl = shares * fraction * (1.0 if hold.get("winner") else 0.0) - total * fraction
    residual.update({
        "status": "CLOSED_OFFICIAL",
        "closed_at_utc": hold.get("closed_at_utc"),
        "winner": hold.get("winner"),
        "official_daily_max_c": hold.get("official_daily_max_c"),
        "passport_sha256": hold.get("passport_sha256"),
        "allocated_entry_cost_usd": total * fraction,
        "realized_pnl_usd": pnl,
    })
    ledger["official_residual_pnl_usd"] = pnl
    if all(row.get("status") == "CLOSED_TP_DEPTH_PROVEN" for row in ledger.get("tranches") or []):
        ledger["status"] = "CLOSED"
        ledger["open_mark"] = None
    return {"event": "split_official_residual_closed", "pnl_usd": pnl}


def split_summary(opportunities, execution_name: str) -> dict[str, Any]:
    policies = [row.get("execution_policies", {}).get(execution_name) or {} for row in opportunities]
    filled = [row for row in policies if row.get("status") == "FILLED"]
    ledgers = [row.get("split_position") or {} for row in filled]
    tp_pnl = sum(number(row.get("realized_tp_pnl_usd")) or 0.0 for row in ledgers)
    official_pnl = sum(number(row.get("official_residual_pnl_usd")) or 0.0 for row in ledgers)
    open_marks = [row.get("open_mark") or {} for row in ledgers if row.get("open_mark")]
    return {
        "economic_entries": len(filled),
        "entry_capital_usd": round(sum(number(row.get("entry_total_cost_usd")) or 0.0 for row in filled), 8),
        "realized_paper_tp_pnl_usd": round(tp_pnl, 8),
        "official_residual_pnl_usd": round(official_pnl, 8),
        "open_mark_unrealized_pnl_usd": round(sum(number(row.get("unrealized_pnl_usd")) or 0.0 for row in open_marks), 8),
        "open_mark_count": len(open_marks),
        "closed_tranches": sum(
            tranche.get("status") == "CLOSED_TP_DEPTH_PROVEN"
            for ledger in ledgers for tranche in ledger.get("tranches") or []
        ),
        "aggregation_warning": "realized_paper_tp, official_residual, and open_mark are separate; do not add alternative execution policies",
    }


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    translated = base_contract(contract)
    legacy = to_base_state(state, base.digest(translated))
    report = base.build_report(legacy, translated, reference)
    opportunities = list((state.get("opportunities") or {}).values())
    proven_ids = {
        row.get("economic_opportunity_id") for row in opportunities
        if any(
            ((policy.get("pre_reprice_proof") or {}).get("status") == "PROVEN")
            for policy in (row.get("execution_policies") or {}).values()
        )
    }
    market_official = ((report.get("execution_lines") or {}).get("MARKET_TAKER") or {}).get("HOLD_OFFICIAL") or {}
    closed = int(market_official.get("closed") or 0)
    pnl_without_largest = number(market_official.get("pnl_without_largest_positive_case_usd")) or 0.0
    reasons = []
    if closed < int(contract["reporting"]["minimum_independent_official_closes_for_review"]):
        reasons.append("minimum_independent_official_closes_not_reached")
    if len(proven_ids) < int(contract["reporting"]["minimum_proven_pre_reprice_windows_for_review"]):
        reasons.append("minimum_causal_pre_reprice_windows_not_reached")
    if pnl_without_largest <= 0:
        reasons.append("official_pnl_without_largest_winner_not_positive")
    report.update({
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle5_evidence_v2",
        "entry_mode": state.get("entry_mode"),
        "causal_pre_reprice_proof": {
            "proven_independent_opportunities": len(proven_ids),
            "minimum_required": contract["reporting"]["minimum_proven_pre_reprice_windows_for_review"],
            "counting_rule": "later full-position executable bid depth reaches configured after-all-cost return",
        },
        "split_position_lines": {
            "MARKET_TAKER": split_summary(opportunities, "MARKET_TAKER"),
            "LIMIT_IMPROVE_ONE_TICK": split_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
        },
        "cycle5_review": {"status": "REVIEWABLE_NOT_PROMOTED" if not reasons else "COLLECTING", "reasons": reasons, "profit_proven": False},
        "aggregation_contract": {
            "execution_policies_are_alternatives": True,
            "full_position_comparison_and_split_position_are_alternatives": True,
            "official_settlement_realized_paper_tp_and_open_mark_are_separate": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
        },
        "recent_opportunities": sorted(opportunities, key=lambda row: str(row.get("signal_at_utc") or ""), reverse=True)[:50],
        "safety": dict(SAFETY),
    })
    return report


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime,
):
    current = validate_state(state, contract_sha256)
    translated = base_contract(contract)
    translated_sha = base.digest(translated)
    next_base, _report, events = base.process_cycle(
        architecture, atomic, closeouts, to_base_state(current, translated_sha), translated, translated_sha,
        reference=reference, new_entries_allowed=True,
    )
    next_state = from_base_state(next_base, contract_sha256)
    quotes = base.engine.all_current_quotes(atomic)
    wrapped_events = [{**dict(row), "cycle_id": "cycle5_evidence_v2", "cohort_id": COHORT_ID} for row in events]
    opportunities = {key: dict(value) for key, value in (next_state.get("opportunities") or {}).items()}
    for opportunity in opportunities.values():
        quote = quotes.get(str(opportunity.get("target_token_id") or ""))
        for name, policy in (opportunity.get("execution_policies") or {}).items():
            if not isinstance(policy, dict):
                continue
            event = update_pre_reprice(policy, quote, contract, opportunity["economic_opportunity_id"])
            if event:
                wrapped_events.append({**event, "execution_policy": name, "cycle_id": "cycle5_evidence_v2", "cohort_id": COHORT_ID})
            for event in update_split(
                policy, quote, contract,
                target_reached=bool(opportunity.get("target_reached_at_utc")) and not bool(opportunity.get("target_invalidated_at_utc")),
                opportunity_id=opportunity["economic_opportunity_id"],
            ):
                wrapped_events.append({**event, "execution_policy": name, "cycle_id": "cycle5_evidence_v2", "cohort_id": COHORT_ID})
            official_event = apply_split_official(policy)
            if official_event:
                wrapped_events.append({**official_event, "economic_opportunity_id": opportunity["economic_opportunity_id"], "execution_policy": name, "cycle_id": "cycle5_evidence_v2", "cohort_id": COHORT_ID})
    next_state = seal({**unsigned(next_state), "opportunities": opportunities, "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, build_report(next_state, contract, reference), wrapped_events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_exact_next_degree_cycle5_evidence_v2.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_exact_next_degree_cycle5_evidence_v2")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture, atomic = base.read_json(args.architecture), base.read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite Cycle 5 evidence v2 state")
        state = initialize_state(architecture, atomic, contract, contract_sha256, reference=now)
        base.atomic_json(state_path, state)
        base.atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(base.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, base.read_json(args.official_closeouts), base.read_json(state_path),
        contract, contract_sha256, reference=now,
    )
    base.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    base.atomic_json(state_path, state)
    base.atomic_json(args.output_dir / "latest.json", report)
    print(base.canonical({"journal_events": len(events), "economic_opportunities": report["economic_opportunities"], "cycle5_review": report["cycle5_review"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
