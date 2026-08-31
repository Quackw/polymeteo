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
FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID = (
    "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
)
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


def _target_dates(contract: dict[str, Any], requested: str | None) -> list[str]:
    if requested:
        return [requested]
    dates = [str(value) for value in contract.get("target_dates") or [] if value]
    today = datetime.now(timezone.utc).date().isoformat()
    ordered = sorted(set(dates))
    current_and_future = [value for value in ordered if value >= today]
    if current_and_future:
        return current_and_future[:2]
    return ordered[-2:] if ordered else [today]


def _closeout_kind(provider: str) -> str | None:
    return {
        "NOAA_WRH": "noaa_wrh_timeseries",
        "WU": "wu_daily_history",
        "HKO": "hko_daily_extract",
    }.get(provider)


def _route(
    provider: str,
    unit: str,
    supported_providers: set[str],
    *,
    fahrenheit_interval_route_proven: bool = False,
) -> tuple[str, str, str]:
    if provider == "NOAA_WRH" and unit == "C":
        return (
            "NOAA_WRH_C_EXACT_NEXT_TRANSITION_V2",
            "SUPPORTED",
            "dynamic_event_authority_to_station_max_jump_bridge",
        )
    if provider == "NOAA_WRH" and unit == "F":
        if fahrenheit_interval_route_proven:
            return (
                "NOAA_WRH_F_MARKET_INTERVAL_TRANSITION_V2",
                "SUPPORTED",
                "proven_market_interval_roster_to_station_max_jump_bridge",
            )
        return (
            "NOAA_WRH_F_RANGE_TRANSITION",
            "EXPLICIT_UNSUPPORTED",
            "fahrenheit_range_semantics_not_implemented",
        )
    if provider == "WU" and provider in supported_providers and unit == "C":
        return (
            "WU_EXACT_SETTLEMENT_SOURCE_TRANSITION_V2",
            "SUPPORTED",
            "exact_event_authority_to_wu_intraday_high_water_bridge",
        )
    if provider == "WU":
        return (
            "WU_SEPARATE_SOURCE_CONTOUR",
            "OBSERVATION_ONLY",
            "not_connected_to_noaa_station_max_jump_transition_bridge",
        )
    if provider == "HKO" and provider in supported_providers and unit == "C":
        return (
            "HKO_OFFICIAL_RUNNING_MAX_TRANSITION_V2",
            "SUPPORTED",
            "exact_event_authority_to_hko_official_high_water_bridge",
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
    observations: dict[str, Any] | None = None,
    closeouts: dict[str, Any] | None = None,
    frozen_profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    dates = _target_dates(contract, target_date)
    rows = [
        row
        for row in contract.get("rows") or []
        if isinstance(row, dict) and str(row.get("local_date") or "") in dates
    ]
    observation_keys = {
        (
            str((item.get("weather") or {}).get("settlement_station")
                or item.get("icao") or "").upper(),
            str(item.get("local_date") or ""),
        )
        for item in (observations or {}).get("events", [])
        if isinstance(item, dict)
    }
    closeout_passports = (
        (closeouts or {}).get("passports")
        if isinstance((closeouts or {}).get("passports"), dict)
        else {}
    )
    model_coverage_enabled = frozen_profiles is not None
    history_stations = {
        str(item.get("station") or "").upper()
        for item in (frozen_profiles or {}).get("daily_profiles", [])
        if isinstance(item, dict) and item.get("station")
    }
    legacy_mismatches = {
        (str(item.get("station") or "").upper(), str(item.get("market_date") or ""))
        for item in (((closeouts or {}).get("summary") or {}).get(
            "event_source_binding", {}
        ).get("legacy_finalized_source_mismatches", []))
        if isinstance(item, dict)
    }
    market_rows: list[dict[str, Any]] = []
    exact_keys: set[tuple[str, str]] = set()
    duplicate_keys: set[tuple[str, str]] = set()
    source_identity_unproven = 0
    supported = 0
    explicit_unsupported = 0
    observation_only = 0
    broken_routes = 0
    future_events_not_listed = 0
    model_context_supported = 0
    model_context_missing = 0
    provider_counts: dict[str, int] = {}
    unit_counts: dict[str, int] = {}
    supported_providers = {
        str(value).upper() for value in bridge.get("provider_routes_supported") or []
        if str(value)
    }
    fahrenheit_interval_route_proven = bool(
        bridge.get("fahrenheit_interval_route_boundary_id")
        == FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID
        and bridge.get("fahrenheit_interval_route_status") == "PROVEN"
        and int(bridge.get("fahrenheit_station_days_seen") or 0) > 0
        and int(bridge.get("intake_delivery_gaps") or 0) == 0
    )

    for row in sorted(rows, key=lambda item: str(item.get("event_slug") or "")):
        station = str(row.get("icao") or "").upper()
        date = str(row.get("local_date") or "")
        key = (station, date)
        if key in exact_keys:
            duplicate_keys.add(key)
        exact_keys.add(key)
        event_not_listed = row.get("event_found") is not True
        is_future_event = date > datetime.now(timezone.utc).date().isoformat()
        authority, authority_reason = exact_event_source_authority(
            contract, station=station, local_date=date,
        )
        provider = str((authority or {}).get("provider") or "UNPROVEN")
        unit = str((authority or {}).get("market_unit") or row.get("market_unit") or "")
        if event_not_listed and is_future_event:
            # A configured city without a published tomorrow market is a
            # visible coverage gap, not a broken source identity.  It becomes
            # a hard failure if the local market date arrives and the event is
            # still absent.
            provider = "NOT_LISTED"
            source_identity = "NOT_APPLICABLE"
            route, route_status, reason = (
                "EVENT_NOT_LISTED_YET",
                "OBSERVATION_ONLY",
                "future_market_event_not_published",
            )
            future_events_not_listed += 1
        elif authority is None:
            source_identity_unproven += 1
            source_identity = "UNPROVEN"
            route, route_status, reason = "UNASSIGNED", "BROKEN", authority_reason
        else:
            source_identity = "PROVEN"
            route, route_status, reason = _route(
                provider,
                unit,
                supported_providers,
                fahrenheit_interval_route_proven=(
                    fahrenheit_interval_route_proven
                ),
            )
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
        if not model_coverage_enabled:
            model_context_status = "NOT_CHECKED"
            model_context_reason = "FROZEN_PROFILES_NOT_PROVIDED"
        elif route_status == "SUPPORTED" and station in history_stations:
            model_context_status = "PROVEN"
            model_context_reason = "FROZEN_PRIOR_STATION_HISTORY_AVAILABLE"
            model_context_supported += 1
        elif route_status == "SUPPORTED":
            model_context_status = "NEEDS_COVERAGE"
            model_context_reason = "NO_PRIOR_CAUSAL_STATION_DAYS"
            model_context_missing += 1
        else:
            model_context_status = "ROUTE_NOT_SUPPORTED"
            model_context_reason = "TRANSITION_ROUTE_NOT_SUPPORTED"
        passport = closeout_passports.get(f"{station}|{date}")
        expected_closeout_kind = _closeout_kind(provider)
        actual_closeout_kind = (
            passport.get("source_kind") if isinstance(passport, dict) else None
        )
        if passport is None:
            closeout_binding = "NOT_DUE_OR_NOT_REGISTERED"
        elif actual_closeout_kind == expected_closeout_kind:
            closeout_binding = "EXACT_MATCH"
        elif key in legacy_mismatches:
            closeout_binding = "LEGACY_PREBOUNDARY_FINAL_PRESERVED"
        else:
            closeout_binding = "BROKEN_SOURCE_MISMATCH"
        market_rows.append({
            "station": station,
            "city": row.get("city"),
            "local_date": date,
            "event_slug": row.get("event_slug"),
            "provider": provider,
            "market_unit": unit,
            "source_identity": source_identity,
            "transition_route": route,
            "transition_route_status": route_status,
            "reason": reason,
            "chain": {
                "event": "PROVEN" if authority is not None else "NO_EVIDENCE",
                "source": "PROVEN" if authority is not None else "NO_EVIDENCE",
                "observation": (
                    "PRESENT" if key in observation_keys else "NOT_PRESENT"
                ),
                "reached": (
                    "AWAITING_CAUSAL_STEP"
                    if route_status == "SUPPORTED" else "ROUTE_NOT_SUPPORTED"
                ),
                "atomic": "AWAITING_CAUSAL_STEP",
                "request": "AWAITING_CAUSAL_STEP",
                "card": "AWAITING_CAUSAL_STEP",
                "model": model_context_status,
                "token_book": "AWAITING_CAUSAL_STEP",
                "entry": "AWAITING_DECISION",
                "lifecycle": "NO_POSITION_OR_NOT_JOINED",
                "settlement": (
                    str(passport.get("status") or "NO_EVIDENCE")
                    if isinstance(passport, dict) else "NOT_DUE"
                ),
            },
            "closeout_source_binding": closeout_binding,
            "closeout_expected_source_kind": expected_closeout_kind,
            "closeout_actual_source_kind": actual_closeout_kind,
            "model_context_status": model_context_status,
            "model_context_reason": model_context_reason,
        })

    source_contract_proven = bool(
        contract.get("publication_status") == "PUBLISHED"
        and isinstance(contract.get("summary"), dict)
        and contract["summary"].get("source_contract_coverage_status") == "PROVEN"
    )
    bridge_binding_proven = bridge.get("source_contract_path") == EXPECTED_SOURCE_CONTRACT
    bridge_gaps = int(bridge.get("intake_delivery_gaps") or 0)
    canary_gaps = int(canary.get("delivery_gaps") or 0)
    canary_historical_latency_over_sla = int(
        canary.get("causal_latency_over_300s") or 0
    )
    latency_boundary_id = canary.get("causal_latency_evaluation_boundary_id")
    canary_latency_over_sla = int((
        canary.get("post_latency_boundary_over_300s")
        if latency_boundary_id else canary_historical_latency_over_sla
    ) or 0)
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
    if canary_latency_over_sla:
        hard_failures.append("transition_causal_latency_sla_breached")
    if not runtime_topology_proven:
        hard_failures.append("runtime_topology_not_proven")
    if not runtime_identity_proven:
        hard_failures.append("runtime_identity_not_proven")
    closeout_broken = sum(
        row["closeout_source_binding"] == "BROKEN_SOURCE_MISMATCH"
        for row in market_rows
    )
    if closeout_broken:
        hard_failures.append("closeout_event_source_contract_mismatch")

    uncovered = explicit_unsupported + observation_only + model_context_missing
    if hard_failures:
        status, health = "BROKEN", "RED"
    elif uncovered:
        status, health = "NEEDS_COVERAGE", "AMBER"
    else:
        status, health = "PROVEN", "GREEN"
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "target_date": dates[0],
        "target_dates": dates,
        "status": status,
        "health": health,
        "summary": {
            "market_events_checked": len(rows),
            "source_identity_proven": (
                len(rows) - source_identity_unproven - future_events_not_listed
            ),
            "source_identity_unproven": source_identity_unproven,
            "transition_routes_supported": supported,
            "transition_routes_explicit_unsupported": explicit_unsupported,
            "transition_routes_observation_only": observation_only,
            "transition_routes_broken": broken_routes,
            "future_events_not_listed": future_events_not_listed,
            "transition_routes_uncovered_total": uncovered,
            "model_context_supported": model_context_supported,
            "model_context_missing": model_context_missing,
            "provider_counts": provider_counts,
            "unit_counts": unit_counts,
            "bridge_intake_delivery_gaps": bridge_gaps,
            "provider_route_boundary_id": bridge.get(
                "provider_route_boundary_id"
            ),
            "fahrenheit_interval_route_boundary_id": bridge.get(
                "fahrenheit_interval_route_boundary_id"
            ),
            "fahrenheit_interval_route_status": bridge.get(
                "fahrenheit_interval_route_status"
            ),
            "canary_delivery_gaps": canary_gaps,
            "canary_causal_latency_over_300s": canary_latency_over_sla,
            "canary_causal_latency_status": (
                canary.get("post_latency_boundary_status")
                if latency_boundary_id else canary.get("causal_latency_status")
            ),
            "canary_causal_latency_boundary_id": latency_boundary_id,
            "canary_post_boundary_measured_cards": int(
                canary.get("post_latency_boundary_measured_cards") or 0
            ),
            "canary_historical_latency_over_300s": (
                canary_historical_latency_over_sla
            ),
            "duplicate_station_days": len(duplicate_keys),
            "dates_checked": {
                value: sum(row["local_date"] == value for row in market_rows)
                for value in dates
            },
            "observations_present": sum(
                row["chain"]["observation"] == "PRESENT" for row in market_rows
            ),
            "closeout_source_mismatches": closeout_broken,
            "legacy_preboundary_closeouts_preserved": sum(
                row["closeout_source_binding"]
                == "LEGACY_PREBOUNDARY_FINAL_PRESERVED"
                for row in market_rows
            ),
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
        f"- Dates: `{', '.join(report.get('target_dates') or [report['target_date']])}`",
        f"- Health: **{report['health']} / {report['status']}**",
        f"- Markets checked: **{summary['market_events_checked']}**",
        f"- Supported transition routes: **{summary['transition_routes_supported']}**",
        f"- Explicitly unsupported: **{summary['transition_routes_explicit_unsupported']}**",
        f"- Observation-only provider routes: **{summary['transition_routes_observation_only']}**",
        f"- Supported routes with frozen station history: **{summary['model_context_supported']}**",
        f"- Supported routes missing frozen station history: **{summary['model_context_missing']}**",
        f"- Delivery gaps: **{summary['bridge_intake_delivery_gaps'] + summary['canary_delivery_gaps']}**",
        "",
        "| Date | Station | City | Provider | Unit | Source | Transition route | Model context | Closeout | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in report["market_rows"]:
        lines.append(
            f"| {row['local_date']} | {row['station']} | {row.get('city') or ''} | {row['provider']} | "
            f"{row['market_unit']} | {row['source_identity']} | "
            f"{row['transition_route_status']} | {row['model_context_status']} | "
            f"{row['closeout_source_binding']} | {row['reason']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-contract", type=Path, required=True)
    parser.add_argument("--source-bridge-state", type=Path, required=True)
    parser.add_argument("--canary-report", type=Path, required=True)
    parser.add_argument("--runtime-topology", type=Path, required=True)
    parser.add_argument("--runtime-identity", type=Path, required=True)
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--official-closeouts", type=Path)
    parser.add_argument("--frozen-profiles", type=Path)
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
        observations=read_json(args.observations) if args.observations else {},
        closeouts=read_json(args.official_closeouts) if args.official_closeouts else {},
        frozen_profiles=read_json(args.frozen_profiles) if args.frozen_profiles else {},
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
