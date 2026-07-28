#!/usr/bin/env python3
"""Deterministic replay of the six required degree-transition control cases."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from evidence.project_temperature_truth import (  # noqa: E402
    build_temperature_truth_contract_from_parts,
)

try:
    from core.degree_transition_shadow_contract import (
        Candidate,
        Position,
        Quote,
        evaluate_replacement,
        evaluate_transition_pair,
        classify_buy_quote_update,
        effective_peak_state,
        select_candidate,
    )
except ModuleNotFoundError:
    from degree_transition_shadow_contract import (  # type: ignore[no-redef]
        Candidate,
        Position,
        Quote,
        evaluate_replacement,
        evaluate_transition_pair,
        classify_buy_quote_update,
        effective_peak_state,
        select_candidate,
    )


def quote(bid=0.20, ask=0.22, bid_depth=10.0, ask_depth=10.0):
    return Quote(bid, ask, bid_depth, ask_depth, 10.0)


def item(city, bucket, *, unit="C", side="YES", observed=None, confirmed=False,
         probability=0.6, score=0.6, bid=0.20, ask=0.22, low=None, high=None):
    return Candidate(
        city, "control-replay", bucket, unit, side, quote(bid, ask),
        probability, observed, confirmed,
        bucket - 0.5 if low is None else low,
        bucket + 0.5 if high is None else high,
        score=score,
    )


def replay() -> dict:
    cases = {}
    decision = select_candidate([
        item("Chengdu", 39, observed=39, confirmed=True),
        item("Chengdu", 40, observed=39, probability=0.95, score=0.95),
    ])
    cases["Chengdu"] = {"pass": decision.candidate.bucket == 39, "selected": 39}

    decision = select_candidate([
        item("Taipei", 34, observed=34, confirmed=True),
        item("Taipei", 34, side="NO", observed=34, confirmed=True, ask=0.30),
    ])
    cases["Taipei"] = {"pass": decision.candidate.side == "YES", "selected": "YES 34C"}

    decision = select_candidate([
        item("Kuala Lumpur", 34, observed=33, probability=0.22, ask=0.087, bid=0.08),
    ])
    cases["Kuala Lumpur"] = {
        "pass": decision.accepted and decision.candidate.quote.ask == 0.087,
        "selected": "YES 34C @ 8.7c",
    }

    active = Position(item("Helsinki", 18, observed=18, score=0.85, bid=0.12, ask=0.15), 1, 0.15)
    replacement = evaluate_replacement(
        active, item("Helsinki", 19, observed=19, confirmed=True, score=0.80)
    )
    cases["Helsinki"] = {
        "pass": replacement.accepted and replacement.reason == "new_physical_winner",
        "selected": "replace with confirmed YES 19C",
    }

    active = Position(item("Istanbul", 35, observed=34, bid=0.05, ask=0.20), 1, 0.20)
    replacement = evaluate_replacement(
        active,
        item("Istanbul", 36, observed=34, probability=0.30, score=0.90, ask=0.20),
        fee_rate=0.01,
    )
    cases["Istanbul"] = {
        "pass": not replacement.accepted and replacement.reason == "edge_does_not_cover_switch_cost",
        "selected": "reject uneconomic replacement",
    }

    denver = [
        item(
            "Denver", 88, unit="F", observed=88,
            probability=0.08, score=0.08, bid=0.245, ask=0.299,
            low=87.5, high=89.5,
        ),
        item(
            "Denver", 90, unit="F", observed=88,
            probability=0.22, score=0.22, low=89.5, high=91.5,
        ),
        item(
            "Denver", 92, unit="F", observed=88,
            probability=0.62, score=0.62, low=91.5, high=93.5,
        ),
    ]
    decision = select_candidate(denver)
    denver_source_lag = build_temperature_truth_contract_from_parts(
        resolution_mode="wu_daily_history_finalized",
        proxy_max_c=(92.0 - 32.0) * 5.0 / 9.0,
        settlement_source_max_c=(89.0 - 32.0) * 5.0 / 9.0,
        settlement_source_source="wu_daily_history_summary",
        settlement_source_status="current_day_summary_open",
        settlement_source_finalized=False,
    )
    cases["Denver"] = {
        "pass": (
            decision.candidate.bucket == 92
            and all(row.unit == "F" for row in denver)
            and denver_source_lag["source_alignment_observation"]
            == "settlement_source_trailing_live_station"
            and denver_source_lag["source_lag_decision_influence"] is False
        ),
        "selected": (
            "winner lane YES 92-93F; YES 88-89F only as separately "
            "measured source-lag short lane"
        ),
    }

    moscow_pair = evaluate_transition_pair(
        item(
            "Moscow", 21, side="NO", observed=21, probability=0.30,
            ask=0.23, low=20.5, high=21.5,
        ),
        item(
            "Moscow", 22, observed=21, probability=0.55,
            ask=0.23, low=21.5, high=22.5,
        ),
        fee_rate=0.01,
    )
    cases["Moscow"] = {
        "pass": (
            moscow_pair.accepted
            and moscow_pair.pair.pair_cost == 0.46
            and moscow_pair.pair.next_bucket_pnl_usd > 3.0
        ),
        "selected": "one position: NO 21C + YES 22C",
    }

    buenos_pair = evaluate_transition_pair(
        item(
            "Buenos Aires", 15, side="NO", observed=15,
            probability=0.45, ask=0.75, low=14.5, high=15.5,
        ),
        item(
            "Buenos Aires", 16, observed=15,
            probability=0.50, ask=0.60, low=15.5, high=16.5,
        ),
    )
    cases["Buenos Aires"] = {
        "pass": (
            not buenos_pair.accepted
            and buenos_pair.reason == "pair_cost_too_high"
        ),
        "selected": "reject costly pair; review standalone YES 16C",
    }

    buenos_active = Position(
        item(
            "Buenos Aires", 17, observed=17, score=0.45,
            bid=0.07773, ask=0.09, low=16.5, high=17.5,
        ),
        1,
        0.05714,
    )
    buenos_18 = item(
        "Buenos Aires", 18, observed=18, probability=0.421,
        score=0.82, bid=0.25, ask=0.18095, low=17.5, high=18.5,
    )
    buenos_18 = Candidate(
        **{**buenos_18.__dict__, "max_confirmation": "repeated"}
    )
    buenos_replacement = evaluate_replacement(
        buenos_active,
        buenos_18,
    )
    cases["Buenos Aires 17->18"] = {
        "pass": (
            buenos_replacement.accepted
            and buenos_replacement.reason == "new_observed_max_bucket"
            and buenos_replacement.exit_value_usd > 1.0
        ),
        "selected": (
            "sell executable YES 17 bid and replace with repeated YES 18 ask; "
            "keep hold lane independent"
        ),
    }

    improved = classify_buy_quote_update(
        0.355, quote(bid=0.20, ask=0.25), budget_usd=1.0
    )
    reopened = effective_peak_state(
        "past_peak",
        remaining_gain=0.7,
        cloud_cover="CLR",
        current_temperature=15.0,
        observed_max=15.0,
    )
    cases["Moscow ask/past_peak"] = {
        "pass": (
            improved.accepted
            and improved.reason == "ask_improved"
            and reopened == "past_peak_reopened"
        ),
        "selected": "re-evaluate lower ask; reopen supported late heating",
    }

    austin = item(
        "Austin", 102, unit="F", observed=103, confirmed=True,
        low=101.5, high=103.5,
    )
    cases["Austin 102-103F"] = {
        "pass": austin.bucket_contains(103) and austin.physical_winner,
        "selected": "YES 102-103F; never flatten range to exact 102F",
    }
    return {
        "schema_version": "degree_transition_control_replay_v1",
        "replay_only": True,
        "prospective_sample": False,
        "safety": {
            "paper_only": True, "telegram_sent": False, "orders_sent": False,
            "live_flags_changed": False, "risk_limits_changed": False,
        },
        "passed": sum(bool(row["pass"]) for row in cases.values()),
        "total": len(cases),
        "cases": cases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = replay()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
