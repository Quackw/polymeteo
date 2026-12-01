from __future__ import annotations

import pytest

from analysis.transition_calibration_observation_manifest_v1 import build_manifest


def receipt(identity, status="SCORED", reason="TWO_COMPARABLE_SHADOW_OUTPUTS"):
    return {
        "shadow_observation_id": identity, "status": status, "reason_code": reason,
        "dataset_row_id": f"row-{identity}", "station": "RKPK",
        "market_date": "2026-08-22", "probability_output_count": 2 if status == "SCORED" else 0,
    }


def edge(parent, status="ACCEPTED", reason="CAUSAL_EXECUTABLE_RAW_EDGE_PROVEN"):
    return {
        "observation_id": f"edge-{parent}", "probability_observation_id": parent,
        "status": status, "reason_code": reason, "economic_action": "NONE",
    }


def build(receipts, edges):
    return build_manifest(
        receipts, edges, dataset_cutoff_utc="2026-08-22T12:00:00Z",
        schema_versions={"probability": "v1", "edge": "v1"},
        runtime_identity={"repository_head": "abc", "runtime": "LOCAL_TEST"},
    )


def test_every_input_has_one_visible_status_and_no_silent_drop():
    report = build(
        [receipt("a"), receipt("b"), receipt("c", "REJECTED", "BAD_SOURCE")],
        [edge("a"), edge("b", "WAITING", "MARKET_MISSING")],
    )
    assert report["status_counts"] == {"ACCEPTED": 1, "INVALID": 0, "REJECTED": 1, "WAITING": 1}
    assert report["observation_count"] == 3
    assert report["reconciliation"]["equals_observation_count"] is True
    assert report["reconciliation"]["silent_drop_count"] == 0
    assert report["safety"]["order_intents"] == 0


def test_scored_without_edge_is_waiting_not_loss_or_zero():
    report = build([receipt("a")], [])
    assert report["observations"][0]["status"] == "WAITING"
    assert report["observations"][0]["reason_code"] == "EDGE_RECORD_NOT_YET_OBSERVED"


def test_idempotent_duplicate_is_deduplicated_but_collision_fails_closed():
    value = receipt("a")
    report = build([value, dict(value)], [edge("a"), edge("a")])
    assert report["input_probability_receipt_count"] == 2
    assert report["unique_probability_receipt_count"] == 1
    collision = dict(value)
    collision["station"] = "WRONG"
    with pytest.raises(ValueError, match="MANIFEST_PROBABILITY_DUPLICATE_COLLISION"):
        build([value, collision], [])


def test_orphan_edge_fails_closed():
    with pytest.raises(ValueError, match="MANIFEST_ORPHAN_EDGE_RECORD"):
        build([], [edge("missing")])

