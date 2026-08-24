#!/usr/bin/env python3
"""Build the read-only Transition Calibration/Edge V1 projection.

The worker reads immutable shadow probability receipts and their exact atomic
bundle.  It has no network, owner, order, position, portfolio, sizing or risk
imports.  Every receipt receives one visible derived record and repeated runs
are idempotent.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_calibration_canary_v1 import build_canary_readiness
from core.transition_calibration_economics_v1 import freeze_edge_eligibility, settle_hold_shadow
from core.transition_calibration_edge_v1 import build_edge_observation
from core.transition_calibration_latency_v1 import build_latency_observation, summarize_latency
from core.transition_calibration_market_adapter_v1 import adapt_atomic_bundle_market
from core.transition_dataset_v2 import parse_time


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def _append_new(
    path: Path,
    values: list[dict[str, Any]],
    key: str,
    *,
    existing_rows: list[dict[str, Any]] | None = None,
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = existing_rows if existing_rows is not None else _jsonl(path)
    existing = {str(row.get(key) or ""): row for row in rows}
    fresh = []
    for row in values:
        identity = str(row.get(key) or "")
        if not identity:
            raise ValueError(f"MISSING_IDEMPOTENCY_KEY:{key}")
        prior = existing.get(identity)
        if prior is not None:
            if json.dumps(prior, sort_keys=True, separators=(",", ":")) != json.dumps(
                row, sort_keys=True, separators=(",", ":")
            ):
                raise ValueError(f"IDEMPOTENCY_COLLISION:{key}:{identity}")
            continue
        fresh.append(row)
        existing[identity] = row
    if fresh:
        with path.open("a", encoding="utf-8") as handle:
            for row in fresh:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(fresh)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _revision_digest(value: dict[str, Any], *volatile: str) -> str:
    stable = {key: item for key, item in value.items() if key not in set(volatile)}
    return hashlib.sha256(_canonical(stable).encode("utf-8")).hexdigest()


def _latest_by(path: Path, key: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in _jsonl(path):
        identity = str(row.get(key) or "")
        if identity:
            latest[identity] = row
    return latest


def _load_bundle(root: Path, request_id: str) -> dict[str, Any] | None:
    path = root / "captures" / request_id / "evidence_bundle.json.gz"
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def _file_hash(path: Path | None) -> str | None:
    if path is None or not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_output_confinement(args: argparse.Namespace) -> Path:
    """Prove every mutable artifact is confined to one dedicated output root."""
    output_paths = (
        args.edge_journal, args.eligibility_journal, args.latency_journal,
        args.economics_journal, args.report, args.canary,
    )
    root = args.report.parent.resolve()
    protected = {
        path.resolve() for path in (args.owner_state, args.portfolio_state, args.risk_state)
        if path is not None
    }
    for path in output_paths:
        resolved = path.resolve()
        if resolved.parent != root or resolved in protected:
            raise ValueError(f"OUTPUT_CONFINEMENT_VIOLATION:{resolved}")
    return root


def run(args: argparse.Namespace) -> dict[str, Any]:
    output_root = _assert_output_confinement(args)
    edge_contract = json.loads(args.edge_config.read_text())
    max_transition_to_ready_seconds = Decimal(
        str(edge_contract["max_transition_to_ready_seconds"])
    )
    if max_transition_to_ready_seconds <= 0:
        raise ValueError("MAX_TRANSITION_TO_READY_SECONDS_INVALID")
    boundary = json.loads(args.boundary.read_text())
    boundary_at = boundary.get("boundary_at_utc")
    boundary_time = parse_time(boundary_at)
    if boundary_time is None:
        raise ValueError("EDGE_ACTIVATION_BOUNDARY_INVALID")
    before = {
        "owner": _file_hash(args.owner_state),
        "portfolio": _file_hash(args.portfolio_state),
        "risk": _file_hash(args.risk_state),
    }
    receipts = _jsonl(args.probability_receipts)
    outcomes = {
        str(row.get("shadow_observation_id") or ""): row
        for row in _jsonl(args.outcomes)
        if row.get("status") == "LABELLED"
    }
    # The exact causal book comes only from the immutable atomic bundle.
    # Reading the separate later market journal was both unused and expensive,
    # and could misleadingly suggest that it participated in edge selection.
    edge_history = _jsonl(args.edge_journal)
    eligibility_history = _jsonl(args.eligibility_journal)
    latency_history = _jsonl(args.latency_journal)
    economics_history = _jsonl(args.economics_journal)
    edges: list[dict[str, Any]] = []
    eligibilities: list[dict[str, Any]] = []
    latencies: list[dict[str, Any]] = []
    economics: list[dict[str, Any]] = []
    canary_events: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc).isoformat()
    previous_edges: dict[str, dict[str, Any]] = {}
    for row in edge_history:
        identity = str(row.get("observation_id") or "")
        if identity:
            previous_edges[identity] = row
    previous_edges_by_probability = {
        str(row.get("probability_observation_id") or ""): row
        for row in previous_edges.values()
        if row.get("probability_observation_id")
    }
    for receipt in receipts:
        request_id = str(receipt.get("source_request_id") or "")
        probability_id = str(receipt.get("shadow_observation_id") or "")
        prior_edge = previous_edges_by_probability.get(probability_id)
        decision_time = parse_time(receipt.get("decision_at_utc"))
        frozen_before_boundary = bool(
            prior_edge and decision_time and decision_time < boundary_time
        )
        if frozen_before_boundary:
            # Do not reopen or even decompress historical source bundles when
            # a new technical boundary is installed.
            continue
        if prior_edge and prior_edge.get("market_adapter_reason") != "CAUSAL_BOOK_PHYSICALLY_MISSING":
            # Atomic bundles are immutable. Once an exact bundle was adapted
            # (including a fail-closed identity mismatch), reopening the gzip
            # on every five-minute run cannot change the result. A physically
            # missing bundle is the only state which may become available
            # later and therefore remains retryable.
            outcome = outcomes.get(probability_id)
            if outcome is not None:
                eligibility = freeze_edge_eligibility(prior_edge)
                economics_row = settle_hold_shadow(eligibility, {
                    "status": "PROVEN",
                    "token_id": eligibility.get("target_token_id"),
                    "target_won": bool(outcome.get("target_next_reached")),
                    "outcome_known_at_utc": outcome.get("label_known_at_utc"),
                    "source": (outcome.get("label_evidence") or {}).get("closeout_reason"),
                })
                economics_row["economics_revision_id"] = _revision_digest(
                    economics_row, "economics_revision_id"
                )
                economics.append(economics_row)
            continue
        # The Transition evaluation is tied only to the exact book already
        # frozen in its source atomic bundle.  A later market-journal quote is
        # retained elsewhere for post-decision research and is never fallback.
        bundle = _load_bundle(args.bundle_root, request_id) if request_id else None
        if bundle is None:
            market = None
            adapter_reason = "CAUSAL_BOOK_PHYSICALLY_MISSING"
        else:
            market, adapter_reason = adapt_atomic_bundle_market(bundle, receipt)
        market_input_sha256 = _revision_digest(dict(market or {}))
        unchanged_forward_input = bool(
            prior_edge and decision_time and decision_time >= boundary_time
            and prior_edge.get("market_input_sha256") == market_input_sha256
        )
        if unchanged_forward_input:
            # Old and unchanged forward rows are already immutable in the
            # append-only projection.  They must not delay a fresh receipt or
            # acquire a synthetic new ready timestamp on every worker run.
            continue
        edge = build_edge_observation(receipt, market, edge_contract)
        edge["decision_at_utc"] = receipt.get("decision_at_utc")
        edge["source_request_id"] = request_id
        edge["market_adapter_reason"] = adapter_reason
        edge["market_adapter_no_fallback"] = True
        edge["market_input_sha256"] = market_input_sha256
        volatile = ("edge_revision_id", "projection_recorded_at_utc", "edge_observed_at_utc")
        if prior_edge is not None and _revision_digest(prior_edge, *volatile) == _revision_digest(edge, *volatile):
            edge = dict(prior_edge)
            if not edge.get("edge_revision_id"):
                edge["edge_revision_id"] = _revision_digest(edge, "edge_revision_id")
        else:
            edge["projection_recorded_at_utc"] = now
            edge["edge_observed_at_utc"] = now if market is not None else None
            edge["edge_revision_id"] = _revision_digest(edge, "edge_revision_id")
        edges.append(edge)

        eligibility = freeze_edge_eligibility(edge)
        eligibility["eligibility_revision_id"] = _revision_digest(eligibility, "eligibility_revision_id")
        eligibilities.append(eligibility)
        outcome = outcomes.get(str(receipt.get("shadow_observation_id") or ""))
        if outcome is not None:
            economics_row = settle_hold_shadow(eligibility, {
                "status": "PROVEN",
                "token_id": eligibility.get("target_token_id"),
                "target_won": bool(outcome.get("target_next_reached")),
                "outcome_known_at_utc": outcome.get("label_known_at_utc"),
                "source": (outcome.get("label_evidence") or {}).get("closeout_reason"),
            })
            economics_row["economics_revision_id"] = _revision_digest(economics_row, "economics_revision_id")
            economics.append(economics_row)

        request = (bundle or {}).get("request") or {}
        # Keep latency evidence attached to the exact adapted atomic book even
        # when the probability receipt itself is rejected.  Rejected model
        # features must not erase already proven request/receive/book clocks.
        market_record = market or {}
        latency = build_latency_observation({
            "edge_observation_id": edge.get("observation_id"),
            "decision_at_utc": edge.get("decision_at_utc"),
            "station": edge.get("station"),
            "station_local_date": edge.get("station_local_date"),
            "generation_id": edge.get("generation_id"),
            }, {
                "source_observed_at_utc": request.get("observed_at_utc"),
                "source_first_seen_at_utc": request.get(
                    "source_first_seen_at_utc"
                ),
                "source_ingested_at_utc": request.get("captured_at_utc"),
                "transition_detected_at_utc": request.get("captured_at_utc"),
                "bridge_emitted_at_utc": request.get("bridge_emitted_at_utc"),
                "probability_decided_at_utc": receipt.get("decision_at_utc"),
                "book_requested_at_utc": market_record.get("book_requested_at"),
                "market_snapshot_at_utc": market_record.get("market_snapshot_time"),
                "book_received_at_utc": market_record.get("book_received_at"),
                "edge_observed_at_utc": edge.get("edge_observed_at_utc"),
                "evidence_role": market_record.get("evidence_role"),
        }, max_transition_to_ready_seconds=max_transition_to_ready_seconds)
        latency["latency_revision_id"] = _revision_digest(latency, "latency_revision_id")
        latencies.append(latency)

    after = {
        "owner": _file_hash(args.owner_state),
        "portfolio": _file_hash(args.portfolio_state),
        "risk": _file_hash(args.risk_state),
    }
    protected_proven = all(before[name] is not None for name in before)
    clean = protected_proven and before == after
    counters = {
        "live_orders": 0,
        "new_canonical_paper_positions": 0,
        "owner_mutations": 0,
        "canonical_portfolio_mutations": 0,
        "risk_mutations": 0,
    }
    appended = {
        "edge": _append_new(
            args.edge_journal, edges, "edge_revision_id", existing_rows=edge_history
        ),
        "eligibility": _append_new(
            args.eligibility_journal, eligibilities, "eligibility_revision_id",
            existing_rows=eligibility_history,
        ),
        "latency": _append_new(
            args.latency_journal, latencies, "latency_revision_id", existing_rows=latency_history
        ),
        "economics": _append_new(
            args.economics_journal, economics, "economics_revision_id",
            existing_rows=economics_history,
        ),
    }
    all_edges = list(_latest_by(args.edge_journal, "observation_id").values())
    all_latencies = list(_latest_by(args.latency_journal, "latency_observation_id").values())
    latency_by_edge = {row.get("edge_observation_id"): row for row in all_latencies}
    for edge in all_edges:
        canary_events.append({
            "event_kind": "NATURAL_FORWARD",
            "station": edge.get("station"),
            "station_local_date": edge.get("station_local_date"),
            "edge_observation_id": edge.get("observation_id"),
            "edge_observed_at_utc": edge.get("edge_observed_at_utc"),
            "decision_at_utc": edge.get("decision_at_utc"),
            "edge_status": edge.get("status"),
            "latency_status": (latency_by_edge.get(edge.get("observation_id")) or {}).get("status"),
            "economic_action": "NONE",
            "mutation_counters": counters,
        })
    canary = build_canary_readiness(canary_events, activation_boundary_utc=boundary_at)
    report = {
        "schema_version": "transition_calibration_edge_runtime_report_v1",
        "generated_at_utc": now,
        "activation_boundary_utc": boundary_at,
        "receipt_count": len(receipts),
        "edge_status_counts": dict(sorted(Counter(row.get("status") for row in all_edges).items())),
        "edge_reason_counts": dict(sorted(Counter(row.get("reason_code") for row in all_edges).items())),
        "latency": summarize_latency(all_latencies),
        "canary": canary,
        "appended": appended,
        "protected_state": {
            "before": before, "after": after, "proven_unchanged": clean,
            "concurrent_external_change_observed": protected_proven and before != after,
            "component_write_confinement_proven": True,
            "component_write_root": str(output_root),
        },
        "safety": {
            "shadow_only": True, "economic_authority": False,
            "decision_influence": False, "paper_entry_allowed": False,
            "order_path_allowed": False, "economic_action": "NONE",
        },
    }
    _write_json(args.report, report)
    _write_json(args.canary, canary)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probability-receipts", type=Path, required=True)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, required=True)
    parser.add_argument("--market-journal", type=Path, required=True)
    parser.add_argument("--edge-config", type=Path, required=True)
    parser.add_argument("--boundary", type=Path, required=True)
    parser.add_argument("--edge-journal", type=Path, required=True)
    parser.add_argument("--eligibility-journal", type=Path, required=True)
    parser.add_argument("--latency-journal", type=Path, required=True)
    parser.add_argument("--economics-journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--canary", type=Path, required=True)
    parser.add_argument("--owner-state", type=Path)
    parser.add_argument("--portfolio-state", type=Path)
    parser.add_argument("--risk-state", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
