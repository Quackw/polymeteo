#!/usr/bin/env python3
"""Consume natural Canary 1 cards through the versioned paper bridge contract.

The repository contract is disabled.  This runner has no order, exchange,
Telegram, or production-risk integration; it persists only paper bridge state,
receipts, and a compact report.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_natural_paper_bridge_v1 import (
    build_proof_accounting, new_state, process_card, process_lifecycle_event,
)
from core.polymeteo_stabilization_freeze_v1 import assert_freeze
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


REPORT_SCHEMA = "transition_natural_paper_bridge_runner_report_v1"


def read_cards(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("canary_card_id"):
                rows.append(row)
    return rows


def read_lifecycle_evaluations(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                evaluation = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(evaluation, dict):
                rows.append(evaluation)
    return rows


def run(
    *, card_journal: Path, contract_path: Path, state_path: Path,
    receipt_journal: Path, report_path: Path, recorded_at_utc: str | None = None,
    lifecycle_journal: Path | None = None,
    proof_exclusions_path: Path | None = None,
    evidence_classification_path: Path | None = None,
    stabilization_contract_path: Path | None = None,
) -> dict[str, Any]:
    if stabilization_contract_path is not None:
        assert_freeze(ROOT, stabilization_contract_path)
    contract = read_json(contract_path)
    cards = read_cards(card_journal)
    if state_path.exists():
        state = read_json(state_path)
    else:
        if contract.get("status") != "PREPARED_DISABLED":
            raise ValueError("ACTIVE_BRIDGE_STATE_MISSING_BASELINE")
        state = new_state(baseline_card_ids=[
            str(card.get("canary_card_id") or "") for card in cards
        ])
    initial_position_ids = set((state.get("positions") or {}).keys())
    known = set(state.get("baseline_card_ids") or []) | set(state.get("processed_card_ids") or [])
    receipts = []
    for card in cards:
        if str(card.get("canary_card_id") or "") in known:
            continue
        state, receipt = process_card(card, state, contract)
        receipts.append(receipt)
        known.add(str(card.get("canary_card_id") or ""))
    known_lifecycle_ids = {
        str(event_id)
        for position in (state.get("positions") or {}).values()
        for event_id in (position.get("lifecycle_event_ids") or [])
    }
    lifecycle_evaluations = read_lifecycle_evaluations(lifecycle_journal)
    lifecycle_receipts = []
    for evaluation in lifecycle_evaluations:
        event = evaluation.get("lifecycle_event")
        if not isinstance(event, dict):
            continue
        event_id = str(event.get("event_id") or "")
        if not event_id or event_id in known_lifecycle_ids:
            continue
        state, receipt = process_lifecycle_event(event, state, contract)
        lifecycle_receipts.append(receipt)
        if receipt.get("status") == "PROVEN":
            known_lifecycle_ids.add(event_id)
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, [*receipts, *lifecycle_receipts])
    generated = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": generated,
        "contract_id": contract.get("contract_id"),
        "contract_status": contract.get("status"),
        "source_card_count": len(cards),
        "baseline_card_count": len(state.get("baseline_card_ids") or []),
        "processed_card_count": len(state.get("processed_card_ids") or []),
        "new_receipt_count": len(receipts),
        "owner_count": len(state.get("owners") or {}),
        "position_count": len(state.get("positions") or {}),
        "new_entries": sum(row.get("status") == "ENTRY" for row in receipts),
        "new_lifecycle_receipt_count": len(lifecycle_receipts),
        "new_realized_paper_tp": sum(
            row.get("reason_code") == "REALIZED_PAPER_TP_RECORDED"
            for row in lifecycle_receipts
        ),
        "new_open_marks": sum(
            row.get("reason_code") == "OPEN_EXECUTABLE_MARK_RECORDED"
            for row in lifecycle_receipts
        ),
        "live_order_mutations": 0,
        "latest_receipts": receipts[-20:],
    }
    positions = list((state.get("positions") or {}).values())
    below_floor = [
        row for row in positions
        if float(row.get("gross_book_cost_usd") or 0.0) < 1.0 - 1e-9
    ]
    new_position_ids = set((state.get("positions") or {}).keys()) - initial_position_ids
    new_below_floor = [
        row for row in below_floor
        if str(row.get("position_id") or "") in new_position_ids
    ]
    report["entry_minimum_audit"] = {
        "minimum_gross_cost_usd": 1.0,
        "contract": "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
        "position_count": len(positions),
        "historical_gross_below_1usd_count": len(below_floor),
        "new_gross_below_1usd_count": len(new_below_floor),
        "status": "PROVEN" if not new_below_floor else "VIOLATION",
        "position_state_rewritten": False,
        "live_order_mutations": 0,
    }
    if proof_exclusions_path is not None:
        report["proof_accounting"] = build_proof_accounting(
            state, read_json(proof_exclusions_path),
            evidence_contract=(
                read_json(evidence_classification_path)
                if evidence_classification_path is not None else None
            ),
            lifecycle_evaluations=lifecycle_evaluations,
        )
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--receipt-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path)
    parser.add_argument("--proof-exclusions", type=Path)
    parser.add_argument("--evidence-classification", type=Path)
    parser.add_argument("--stabilization-contract", type=Path, required=True)
    parser.add_argument("--recorded-at-utc")
    args = parser.parse_args()
    print(json.dumps(run(
        card_journal=args.card_journal, contract_path=args.contract,
        state_path=args.state, receipt_journal=args.receipt_journal,
        report_path=args.report, recorded_at_utc=args.recorded_at_utc,
        lifecycle_journal=args.lifecycle_journal,
        proof_exclusions_path=args.proof_exclusions,
        evidence_classification_path=args.evidence_classification,
        stabilization_contract_path=args.stabilization_contract,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
