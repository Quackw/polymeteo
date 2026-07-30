#!/usr/bin/env python3
"""Safely compact an existing flip-paper state before a small VPS reloads it."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.flip_paper_contract import (
    compact_historical_order_books,
    compact_position_history,
    compact_state_weather,
    reconcile_legacy_official_positions,
    report,
)


def atomic_json(path: Path, payload: dict) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--learning-positions", type=Path)
    args = parser.parse_args()

    state = json.loads(args.state.read_text(encoding="utf-8"))
    compact_state_weather(state)
    reconciled = reconcile_legacy_official_positions(state)
    snapshots = compact_position_history(state)
    levels = compact_historical_order_books(state)
    atomic_json(args.state, state)
    if args.report is not None:
        payload = report(state, include_records=False)
        payload["input_contract"] = {
            "legacy_official_positions_reconciled_this_run": reconciled,
            "position_book_snapshots_compacted_this_run": snapshots,
            "historical_order_book_levels_compacted_this_run": levels,
            "paper_only": True,
        }
        atomic_json(args.report, payload)
    if args.learning_positions is not None:
        atomic_json(args.learning_positions, {
            "schema_version": "flip_paper_learning_positions_v1",
            "generated_at_utc": state.get("updated_at_utc"),
            "paper_only": True,
            "positions": state.get("positions") or [],
        })
    print(json.dumps({
        "legacy_official_positions_reconciled": reconciled,
        "position_book_snapshots_compacted": snapshots,
        "historical_order_book_levels_compacted": levels,
        "paper_only": True,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
