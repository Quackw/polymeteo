#!/usr/bin/env python3
"""Causal, all-case replay for Airport Degree Transition Shadow v1.

Every supplied atomic snapshot is replayed in chronological order.  Missing
weather, books, timing, or official outcomes remain explicit NO_EVIDENCE rows;
the tool never selects only winners and never mutates runtime state.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_airport_degree_transition_shadow_v1 import (  # noqa: E402
    atomic_json,
    build_health,
    build_payload,
    read_json,
)


def _capture_key(path: Path) -> str:
    payload = read_json(path)
    return str(payload.get("captured_at_utc") or payload.get("generated_at_utc") or "")


def replay(
    snapshots: list[Path], timing: dict[str, Any], *, stake_usd: float, fee_rate: float
) -> dict[str, Any]:
    state: dict[str, Any] = {}
    receipts: list[dict[str, Any]] = []
    health_counts = {"PROVEN": 0, "NO_EVIDENCE": 0, "BROKEN": 0}
    ordered = sorted(snapshots, key=lambda path: (_capture_key(path), str(path)))
    for path in ordered:
        atomic = read_json(path)
        payload, state = build_payload(
            atomic, timing, state, stake_usd=stake_usd, fee_rate=fee_rate
        )
        health = build_health(payload, state)
        health_counts[health["overall_status"]] += 1
        for event in payload["events"]:
            receipts.append({
                "snapshot_path": str(path),
                "capture_generation_id": event.get("capture_generation_id"),
                "icao": event.get("icao"),
                "city": event.get("city"),
                "local_date": event.get("local_date"),
                "source_status": event.get("source_status"),
                "timing_status": (event.get("timing_evidence") or {}).get("status"),
                "strategy_statuses": {
                    name: row.get("status")
                    for name, row in (event.get("strategy_observations") or {}).items()
                },
                "selected_strategy": (event.get("single_monetary_shadow_selection") or {}).get("strategy"),
                "selected_role": (event.get("single_monetary_shadow_selection") or {}).get("role"),
                "official_weather_final_status": (
                    "available" if (event.get("weather") or {}).get("official_final_c") is not None
                    else "NO_EVIDENCE"
                ),
                "official_token_settlement_status": "NO_EVIDENCE",
                "paper_pnl_status": "NO_EVIDENCE",
            })
    unique_cases = {(row["icao"], row["local_date"]) for row in receipts}
    selected_cases = {(row["icao"], row["local_date"]) for row in receipts if row["selected_strategy"]}
    source_missing_cases = {(row["icao"], row["local_date"]) for row in receipts if row["source_status"] != "complete"}
    return {
        "schema_version": "airport_degree_transition_shadow_causal_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshot_count": len(snapshots),
        "receipt_count": len(receipts),
        "case_count": len(unique_cases),
        "selected_case_count": len(selected_cases),
        "source_missing_case_count": len(source_missing_cases),
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "health_counts": health_counts,
        "receipts": receipts,
        "final_shadow_state": state,
        "acceptance": {
            "status": "NO_EVIDENCE",
            "reason": "official token settlements and forward 20/3 gate not joined",
            "requires_new_official_closures": 20,
            "requires_independent_days": 3,
        },
        "safety": {
            "paper_only": True, "shadow_only": True, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic-dir", type=Path, required=True)
    parser.add_argument("--timing", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    snapshots = sorted(path for path in args.atomic_dir.rglob("*.json") if path.is_file())
    report = replay(
        snapshots, read_json(args.timing), stake_usd=args.stake_usd,
        fee_rate=args.fee_rate,
    )
    atomic_json(args.output, report)
    print(json.dumps({
        "snapshots": report["snapshot_count"], "cases": report["case_count"],
        "status": report["acceptance"]["status"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
