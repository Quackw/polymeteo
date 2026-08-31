#!/usr/bin/env python3
"""Collect natural, read-only Transition V2 Canary 1 cards after a boundary."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_canary_readiness_v2 import build_canary1_card
from core.transition_canary_readiness_v2 import CARD_SCHEMA
from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from core.transition_dataset_v2 import parse_time
from core.transition_weather_decision_v2 import build_shadow_weather_decision
from work.run_transition_shadow_observer_v1 import (
    append_jsonl,
    atomic_json,
    discover,
    read_bundle,
    read_journal,
    read_json,
    ATTEMPT_SCHEMA,
    pinned_bundle,
    sha256_json,
)


REPORT_SCHEMA = "transition_v2_canary1_observer_report_v1"
INCREMENTAL_STATE_SCHEMA = "transition_v2_canary1_incremental_state_v1"
FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID = (
    "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
)
FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC = datetime(
    2026, 8, 28, 14, 15, tzinfo=timezone.utc,
)


def _card_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict) and value.get("canary_card_id"):
                rows.append(value)
    return rows


def _load_incremental_state(
    path: Path | None, *, boundary_id: str, boundary_utc: str,
) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        value = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    if (
        value.get("schema_version") != INCREMENTAL_STATE_SCHEMA
        or value.get("forward_boundary_id") != boundary_id
        or value.get("forward_boundary_utc") != boundary_utc
        or not isinstance(value.get("bundle_index"), dict)
    ):
        return {}
    return value


def _index_atomic_bundles(
    *, bundle_roots: Iterable[Path], boundary: dict[str, Any],
    state_path: Path | None, retain_request_ids: set[str],
) -> tuple[
    list[Path], dict[str, Path], list[dict[str, Any]], int,
    dict[str, Any], dict[Path, dict[str, Any]], int, int,
]:
    discovered = discover(
        bundle_roots, source_mtime_after_utc=boundary["activated_at_utc"],
    )
    previous = _load_incremental_state(
        state_path,
        boundary_id=str(boundary.get("boundary_id") or ""),
        boundary_utc=str(boundary.get("activated_at_utc") or ""),
    )
    previous_index = previous.get("bundle_index") or {}
    current_index: dict[str, Any] = {}
    fresh_bundles: dict[Path, dict[str, Any]] = {}
    paths: list[Path] = []
    by_request: dict[str, Path] = {}
    valid_atomic_rows: list[dict[str, Any]] = []
    excluded = 0
    cache_hits = 0
    cache_misses = 0
    activated = parse_time(boundary.get("activated_at_utc"))
    for path in discovered:
        stat = path.stat()
        key = str(path.resolve())
        cached = previous_index.get(key)
        if (
            isinstance(cached, dict)
            and cached.get("mtime_ns") == stat.st_mtime_ns
            and cached.get("size_bytes") == stat.st_size
        ):
            row = cached
            cache_hits += 1
        else:
            bundle = read_bundle(path)
            if path.parent.name in retain_request_ids:
                fresh_bundles[path] = bundle
            request = bundle.get("request") or {}
            validation = bundle.get("validation") or {}
            request_captured = parse_time(
                request.get("request_captured_at_utc")
                or request.get("captured_at_utc")
            )
            eligible = bool(
                request_captured is not None
                and activated is not None
                and request_captured >= activated
            )
            valid_atomic_row = None
            if (
                eligible
                and validation.get("status") == "PROVEN"
                and not validation.get("reasons")
                and request.get("transition_event_id")
            ):
                valid_atomic_row = {
                    "transition_event_id": str(request.get("transition_event_id")),
                    "source_request_id": str(request.get("request_id") or ""),
                    "station": request.get("station"),
                    "local_date": request.get("local_date"),
                    "reached_temperature": request.get("reached_temperature"),
                    "target_temperature": request.get("target_temperature"),
                }
            row = {
                "mtime_ns": stat.st_mtime_ns,
                "size_bytes": stat.st_size,
                "eligible": eligible,
                "lookup_request_id": path.parent.name,
                "valid_atomic_row": valid_atomic_row,
            }
            cache_misses += 1
        current_index[key] = row
        if not row.get("eligible"):
            excluded += 1
            continue
        paths.append(path)
        by_request[str(row.get("lookup_request_id") or path.parent.name)] = path
        valid_row = row.get("valid_atomic_row")
        if isinstance(valid_row, dict):
            valid_atomic_rows.append(valid_row)
    state = {
        "schema_version": INCREMENTAL_STATE_SCHEMA,
        "forward_boundary_id": boundary.get("boundary_id"),
        "forward_boundary_utc": boundary.get("activated_at_utc"),
        "bundle_index": current_index,
    }
    return (
        paths, by_request, valid_atomic_rows, excluded, state,
        fresh_bundles, cache_hits, cache_misses,
    )


def run(
    *, bundle_roots: Iterable[Path], receipt_journal: Path,
    registry_path: Path, execution_contract_path: Path,
    value_policy_path: Path, boundary_path: Path,
    weather_journal_path: Path, card_journal_path: Path, report_path: Path,
    recorded_at_utc: str | None = None,
    source_bridge_state_path: Path | None = None,
    incremental_state_path: Path | None = None,
) -> dict[str, Any]:
    registry = read_json(registry_path)
    execution_contract = read_json(execution_contract_path)
    value_policy = read_json(value_policy_path)
    boundary = read_json(boundary_path)
    activated = parse_time(boundary.get("activated_at_utc"))
    recorded = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    if (
        boundary.get("schema_version")
        != "transition_v2_canary1_forward_boundary_v1"
        or activated is None
        or parse_time(recorded) is None
        or (boundary.get("safety") or {}).get("decision_influence") is not False
        or (boundary.get("safety") or {}).get("paper_entry_allowed") is not False
    ):
        raise ValueError("CANARY1_FORWARD_BOUNDARY_INVALID")

    receipts = [
        row for row in read_journal(receipt_journal)
        if row.get("status") in {"SCORED", "REJECTED"}
        and (parse_time(row.get("observer_recorded_at_utc")) or activated) >= activated
    ]
    previous_cards = _card_rows(card_journal_path)
    current_cards = [
        row for row in previous_cards
        if row.get("schema_version") == CARD_SCHEMA
        and row.get("forward_boundary_id") == boundary.get("boundary_id")
    ]
    known_receipts = {
        str(row.get("shadow_observation_id")) for row in current_cards
    }
    retain_request_ids = {
        str(row.get("source_request_id") or "")
        for row in receipts
        if str(row.get("shadow_observation_id") or "") not in known_receipts
        and row.get("source_request_id")
    }
    (
        paths, by_request, valid_atomic_rows,
        atomic_bundles_excluded_by_request_boundary, incremental_state,
        fresh_bundles, bundle_index_cache_hits, bundle_index_cache_misses,
    ) = _index_atomic_bundles(
        bundle_roots=bundle_roots, boundary=boundary,
        state_path=incremental_state_path,
        retain_request_ids=retain_request_ids,
    )
    weather_rows: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for receipt in receipts:
        observation_id = str(receipt.get("shadow_observation_id") or "")
        if observation_id in known_receipts:
            continue
        source_request_id = str(receipt.get("source_request_id") or "")
        attempt = receipt.get("source_attempt") or {}
        pinned = attempt.get("schema_version") == ATTEMPT_SCHEMA
        path = (
            pinned_bundle(receipt_journal, str(receipt.get("source_bundle_sha256") or ""))
            if pinned else by_request.get(source_request_id)
        )
        if path is None:
            diagnostics.append({
                "shadow_observation_id": observation_id,
                "reason_code": "CANARY1_SOURCE_BUNDLE_PATH_NOT_FOUND",
            })
            continue
        try:
            bundle = fresh_bundles.get(path) or read_bundle(path)
            if pinned and sha256_json(bundle) != receipt.get("source_bundle_sha256"):
                raise ValueError("CANARY1_PINNED_SOURCE_HASH_MISMATCH")
        except (OSError, ValueError) as error:
            diagnostics.append({"shadow_observation_id": observation_id,
                                "reason_code": "CANARY1_PINNED_SOURCE_UNAVAILABLE",
                                "error_type": type(error).__name__})
            continue
        adapted = adapt_station_max_jump_bundle(bundle)
        decisions = []
        try:
            if adapted.row is None:
                raise ValueError(adapted.reason_code)
            for probability in receipt.get("probability_outputs") or []:
                decisions.append(build_shadow_weather_decision(
                    adapted.row, probability, heating_state="HEATING_CONFIRMED",
                ))
        except ValueError as error:
            diagnostics.append({
                "shadow_observation_id": observation_id,
                "reason_code": str(error),
            })
        card = build_canary1_card(
            bundle, receipt, registry, weather_decisions=decisions,
            execution_contract=execution_contract, value_policy=value_policy,
        )
        card["forward_boundary_id"] = boundary.get("boundary_id")
        card["forward_boundary_utc"] = boundary.get("activated_at_utc")
        card["observer_recorded_at_utc"] = recorded
        if pinned:
            card["source_attempt"] = {
                key: attempt.get(key) for key in (
                    "schema_version", "number", "previous_shadow_observation_id",
                    "first_observer_recorded_at_utc",
                )
            }
        cards.append(card)
        weather_rows.extend(decisions)
        known_receipts.add(observation_id)

    append_jsonl(weather_journal_path, weather_rows)
    append_jsonl(card_journal_path, cards)
    all_cards = previous_cards + cards
    current_cards = current_cards + cards
    proven = [row for row in current_cards if row.get("status") == "PROVEN"]
    valid_atomic = {
        row["transition_event_id"]: row for row in valid_atomic_rows
    }
    request_ids = {
        str(row.get("transition_event_id") or "")
        for row in receipts
        if row.get("transition_event_id")
    }
    card_ids = {
        str(row.get("transition_event_id") or "")
        for row in current_cards
        if row.get("transition_event_id")
    }
    downstream_delivery_gaps = [
        {
            **row,
            "reason_code": (
                "TRANSITION_REQUEST_MISSING"
                if transition_id not in request_ids
                else "TRANSITION_CARD_MISSING"
            ),
        }
        for transition_id, row in sorted(valid_atomic.items())
        if transition_id not in request_ids or transition_id not in card_ids
    ]
    # A first failed card must not hide a missing card for a later attempt.
    missing_transition_ids = {
        row["transition_event_id"] for row in downstream_delivery_gaps
    }
    attempt_delivery_gaps = [
        {"source_request_id": row.get("source_request_id"),
         "transition_event_id": row.get("transition_event_id"),
         "shadow_observation_id": row.get("shadow_observation_id"),
         "reason_code": "TRANSITION_ATTEMPT_CARD_MISSING"}
        for row in receipts
        if (row.get("source_attempt") or {}).get("schema_version") == ATTEMPT_SCHEMA
        and row.get("shadow_observation_id") not in known_receipts
    ]
    downstream_delivery_gaps.extend(
        row for row in attempt_delivery_gaps
        if row.get("transition_event_id") not in missing_transition_ids
    )
    source_bridge = (
        read_json(source_bridge_state_path)
        if source_bridge_state_path is not None else {}
    )
    source_bridge_updated = parse_time(source_bridge.get("updated_at_utc"))
    source_bridge_in_boundary = bool(
        source_bridge.get("schema_version") == "station_max_jump_source_bridge_v1"
        and source_bridge_updated is not None
        and source_bridge_updated >= activated
    )
    upstream_delivery_gaps = (
        source_bridge.get("intake_delivery_gap_rows") or []
        if source_bridge_in_boundary else []
    )
    upstream_delivery_gaps = [
        {**row, "delivery_stage": "source_bridge_intake"}
        for row in upstream_delivery_gaps
        if isinstance(row, dict)
    ]
    delivery_gaps = downstream_delivery_gaps + upstream_delivery_gaps
    measured_latencies = [
        float((row.get("causal_timing") or {})["source_first_seen_to_decision_seconds"])
        for row in current_cards
        if isinstance((row.get("causal_timing") or {}).get(
            "source_first_seen_to_decision_seconds"
        ), (int, float))
    ]
    latency_over_sla = [value for value in measured_latencies if value > 300]
    latency_boundary = boundary.get("causal_latency_evaluation_boundary") or {}
    latency_activated = parse_time(latency_boundary.get("activated_at_utc"))

    def _latency_card_is_forward(row: dict[str, Any]) -> bool:
        source_first_seen = parse_time((row.get("causal_timing") or {}).get(
            "source_first_seen_at_utc"
        ))
        if latency_activated is None or source_first_seen is None:
            return False
        effective_boundary = latency_activated
        is_fahrenheit_interval_card = (
            row.get("fahrenheit_interval_route_boundary_id")
            == FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID
            or row.get("transition_identity_schema_version")
            == "transition_market_interval_identity_v1"
        )
        if is_fahrenheit_interval_card:
            effective_boundary = max(
                effective_boundary, FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC,
            )
        return source_first_seen >= effective_boundary

    post_boundary_latency_cards = [
        row for row in current_cards
        if _latency_card_is_forward(row)
        and isinstance((row.get("causal_timing") or {}).get(
            "source_first_seen_to_decision_seconds"
        ), (int, float))
    ]
    post_boundary_latencies = [
        float((row.get("causal_timing") or {})[
            "source_first_seen_to_decision_seconds"
        ])
        for row in post_boundary_latency_cards
    ]
    post_boundary_over_sla = [
        value for value in post_boundary_latencies if value > 300
    ]
    cold_start_cards = [
        row for row in current_cards
        if row.get("cold_start_research_available") is True
    ]
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": recorded,
        "forward_boundary_id": boundary.get("boundary_id"),
        "forward_boundary_utc": boundary.get("activated_at_utc"),
        "eligible_shadow_receipt_count": len(receipts),
        "new_weather_decision_count": len(weather_rows),
        "new_card_count": len(cards),
        "journal_card_count": len(all_cards),
        "current_schema_card_count": len(current_cards),
        "superseded_schema_card_count": len(all_cards) - len(current_cards),
        "proven_card_count": len(proven),
        "valid_atomic_transitions": len(valid_atomic),
        "atomic_bundles_excluded_by_request_boundary": (
            atomic_bundles_excluded_by_request_boundary
        ),
        "bundle_index_cache_hits": bundle_index_cache_hits,
        "bundle_index_cache_misses": bundle_index_cache_misses,
        "transition_requests_created": len(request_ids & set(valid_atomic)),
        "transition_cards_created": len(card_ids & set(valid_atomic)),
        "delivery_gaps": len(delivery_gaps),
        "attempt_delivery_gaps": len(attempt_delivery_gaps),
        "delivery_gap_rows": delivery_gaps[-50:],
        "source_bridge_in_forward_boundary": source_bridge_in_boundary,
        "source_transition_candidates_observed": (
            int(source_bridge.get("source_transition_candidates_observed") or 0)
            if source_bridge_in_boundary else 0
        ),
        "source_bridge_intake_delivery_gaps": len(upstream_delivery_gaps),
        "unsupported_transition_observations": (
            int(source_bridge.get("unsupported_transition_observations") or 0)
            if source_bridge_in_boundary else 0
        ),
        "causal_latency_measured_cards": len(measured_latencies),
        "causal_latency_within_300s": sum(
            value <= 300 for value in measured_latencies
        ),
        "causal_latency_over_300s": len(latency_over_sla),
        "causal_latency_max_seconds": max(measured_latencies, default=None),
        "causal_latency_status": (
            "BROKEN" if latency_over_sla else
            "PROVEN" if measured_latencies else "NEEDS_EVIDENCE"
        ),
        "causal_latency_evaluation_boundary_id": latency_boundary.get(
            "boundary_id"
        ),
        "causal_latency_evaluation_boundary_utc": latency_boundary.get(
            "activated_at_utc"
        ),
        "causal_latency_evaluation_basis": latency_boundary.get("basis"),
        "pre_latency_boundary_measured_cards": (
            len(measured_latencies) - len(post_boundary_latencies)
        ),
        "post_latency_boundary_measured_cards": len(post_boundary_latencies),
        "post_latency_boundary_within_300s": sum(
            value <= 300 for value in post_boundary_latencies
        ),
        "post_latency_boundary_over_300s": len(post_boundary_over_sla),
        "post_latency_boundary_max_seconds": max(
            post_boundary_latencies, default=None
        ),
        "post_latency_boundary_status": (
            "BROKEN" if post_boundary_over_sla else
            "PROVEN" if post_boundary_latencies else "NEEDS_EVIDENCE"
        ),
        "cold_start_research_card_count": len(cold_start_cards),
        "cold_start_research_probability_output_count": sum(
            len(((row.get("stages") or {}).get("cold_start_research") or {})
                .get("evidence", {}).get("probability_outputs", []))
            for row in cold_start_cards
        ),
        "forward_canary1_status": "PROVEN" if proven else "WAITING_NATURAL_EVENT",
        "latest_cards": current_cards[-20:],
        "diagnostics": diagnostics[-50:],
        "economic_actions": 0,
        "trading_mutations": 0,
        "safety": {
            "paper_only": True, "shadow_only": True,
            "decision_influence": False, "paper_entry_allowed": False,
            "owner_creation_allowed": False, "orders_sent": False,
            "live_changed": False, "risk_changed": False,
            "telegram_sent": False,
        },
    }
    atomic_json(report_path, report)
    if incremental_state_path is not None:
        incremental_state["updated_at_utc"] = recorded
        incremental_state["bundle_count"] = len(
            incremental_state.get("bundle_index") or {}
        )
        atomic_json(incremental_state_path, incremental_state)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", action="append", type=Path, required=True)
    parser.add_argument("--receipt-journal", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--execution-contract", type=Path, required=True)
    parser.add_argument("--value-policy", type=Path, required=True)
    parser.add_argument("--boundary", type=Path, required=True)
    parser.add_argument("--weather-journal", type=Path, required=True)
    parser.add_argument("--card-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--source-bridge-state", type=Path)
    parser.add_argument("--incremental-state", type=Path)
    parser.add_argument("--recorded-at-utc")
    args = parser.parse_args()
    report = run(
        bundle_roots=args.bundle_root, receipt_journal=args.receipt_journal,
        registry_path=args.registry, execution_contract_path=args.execution_contract,
        value_policy_path=args.value_policy, boundary_path=args.boundary,
        weather_journal_path=args.weather_journal,
        card_journal_path=args.card_journal, report_path=args.report,
        recorded_at_utc=args.recorded_at_utc,
        source_bridge_state_path=args.source_bridge_state,
        incremental_state_path=args.incremental_state,
    )
    print(json.dumps({
        "new_card_count": report["new_card_count"],
        "proven_card_count": report["proven_card_count"],
        "forward_canary1_status": report["forward_canary1_status"],
        "trading_mutations": report["trading_mutations"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
