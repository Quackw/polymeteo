#!/usr/bin/env python3
"""Forward-only immediate causal TP comparison for Cycle 6 entries.

The observer never changes Cycle 6 selection or state.  Initialization seals a
new activation boundary and excludes every Cycle 6 opportunity that already
exists.  Only a later filled Cycle 6 entry may enter this comparison.  TP25,
TP50 and TP90 are alternative full-position paper exits, each requiring a
later causal book and enough visible bid depth for the complete frozen entry.
Official HOLD and target-gated TP remain owned by Cycle 6 and are not added to
this report.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import math
from pathlib import Path
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_confirmed_transition_cycle6_v1 as cycle6


CONTRACT_SCHEMA = "weather_confirmed_transition_cycle6_immediate_tp_contract_v1"
STATE_SCHEMA = "weather_confirmed_transition_cycle6_immediate_tp_state_v1"
REPORT_SCHEMA = "weather_confirmed_transition_cycle6_immediate_tp_report_v1"
COHORT_ID = "weather_confirmed_transition_cycle6_immediate_tp_v1"
SOURCE_COHORT_ID = cycle6.COHORT_ID
SAFETY = dict(cycle6.SAFETY)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = cycle6.v2.base.read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("Cycle 6 immediate TP contract schema mismatch")
    if contract.get("cohort_id") != COHORT_ID or contract.get("source_cohort_id") != SOURCE_COHORT_ID:
        raise ValueError("Cycle 6 immediate TP identity mismatch")
    if contract.get("safety") != SAFETY:
        raise ValueError("Cycle 6 immediate TP safety mismatch")
    exits = contract.get("exit") or {}
    if exits.get("requires_later_causal_book") is not True or exits.get("requires_full_position_bid_depth") is not True:
        raise ValueError("Cycle 6 immediate TP causal execution mismatch")
    if exits.get("requires_settlement_authorized_target_reached") is not False:
        raise ValueError("Cycle 6 immediate TP must not use the target-reached gate")
    targets = [number(value) for value in exits.get("take_profit_returns") or []]
    if targets != [0.25, 0.5, 0.9]:
        raise ValueError("Cycle 6 immediate TP targets mismatch")
    reporting = contract.get("reporting") or {}
    if reporting.get("source_cycle6_hold_and_target_gated_tp_are_alternatives") is not True:
        raise ValueError("Cycle 6 immediate TP aggregation boundary missing")
    if reporting.get("model_promotion_allowed") is not False:
        raise ValueError("Cycle 6 immediate TP cannot promote automatically")
    return contract, cycle6.v2.base.digest(contract)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": cycle6.v2.base.digest(value)}


def validate_source_state(state: Mapping[str, Any]) -> None:
    if state.get("schema_version") != cycle6.STATE_SCHEMA or state.get("cohort_id") != SOURCE_COHORT_ID:
        raise ValueError("Cycle 6 source state identity mismatch")
    if state.get("state_integrity_sha256") != cycle6.v2.base.digest(cycle6.unsigned(state)):
        raise ValueError("Cycle 6 source state integrity mismatch")
    if state.get("safety") != SAFETY or not isinstance(state.get("opportunities"), Mapping):
        raise ValueError("Cycle 6 source state contract mismatch")


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("Cycle 6 immediate TP state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("Cycle 6 immediate TP frozen contract changed")
    if state.get("state_integrity_sha256") != cycle6.v2.base.digest(unsigned(state)):
        raise ValueError("Cycle 6 immediate TP state integrity mismatch")
    if cycle6.v2.base.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("Cycle 6 immediate TP activation boundary invalid")
    if not isinstance(state.get("tracked_opportunities"), Mapping) or state.get("safety") != SAFETY:
        raise ValueError("Cycle 6 immediate TP state contract mismatch")
    return dict(state)


def initialize_state(
    source_state: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    validate_source_state(source_state)
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle6",
        "source_cohort_id": SOURCE_COHORT_ID,
        "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_source_opportunity_ids": sorted(str(key) for key in source_state["opportunities"]),
        "last_source_updated_at_utc": source_state.get("updated_at_utc"),
        "last_processed_capture_generation_id": source_state.get("last_processed_capture_generation_id"),
        "tracked_opportunities": {},
        "entry_mode": "CYCLE6_IMMEDIATE_TP_FORWARD_ONLY",
        "safety": dict(SAFETY),
        "updated_at_utc": reference.isoformat(),
    })


def _new_tracking_row(
    opportunity: Mapping[str, Any], policy_name: str, policy: Mapping[str, Any], contract: Mapping[str, Any],
) -> dict[str, Any] | None:
    if policy.get("status") != "FILLED":
        return None
    shares, total, entered = cycle6.v2.base.engine.entry_fill_view(policy)
    if None in (shares, total, entered):
        return None
    return {
        "economic_opportunity_id": opportunity.get("economic_opportunity_id"),
        "station": opportunity.get("station"),
        "local_date": opportunity.get("local_date"),
        "event_slug": opportunity.get("event_slug"),
        "target_bucket_label": opportunity.get("target_bucket_label"),
        "target_token_id": opportunity.get("target_token_id"),
        "source_signal_at_utc": opportunity.get("signal_at_utc"),
        "execution_policy": policy_name,
        "entry_at_utc": entered.isoformat(),
        "entry_book_hash": policy.get("book_hash") or policy.get("fill_book_hash"),
        "entry_total_cost_usd": total,
        "entry_shares": shares,
        "lanes": {
            f"TP{int(float(target) * 100)}": {
                "target_return": float(target),
                "status": "ACTIVE",
            }
            for target in contract["exit"]["take_profit_returns"]
        },
        "latest_executable_mark": None,
        "source_official_hold_status": ((policy.get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}).get("status"),
    }


def _update_tracking_row(
    row: dict[str, Any], quote: Mapping[str, Any] | None, source_policy: Mapping[str, Any],
    contract: Mapping[str, Any],
) -> list[dict[str, Any]]:
    row["source_official_hold_status"] = ((source_policy.get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}).get("status")
    entered = cycle6.v2.base.parse_time(row.get("entry_at_utc"))
    captured = cycle6.v2.base.parse_time((quote or {}).get("captured_at_utc"))
    shares = number(row.get("entry_shares"))
    total = number(row.get("entry_total_cost_usd"))
    if None in (entered, captured, shares, total) or captured <= entered:
        return []
    fill = cycle6.v2.base.engine.full_bid_fill(
        quote, shares, float(contract["exit"]["fee_rate"]),
    )
    if fill is None:
        return []
    pnl = float(fill["net_proceeds_usd"]) - total
    observed_return = pnl / total
    row["latest_executable_mark"] = {
        **fill,
        "book_hash": quote.get("book_hash"),
        "quote_captured_at_utc": captured.isoformat(),
        "pnl_after_all_costs_usd": pnl,
        "return_after_all_costs": observed_return,
    }
    events = []
    for lane_name, lane in row["lanes"].items():
        if lane.get("status") != "ACTIVE" or observed_return + 1e-9 < float(lane["target_return"]):
            continue
        lane.update({
            "status": "CLOSED_IMMEDIATE_TP_DEPTH_PROVEN",
            "closed_at_utc": captured.isoformat(),
            "realized_pnl_usd": pnl,
            "return_after_all_costs": observed_return,
            "exit_fill": deepcopy(row["latest_executable_mark"]),
        })
        events.append({
            "event": "cycle6_immediate_tp_closed",
            "economic_opportunity_id": row["economic_opportunity_id"],
            "execution_policy": row["execution_policy"],
            "lane": lane_name,
            "realized_pnl_usd": pnl,
            "return_after_all_costs": observed_return,
        })
    return events


def _lane_summary(rows: list[Mapping[str, Any]], lane_name: str) -> dict[str, Any]:
    lane_rows = [row["lanes"][lane_name] for row in rows]
    closed = [row for row in lane_rows if row.get("status") == "CLOSED_IMMEDIATE_TP_DEPTH_PROVEN"]
    pnls = [float(row.get("realized_pnl_usd") or 0.0) for row in closed]
    largest = max(pnls, default=0.0)
    return {
        "entries": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "realized_paper_tp_pnl_usd": round(sum(pnls), 8),
        "largest_positive_case_usd": round(max(0.0, largest), 8),
        "pnl_without_largest_positive_case_usd": round(sum(pnls) - max(0.0, largest), 8),
    }


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    tracked = list((state.get("tracked_opportunities") or {}).values())
    by_policy: dict[str, list[Mapping[str, Any]]] = {}
    for row in tracked:
        by_policy.setdefault(str(row.get("execution_policy")), []).append(row)
    policies = {
        name: {
            "entry_capital_usd": round(sum(float(row["entry_total_cost_usd"]) for row in rows), 8),
            "latest_mark_count": sum(row.get("latest_executable_mark") is not None for row in rows),
            "latest_open_mark_unrealized_pnl_usd": round(sum(
                float((row.get("latest_executable_mark") or {}).get("pnl_after_all_costs_usd") or 0.0)
                for row in rows
            ), 8),
            "lanes": {lane: _lane_summary(rows, lane) for lane in ("TP25", "TP50", "TP90")},
        }
        for name, rows in sorted(by_policy.items())
    }
    market = by_policy.get("MARKET_TAKER", [])
    market_tp25 = _lane_summary(market, "TP25")
    reasons = []
    reporting = contract["reporting"]
    if len(market) < int(reporting["minimum_forward_entries_for_review"]):
        reasons.append("minimum_forward_entries_not_reached")
    if market_tp25["closed"] < int(reporting["minimum_realized_immediate_tp_exits_for_review"]):
        reasons.append("minimum_realized_immediate_tp_exits_not_reached")
    if market_tp25["pnl_without_largest_positive_case_usd"] <= 0:
        reasons.append("tp25_pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": COHORT_ID,
        "cycle_id": "cycle6",
        "source_cohort_id": SOURCE_COHORT_ID,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "entry_mode": state.get("entry_mode"),
        "economic_opportunities": len({row.get("economic_opportunity_id") for row in tracked}),
        "execution_policies": policies,
        "review": {"status": "REVIEWABLE_NOT_PROMOTED" if not reasons else "COLLECTING", "reasons": reasons, "profit_proven": False},
        "aggregation_contract": {
            "tp25_tp50_tp90_are_alternative_full_position_exits": True,
            "market_and_limit_are_alternative_execution_policies": True,
            "source_cycle6_hold_and_target_gated_tp_are_alternatives": True,
            "official_settlement_is_not_owned_or_added": True,
            "old_cycle6_opportunities_are_excluded": True,
        },
        "recent_tracked_opportunities": sorted(tracked, key=lambda row: str(row.get("entry_at_utc") or ""), reverse=True)[:50],
        "safety": dict(SAFETY),
    }


def process_cycle(
    source_state: Mapping[str, Any], atomic: Mapping[str, Any], state: Mapping[str, Any],
    contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    validate_source_state(source_state)
    current = validate_state(state, contract_sha256)
    boundary = cycle6.v2.base.parse_time(current["activation_boundary_utc"])
    baseline = set(current.get("baseline_source_opportunity_ids") or [])
    tracked = {str(key): deepcopy(value) for key, value in current["tracked_opportunities"].items()}
    quotes = cycle6.v2.base.engine.all_current_quotes(atomic)
    events: list[dict[str, Any]] = []
    for opportunity_id, opportunity in (source_state.get("opportunities") or {}).items():
        signal_at = cycle6.v2.base.parse_time(opportunity.get("signal_at_utc"))
        if str(opportunity_id) in baseline or signal_at is None or signal_at <= boundary:
            continue
        for policy_name, policy in (opportunity.get("execution_policies") or {}).items():
            tracking_id = f"{opportunity_id}|{policy_name}"
            if tracking_id not in tracked:
                row = _new_tracking_row(opportunity, str(policy_name), policy, contract)
                if row is None:
                    continue
                tracked[tracking_id] = row
                events.append({
                    "event": "cycle6_immediate_tp_entry_mirrored",
                    "economic_opportunity_id": opportunity.get("economic_opportunity_id"),
                    "execution_policy": policy_name,
                    "entry_at_utc": row["entry_at_utc"],
                })
            quote = quotes.get(str(opportunity.get("target_token_id") or ""))
            events.extend(_update_tracking_row(tracked[tracking_id], quote, policy, contract))
    next_state = seal({
        **unsigned(current),
        "tracked_opportunities": tracked,
        "last_source_updated_at_utc": source_state.get("updated_at_utc"),
        "last_processed_capture_generation_id": source_state.get("last_processed_capture_generation_id"),
        "updated_at_utc": reference.isoformat(),
        "entry_mode": "CYCLE6_IMMEDIATE_TP_FORWARD_ONLY",
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference=reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_confirmed_transition_cycle6_immediate_tp_v1.json")
    parser.add_argument("--cycle6-state", type=Path, default=ROOT / "outputs/weather_confirmed_transition_cycle6_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_confirmed_transition_cycle6_immediate_tp_v1")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    source_state = cycle6.v2.base.read_json(args.cycle6_state)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite Cycle 6 immediate TP state")
        state = initialize_state(source_state, contract_sha256, reference=now)
        cycle6.v2.base.atomic_json(state_path, state)
        cycle6.v2.base.atomic_json(args.output_dir / "latest.json", build_report(state, contract, reference=now))
        print(cycle6.v2.base.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        source_state, cycle6.v2.base.read_json(args.atomic), cycle6.v2.base.read_json(state_path),
        contract, contract_sha256, reference=now,
    )
    cycle6.v2.base.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    cycle6.v2.base.atomic_json(state_path, state)
    cycle6.v2.base.atomic_json(args.output_dir / "latest.json", report)
    print(cycle6.v2.base.canonical({"journal_events": len(events), "economic_opportunities": report["economic_opportunities"], "review": report["review"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
