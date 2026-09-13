#!/usr/bin/env python3
"""Coalesce durable source inputs through the existing canonical bridge.

Only this worker writes its checkpoint; notifiers write nothing. A lightweight
timer checks unacknowledged input identities, covering notifications arriving
at worker exit and interrupted runs. No source/model/entry rules live here.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from work import bridge_station_max_jump_source_v1 as bridge

SCHEMA = "station_source_bridge_worker_v1"
CANONICAL_SOURCE_CONTRACT = Path(
    "/opt/weather-hunt/state/server68/outputs/"
    "settlement_source_identity_runtime_v1/latest.json"
)


def file_identity(path: Path) -> list[Any]:
    try:
        stat = path.stat()
        return [str(path.resolve()), stat.st_dev, stat.st_ino, stat.st_size,
                stat.st_mtime_ns, stat.st_ctime_ns]
    except FileNotFoundError:
        return [str(path.resolve()), "missing"]


def input_identity(kwargs: dict[str, Any]) -> str:
    # Stat the individual immutable receipts too: recovery from a missing or
    # replaced receipt must invalidate the acknowledgement, not just new claims.
    values = []
    for key, value in sorted(kwargs.items()):
        if key in {"requests", "state_path", "fast_path_state_path"}:
            continue
        if isinstance(value, Path):
            values.append([key, file_identity(value)])
            if key == "source_receipt_dir_path" and value.is_dir():
                values.append([key + ":files", [
                    file_identity(p) for p in sorted(value.glob("*.json"))
                ]])
        else:
            values.append([key, value])
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def output_identity(lanes: dict[str, dict[str, Any]]) -> dict[str, list[Any]]:
    paths = {v for args in lanes.values() for k, v in args.items()
             if k in {"requests", "state_path", "fast_path_state_path"}
             and isinstance(v, Path)}
    return {str(p): file_identity(p) for p in sorted(paths)}


def code_identity() -> list[list[Any]]:
    return [file_identity(Path(__file__)), file_identity(Path(bridge.__file__))]


def acknowledgements(checkpoint: Path, lanes: dict[str, dict[str, Any]]) -> dict[str, str]:
    data = bridge.read_json(checkpoint)
    if (data.get("schema_version") != SCHEMA
            or data.get("code_identity") != code_identity()
            or data.get("output_identity") != output_identity(lanes)):
        return {}
    acks = data.get("acknowledged_inputs")
    return dict(acks) if isinstance(acks, dict) else {}


def pending(checkpoint: Path, lanes: dict[str, dict[str, Any]]) -> bool:
    acks = acknowledgements(checkpoint, lanes)
    return any(acks.get(name) != input_identity(args) for name, args in lanes.items())


def run_worker(*, checkpoint: Path, lanes: dict[str, dict[str, Any]],
               max_passes: int = 1, budget_seconds: float = 20.0) -> dict[str, Any]:
    started = time.monotonic()
    acks = acknowledgements(checkpoint, lanes)
    cache = bridge.RequestReadCache()
    first_lane = next(iter(lanes.values()), {})
    source_contract = bridge.read_json(first_lane.get("source_contract_path"))
    wu_state_path = first_lane.get("wu_state_path")
    shared_wu_state = (
        bridge.read_relevant_wu_state(wu_state_path, source_contract)
        if isinstance(wu_state_path, Path)
        else {}
    )
    cycles = []
    for _ in range(max_passes):
        changed = False
        for name, args in lanes.items():
            if cycles and time.monotonic() - started >= budget_seconds:
                break
            before = input_identity(args)
            if acks.get(name) == before:
                continue
            changed = True
            if args["weather"].exists():
                result = bridge.run_cycle(
                    **args,
                    request_read_cache=cache,
                    wu_state_payload=shared_wu_state,
                )
                cycles.append({"input": name, **result})
            else:
                cycles.append({"input": name, "status": "INPUT_MISSING", "emitted": 0})
            # Changes observed during a pass stay pending. The next pass or
            # next timer invocation revisits them under the same writer lock.
            if input_identity(args) == before:
                acks[name] = before
            else:
                acks.pop(name, None)
            bridge.atomic_json(checkpoint, {
                "schema_version": SCHEMA,
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
                "code_identity": code_identity(),
                "output_identity": output_identity(lanes),
                "acknowledged_inputs": acks,
            })
        if not changed or time.monotonic() - started >= budget_seconds:
            break
    return {
        "schema_version": SCHEMA, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cycles": cycles, "cycle_count": len(cycles),
        "emitted_total": sum(int(c.get("emitted", 0)) for c in cycles),
        "request_journal_scans": cache.scans,
        "pending": pending(checkpoint, lanes),
        "elapsed_seconds": round(time.monotonic() - started, 6),
        "safety": dict(bridge.SAFETY),
    }


def configuration(root: Path, claim_state: Path) -> tuple[Path, dict[str, dict[str, Any]]]:
    out = root / "outputs"
    common = {
        "requests": out / "station_max_jump_atomic_v1/requests.jsonl",
        "state_path": out / "station_max_jump_source_bridge_v1/state.json",
        "trigger_claim_state_path": claim_state,
        # Keep the published bridge identity canonical.  ``root/outputs`` is
        # a compatibility symlink to this same inode on Server68, but fleet
        # health intentionally rejects the alias string.
        "source_contract_path": CANONICAL_SOURCE_CONTRACT,
        "wu_state_path": out / "wu_intraday_station_observations/bridge_state.json",
        "hko_snapshot_path": out / "hko_official_temperature_latest.json",
        "fast_path_state_path": out / "station_max_jump_source_bridge_v1/fast_path_state.json",
    }
    return out / "station_max_jump_source_bridge_v1/worker_checkpoint_v1.json", {
        "canonical": {**common,
            "weather": out / "temperature_ladder_books/weather_latest.json",
            "source_receipt_path": out / "noaa_direct_intake_v1/latest.json",
            "source_receipt_dir_path": out / "noaa_direct_intake_v1/receipts",
            "fast_path_mode": "active"},
        "source_projection": {**common,
            "weather": out / "temperature_ladder_source_fast_path_v1/weather_latest.json",
            "source_receipt_path": out / "source_high_water_receipt_v1/latest.json",
            "fast_path_mode": "off"},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/opt/weather-hunt/new-chat"))
    parser.add_argument("--claim-state", type=Path, default=bridge.DEFAULT_TRIGGER_CLAIM_STATE)
    parser.add_argument("--check-pending", action="store_true")
    args = parser.parse_args()
    checkpoint, lanes = configuration(args.root, args.claim_state)
    if args.check_pending:
        # ExecCondition: 1 means unchanged inputs, not service failure.
        return 0 if pending(checkpoint, lanes) else 1
    result = run_worker(checkpoint=checkpoint, lanes=lanes)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
