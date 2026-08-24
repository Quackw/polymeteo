"""Reconciled immutable manifest for Transition Calibration/Edge V1."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from typing import Any, Iterable, Mapping


SCHEMA = "transition_calibration_observation_manifest_v1"
FINAL_STATUSES = frozenset({"ACCEPTED", "REJECTED", "WAITING", "INVALID"})


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def build_manifest(
    probability_receipts: Iterable[Mapping[str, Any]],
    edge_records: Iterable[Mapping[str, Any]],
    *, dataset_cutoff_utc: str, schema_versions: Mapping[str, str],
    runtime_identity: Mapping[str, Any],
) -> dict[str, Any]:
    receipts = [dict(row) for row in probability_receipts]
    edges = [dict(row) for row in edge_records]
    receipt_by_id: dict[str, dict[str, Any]] = {}
    for row in receipts:
        identity = str(row.get("shadow_observation_id") or "")
        if not identity:
            raise ValueError("MANIFEST_PROBABILITY_ID_MISSING")
        if identity in receipt_by_id:
            if _canonical(receipt_by_id[identity]) != _canonical(row):
                raise ValueError("MANIFEST_PROBABILITY_DUPLICATE_COLLISION")
            continue
        receipt_by_id[identity] = row
    edge_by_probability: dict[str, dict[str, Any]] = {}
    for row in edges:
        identity = str(row.get("probability_observation_id") or "")
        if not identity:
            raise ValueError("MANIFEST_EDGE_PARENT_ID_MISSING")
        if identity in edge_by_probability:
            if _canonical(edge_by_probability[identity]) != _canonical(row):
                raise ValueError("MANIFEST_EDGE_DUPLICATE_COLLISION")
            continue
        edge_by_probability[identity] = row
    orphan_edges = sorted(set(edge_by_probability) - set(receipt_by_id))
    if orphan_edges:
        raise ValueError("MANIFEST_ORPHAN_EDGE_RECORD")

    observations = []
    for identity, receipt in sorted(receipt_by_id.items()):
        edge = edge_by_probability.get(identity)
        receipt_status = receipt.get("status")
        if receipt_status == "REJECTED":
            status = "REJECTED"
            reason = str(receipt.get("reason_code") or "PROBABILITY_REJECTED_NO_REASON")
        elif receipt_status != "SCORED":
            status = "INVALID"
            reason = "PROBABILITY_RECEIPT_STATUS_INVALID"
        elif edge is None:
            status = "WAITING"
            reason = "EDGE_RECORD_NOT_YET_OBSERVED"
        else:
            status = str(edge.get("status") or "INVALID")
            reason = str(edge.get("reason_code") or "EDGE_REASON_MISSING")
            if status not in FINAL_STATUSES:
                status = "INVALID"
                reason = "EDGE_FINAL_STATUS_INVALID"
        observations.append({
            "probability_observation_id": identity,
            "dataset_row_id": receipt.get("dataset_row_id"),
            "station": receipt.get("station"),
            "station_local_date": receipt.get("market_date"),
            "status": status,
            "reason_code": reason,
            "paired_probability_output_count": receipt.get("probability_output_count"),
            "edge_observation_id": (edge or {}).get("observation_id"),
            "economic_action": (edge or {}).get("economic_action", "NONE"),
        })
    counts = Counter(row["status"] for row in observations)
    reasons = Counter(row["reason_code"] for row in observations)
    if sum(counts.values()) != len(observations):
        raise AssertionError("MANIFEST_RECONCILIATION_INTERNAL_ERROR")
    input_identity = {
        "probability_receipts_sha256": _digest(sorted(receipt_by_id.values(), key=lambda row: row["shadow_observation_id"])),
        "edge_records_sha256": _digest(sorted(edge_by_probability.values(), key=lambda row: row["probability_observation_id"])),
        "dataset_cutoff_utc": dataset_cutoff_utc,
        "schema_versions": dict(schema_versions),
        "runtime_identity": dict(runtime_identity),
    }
    return {
        "schema_version": SCHEMA,
        "manifest_id": _digest(input_identity),
        "dataset_cutoff_utc": dataset_cutoff_utc,
        "input_identity": input_identity,
        "input_probability_receipt_count": len(receipts),
        "unique_probability_receipt_count": len(receipt_by_id),
        "input_edge_record_count": len(edges),
        "unique_edge_record_count": len(edge_by_probability),
        "observation_count": len(observations),
        "independent_station_day_count": len({
            (row["station"], row["station_local_date"])
            for row in observations if row["station"] and row["station_local_date"]
        }),
        "status_counts": {name: counts.get(name, 0) for name in sorted(FINAL_STATUSES)},
        "reason_counts": dict(sorted(reasons.items())),
        "paired_probability_receipt_count": sum(
            row["paired_probability_output_count"] == 2 for row in observations
        ),
        "reconciliation": {
            "accepted_plus_rejected_plus_waiting_plus_invalid": sum(counts.values()),
            "equals_observation_count": sum(counts.values()) == len(observations),
            "silent_drop_count": 0,
            "orphan_edge_count": 0,
        },
        "observations": observations,
        "safety": {
            "shadow_only": True, "economic_authority": False,
            "owner_mutations": 0, "position_mutations": 0,
            "order_intents": 0, "portfolio_mutations": 0, "risk_mutations": 0,
        },
    }

