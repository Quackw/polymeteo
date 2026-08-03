#!/usr/bin/env python3
"""Publish the small current-state surface consumed by server 68."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


FILES = (
    "data/day_state.json",
    "data/day_state_floor.json",
    "data/forecast_history.json",
    "data/polymarket_connection_health.json",
    "data/polymarket_connection_quote_cache.json",
    "data/polymarket_connection_quote_cache.last_good.json",
    "data/polymarket_weather_closed_vanished_cohorts.json",
    "data/polymarket_weather_topology_watchdog.last_good.json",
    "data/trading_consensus_dashboard.json",
    "runtime/polymeteo_healthcheck.txt",
    "runtime/polymeteo_minute_state.json",
)

# The long-running weather producer executes from the immutable current release,
# while market-topology collectors write to the shared executor directory.  A
# single source root silently published stale weather with fresh market files.
RUNTIME_OWNED_FILES = {
    "data/day_state.json",
    "data/day_state_floor.json",
    "data/forecast_history.json",
    "data/trading_consensus_dashboard.json",
    "runtime/polymeteo_healthcheck.txt",
    "runtime/polymeteo_minute_state.json",
}


def source_path(
    relative: str,
    *,
    runtime_root: Path,
    shared_root: Path,
) -> Path:
    return (runtime_root if relative in RUNTIME_OWNED_FILES else shared_root) / relative


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, object]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def main() -> int:
    shared_root = Path(
        os.environ.get("POLYMETEO_EXECUTOR_SHARED_ROOT", "/opt/polymeteo_executor")
    )
    runtime_root = Path(
        os.environ.get("POLYMETEO_EXECUTOR_RUNTIME_ROOT", "/opt/polymeteo_releases/current")
    )
    publish_root = Path("/srv/weather-compute/app/executor_state")
    ready_path = Path("/srv/weather-compute/ready/executor_state.json")
    completed = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    generation_stamp = completed.replace("+00:00", "Z").replace(":", "")
    generation = f"executor-state-{generation_stamp}"
    generation_root = publish_root / "generations" / generation
    rows: list[dict[str, object]] = []

    for relative in FILES:
        source = source_path(
            relative,
            runtime_root=runtime_root,
            shared_root=shared_root,
        )
        if not source.is_file() or source.stat().st_size <= 0:
            raise FileNotFoundError(f"missing executor state: {source}")
        destination = generation_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        incoming = destination.with_name(destination.name + ".incoming")
        shutil.copy2(source, incoming)
        os.replace(incoming, destination)
        rows.append(
            {
                "path": relative,
                "remote_path": str(destination.relative_to(publish_root.parent)),
                "bytes": destination.stat().st_size,
                "sha256": sha256(destination),
                "source_owner": (
                    "executor_runtime" if relative in RUNTIME_OWNED_FILES else "shared_market_state"
                ),
            }
        )

    payload: dict[str, object] = {
        "schema_version": 1,
        "task": "executor_state",
        "status": "ready",
        "shadow_only": True,
        "live_trading_allowed": False,
        "completed_at_utc": completed,
        "generation": generation,
        "files": rows,
    }
    ready_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(ready_path, payload)

    generations_root = publish_root / "generations"
    generations = sorted(
        (path for path in generations_root.iterdir() if path.is_dir()),
        key=lambda path: path.name,
        reverse=True,
    )
    for obsolete in generations[10:]:
        shutil.rmtree(obsolete)

    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
