#!/usr/bin/env python3
"""Build the forward-only Polymeteo stabilization evidence scoreboard."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.polymeteo_stabilization_freeze_v1 import parse_time, read_contract, validate_freeze
from work.run_transition_shadow_observer_v1 import atomic_json, read_json


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows


def card_clock(card: Mapping[str, Any]) -> datetime | None:
    stages = card.get("stages") if isinstance(card.get("stages"), Mapping) else {}
    exact = stages.get("exact_next") if isinstance(stages.get("exact_next"), Mapping) else {}
    evidence = exact.get("evidence") if isinstance(exact.get("evidence"), Mapping) else {}
    return parse_time(evidence.get("decision_at_utc"))


def strict_entry(position: Mapping[str, Any], boundary: datetime) -> bool:
    entry_at = parse_time(position.get("book_captured_at_utc"))
    return bool(
        entry_at is not None and entry_at >= boundary
        and position.get("entry_safe_minimum_contract") == "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE"
        and position.get("entry_ask_levels_used")
        and float(position.get("gross_book_cost_usd") or 0.0) >= 1.0 - 1e-9
        and position.get("token_id") and position.get("book_hash")
    )


def build(*, root: Path, contract_path: Path, card_journal: Path,
          bridge_state_path: Path, bridge_report_path: Path,
          canary_report_path: Path, generated_at_utc: str | None = None) -> dict[str, Any]:
    contract = read_contract(contract_path)
    freeze = validate_freeze(root, contract)
    boundary = parse_time(contract.get("activated_at_utc"))
    if boundary is None:
        raise ValueError("STABILIZATION_FREEZE_BOUNDARY_INVALID")
    targets = contract["evidence_targets"]

    cards = []
    for card in read_jsonl(card_journal):
        clock = card_clock(card)
        if clock is not None and clock >= boundary:
            cards.append(card)
    station_day_keys = sorted({
        f"{str(card.get('station') or '').upper()}|{card.get('market_date')}"
        for card in cards if card.get("station") and card.get("market_date")
    })
    decision_ready_keys = sorted({
        f"{str(card.get('station') or '').upper()}|{card.get('market_date')}"
        for card in cards
        if card.get("station") and card.get("market_date")
        and card.get("delivery_status") == "READY_FOR_TRANSITION_DECISION"
    })

    bridge_state = read_json(bridge_state_path) if bridge_state_path.exists() else {}
    positions = bridge_state.get("positions") if isinstance(bridge_state.get("positions"), Mapping) else {}
    strict_entries = [
        dict(position) for position in positions.values()
        if isinstance(position, Mapping) and strict_entry(position, boundary)
    ]
    bridge_report = read_json(bridge_report_path) if bridge_report_path.exists() else {}
    proof = bridge_report.get("proof_accounting") if isinstance(bridge_report.get("proof_accounting"), Mapping) else {}
    classification = proof.get("evidence_classification") if isinstance(proof.get("evidence_classification"), Mapping) else {}
    evidence_rows = classification.get("positions") if isinstance(classification.get("positions"), list) else []
    strict_completed = [
        dict(row) for row in evidence_rows
        if isinstance(row, Mapping)
        and row.get("evidence_tier") == "STRICT_POST_BOUNDARY"
        and (parse_time(row.get("entry_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)) >= boundary
    ]
    canary = read_json(canary_report_path) if canary_report_path.exists() else {}
    delivery_gaps = int(canary.get("delivery_gaps") or 0)

    minimum_trades = int(targets["minimum_strict_completed_trades"])
    preferred_trades = int(targets["preferred_strict_completed_trades"])
    minimum_days = int(targets["minimum_independent_station_days"])
    conclusion_allowed = bool(
        freeze["status"] == "PROVEN" and delivery_gaps == 0
        and len(strict_completed) >= minimum_trades
        and len(station_day_keys) >= minimum_days
    )
    now = generated_at_utc or datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": "polymeteo_stabilization_status_v1",
        "generated_at_utc": now,
        "status": "PROVEN" if conclusion_allowed else "BROKEN" if freeze["status"] == "BROKEN" or delivery_gaps else "NEEDS_EVIDENCE",
        "contract_id": contract.get("contract_id"),
        "activation_boundary_utc": contract.get("activated_at_utc"),
        "freeze_integrity": freeze,
        "progress": {
            "strict_entries": len(strict_entries),
            "strict_completed_trades": len(strict_completed),
            "minimum_strict_completed_trades": minimum_trades,
            "preferred_strict_completed_trades": preferred_trades,
            "independent_station_days": len(station_day_keys),
            "minimum_independent_station_days": minimum_days,
            "decision_ready_station_days": len(decision_ready_keys),
            "delivery_gaps": delivery_gaps,
            "station_day_keys": station_day_keys,
            "strict_position_ids": sorted(str(row.get("position_id") or "") for row in strict_completed),
        },
        "conclusion_allowed": conclusion_allowed,
        "configuration_action": "FREEZE_AND_COLLECT" if not conclusion_allowed else "EVIDENCE_THRESHOLD_REACHED_REVIEW_ONLY",
        "historical_cases_counted": False,
        "paper_state_mutations": 0,
        "live_order_mutations": 0,
    }


def markdown(report: Mapping[str, Any]) -> str:
    progress = report["progress"]
    return "\n".join([
        "# Polymeteo stabilization status V1", "",
        f"- Status: `{report['status']}`",
        f"- Boundary: `{report['activation_boundary_utc']}`",
        f"- Freeze integrity: `{report['freeze_integrity']['status']}`",
        f"- Strict completed trades: `{progress['strict_completed_trades']} / {progress['minimum_strict_completed_trades']}` (preferred `{progress['preferred_strict_completed_trades']}`)",
        f"- Independent station-days: `{progress['independent_station_days']} / {progress['minimum_independent_station_days']}`",
        f"- Decision-ready station-days: `{progress['decision_ready_station_days']}`",
        f"- Delivery gaps: `{progress['delivery_gaps']}`",
        f"- Conclusion allowed: `{str(report['conclusion_allowed']).lower()}`",
        "- Live/order mutations: `0`", "",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--bridge-state", type=Path, required=True)
    parser.add_argument("--bridge-report", type=Path, required=True)
    parser.add_argument("--canary-report", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    args = parser.parse_args()
    report = build(
        root=args.root, contract_path=args.contract, card_journal=args.card_journal,
        bridge_state_path=args.bridge_state, bridge_report_path=args.bridge_report,
        canary_report_path=args.canary_report,
    )
    atomic_json(args.output_json, report)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 1 if report["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
