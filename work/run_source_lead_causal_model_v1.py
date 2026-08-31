#!/usr/bin/env python3
"""Produce forward-only causal FULL cards for SOURCE_LEAD_SHADOW_V1."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.source_lead_causal_model_v1 import (
    build_report, new_state, process, validate_state,
)
from work.run_transition_shadow_observer_v1 import append_jsonl, atomic_json, read_json


def run(*, authority_audit: Path, atomic_passport: Path, timing_state: Path,
        registry_path: Path, profiles_path: Path, contract_path: Path,
        state_path: Path, receipt_journal: Path, report_path: Path,
        recorded_at_utc: str | None = None) -> dict:
    now = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    contract = read_json(contract_path)
    state = read_json(state_path) if state_path.exists() else new_state(contract)
    validate_state(state, contract)
    state, receipts = process(
        state, read_json(authority_audit), read_json(atomic_passport),
        read_json(timing_state), read_json(registry_path), read_json(profiles_path),
        contract, recorded_at_utc=now,
    )
    atomic_json(state_path, state)
    append_jsonl(receipt_journal, receipts)
    report = build_report(state, contract, generated_at_utc=now, new_receipts=receipts)
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "authority-audit", "atomic-passport", "timing-state", "registry",
        "profiles", "contract", "state", "receipt-journal", "report",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(
        authority_audit=args.authority_audit, atomic_passport=args.atomic_passport,
        timing_state=args.timing_state, registry_path=args.registry,
        profiles_path=args.profiles, contract_path=args.contract,
        state_path=args.state, receipt_journal=args.receipt_journal,
        report_path=args.report,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
