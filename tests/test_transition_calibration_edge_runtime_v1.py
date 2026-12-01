from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from work.run_transition_calibration_edge_v1 import run
from work.run_transition_calibration_edge_v1 import _append_new
from work.run_transition_calibration_edge_v1 import _assert_output_confinement
from core.transition_shadow_observer_v1 import sha256_json


def _write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def _receipt():
    exact = {"token_id": "yes20", "side": "YES", "bucket_label": "20",
             "condition_id": "0xmarket20", "market_id": "market-20"}
    return {
        "status": "SCORED", "shadow_observation_id": "obs1", "dataset_row_id": "row1",
        "source_request_id": "req1", "station": "LFPB", "market_date": "2026-08-22",
        "decision_at_utc": "2026-08-22T07:20:23Z", "observer_recorded_at_utc": "2026-08-22T07:20:26Z",
        "capture_generation_id": "g1", "reached_event_id": "req1",
        "exact_next": exact,
        "probability_outputs": [
            {"model_role": "FULL_CONTROL", "transition_probability_raw": .8, "calibrated_p_next": .8},
            {"model_role": "SIMPLIFIED_SHADOW", "transition_probability_raw": .7, "calibrated_p_next": .7},
        ],
    }


def _bundle():
    role = {
        "token_id": "yes20", "side": "YES", "bucket_label": "20", "capture_generation_id": "g1", "present": True,
        "condition_id": "0xmarket20", "market_slug": "market-20",
        "request_started_at_utc": "2026-08-22T07:20:21Z", "received_at_utc": "2026-08-22T07:20:23Z",
        "book_timestamp": 1787383222000, "order_min_size": 5, "min_tick": .01,
        "fetch_status": "OK", "book_hash": "book1",
        "bids_top": [{"price": .39, "size": 20}], "asks_top": [{"price": .4, "size": 20}],
    }
    return {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "request": {"request_id": "req1", "station": "LFPB", "local_date": "2026-08-22",
                    "observed_at_utc": "2026-08-22T07:20:18Z", "captured_at_utc": "2026-08-22T07:20:19Z"},
        "validation": {"status": "PROVEN"}, "request_attempt_count": 1,
        "first_valid_request_attempt": True, "request_attempt_lineage_complete": True,
        "request_attempt_history": [{"attempt": 1, "status": "PROVEN"}],
        "atomic_probability_passport": {"capture_generation_id": "g1", "events": [{
            "icao": "LFPB", "local_date": "2026-08-22", "capture_generation_id": "g1",
            "ladder_roles": {"higher_step_1_yes": role},
        }]},
    }


def _linked_receipt():
    value = _receipt()
    source = _bundle()
    value["source_bundle_sha256"] = sha256_json(source)
    value["transition_evaluation_id"] = value["shadow_observation_id"]
    return value


def test_runtime_projection_is_idempotent_read_only_and_waits_for_second_canary(tmp_path):
    receipts = tmp_path / "receipts.jsonl"; outcomes = tmp_path / "outcomes.jsonl"
    _write_jsonl(receipts, [_linked_receipt()]); _write_jsonl(outcomes, [])
    bundle_path = tmp_path / "bundles/captures/req1/evidence_bundle.json.gz"
    bundle_path.parent.mkdir(parents=True)
    with gzip.open(bundle_path, "wt") as handle: json.dump(_bundle(), handle)
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "contract_version": "edge-v1", "research_quantity_shares": "6",
        "max_market_latency_seconds": "300", "max_transition_to_ready_seconds": "999999999",
        "fee_contract": {"status": "UNKNOWN"},
    }))
    boundary = tmp_path / "boundary.json"
    boundary.write_text(json.dumps({"boundary_at_utc": "2026-08-22T07:20:00Z"}))
    protected = tmp_path / "protected.json"; protected.write_text("{}")
    market_journal = tmp_path / "market.jsonl"
    role = _bundle()["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    _write_jsonl(market_journal, [{
        "status": "PROVEN", "shadow_observation_id": "obs1",
        "market_evidence": {
            "station": "LFPB", "station_local_date": "2026-08-22", "generation_id": "obs1",
            "token_id": "yes20", "side": "YES", "bucket_label": "20",
            "asset_id": "yes20", "condition_id": "0xmarket20",
            "book_market": "0xmarket20", "market_id": "market-20",
            "book_requested_at": role["request_started_at_utc"],
            "market_snapshot_time": "2026-08-22T07:20:22Z",
            "book_received_at": role["received_at_utc"], "causal_attempt": 1,
            "first_valid_causal_result": True, "request_attempt_lineage_complete": True,
            "minimum_order_shares": 5, "minimum_order_notional": None,
            "bids": role["bids_top"], "asks": role["asks_top"], "fetch_status": "ok",
        },
    }])
    args = argparse.Namespace(
        probability_receipts=receipts, bundle_root=tmp_path / "bundles", outcomes=outcomes,
        market_journal=market_journal, edge_config=config, boundary=boundary,
        edge_journal=tmp_path / "out/edge.jsonl",
        eligibility_journal=tmp_path / "out/eligibility.jsonl", latency_journal=tmp_path / "out/latency.jsonl",
        economics_journal=tmp_path / "out/economics.jsonl", report=tmp_path / "out/latest.json",
        canary=tmp_path / "out/canary.json", owner_state=protected, portfolio_state=protected,
        risk_state=protected,
    )
    first = run(args); second = run(args)
    assert first["appended"]["edge"] == 1 and second["appended"]["edge"] == 0
    assert first["edge_status_counts"] == {"ACCEPTED": 1}
    assert first["canary"]["status"] == "WAITING_NATURAL_EVENT"
    assert first["canary"]["canary_1"]["status"] == "VALIDATED"
    assert first["protected_state"]["proven_unchanged"] is True
    assert first["safety"]["economic_authority"] is False


def test_waiting_receipt_can_advance_append_only_to_accepted_after_market_arrives(tmp_path):
    receipts = tmp_path / "receipts.jsonl"; outcomes = tmp_path / "outcomes.jsonl"
    _write_jsonl(receipts, [_linked_receipt()]); _write_jsonl(outcomes, [])
    bundle_path = tmp_path / "bundles/captures/req1/evidence_bundle.json.gz"
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "contract_version": "edge-v1", "research_quantity_shares": "6",
        "max_market_latency_seconds": "300", "max_transition_to_ready_seconds": "999999999",
        "fee_contract": {"status": "UNKNOWN"},
    }))
    boundary = tmp_path / "boundary.json"
    boundary.write_text(json.dumps({"boundary_at_utc": "2026-08-22T07:20:00Z"}))
    protected = tmp_path / "protected.json"; protected.write_text("{}")
    market_journal = tmp_path / "market.jsonl"; _write_jsonl(market_journal, [])
    args = argparse.Namespace(
        probability_receipts=receipts, bundle_root=tmp_path / "bundles", outcomes=outcomes,
        market_journal=market_journal, edge_config=config, boundary=boundary,
        edge_journal=tmp_path / "out/edge.jsonl", eligibility_journal=tmp_path / "out/eligibility.jsonl",
        latency_journal=tmp_path / "out/latency.jsonl", economics_journal=tmp_path / "out/economics.jsonl",
        report=tmp_path / "out/latest.json", canary=tmp_path / "out/canary.json",
        owner_state=protected, portfolio_state=protected, risk_state=protected,
    )
    first = run(args)
    assert first["edge_status_counts"] == {"WAITING": 1}
    bundle_path.parent.mkdir(parents=True)
    with gzip.open(bundle_path, "wt") as handle: json.dump(_bundle(), handle)
    second = run(args)
    assert second["edge_status_counts"] == {"ACCEPTED": 1}
    rows = [json.loads(line) for line in args.edge_journal.read_text().splitlines()]
    assert [row["status"] for row in rows] == ["WAITING", "ACCEPTED"]
    assert rows[1]["edge_observed_at_utc"] > rows[1]["market"]["book_received_at"]


def test_stable_atomic_bundle_is_not_reopened_on_idempotent_run(tmp_path, monkeypatch):
    receipts = tmp_path / "receipts.jsonl"; outcomes = tmp_path / "outcomes.jsonl"
    _write_jsonl(receipts, [_linked_receipt()]); _write_jsonl(outcomes, [])
    bundle_path = tmp_path / "bundles/captures/req1/evidence_bundle.json.gz"
    bundle_path.parent.mkdir(parents=True)
    with gzip.open(bundle_path, "wt") as handle: json.dump(_bundle(), handle)
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "contract_version": "edge-v1", "research_quantity_shares": "6",
        "max_market_latency_seconds": "300", "max_transition_to_ready_seconds": "999999999",
        "fee_contract": {"status": "UNKNOWN"},
    }))
    boundary = tmp_path / "boundary.json"
    boundary.write_text(json.dumps({"boundary_at_utc": "2026-08-22T07:20:00Z"}))
    protected = tmp_path / "protected.json"; protected.write_text("{}")
    market_journal = tmp_path / "market.jsonl"; _write_jsonl(market_journal, [])
    args = argparse.Namespace(
        probability_receipts=receipts, bundle_root=tmp_path / "bundles", outcomes=outcomes,
        market_journal=market_journal, edge_config=config, boundary=boundary,
        edge_journal=tmp_path / "out/edge.jsonl", eligibility_journal=tmp_path / "out/eligibility.jsonl",
        latency_journal=tmp_path / "out/latency.jsonl", economics_journal=tmp_path / "out/economics.jsonl",
        report=tmp_path / "out/latest.json", canary=tmp_path / "out/canary.json",
        owner_state=protected, portfolio_state=protected, risk_state=protected,
    )
    first = run(args)
    assert first["edge_status_counts"] == {"ACCEPTED": 1}

    def forbidden_reopen(*_args, **_kwargs):
        raise AssertionError("stable immutable bundle must not be reopened")

    monkeypatch.setattr("work.run_transition_calibration_edge_v1._load_bundle", forbidden_reopen)
    second = run(args)
    assert second["appended"] == {"edge": 0, "eligibility": 0, "latency": 0, "economics": 0}


def test_rejected_probability_receipt_keeps_exact_atomic_book_latency_clocks(tmp_path):
    receipt = _linked_receipt()
    receipt["status"] = "NEEDS_EVIDENCE"
    receipt["probability_outputs"] = []
    receipts = tmp_path / "receipts.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    _write_jsonl(receipts, [receipt])
    _write_jsonl(outcomes, [])
    bundle_path = tmp_path / "bundles/captures/req1/evidence_bundle.json.gz"
    bundle_path.parent.mkdir(parents=True)
    with gzip.open(bundle_path, "wt") as handle:
        json.dump(_bundle(), handle)
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "contract_version": "edge-v1", "research_quantity_shares": "6",
        "max_market_latency_seconds": "300", "max_transition_to_ready_seconds": "999999999",
        "fee_contract": {"status": "UNKNOWN"},
    }))
    boundary = tmp_path / "boundary.json"
    boundary.write_text(json.dumps({"boundary_at_utc": "2026-08-22T07:20:00Z"}))
    protected = tmp_path / "protected.json"
    protected.write_text("{}")
    market_journal = tmp_path / "market.jsonl"
    _write_jsonl(market_journal, [])
    args = argparse.Namespace(
        probability_receipts=receipts, bundle_root=tmp_path / "bundles", outcomes=outcomes,
        market_journal=market_journal, edge_config=config, boundary=boundary,
        edge_journal=tmp_path / "out/edge.jsonl", eligibility_journal=tmp_path / "out/eligibility.jsonl",
        latency_journal=tmp_path / "out/latency.jsonl", economics_journal=tmp_path / "out/economics.jsonl",
        report=tmp_path / "out/latest.json", canary=tmp_path / "out/canary.json",
        owner_state=protected, portfolio_state=protected, risk_state=protected,
    )

    report = run(args)

    edge = json.loads(args.edge_journal.read_text().strip())
    latency = json.loads(args.latency_journal.read_text().strip())
    assert edge["status"] == "REJECTED"
    assert edge["reason_code"] == "PAIRED_PROBABILITY_RECEIPT_INVALID"
    assert edge["market_adapter_reason"] == "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
    assert latency["status"] == "ACCEPTED"
    assert latency["evidence_role"] == "ATOMIC_REACHED_CAUSAL_BOOK"
    assert latency["clocks"]["book_requested_at_utc"] == "2026-08-22T07:20:21+00:00"
    assert latency["clocks"]["book_received_at_utc"] == "2026-08-22T07:20:23+00:00"
    assert report["latency"]["status_counts"]["WAITING"] == 0


def test_systemd_worker_has_no_network_or_canonical_write_path():
    unit = (Path(__file__).parents[1] / "deploy/systemd/weather-transition-calibration-edge-v1.service").read_text()
    assert "PrivateNetwork=true" in unit
    assert "ProtectSystem=strict" in unit
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/transition_calibration_edge_v1" in unit
    command = unit.split("ExecStart=", 1)[1].splitlines()[0].lower()
    assert "place_order" not in command
    assert "order-intent" not in command


def test_edge_projection_is_triggered_by_new_causal_market_evidence():
    path_unit = (
        Path(__file__).parents[1]
        / "deploy/systemd/weather-transition-calibration-edge-v1.path"
    ).read_text()
    assert "transition_v2_shadow_observer_v1/journal.jsonl" in path_unit
    assert "Unit=weather-transition-calibration-edge-v1.service" in path_unit


def test_later_market_journal_is_never_fallback_for_atomic_mismatch(tmp_path):
    receipts = tmp_path / "receipts.jsonl"; outcomes = tmp_path / "outcomes.jsonl"
    source = _bundle(); linked = _linked_receipt()
    linked["capture_generation_id"] = "wrong-generation"
    _write_jsonl(receipts, [linked]); _write_jsonl(outcomes, [])
    bundle_path = tmp_path / "bundles/captures/req1/evidence_bundle.json.gz"
    bundle_path.parent.mkdir(parents=True)
    with gzip.open(bundle_path, "wt") as handle: json.dump(source, handle)
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "contract_version": "edge-v1", "research_quantity_shares": "6",
        "max_market_latency_seconds": "300", "max_transition_to_ready_seconds": "999999999",
        "fee_contract": {"status": "UNKNOWN"},
    }))
    boundary = tmp_path / "boundary.json"
    boundary.write_text(json.dumps({"boundary_at_utc": "2026-08-22T07:20:00Z"}))
    protected = tmp_path / "protected.json"; protected.write_text("{}")
    market_journal = tmp_path / "market.jsonl"
    _write_jsonl(market_journal, [{
        "status": "PROVEN", "shadow_observation_id": "obs1",
        "market_evidence": {"token_id": "yes20"},
    }])
    args = argparse.Namespace(
        probability_receipts=receipts, bundle_root=tmp_path / "bundles", outcomes=outcomes,
        market_journal=market_journal, edge_config=config, boundary=boundary,
        edge_journal=tmp_path / "out/edge.jsonl", eligibility_journal=tmp_path / "out/eligibility.jsonl",
        latency_journal=tmp_path / "out/latency.jsonl", economics_journal=tmp_path / "out/economics.jsonl",
        report=tmp_path / "out/latest.json", canary=tmp_path / "out/canary.json",
        owner_state=protected, portfolio_state=protected, risk_state=protected,
    )
    report = run(args)
    row = json.loads(args.edge_journal.read_text().strip())
    assert report["edge_status_counts"] == {"WAITING": 1}
    assert row["market_adapter_reason"] == "CAUSAL_BOOK_GENERATION_MISMATCH"
    assert row["market_adapter_no_fallback"] is True
    assert row["reason_code"] == "CAUSAL_MARKET_EVIDENCE_MISSING"


def test_runtime_journal_duplicate_collision_fails_closed(tmp_path):
    path = tmp_path / "journal.jsonl"
    assert _append_new(path, [{"observation_id": "one", "status": "WAITING"}], "observation_id") == 1
    try:
        _append_new(path, [{"observation_id": "one", "status": "ACCEPTED"}], "observation_id")
    except ValueError as error:
        assert "IDEMPOTENCY_COLLISION" in str(error)
    else:
        raise AssertionError("conflicting duplicate must fail closed")


def test_output_confinement_rejects_protected_or_second_write_root(tmp_path):
    protected = tmp_path / "protected.json"
    out = tmp_path / "out"
    args = argparse.Namespace(
        edge_journal=out / "edge.jsonl", eligibility_journal=out / "eligibility.jsonl",
        latency_journal=out / "latency.jsonl", economics_journal=out / "economics.jsonl",
        report=out / "latest.json", canary=protected, owner_state=protected,
        portfolio_state=protected, risk_state=protected,
    )
    try:
        _assert_output_confinement(args)
    except ValueError as error:
        assert "OUTPUT_CONFINEMENT_VIOLATION" in str(error)
    else:
        raise AssertionError("protected write target must fail closed")
