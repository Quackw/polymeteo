#!/usr/bin/env python3
"""Persist owner-blocked Transition V2 alternatives without economic authority."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_owner_blocked_shadow_v1 import (
    build_opportunity_cost, new_state, process_blocked_card, process_lifecycle_event,
)
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


LIFECYCLE_PROJECTION_SCHEMA = "transition_owner_blocked_lifecycle_projection_v1"


def _journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.open(encoding="utf-8"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _card_after_boundary(card: dict[str, Any], boundary: datetime) -> bool:
    captured = _time(
        (((card.get("stages") or {}).get("book") or {}).get("evidence") or {}).get("captured_at_utc")
    )
    return captured is not None and captured > boundary


def _ingest_lifecycle_tail(
    *, path: Path | None, projection_path: Path, state: dict[str, Any],
    contract: dict[str, Any], known_event_ids: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Consume complete appended JSONL rows after a durable byte offset.

    The projection is persisted only after the shadow state and receipts.  A
    crash can therefore replay bytes, but can never advance past unpersisted
    state.  Proven lifecycle event ids in state make such replay idempotent.
    """
    report: dict[str, Any] = {
        "schema_version": LIFECYCLE_PROJECTION_SCHEMA,
        "mode": "incremental_byte_offset",
        "path": str(path) if path is not None else None,
        "start_offset": 0,
        "end_offset": 0,
        "complete_rows_scanned": 0,
        "valid_rows_scanned": 0,
        "reset_reason": None,
        "status": "SOURCE_MISSING",
    }
    if path is None or not path.exists():
        return state, [], {}, report
    projection: dict[str, Any] = {}
    if projection_path.exists():
        projection = read_json(projection_path)
        if projection.get("schema_version") != LIFECYCLE_PROJECTION_SCHEMA:
            raise ValueError("OWNER_BLOCKED_LIFECYCLE_PROJECTION_SCHEMA_INVALID")
    receipts: list[dict[str, Any]] = []
    with path.open("rb") as source:
        stat = os.fstat(source.fileno())
        previous_device = projection.get("source_device")
        previous_inode = projection.get("source_inode")
        try:
            previous_offset = int(projection.get("source_offset") or 0)
        except (TypeError, ValueError):
            raise ValueError("OWNER_BLOCKED_LIFECYCLE_PROJECTION_OFFSET_INVALID")
        same_source = previous_device == stat.st_dev and previous_inode == stat.st_ino
        if same_source and 0 <= previous_offset <= stat.st_size:
            offset = previous_offset
        else:
            offset = 0
            if not projection:
                report["reset_reason"] = "INITIAL_BUILD"
            elif same_source:
                report["reset_reason"] = "SOURCE_TRUNCATED"
            else:
                report["reset_reason"] = "SOURCE_IDENTITY_CHANGED"
        report["start_offset"] = offset
        source.seek(offset)
        while True:
            line_start = source.tell()
            raw = source.readline()
            if not raw:
                break
            if not raw.endswith(b"\n"):
                source.seek(line_start)
                break
            offset = source.tell()
            report["complete_rows_scanned"] += 1
            try:
                evaluation = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(evaluation, dict):
                continue
            report["valid_rows_scanned"] += 1
            event = evaluation.get("lifecycle_event")
            if not isinstance(event, dict):
                continue
            event_id = str(event.get("event_id") or "")
            if not event_id or event_id in known_event_ids:
                continue
            state, receipt = process_lifecycle_event(event, state, contract)
            receipts.append(receipt)
            if receipt.get("status") == "PROVEN":
                known_event_ids.add(event_id)
    next_projection = {
        "schema_version": LIFECYCLE_PROJECTION_SCHEMA,
        "source_path": str(path),
        "source_device": stat.st_dev,
        "source_inode": stat.st_ino,
        "source_offset": offset,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    report["end_offset"] = offset
    report["status"] = "PROVEN"
    return state, receipts, next_projection, report


def run(
    *, card_journal: Path, bridge_receipt_journal: Path, main_state_path: Path,
    contract_path: Path, shadow_state_path: Path, shadow_receipt_journal: Path,
    report_path: Path, lifecycle_journal: Path | None = None,
    lifecycle_projection_path: Path | None = None,
    recorded_at_utc: str | None = None,
) -> dict[str, Any]:
    cards = {str(row.get("canary_card_id") or ""): row for row in _journal(card_journal)}
    contract = read_json(contract_path)
    boundary = _time(contract.get("activated_at_utc"))
    if boundary is None:
        raise ValueError("OWNER_BLOCKED_SHADOW_BOUNDARY_INVALID")
    # Non-owner rejections can never create this shadow.  Filtering before
    # state projection also keeps first activation bounded on long journals.
    bridge_receipts = [
        row for row in _journal(bridge_receipt_journal)
        if row.get("reason_code") == "STATION_DAY_OWNER_ALREADY_EXISTS"
        and _card_after_boundary(cards.get(str(row.get("card_id") or ""), {}), boundary)
    ]
    main_state = read_json(main_state_path)
    state = read_json(shadow_state_path) if shadow_state_path.exists() else new_state()
    known = set(state.get("processed_bridge_receipt_ids") or [])
    receipts = []
    for bridge_receipt in bridge_receipts:
        receipt_id = str(bridge_receipt.get("receipt_id") or "")
        if not receipt_id or receipt_id in known:
            continue
        card = cards.get(str(bridge_receipt.get("card_id") or ""), {})
        state, receipt = process_blocked_card(card, bridge_receipt, main_state, state, contract)
        receipts.append(receipt)
        known.add(receipt_id)
    lifecycle_receipts = []
    lifecycle_projection = None
    next_lifecycle_projection: dict[str, Any] | None = None
    lifecycle_known = {
        eid for row in state.get("positions", {}).values()
        for eid in row.get("lifecycle_event_ids", [])
    }
    if lifecycle_projection_path is not None:
        state, lifecycle_receipts, next_lifecycle_projection, lifecycle_projection = (
            _ingest_lifecycle_tail(
                path=lifecycle_journal, projection_path=lifecycle_projection_path,
                state=state, contract=contract, known_event_ids=lifecycle_known,
            )
        )
    else:
        for evaluation in _journal(lifecycle_journal) if lifecycle_journal else []:
            event = evaluation.get("lifecycle_event")
            if not isinstance(event, dict) or not event.get("event_id") or event["event_id"] in lifecycle_known:
                continue
            state, receipt = process_lifecycle_event(event, state, contract)
            lifecycle_receipts.append(receipt)
            if receipt.get("status") == "PROVEN":
                lifecycle_known.add(event["event_id"])
    atomic_json(shadow_state_path, state)
    append_jsonl(shadow_receipt_journal, [*receipts, *lifecycle_receipts])
    if lifecycle_projection_path is not None and next_lifecycle_projection:
        atomic_json(lifecycle_projection_path, next_lifecycle_projection)
    report = {
        "schema_version": "transition_owner_blocked_shadow_runner_report_v1",
        "generated_at_utc": recorded_at_utc or datetime.now(timezone.utc).isoformat(),
        "status": "ACTIVE",
        "new_shadow_entries": sum(row.get("status") == "SHADOW_ENTRY" for row in receipts),
        "new_lifecycle_receipts": len(lifecycle_receipts),
        "shadow_position_count": len(state.get("positions") or {}),
        "owner_rule_opportunity_cost": build_opportunity_cost(main_state, state),
        "main_owner_mutations": 0,
        "main_position_mutations": 0,
        "main_pnl_mutations": 0,
        "live_order_mutations": 0,
        "latest_receipts": receipts[-20:],
    }
    if lifecycle_projection is not None:
        report["lifecycle_projection"] = lifecycle_projection
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--bridge-receipt-journal", type=Path, required=True)
    parser.add_argument("--main-state", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--shadow-state", type=Path, required=True)
    parser.add_argument("--shadow-receipt-journal", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path)
    parser.add_argument("--lifecycle-projection", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        card_journal=args.card_journal,
        bridge_receipt_journal=args.bridge_receipt_journal,
        main_state_path=args.main_state,
        contract_path=args.contract,
        shadow_state_path=args.shadow_state,
        shadow_receipt_journal=args.shadow_receipt_journal,
        lifecycle_journal=args.lifecycle_journal,
        lifecycle_projection_path=args.lifecycle_projection,
        report_path=args.report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
