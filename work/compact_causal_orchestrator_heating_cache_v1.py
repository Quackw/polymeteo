#!/usr/bin/env python3
"""Compact the rebuildable heating cache without changing causal decisions.

The append-only heating journal remains the source of truth.  Only epochs
referenced by still-actionable jump observations are retained in the sealed
orchestrator state before the normal cycle starts.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def heating_key(station: Any, local_date: Any, observed_at: Any) -> str:
    return "|".join((str(station or "").upper(), str(local_date or ""), str(observed_at or "")))


def required_heating_keys(rows: Iterable[Mapping[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for row in rows:
        key = heating_key(row.get("station"), row.get("local_date"), row.get("trigger_observed_at_utc"))
        if key.count("|") == 2 and not key.startswith("|") and not key.endswith("|"):
            keys.add(key)
    return keys


def compact_store(store: Mapping[str, Any], required: set[str]) -> tuple[dict[str, Any], dict[str, int]]:
    before = len(store)
    kept = {key: value for key, value in store.items() if key in required and isinstance(value, Mapping)}
    return kept, {"before": before, "after": len(kept), "removed": before - len(kept)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--jump-journal-dir", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from work import build_causal_transaction_orchestrator_v1 as orchestrator

    contract, contract_sha256 = orchestrator.load_contract(args.contract)
    del contract
    current = orchestrator.engine.read_json(args.state)
    current = orchestrator.validate_state(current, contract_sha256)
    boundary = orchestrator.engine.parse_time(current.get("activation_boundary_utc"))
    if boundary is None:
        raise ValueError("causal orchestrator activation boundary invalid")
    rows = orchestrator.load_actionable_jump_rows(
        args.jump_journal_dir,
        boundary=boundary,
        state=current,
    )
    required = required_heating_keys(rows)
    compacted, counts = compact_store(current.get("heating_epoch_store") or {}, required)
    result = {
        "schema_version": "causal_orchestrator_heating_cache_compaction_v1",
        "status": "DRY_RUN" if args.dry_run else "COMPACTED",
        "required_keys": len(required),
        "cache": counts,
        "journal_source_preserved": True,
        "decision_influence": False,
    }
    if not args.dry_run and counts["removed"]:
        next_state = orchestrator.seal({
            **orchestrator.unsigned(current),
            "heating_epoch_store": compacted,
            "heating_cache_compaction": result,
        })
        orchestrator.engine.atomic_json(args.state, next_state)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
