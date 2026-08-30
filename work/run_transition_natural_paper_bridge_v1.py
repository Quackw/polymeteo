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
import sqlite3
import sys
from typing import Any, Iterable, Iterator


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_natural_paper_bridge_v1 import (
    build_proof_accounting, new_state, process_card, process_lifecycle_event,
)
from core.polymeteo_stabilization_freeze_v1 import assert_freeze
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


REPORT_SCHEMA = "transition_natural_paper_bridge_runner_report_v1"
PROJECTION_SCHEMA = "transition_natural_paper_bridge_lifecycle_projection_v1"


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


def read_lifecycle_evaluations(path: Path | None) -> Iterator[dict[str, Any]]:
    if path is None or not path.exists():
        return
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                evaluation = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(evaluation, dict):
                yield evaluation


def _projection_metadata(connection: sqlite3.Connection) -> dict[str, str]:
    return {
        str(key): str(value)
        for key, value in connection.execute("SELECT key, value FROM metadata")
    }


def open_lifecycle_projection(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS metadata("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS proven_clocks("
        "position_id TEXT NOT NULL, token_id TEXT NOT NULL, "
        "observed_at_utc TEXT NOT NULL, "
        "PRIMARY KEY(position_id, token_id, observed_at_utc))"
    )
    connection.execute(
        "INSERT INTO metadata(key,value) VALUES('schema_version',?) "
        "ON CONFLICT(key) DO NOTHING",
        (PROJECTION_SCHEMA,),
    )
    connection.commit()
    metadata = _projection_metadata(connection)
    if metadata.get("schema_version") != PROJECTION_SCHEMA:
        connection.close()
        raise ValueError("LIFECYCLE_PROJECTION_SCHEMA_INVALID")
    return connection


def _set_projection_metadata(
    connection: sqlite3.Connection, values: dict[str, Any],
) -> None:
    connection.executemany(
        "INSERT INTO metadata(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        [(str(key), json.dumps(value, sort_keys=True)) for key, value in values.items()],
    )


def _metadata_int(metadata: dict[str, str], key: str, default: int = 0) -> int:
    try:
        value = json.loads(metadata.get(key, ""))
        return int(value) if not isinstance(value, bool) else default
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def ingest_lifecycle_projection(
    *, path: Path | None, connection: sqlite3.Connection,
    state: dict[str, Any], contract: dict[str, Any], known_event_ids: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    report: dict[str, Any] = {
        "schema_version": PROJECTION_SCHEMA,
        "mode": "incremental_byte_offset",
        "path": str(path) if path is not None else None,
        "start_offset": 0,
        "end_offset": 0,
        "rows_scanned": 0,
        "proven_clocks_inserted": 0,
        "reset_reason": None,
    }
    if path is None or not path.exists():
        report["status"] = "SOURCE_MISSING"
        return state, [], report
    stat = path.stat()
    metadata = _projection_metadata(connection)
    previous_device = _metadata_int(metadata, "source_device", -1)
    previous_inode = _metadata_int(metadata, "source_inode", -1)
    previous_offset = _metadata_int(metadata, "source_offset", 0)
    if previous_device == stat.st_dev and previous_inode == stat.st_ino and previous_offset <= stat.st_size:
        offset = previous_offset
    else:
        offset = 0
        report["reset_reason"] = (
            "SOURCE_IDENTITY_CHANGED" if previous_device >= 0 else "INITIAL_BUILD"
        )
    report["start_offset"] = offset
    lifecycle_receipts: list[dict[str, Any]] = []
    connection.execute("BEGIN IMMEDIATE")
    with path.open("rb") as source:
        source.seek(offset)
        while True:
            line_start = source.tell()
            line = source.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                source.seek(line_start)
                break
            offset = source.tell()
            try:
                evaluation = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(evaluation, dict):
                continue
            report["rows_scanned"] += 1
            position_id = str(evaluation.get("position_id") or "")
            token_id = str(evaluation.get("token_id") or "")
            observed_at = str(evaluation.get("observed_at_utc") or "")
            if (
                evaluation.get("status") == "PROVEN"
                and position_id and token_id and observed_at
            ):
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO proven_clocks"
                    "(position_id,token_id,observed_at_utc) VALUES(?,?,?)",
                    (position_id, token_id, observed_at),
                )
                report["proven_clocks_inserted"] += max(0, cursor.rowcount)
            event = evaluation.get("lifecycle_event")
            if not isinstance(event, dict):
                continue
            event_id = str(event.get("event_id") or "")
            if not event_id or event_id in known_event_ids:
                continue
            state, receipt = process_lifecycle_event(event, state, contract)
            lifecycle_receipts.append(receipt)
            if receipt.get("status") == "PROVEN":
                known_event_ids.add(event_id)
    _set_projection_metadata(connection, {
        "source_device": stat.st_dev,
        "source_inode": stat.st_ino,
        "source_offset": offset,
        "source_path": str(path),
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    })
    report["end_offset"] = offset
    report["status"] = "PROVEN"
    return state, lifecycle_receipts, report


def projected_lifecycle_evaluations(
    connection: sqlite3.Connection, position_ids: Iterable[str],
) -> Iterator[dict[str, Any]]:
    selected = sorted({str(value) for value in position_ids if value})
    if not selected:
        return
    for start in range(0, len(selected), 500):
        group = selected[start:start + 500]
        placeholders = ",".join("?" for _ in group)
        query = (
            "SELECT position_id,token_id,observed_at_utc FROM proven_clocks "
            f"WHERE position_id IN ({placeholders}) ORDER BY observed_at_utc"
        )
        for position_id, token_id, observed_at in connection.execute(query, group):
            yield {
                "position_id": position_id,
                "token_id": token_id,
                "observed_at_utc": observed_at,
                "status": "PROVEN",
            }


def run(
    *, card_journal: Path, contract_path: Path, state_path: Path,
    receipt_journal: Path, report_path: Path, recorded_at_utc: str | None = None,
    lifecycle_journal: Path | None = None,
    lifecycle_projection_path: Path | None = None,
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
    projection_connection: sqlite3.Connection | None = None
    projection_report: dict[str, Any] | None = None
    if lifecycle_projection_path is not None:
        projection_connection = open_lifecycle_projection(lifecycle_projection_path)
        try:
            state, lifecycle_receipts, projection_report = ingest_lifecycle_projection(
                path=lifecycle_journal, connection=projection_connection,
                state=state, contract=contract, known_event_ids=known_lifecycle_ids,
            )
        except Exception:
            projection_connection.rollback()
            projection_connection.close()
            raise
    else:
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
    try:
        atomic_json(state_path, state)
        append_jsonl(receipt_journal, [*receipts, *lifecycle_receipts])
        if projection_connection is not None:
            projection_connection.commit()
    except Exception:
        if projection_connection is not None:
            projection_connection.rollback()
        raise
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
    if projection_report is not None:
        report["lifecycle_projection"] = projection_report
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
        realized_position_ids = {
            str(position_id) for position_id, position in (state.get("positions") or {}).items()
            if position.get("realized_paper_tp_usd") is not None
        }
        if projection_connection is not None:
            lifecycle_evaluations_for_proof: Iterable[dict[str, Any]] = (
                projected_lifecycle_evaluations(
                    projection_connection, realized_position_ids,
                )
            )
        else:
            lifecycle_evaluations_for_proof = read_lifecycle_evaluations(
                lifecycle_journal
            )
        report["proof_accounting"] = build_proof_accounting(
            state, read_json(proof_exclusions_path),
            evidence_contract=(
                read_json(evidence_classification_path)
                if evidence_classification_path is not None else None
            ),
            lifecycle_evaluations=lifecycle_evaluations_for_proof,
        )
    atomic_json(report_path, report)
    if projection_connection is not None:
        projection_connection.close()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--receipt-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path)
    parser.add_argument("--lifecycle-projection", type=Path)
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
        lifecycle_projection_path=args.lifecycle_projection,
        proof_exclusions_path=args.proof_exclusions,
        evidence_classification_path=args.evidence_classification,
        stabilization_contract_path=args.stabilization_contract,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
