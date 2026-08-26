#!/usr/bin/env python3
"""Atomically publish a local-date-aware WU daily-history source snapshot.

The executable imports the already installed Polymeteo station registry and
WU fetcher from an executor root, but writes through an isolated temporary
runtime directory.  Only the validated cache is atomically published.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wu_market_units import (
    api_units_for_market_unit,
    normalize_history_entry,
    wu_market_unit,
)


SCHEMA_VERSION = "wu_history_source_snapshot_producer_v1"


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def validate_cache(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("WU cache must be an object")
    cities = payload.get("cities")
    if not isinstance(cities, dict) or not cities:
        raise ValueError("WU cache has no station rows")
    invalid = [
        station for station, row in cities.items()
        if not isinstance(row, dict)
        or not row.get("target_local_date")
        or not row.get("confirm_status")
    ]
    if invalid:
        raise ValueError(f"invalid WU station rows: {','.join(sorted(invalid)[:8])}")
    statuses = Counter(str(row.get("confirm_status")) for row in cities.values())
    dates = Counter(str(row.get("target_local_date")) for row in cities.values())
    return {
        "stations": len(cities),
        "statuses": dict(sorted(statuses.items())),
        "local_dates": dict(sorted(dates.items())),
        "source_confirmed_intraday": sum(
            row.get("source_confirmed_intraday") is True
            for row in cities.values()
        ),
        "native_market_unit_preserved": sum(
            row.get("native_market_unit_preserved") is True
            for row in cities.values()
        ),
    }


def normalize_cache_market_units(
    cache: dict[str, dict[str, Any]],
    stations: dict[str, dict[str, Any]],
    source: Any,
) -> dict[str, dict[str, Any]]:
    """Replace lossy metric rows for Fahrenheit markets with native WU rows."""

    normalized: dict[str, dict[str, Any]] = {}
    for station, row in cache.items():
        config = stations.get(station) if isinstance(stations.get(station), dict) else {}
        unit = wu_market_unit(station, config)
        candidate = dict(row)
        if unit == "F":
            try:
                params = {
                    "apiKey": source.WU_HISTORY_API_KEY,
                    "icaoCode": station,
                    "units": api_units_for_market_unit(unit),
                    "language": "en-US",
                    "format": "json",
                }
                url = f"{source.WU_HISTORY_API_URL}?{urllib.parse.urlencode(params)}"
                with urllib.request.urlopen(url, timeout=20) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                candidate = source.build_wu_history_confirm_entry(
                    station,
                    config,
                    payload,
                    target_local_date=str(row.get("target_local_date") or ""),
                    now_utc=datetime.now(timezone.utc),
                )
            except Exception as exc:
                candidate.update(
                    {
                        "fallback_metric_source_summary_max_c": candidate.get(
                            "source_summary_max_c"
                        ),
                        "fallback_metric_source_summary_min_c": candidate.get(
                            "source_summary_min_c"
                        ),
                        "source_summary_max_c": None,
                        "source_summary_min_c": None,
                        "source_summary_bucket": None,
                        "source_summary_max_market_unit": None,
                        "source_summary_min_market_unit": None,
                        "source_summary_bucket_market_unit": None,
                        "source_summary_unit": "F",
                        "source_query_units": "e",
                        "source_confirmed_intraday": False,
                        "finalized": False,
                        "confirm_status": "native_market_unit_fetch_failed",
                        "native_market_unit_preserved": False,
                        "market_unit_status": "native_fetch_failed",
                        "native_fetch_error": str(exc),
                    }
                )
                normalized[station] = candidate
                continue
        normalized[station] = normalize_history_entry(
            candidate, market_unit=unit
        )
        normalized[station]["market_unit_status"] = "native_preserved"
    return normalized


def refresh(executor_root: Path, output: Path) -> dict[str, Any]:
    executor_root = executor_root.resolve()
    if not (executor_root / "polymeteo_unified.py").exists():
        raise FileNotFoundError("executor root lacks polymeteo_unified.py")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_runtime = Path(
        tempfile.mkdtemp(prefix=".wu-refresh.", dir=output.parent)
    )
    previous_runtime = os.environ.get("POLYMETEO_RUNTIME_DIR")
    try:
        os.environ["POLYMETEO_RUNTIME_DIR"] = str(temporary_runtime)
        sys.path.insert(0, str(executor_root))
        unified = importlib.import_module("polymeteo_unified")
        source = importlib.import_module("sources.project_wu_history_confirm")
        cache = source.refresh_wu_history_confirm_cache(
            unified.STATIONS,
            state={},
            force_refresh=True,
            cache_ttl_minutes=0,
        )
        raw_path = temporary_runtime / "wu_daily_history_confirm.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        if set(cache) != set(raw.get("cities") or {}):
            raise ValueError("returned WU cache differs from published temporary cache")
        normalized_cities = normalize_cache_market_units(
            dict(raw.get("cities") or {}), unified.STATIONS, source
        )
        raw["cities"] = normalized_cities
        summary = validate_cache(raw)
        payload = {
            **raw,
            "producer_schema_version": SCHEMA_VERSION,
            "producer_generated_at_utc": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "producer_summary": summary,
            "decision_influence": False,
            "safety": {
                "paper_only": True,
                "telegram_sent": False,
                "orders_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        }
        atomic_json(output, payload)
        return payload
    finally:
        if str(executor_root) in sys.path:
            sys.path.remove(str(executor_root))
        if previous_runtime is None:
            os.environ.pop("POLYMETEO_RUNTIME_DIR", None)
        else:
            os.environ["POLYMETEO_RUNTIME_DIR"] = previous_runtime
        shutil.rmtree(temporary_runtime, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--executor-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = refresh(args.executor_root, args.output)
    print(json.dumps(payload["producer_summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
