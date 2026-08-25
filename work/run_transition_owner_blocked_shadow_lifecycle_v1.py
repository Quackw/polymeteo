#!/usr/bin/env python3
"""Poll exact tokens for open owner-blocked shadow alternatives."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_owner_blocked_shadow_v1 import evaluate_shadow_book, validate_contract
from work.run_transition_natural_paper_lifecycle_v1 import fetch_exact_book
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


def run(*, shadow_contract_path: Path, lifecycle_contract_path: Path,
        shadow_state_path: Path, lifecycle_journal: Path, report_path: Path,
        observed_at_utc: str | None = None, fetcher=fetch_exact_book) -> dict:
    shadow_contract = read_json(shadow_contract_path)
    validate_contract(shadow_contract)
    lifecycle_contract = read_json(lifecycle_contract_path)
    state = read_json(shadow_state_path)
    now = observed_at_utc or datetime.now(timezone.utc).isoformat()
    rows = []
    for position in state.get("positions", {}).values():
        if position.get("status") not in {"SHADOW_FILLED", "SHADOW_OPEN"}:
            continue
        try:
            book = fetcher(str(position.get("token_id") or ""))
            row = evaluate_shadow_book(
                position, book, lifecycle_contract,
                observed_at_utc=observed_at_utc or datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            row = {
                "schema_version": "transition_owner_blocked_shadow_lifecycle_evaluation_v1",
                "position_id": position.get("position_id"),
                "token_id": position.get("token_id"),
                "status": "NEEDS_EVIDENCE",
                "reason_code": "SHADOW_EXACT_TOKEN_BOOK_FETCH_FAILED",
                "diagnostic": f"{type(exc).__name__}: {exc}",
                "economic_action": "NONE", "main_pnl_influence": False,
                "live_order_mutations": 0,
            }
        rows.append(row)
    append_jsonl(lifecycle_journal, rows)
    report = {
        "schema_version": "transition_owner_blocked_shadow_lifecycle_runner_report_v1",
        "generated_at_utc": now,
        "open_shadow_positions_checked": len(rows),
        "proven": sum(row.get("status") == "PROVEN" for row in rows),
        "tp_events": sum((row.get("lifecycle_event") or {}).get("event_type") == "TP_EXIT" for row in rows),
        "mark_events": sum((row.get("lifecycle_event") or {}).get("event_type") == "MARK" for row in rows),
        "economic_actions": 0, "main_pnl_mutations": 0, "live_order_mutations": 0,
        "latest_evaluations": rows[-50:],
    }
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow-contract", type=Path, required=True)
    parser.add_argument("--lifecycle-contract", type=Path, required=True)
    parser.add_argument("--shadow-state", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        shadow_contract_path=args.shadow_contract,
        lifecycle_contract_path=args.lifecycle_contract,
        shadow_state_path=args.shadow_state,
        lifecycle_journal=args.lifecycle_journal,
        report_path=args.report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
