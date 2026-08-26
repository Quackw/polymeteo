#!/usr/bin/env python3
"""Poll exact tokens for existing Transition V2 paper positions."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import urllib.parse
import urllib.request
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_natural_paper_lifecycle_v1 import evaluate_book, validate_contract
from core.polymeteo_stabilization_freeze_v1 import assert_freeze
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


def fetch_exact_book(token: str, *, timeout: float = 10.0) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token, safe="")
    request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoNaturalPaperLifecycle/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    received = datetime.now(timezone.utc)
    return {
        "token_id": token,
        "asset_id": payload.get("asset_id"),
        "market": payload.get("market"),
        "book_hash": payload.get("hash"),
        "exchange_timestamp": payload.get("timestamp"),
        "captured_at_utc": received.isoformat(),
        "request_started_at_utc": started.isoformat(),
        "request_duration_ms": (received - started).total_seconds() * 1000,
        "bids": payload.get("bids") or [],
        "asks": payload.get("asks") or [],
        "min_order_size": payload.get("min_order_size"),
        "tick_size": payload.get("tick_size"),
    }


def run(*, bridge_contract_path: Path, lifecycle_contract_path: Path,
        state_path: Path, lifecycle_journal: Path, report_path: Path,
        observed_at_utc: str | None = None, fetcher=fetch_exact_book,
        stabilization_contract_path: Path | None = None) -> dict[str, Any]:
    # The lifecycle observer is deliberately not a paper-state writer.  The
    # bridge remains the only owner of state.json and consumes the published
    # lifecycle events on its next cycle.
    if stabilization_contract_path is not None:
        assert_freeze(ROOT, stabilization_contract_path)
    read_json(bridge_contract_path)
    lifecycle_contract = read_json(lifecycle_contract_path)
    validate_contract(lifecycle_contract)
    state = read_json(state_path)
    now = observed_at_utc or datetime.now(timezone.utc).isoformat()
    evaluations = []
    for position_id in sorted((state.get("positions") or {})):
        position = state["positions"][position_id]
        if position.get("status") not in {"PAPER_FILLED", "OPEN"}:
            continue
        try:
            book = fetcher(str(position.get("token_id") or ""))
            evaluation_clock = observed_at_utc or datetime.now(timezone.utc).isoformat()
            evaluation = evaluate_book(
                position, book, lifecycle_contract, observed_at_utc=evaluation_clock,
            )
        except Exception as exc:
            evaluation = {
                "schema_version": "transition_natural_paper_lifecycle_evaluation_v1",
                "position_id": position_id,
                "token_id": position.get("token_id"),
                "observed_at_utc": now,
                "status": "NEEDS_EVIDENCE",
                "reason_code": "CURRENT_EXACT_TOKEN_BOOK_FETCH_FAILED",
                "diagnostic": f"{type(exc).__name__}: {exc}",
                "live_order_mutations": 0, "entry_mutations": 0, "owner_mutations": 0,
            }
        evaluations.append(evaluation)
    append_jsonl(lifecycle_journal, evaluations)
    report = {
        "schema_version": "transition_natural_paper_lifecycle_runner_report_v1",
        "generated_at_utc": now,
        "open_positions_checked": len(evaluations),
        "proven_evaluations": sum(row.get("status") == "PROVEN" for row in evaluations),
        "needs_evidence": sum(row.get("status") != "PROVEN" for row in evaluations),
        "mark_events": sum((row.get("lifecycle_event") or {}).get("event_type") == "MARK" for row in evaluations),
        "tp_exit_events": sum((row.get("lifecycle_event") or {}).get("event_type") == "TP_EXIT" for row in evaluations),
        "published_lifecycle_events": sum(
            isinstance(row.get("lifecycle_event"), dict) for row in evaluations
        ),
        "paper_state_mutations": 0,
        "latest_evaluations": evaluations[-50:],
        "live_order_mutations": 0,
        "entry_mutations": 0,
        "owner_mutations": 0,
    }
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-contract", type=Path, required=True)
    parser.add_argument("--lifecycle-contract", type=Path, required=True)
    parser.add_argument("--position-state-input", dest="state", type=Path, required=True)
    parser.add_argument("--lifecycle-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--stabilization-contract", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        bridge_contract_path=args.bridge_contract,
        lifecycle_contract_path=args.lifecycle_contract,
        state_path=args.state,
        lifecycle_journal=args.lifecycle_journal,
        report_path=args.report,
        stabilization_contract_path=args.stabilization_contract,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
