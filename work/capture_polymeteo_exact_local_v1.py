#!/usr/bin/env python3
"""Append eligible atomic Exact snapshots to a local-only forward archive."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
for path in (ROOT, WORK):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import build_polymeteo_exact_local_v1 as exact
from run_transition_current_no_pilot_v1 import load_settlements


ARCHIVE_SCHEMA = "polymeteo_exact_snapshot_archive_v1"


def read_json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def refresh_settlement(snapshot: dict[str, Any], settlements: Mapping[str, tuple[float, str]]) -> None:
    winners = []
    closed_times = []
    for bucket in snapshot.get("buckets") or []:
        token = str(bucket.get("token_id") or "")
        if token not in settlements:
            continue
        payout, closed_at = settlements[token]
        closed_times.append(closed_at)
        if payout == 1.0:
            winners.append(token)
    if len(winners) == 1:
        snapshot["official_settlement"] = {
            "status": "SETTLED",
            "winning_token_id": winners[0],
            "closed_at_utc": max(closed_times) if closed_times else None,
        }


def update_archive(
    prior: Mapping[str, Any],
    incoming: list[dict[str, Any]],
    contract: Mapping[str, Any],
    settlements: Mapping[str, tuple[float, str]],
) -> tuple[dict[str, Any], dict[str, int]]:
    existing = {
        str(row.get("snapshot_id")): dict(row)
        for row in prior.get("snapshots") or []
        if isinstance(row, Mapping) and row.get("snapshot_id")
    }
    counts = {"observed": len(incoming), "in_frozen_window": 0, "added": 0, "settled": 0}
    for snapshot in incoming:
        captured = exact.utc(snapshot.get("captured_at_utc"))
        if captured is None:
            continue
        window = exact.window_for(
            captured,
            str(snapshot.get("local_date") or ""),
            str(snapshot.get("station_timezone") or ""),
            contract.get("windows") or {},
        )
        if window is None:
            continue
        counts["in_frozen_window"] += 1
        snapshot["captured_window"] = window
        key = str(snapshot.get("snapshot_id") or "")
        if key and key not in existing:
            existing[key] = snapshot
            counts["added"] += 1
    for snapshot in existing.values():
        refresh_settlement(snapshot, settlements)
        if (snapshot.get("official_settlement") or {}).get("status") == "SETTLED":
            counts["settled"] += 1
    archive = {
        "schema_version": ARCHIVE_SCHEMA,
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "snapshots": sorted(existing.values(), key=lambda row: str(row.get("captured_at_utc") or "")),
        "safety": contract.get("safety"),
    }
    return archive, counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic", type=Path, required=True)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/polymeteo_exact_local_v1.json")
    parser.add_argument("--calibration-manifest", type=Path, default=ROOT / "config/station_model_calibration_v2/manifest.json")
    parser.add_argument("--settlement-cache", type=Path)
    parser.add_argument("--archive", type=Path, default=ROOT / "outputs/polymeteo_exact_local_v1/snapshots.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    contract = read_json(args.contract)
    exact.validate_contract(contract)
    registry = exact.station_registry(read_json(args.calibration_manifest))
    incoming = exact.adapt_atomic_passport(read_json(args.atomic), registry)
    settlements = load_settlements(args.settlement_cache) if args.settlement_cache else {}
    archive, counts = update_archive(read_json(args.archive), incoming, contract, settlements)
    atomic_json(args.archive, archive)
    print(json.dumps({**counts, "archive_snapshots": len(archive["snapshots"])}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
