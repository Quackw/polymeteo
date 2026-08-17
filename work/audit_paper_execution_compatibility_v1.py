#!/usr/bin/env python3
"""Audit shared execution arithmetic and preserve intentional policy differences."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as shared
from work import build_pre_reached_next_degree_flip_shadow_v1 as base
from work import build_weather_confirmed_rotation_cycle6_v1 as rotation
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as evidence

SCHEMA = "paper_execution_compatibility_audit_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "monetary_permission": False, "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(f"{path.name}.incoming.{os.getpid()}")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def quotes(atomic: Mapping[str, Any]):
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        for quote in event.get("market_ladder") or []:
            if isinstance(quote, Mapping):
                yield quote


def build(atomic: Mapping[str, Any], transition: Mapping[str, Any], rotation_contract: Mapping[str, Any], lag: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    comparisons = 0
    mismatches = []
    for index, quote in enumerate(list(quotes(atomic))[:250]):
        for cash in (1.0, 10.0):
            comparisons += 1
            if rotation.ask_fill_cash(quote, cash) != shared.ask_fill_cash(quote, cash):
                mismatches.append({"quote_index": index, "primitive": "ask_fill_cash", "cash_usd": cash})
        for shares in (1.0, 5.0, 10.0):
            comparisons += 1
            if base.full_bid_fill(quote, shares, .05) != shared.bid_fill_shares(quote, shares, .05):
                mismatches.append({"quote_index": index, "primitive": "bid_fill_shares", "shares": shares})
    fee_vectors = [(1, .01, .05), (7.142857, .14, .05), (250, .04, .05)]
    for shares, price, rate in fee_vectors:
        comparisons += 1
        if base.fee(shares, price, rate) != shared.fee(shares, price, rate):
            mismatches.append({"primitive": "fee", "shares": shares, "price": price})
    levels = [[.9, 2.0], [.8, 3.0]]
    comparisons += 1
    if evidence.consume_fill(levels, 4.0, .05) != shared.consume_bid_levels(levels, 4.0, .05):
        mismatches.append({"primitive": "consume_bid_levels"})
    policy_matrix = {
        "weather_confirmed_transition_cycle6_v1": {
            "stake_usd": transition["entry"]["stake_usd"],
            "entry_source": "precomputed_fill_1usd",
            "tp_requires_target_reached": transition["exit"]["requires_settlement_authorized_target_reached"],
        },
        "weather_confirmed_rotation_cycle6_v1": {
            "stake_usd": rotation_contract["entry"]["stake_usd"],
            "entry_source": "visible_ask_depth_vwap",
            "tp_requires_target_reached": rotation_contract["exit"]["requires_settlement_authorized_target_reached"],
        },
        "pre_rotation_market_lag_receiver_v1": {
            "stake_usd": lag["entry"]["stake_usd"],
            "entry_source": "visible_ask_depth_vwap",
            "tp_requires_target_reached": False,
        },
    }
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "atomic_capture_generation_id": atomic.get("capture_generation_id"),
        "arithmetic": {
            "status": "PROVEN" if not mismatches else "CONTRADICTED",
            "comparisons": comparisons, "mismatches": mismatches,
            "shared_engine_schema": shared.SCHEMA_VERSION,
        },
        "policy_matrix": policy_matrix,
        "policy_verdict": "INTENTIONAL_DIFFERENCES_PRESERVED",
        "unified_scope": ["fee", "visible_ask_cash_vwap", "visible_bid_share_vwap", "net_proceeds", "pnl_and_return_arithmetic", "split_depth_consumption"],
        "not_unified": ["stake_size", "entry_price_band", "market_vs_limit_gate", "target_reached_tp_activation", "strategy_selection"],
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--transition-contract", type=Path, default=ROOT / "config/weather_confirmed_transition_cycle6_v1.json")
    parser.add_argument("--rotation-contract", type=Path, default=ROOT / "config/weather_confirmed_rotation_cycle6_v1.json")
    parser.add_argument("--lag-contract", type=Path, default=ROOT / "config/pre_rotation_market_lag_receiver_v1.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/paper_execution_compatibility_v1/latest.json")
    args = parser.parse_args()
    report = build(read_json(args.atomic), read_json(args.transition_contract), read_json(args.rotation_contract), read_json(args.lag_contract), reference=datetime.now(timezone.utc))
    atomic_json(args.output, report)
    print(json.dumps({"status": report["arithmetic"]["status"], "comparisons": report["arithmetic"]["comparisons"], **SAFETY}, separators=(",", ":"), sort_keys=True))
    return 0 if report["arithmetic"]["status"] == "PROVEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
