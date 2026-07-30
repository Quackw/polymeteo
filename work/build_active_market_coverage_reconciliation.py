#!/usr/bin/env python3
"""Reconcile active weather markets with runtime, source and book collectors."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def stations(payload: dict[str, Any]) -> set[str]:
    return {str(row.get("station") or "").upper() for row in payload.get("rows", []) if row.get("station")}


def runtime_source_stations(runtime: dict[str, Any]) -> set[str]:
    """Return cities with an actually persisted intraday weather source.

    The settlement-alignment report is deliberately sparse: it audits only the
    current priority board.  It must not be used as the operational source
    registry for every active market.
    """
    covered: set[str] = set()
    for station, state in runtime.items():
        if not isinstance(state, dict):
            continue
        metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
        has_persisted_source = bool(
            metar.get("source")
            or metar.get("raw")
            or state.get("last_good_metar_source")
            or qc.get("wu_present") is True
            or qc.get("pws_present") is True
            or qc.get("metar_parse_ok") is True
        )
        if has_persisted_source:
            covered.add(str(station).upper())
    return covered


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def build(root: Path, outputs: Path, date: str) -> dict[str, Any]:
    ladder = read_json(outputs / f"polymarket_day_ladder_replay_{date}.json")
    source = read_json(outputs / f"settlement_source_alignment_audit_{date}.json")
    execution = read_json(outputs / f"weather_execution_snapshot_{date}.json")
    runtime = read_json(outputs / "weather_day_state_full_shadow.json")
    quarantine = read_json(root / "config" / "coverage_quarantine.json")

    active = stations(ladder)
    official_source_contract_stations = stations(source)
    execution_stations = stations(execution)
    runtime_stations = {str(key).upper() for key in runtime}
    source_stations = runtime_source_stations(runtime)
    quarantined = set(quarantine) & active

    runtime_missing = sorted(active - runtime_stations)
    source_missing = sorted(active - source_stations)
    # The execution snapshot is intentionally sparse: it contains only cities
    # where a strategy produced an executable candidate.  Absence there is not
    # a data-coverage failure.  A candidate for a non-active city is a real
    # topology error, however, and must fail the reconciliation.
    execution_outside_active = sorted(execution_stations - active)
    unresolved = sorted((set(runtime_missing) | set(source_missing) | set(execution_outside_active)) - quarantined)
    discovered_only = sorted(active - runtime_stations - quarantined)
    status = "PASS" if active and not unresolved else "BROKEN"

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "date": date,
        "summary": {
            "status": status,
            "active_market_cities": len(active),
            "runtime_cities": len(active & runtime_stations),
            "source_cities": len(active & source_stations),
            "official_source_contract_cities": len(active & official_source_contract_stations),
            "strategy_candidate_cities": len(active & execution_stations),
            "explicit_quarantines": len(quarantined),
            "unresolved_gaps": len(unresolved),
        },
        "gaps": {
            "discovered_only": discovered_only,
            "runtime_missing": runtime_missing,
            "source_missing": source_missing,
            "official_source_contract_missing": sorted(active - official_source_contract_stations),
            "strategy_candidates": sorted(active & execution_stations),
            "execution_outside_active": execution_outside_active,
            "unresolved": unresolved,
        },
        "quarantines": {key: quarantine[key] for key in sorted(quarantined)},
        "policy": (
            "every active city needs runtime and persisted intraday source coverage; "
            "the sparse settlement-contract audit is reported separately; "
            "execution snapshots are sparse strategy candidates"
        ),
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    s = report["summary"]
    lines = [
        "# Active Market Coverage Reconciliation", "",
        f"- Status: **{s['status']}**",
        f"- Active markets: **{s['active_market_cities']}**",
        f"- Runtime: **{s['runtime_cities']}**",
        f"- Persisted intraday source: **{s['source_cities']}**",
        f"- Audited official settlement contract: **{s['official_source_contract_cities']}**",
        f"- Strategy candidates with execution snapshots: **{s['strategy_candidate_cities']}**",
        f"- Explicit quarantines: **{s['explicit_quarantines']}**",
        f"- Unresolved gaps: **{s['unresolved_gaps']}**", "",
    ]
    for name, values in report["gaps"].items():
        lines.append(f"- `{name}`: {', '.join(values) if values else 'none'}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    args = parser.parse_args()
    report = build(args.root, args.outputs, args.date)
    atomic_json(args.outputs / "ACTIVE_MARKET_COVERAGE_RECONCILIATION.json", report)
    write_markdown(args.outputs / "ACTIVE_MARKET_COVERAGE_RECONCILIATION.md", report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
