#!/usr/bin/env python3
"""Publish a bounded NOAA source projection without fetching CLOB books.

The five-minute temperature ladder remains the canonical audit snapshot and
the only owner of its state.  This projection reuses that builder's target,
weather, high-water, and compact-publish functions, but reads the canonical
aviation baseline without modifying it.  The downstream source bridge remains
the sole request writer and the atomic worker remains the sole book writer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid
from typing import Any

ROOT = Path(
    os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1])
)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.event_source_authority_v1 import (
    NOAA_WRH,
    declared_event_station_dates,
)
from work import capture_temperature_ladder_books as ladder


SCHEMA_VERSION = "temperature_ladder_source_fast_path_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def project(
    *,
    cache: Path,
    canonical_state: Path,
    source_contract: Path,
    out_dir: Path,
) -> dict[str, Any]:
    started = time.monotonic()
    contract = read_json(source_contract)
    station_days = declared_event_station_dates(contract, provider=NOAA_WRH)
    stations = {station for station, _ in station_days}
    dates = {local_date for _, local_date in station_days}
    targets = ladder.load_targets(cache, dates=dates, stations=stations)
    targets = [
        target for target in targets
        if (
            str(target.get("icao") or "").upper(),
            str(target.get("local_date") or ""),
        ) in station_days
    ]
    targets = ladder.enrich_targets(targets)
    state = ladder.read_state(canonical_state)
    previous = state.get("aviation_max_by_case")
    previous = previous if isinstance(previous, dict) else {}
    projected = ladder.enforce_monotonic_aviation_max(targets, previous)
    generation_id = str(uuid.uuid4())
    captured_at = ladder.now_utc()
    builder_sha256 = ladder.code_sha256()
    ladder.add_generation_metadata(
        targets,
        generation_id=generation_id,
        builder_sha256=builder_sha256,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    ladder.write_weather_latest_snapshot(
        out_dir / "weather_latest.json",
        targets,
        captured_at,
        generation_id=generation_id,
        builder_sha256=builder_sha256,
    )
    summary = {
        "schema_version": SCHEMA_VERSION,
        "captured_at_utc": captured_at,
        "capture_generation_id": generation_id,
        "evidence_builder_sha256": builder_sha256,
        "canonical_state_path": str(canonical_state),
        "canonical_state_sha256": file_sha256(canonical_state),
        "source_contract_path": str(source_contract),
        "source_contract_sha256": file_sha256(source_contract),
        "declared_noaa_station_days": len(station_days),
        "projected_station_days": len({
            (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
            for row in targets
        }),
        "projected_market_rows": len(targets),
        "proven_high_water_rows": sum(
            isinstance(row.get("weather_facts"), dict)
            and isinstance(
                row["weather_facts"].get(
                    "same_station_aviation_high_water_evidence"
                ),
                dict,
            )
            and row["weather_facts"][
                "same_station_aviation_high_water_evidence"
            ].get("status") == "PROVEN"
            for row in targets
        ),
        "canonical_projected_high_water_cases": len(projected),
        "duration_ms": round((time.monotonic() - started) * 1000.0, 3),
        "weather_snapshot": str(out_dir / "weather_latest.json"),
        "canonical_state_modified": False,
        "clob_book_fetches": 0,
        "safety": SAFETY,
    }
    ladder.atomic_json(out_dir / "status.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--canonical-state", type=Path, required=True)
    parser.add_argument("--source-contract", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    summary = project(
        cache=args.cache,
        canonical_state=args.canonical_state,
        source_contract=args.source_contract,
        out_dir=args.out_dir,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
