#!/usr/bin/env python3
"""Read-only fleet invariant for event source -> Transition V2 delivery.

This audit exists to prevent a source-contract success from being mistaken for
end-to-end transition readiness.  It enumerates the exact market-day contract,
classifies every event into a supported or explicitly unsupported transition
route, and joins that with the live bridge/canary and runtime identity health.
It never mutates weather, model, paper, owner, order, risk or live state.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.event_source_authority_v1 import exact_event_source_authority


SCHEMA_VERSION = "transition_source_fleet_health_v1"
EXPECTED_SOURCE_CONTRACT = (
    "/opt/weather-hunt/state/server68/outputs/"
    "settlement_source_identity_runtime_v1/latest.json"
)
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


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def _target_date(contract: dict[str, Any], requested: str | None) -> str:
    if requested:
        return requested
    dates = [str(value) for value in contract.get("target_dates") or [] if value]
    today = datetime.now(timezone.utc).date().isoformat()
    if today in dates:
        return today
    return sorted(dates)[-1] if dates else today


def _route(provider: str, unit: str) -> tuple[str, str, str]:
    if provider == "NOAA_WRH" and unit == "C":
        return (
            "NOAA_WRH_C_EXACT_NEXT_TRANSITION_V2",
            "SUPPORTED",
            "dynamic_event_authority_to_station_max_jump_bridge",
        )
    if provider == "NOAA_WRH" and unit == "F":
        return (
            "NOAA_WRH_F_RANGE_TRANSITION",
            "EXPLICIT_UNSUPPORTED",
            "fahrenheit_range_semantics_not_implemented",
        )
    if provider == "WU":
        return (
            "WU_SEPARATE_SOURCE_CONTOUR",
            "OBSERVATION_ONLY",
            "not_connected_to_noaa_station_max_jump_transition_bridge",
        )
    if provider == "HKO":
        return (
            "HKO_SEPARATE_SOURCE_CONTOUR",
            "OBSERVATION_ONLY",
            "not_connected_to_noaa_station_max_jump_transition_bridge",
        )
    return "UNASSIGNED", "BROKEN", "provider_route_unassigned"


def build_report(
    *,
    contract: dict[str, Any],
    bridge: dict[str, Any],
    canary: dict[str, Any],
    topology: dict[str, Any],
    identity: dict[str, Any],
    target_date: str | None = None,
) -> dict[str, Any]:
    date = _target_date(contract, target_date)
    rows = [
        row
        for row in contract.get("rows") or []
        if isinstance(row, dict) and str(row.get("local_date") or "") == date
    ]
    market_rows: list[dict[str, Any]] = []
    exact_keys: set[tuple[str, str]] = set()
    duplicate_keys: set[tuple[str, str]] = set()
    source_identity_unproven = 0
    supported = 0
    explicit_unsupported = 0
    observation_only = 0
    broken_routes = 0
    provider_counts: dict[str, int] = {}
    unit_counts: dict[str, int] = {}

    for row in sorted(rows, key=lambda item: str(item.get("event_slug") or "")):
        station = str(row.get("icao") or "").upper()
        key = (station, date)
        if key in exact_keys:
            duplicate_keys.add(key)
        exact_keys.add(key)
        authority, authority_reason = exact_event_source_authority(
            contract, station=station, local_date=date,
        )
        provider = str((authority or {}).get("provider") or "UNPROVEN")
        unit = str((authority or {}).get("market_unit") or row.get("market_unit") or "")
        if authority is None:
            source_identity_unproven += 1
            route, route_status, reason = "UNASSIGNED", "BROKEN", authority_reason
        else:
            route, route_status, reason = _route(provider, unit)
        provider_counts[provider] = provider_counts.get(provider, 0) + 1
        unit_counts[unit or "UNKNOWN"] = unit_counts.get(unit or "UNKNOWN", 0) + 1
        if route_status == "SUPPORTED":
            supported += 1
        elif route_status == "EXPLICIT_UNSUPPORTED":
            explicit_unsupported += 1
        elif route_status == "OBSERVATION_ONLY":
            observation_only += 1
        else:
            broken_routes += 1
        market_rows.append({
            "station": station,
            "city": row.get("city"),
            "local_date": date,
            "event_slug": row.get("event_slug"),
            "provider": provider,
            "market_unit": unit,
            "source_identity": "PROVEN" if authority is not None else "UNPROVEN",
            "transition_route": route,
            "transition_route_status": route_status,
            "reason": reason,
        })

    source_contract_proven = bool(
        contract.get("publication_status") == "PUBLISHED"
        and isinstance(contract.get("summary"), dict)
        and contract["summary"].get("source_contract_coverage_status") == "PROVEN"
    )
    bridge_binding_proven = bridge.get("source_contract_path") == EXPECTED_SOURCE_CONTRACT
    bridge_gaps = int(bridge.get("intake_delivery_gaps") or 0)
    canary_gaps = int(canary.get("delivery_gaps") or 0)
    runtime_topology_proven = topology.get("status") == "PROVEN"
    runtime_identity_proven = identity.get("status") == "PROVEN"
    hard_failures: list[str] = []
    if not source_contract_proven:
        hard_failures.append("source_contract_not_proven")
    if source_identity_unproven:
        hard_failures.append("exact_source_identity_unproven")
    if duplicate_keys:
        hard_failures.append("duplicate_station_day_contract")
    if broken_routes:
        hard_failures.append("provider_route_unassigned")
    if not bridge_binding_proven:
        hard_failures.append("bridge_not_bound_to_canonical_source_contract")
    if bridge_gaps:
        hard_failures.append("source_bridge_delivery_gap")
    if canary_gaps:
        hard_failures.append("transition_canary_delivery_gap")
    if not runtime_topology_proven:
        hard_failures.append("runtime_topology_not_proven")
    if not runtime_identity_proven:
        hard_failures.append("runtime_identity_not_proven")

    uncovered = explicit_unsupported + observation_only
    if hard_failures:
        status, health = "BROKEN", "RED"
    elif uncovered:
        status, health = "NEEDS_COVERAGE", "AMBER"
    else:
        status, health = "PROVEN", "GREEN"
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "target_date": date,
        "status": status,
        "health": health,
        "summary": {
            "market_events_checked": len(rows),
            "source_identity_proven": len(rows) - source_identity_unproven,
            "source_identity_unproven": source_identity_unproven,
            "transition_routes_supported": supported,
            "transition_routes_explicit_unsupported": explicit_unsupported,
            "transition_routes_observation_only": observation_only,
            "transition_routes_broken": broken_routes,
            "transition_routes_uncovered_total": uncovered,
            "provider_counts": provider_counts,
            "unit_counts": unit_counts,
            "bridge_intake_delivery_gaps": bridge_gaps,
            "canary_delivery_gaps": canary_gaps,
            "duplicate_station_days": len(duplicate_keys),
        },
        "checks": {
            "source_contract_proven": source_contract_proven,
            "bridge_binding_proven": bridge_binding_proven,
            "runtime_topology_proven": runtime_topology_proven,
            "runtime_identity_proven": runtime_identity_proven,
            "hard_failures": hard_failures,
        },
        "market_rows": market_rows,
        "safety": dict(SAFETY),
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Transition source fleet health V1",
        "",
        f"- Date: `{report['target_date']}`",
        f"- Health: **{report['health']} / {report['status']}**",
        f"- Markets checked: **{summary['market_events_checked']}**",
        f"- Supported transition routes: **{summary['transition_routes_supported']}**",
        f"- Explicitly unsupported: **{summary['transition_routes_explicit_unsupported']}**",
        f"- Observation-only provider routes: **{summary['transition_routes_observation_only']}**",
        f"- Delivery gaps: **{summary['bridge_intake_delivery_gaps'] + summary['canary_delivery_gaps']}**",
        "",
        "| Station | City | Provider | Unit | Source | Transition route | Reason |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in report["market_rows"]:
        lines.append(
            f"| {row['station']} | {row.get('city') or ''} | {row['provider']} | "
            f"{row['market_unit']} | {row['source_identity']} | "
            f"{row['transition_route_status']} | {row['reason']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-contract", type=Path, required=True)
    parser.add_argument("--source-bridge-state", type=Path, required=True)
    parser.add_argument("--canary-report", type=Path, required=True)
    parser.add_argument("--runtime-topology", type=Path, required=True)
    parser.add_argument("--runtime-identity", type=Path, required=True)
    parser.add_argument("--target-date")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    args = parser.parse_args()
    report = build_report(
        contract=read_json(args.source_contract),
        bridge=read_json(args.source_bridge_state),
        canary=read_json(args.canary_report),
        topology=read_json(args.runtime_topology),
        identity=read_json(args.runtime_identity),
        target_date=args.target_date,
    )
    atomic_json(args.output_json, report)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    # Publishing RED is a successful observer action.  Returning non-zero here
    # would make runtime topology consume this observer's own alarm as a unit
    # failure, creating a circular RED latch.  Alert consumers must read the
    # report status; systemd failure remains reserved for inability to publish.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
