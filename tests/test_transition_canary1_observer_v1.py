from __future__ import annotations

import json
import hashlib
from copy import deepcopy
from pathlib import Path

from core.transition_shadow_observer_v1 import observe_bundle
from tests.test_transition_canary_readiness_v2 import (
    executable_bundle,
    execution_contract,
    registry_with_value_policy,
    value_policy,
)
from tests.test_transition_shadow_observer_v1 import profiles
from work.run_transition_canary1_observer_v1 import run


ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def test_natural_observer_builds_one_idempotent_non_economic_card(tmp_path: Path) -> None:
    bundle = executable_bundle()
    capture = tmp_path / "captures" / bundle["request"]["request_id"] / "evidence_bundle.json"
    _write(capture, bundle)
    scored = observe_bundle(
        registry_with_value_policy(), profiles(), bundle,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    receipt_journal = tmp_path / "shadow.jsonl"
    _write(receipt_journal, scored)
    registry_path = tmp_path / "registry.json"
    execution_path = tmp_path / "execution.json"
    policy_path = tmp_path / "policy.json"
    boundary_path = tmp_path / "boundary.json"
    _write(registry_path, registry_with_value_policy())
    _write(execution_path, execution_contract())
    _write(policy_path, value_policy())
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "test-boundary",
        "activated_at_utc": "2026-08-20T00:00:00Z",
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    kwargs = {
        "bundle_roots": [tmp_path / "captures"],
        "receipt_journal": receipt_journal,
        "registry_path": registry_path,
        "execution_contract_path": execution_path,
        "value_policy_path": policy_path,
        "boundary_path": boundary_path,
        "weather_journal_path": tmp_path / "weather.jsonl",
        "card_journal_path": tmp_path / "cards.jsonl",
        "report_path": tmp_path / "latest.json",
        "recorded_at_utc": "2026-08-21T10:12:00Z",
    }
    first = run(**kwargs)
    second = run(**kwargs)
    assert first["new_card_count"] == 1
    assert first["proven_card_count"] == 1
    assert first["forward_canary1_status"] == "PROVEN"
    assert first["trading_mutations"] == 0
    assert second["new_card_count"] == 0
    assert second["journal_card_count"] == 1


def test_canary1_systemd_is_separate_bounded_and_has_no_trading_authority() -> None:
    service = (
        ROOT / "deploy/systemd/weather-transition-v2-canary1-observer-v1.service"
    ).read_text()
    path = (
        ROOT / "deploy/systemd/weather-transition-v2-canary1-observer-v1.path"
    ).read_text()
    assert "run_transition_canary1_observer_v1.py" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=35%" in service
    assert "CPUWeight=800" in service
    assert "IOSchedulingClass=best-effort" in service
    assert "transition_v2_shadow_observer_v1/journal.jsonl" in path
    assert "--incremental-state" in service
    for forbidden in (
        "operator_paper_portfolio", "owner_replacement", "--live",
        "telegram", "place-order", "risk",
    ):
        assert forbidden not in service.lower()


def test_incremental_bundle_index_skips_unchanged_bundle_reads(
    tmp_path: Path, monkeypatch,
) -> None:
    bundle = executable_bundle()
    capture = (
        tmp_path / "captures" / bundle["request"]["request_id"]
        / "evidence_bundle.json"
    )
    _write(capture, bundle)
    scored = observe_bundle(
        registry_with_value_policy(), profiles(), bundle,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    _write(tmp_path / "shadow.jsonl", scored)
    for name, value in (
        ("registry.json", registry_with_value_policy()),
        ("execution.json", execution_contract()),
        ("policy.json", value_policy()),
        ("boundary.json", {
            "schema_version": "transition_v2_canary1_forward_boundary_v1",
            "boundary_id": "incremental-boundary",
            "activated_at_utc": "2026-08-20T00:00:00Z",
            "safety": {"decision_influence": False, "paper_entry_allowed": False},
        }),
    ):
        _write(tmp_path / name, value)
    kwargs = {
        "bundle_roots": [tmp_path / "captures"],
        "receipt_journal": tmp_path / "shadow.jsonl",
        "registry_path": tmp_path / "registry.json",
        "execution_contract_path": tmp_path / "execution.json",
        "value_policy_path": tmp_path / "policy.json",
        "boundary_path": tmp_path / "boundary.json",
        "weather_journal_path": tmp_path / "weather.jsonl",
        "card_journal_path": tmp_path / "cards.jsonl",
        "report_path": tmp_path / "latest.json",
        "incremental_state_path": tmp_path / "incremental.json",
        "recorded_at_utc": "2026-08-21T10:12:00Z",
    }
    first = run(**kwargs)
    assert first["bundle_index_cache_hits"] == 0
    assert first["bundle_index_cache_misses"] == 1

    import work.run_transition_canary1_observer_v1 as observer
    original = observer.read_bundle
    reads = []

    def tracked(path: Path) -> dict:
        reads.append(path)
        return original(path)

    monkeypatch.setattr(observer, "read_bundle", tracked)
    second = run(**kwargs)
    assert second["new_card_count"] == 0
    assert second["bundle_index_cache_hits"] == 1
    assert second["bundle_index_cache_misses"] == 0
    assert reads == []
    assert second["valid_atomic_transitions"] == first["valid_atomic_transitions"]
    assert second["delivery_gaps"] == first["delivery_gaps"]


def test_new_boundary_does_not_count_old_boundary_cards(tmp_path: Path) -> None:
    boundary_path = tmp_path / "boundary.json"
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "new-boundary",
        "activated_at_utc": "2026-08-27T19:00:00Z",
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    old_card = {
        "schema_version": "transition_v2_canary1_card_v2",
        "canary_card_id": "old-card",
        "shadow_observation_id": "old-observation",
        "forward_boundary_id": "old-boundary",
        "status": "PROVEN",
    }
    _write(tmp_path / "cards.jsonl", old_card)
    for name, value in (
        ("registry.json", registry_with_value_policy()),
        ("execution.json", execution_contract()),
        ("policy.json", value_policy()),
    ):
        _write(tmp_path / name, value)
    report = run(
        bundle_roots=[tmp_path / "captures"],
        receipt_journal=tmp_path / "missing-receipts.jsonl",
        registry_path=tmp_path / "registry.json",
        execution_contract_path=tmp_path / "execution.json",
        value_policy_path=tmp_path / "policy.json",
        boundary_path=boundary_path,
        weather_journal_path=tmp_path / "weather.jsonl",
        card_journal_path=tmp_path / "cards.jsonl",
        report_path=tmp_path / "latest.json",
        recorded_at_utc="2026-08-27T19:01:00Z",
    )
    assert report["journal_card_count"] == 1
    assert report["current_schema_card_count"] == 0
    assert report["proven_card_count"] == 0
    assert report["forward_canary1_status"] == "WAITING_NATURAL_EVENT"
    assert report["latest_cards"] == []


def test_latency_boundary_preserves_old_breach_but_grades_only_new_events(
    tmp_path: Path,
) -> None:
    boundary_path = tmp_path / "boundary.json"
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "collection-boundary",
        "activated_at_utc": "2026-08-28T04:20:00Z",
        "causal_latency_evaluation_boundary": {
            "boundary_id": "resource-priority-boundary",
            "activated_at_utc": "2026-08-28T06:47:01Z",
            "basis": "source_first_seen_at_utc",
        },
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    cards = [
        {
            "schema_version": "transition_v2_canary1_card_v2",
            "canary_card_id": "old-slow",
            "shadow_observation_id": "old-slow-observation",
            "forward_boundary_id": "collection-boundary",
            "causal_timing": {
                "source_first_seen_at_utc": "2026-08-28T06:30:00Z",
                "source_first_seen_to_decision_seconds": 900,
            },
        },
        {
            "schema_version": "transition_v2_canary1_card_v2",
            "canary_card_id": "new-fast",
            "shadow_observation_id": "new-fast-observation",
            "forward_boundary_id": "collection-boundary",
            "causal_timing": {
                "source_first_seen_at_utc": "2026-08-28T06:50:00Z",
                "source_first_seen_to_decision_seconds": 120,
            },
        },
    ]
    card_journal = tmp_path / "cards.jsonl"
    card_journal.write_text(
        "".join(json.dumps(row) + "\n" for row in cards), encoding="utf-8"
    )
    for name, value in (
        ("registry.json", registry_with_value_policy()),
        ("execution.json", execution_contract()),
        ("policy.json", value_policy()),
    ):
        _write(tmp_path / name, value)

    report = run(
        bundle_roots=[tmp_path / "captures"],
        receipt_journal=tmp_path / "missing-receipts.jsonl",
        registry_path=tmp_path / "registry.json",
        execution_contract_path=tmp_path / "execution.json",
        value_policy_path=tmp_path / "policy.json",
        boundary_path=boundary_path,
        weather_journal_path=tmp_path / "weather.jsonl",
        card_journal_path=card_journal,
        report_path=tmp_path / "latest.json",
        recorded_at_utc="2026-08-28T07:00:00Z",
    )

    assert report["causal_latency_over_300s"] == 1
    assert report["pre_latency_boundary_measured_cards"] == 1
    assert report["post_latency_boundary_measured_cards"] == 1
    assert report["post_latency_boundary_within_300s"] == 1
    assert report["post_latency_boundary_over_300s"] == 0
    assert report["post_latency_boundary_status"] == "PROVEN"


def test_fahrenheit_card_before_route_boundary_is_diagnostic_for_latency(
    tmp_path: Path,
) -> None:
    boundary_path = tmp_path / "boundary.json"
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "collection-boundary",
        "activated_at_utc": "2026-08-28T04:20:00Z",
        "causal_latency_evaluation_boundary": {
            "boundary_id": "resource-priority-boundary",
            "activated_at_utc": "2026-08-28T06:47:01Z",
            "basis": "source_first_seen_at_utc",
        },
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    cards = [
        {
            "schema_version": "transition_v2_canary1_card_v2",
            "canary_card_id": "f-preboundary-slow",
            "shadow_observation_id": "f-preboundary-observation",
            "forward_boundary_id": "collection-boundary",
            # Cards written before the route release lack the explicit boundary
            # field, but retain the immutable interval identity schema.
            "transition_identity_schema_version": (
                "transition_market_interval_identity_v1"
            ),
            "causal_timing": {
                "source_first_seen_at_utc": "2026-08-28T13:54:25Z",
                "source_first_seen_to_decision_seconds": 2905,
            },
        },
        {
            "schema_version": "transition_v2_canary1_card_v2",
            "canary_card_id": "celsius-forward-fast",
            "shadow_observation_id": "celsius-forward-observation",
            "forward_boundary_id": "collection-boundary",
            "causal_timing": {
                "source_first_seen_at_utc": "2026-08-28T14:00:00Z",
                "source_first_seen_to_decision_seconds": 120,
            },
        },
    ]
    card_journal = tmp_path / "cards.jsonl"
    card_journal.write_text(
        "".join(json.dumps(row) + "\n" for row in cards), encoding="utf-8"
    )
    for name, value in (
        ("registry.json", registry_with_value_policy()),
        ("execution.json", execution_contract()),
        ("policy.json", value_policy()),
    ):
        _write(tmp_path / name, value)

    report = run(
        bundle_roots=[tmp_path / "captures"],
        receipt_journal=tmp_path / "missing-receipts.jsonl",
        registry_path=tmp_path / "registry.json",
        execution_contract_path=tmp_path / "execution.json",
        value_policy_path=tmp_path / "policy.json",
        boundary_path=boundary_path,
        weather_journal_path=tmp_path / "weather.jsonl",
        card_journal_path=card_journal,
        report_path=tmp_path / "latest.json",
        recorded_at_utc="2026-08-28T14:30:00Z",
    )

    assert report["causal_latency_over_300s"] == 1
    assert report["pre_latency_boundary_measured_cards"] == 1
    assert report["post_latency_boundary_measured_cards"] == 1
    assert report["post_latency_boundary_over_300s"] == 0
    assert report["post_latency_boundary_status"] == "PROVEN"


def test_rewritten_preboundary_atomic_bundle_is_not_a_delivery_gap(
    tmp_path: Path,
) -> None:
    bundle = executable_bundle()
    bundle["request"]["captured_at_utc"] = "2026-08-27T18:59:00Z"
    capture = (
        tmp_path / "captures" / bundle["request"]["request_id"]
        / "evidence_bundle.json"
    )
    _write(capture, bundle)
    scored = observe_bundle(
        registry_with_value_policy(), profiles(), bundle,
        recorded_at_utc="2026-08-27T18:59:30Z",
    )
    _write(tmp_path / "shadow.jsonl", scored)
    for name, value in (
        ("registry.json", registry_with_value_policy()),
        ("execution.json", execution_contract()),
        ("policy.json", value_policy()),
        ("boundary.json", {
            "schema_version": "transition_v2_canary1_forward_boundary_v1",
            "boundary_id": "request-time-boundary",
            "activated_at_utc": "2026-08-27T19:00:00Z",
            "safety": {"decision_influence": False, "paper_entry_allowed": False},
        }),
    ):
        _write(tmp_path / name, value)

    report = run(
        bundle_roots=[tmp_path / "captures"],
        receipt_journal=tmp_path / "shadow.jsonl",
        registry_path=tmp_path / "registry.json",
        execution_contract_path=tmp_path / "execution.json",
        value_policy_path=tmp_path / "policy.json",
        boundary_path=tmp_path / "boundary.json",
        weather_journal_path=tmp_path / "weather.jsonl",
        card_journal_path=tmp_path / "cards.jsonl",
        report_path=tmp_path / "latest.json",
        recorded_at_utc="2026-08-27T19:01:00Z",
    )

    assert report["atomic_bundles_excluded_by_request_boundary"] == 1
    assert report["valid_atomic_transitions"] == 0
    assert report["delivery_gaps"] == 0


def test_rkpk_two_steps_create_two_cards_and_repeat_is_idempotent(
    tmp_path: Path,
) -> None:
    def transition_bundle(reached: float, source_event_id: str) -> dict:
        bundle = deepcopy(executable_bundle())
        request = bundle["request"]
        request.update({
            "station": "RKPK", "city": "Busan", "local_date": "2026-08-26",
            "previous_max_native": reached - 1.0,
            "new_max_native": reached,
            "reached_temperature": reached,
            "target_temperature": reached + 1.0,
            "source_event_id": source_event_id,
            "observed_at_utc": "2026-08-26T05:30:00+00:00",
            "captured_at_utc": "2026-08-26T05:31:00+00:00",
            "transition_identity_schema_version": "transition_event_identity_v1",
        })
        identity = {
            "station": "RKPK", "local_date": "2026-08-26",
            "reached_temperature": reached,
            "target_temperature": reached + 1.0,
            "source_event_id": source_event_id,
        }
        transition_id = hashlib.sha256(json.dumps(
            identity, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()
        request["request_id"] = transition_id
        request["transition_event_id"] = transition_id
        passport = bundle["atomic_probability_passport"]
        generation = f"rkpk-generation-{int(reached)}"
        passport["capture_generation_id"] = generation
        event = passport["events"][0]
        event.update({
            "icao": "RKPK", "local_date": "2026-08-26",
            "capture_generation_id": generation,
            "captured_at_utc": "2026-08-26T05:31:30+00:00",
        })
        event["weather"]["running_daily_max_c"] = reached
        for role in event["ladder_roles"].values():
            role["capture_generation_id"] = generation
        exact = event["ladder_roles"]["higher_step_1_yes"]
        exact.update({
            "bucket_market_unit": reached + 1.0,
            "bucket_label": f"{int(reached + 1)}°C",
            "token_id": f"rkpk-yes-{int(reached + 1)}",
            "captured_at_utc": "2026-08-26T05:31:30+00:00",
        })
        return bundle

    bundles = [transition_bundle(33.0, "rkpk-33"), transition_bundle(34.0, "rkpk-34")]
    receipt_journal = tmp_path / "shadow.jsonl"
    for bundle in bundles:
        capture = tmp_path / "captures" / bundle["request"]["request_id"] / "evidence_bundle.json"
        _write(capture, bundle)
        scored = observe_bundle(
            registry_with_value_policy(), profiles(), bundle,
            recorded_at_utc="2026-08-26T05:32:00Z",
        )
        with receipt_journal.open("a", encoding="utf-8") as target:
            target.write(json.dumps(scored) + "\n")

    registry_path = tmp_path / "registry.json"
    execution_path = tmp_path / "execution.json"
    policy_path = tmp_path / "policy.json"
    boundary_path = tmp_path / "boundary.json"
    _write(registry_path, registry_with_value_policy())
    _write(execution_path, execution_contract())
    _write(policy_path, value_policy())
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "rkpk-delivery-regression",
        "activated_at_utc": "2026-08-20T00:00:00Z",
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    kwargs = {
        "bundle_roots": [tmp_path / "captures"],
        "receipt_journal": receipt_journal,
        "registry_path": registry_path,
        "execution_contract_path": execution_path,
        "value_policy_path": policy_path,
        "boundary_path": boundary_path,
        "weather_journal_path": tmp_path / "weather.jsonl",
        "card_journal_path": tmp_path / "cards.jsonl",
        "report_path": tmp_path / "latest.json",
        "recorded_at_utc": "2026-08-26T05:33:00Z",
    }
    first = run(**kwargs)
    repeated = run(**kwargs)
    cards = [json.loads(line) for line in (tmp_path / "cards.jsonl").read_text().splitlines()]

    assert first["valid_atomic_transitions"] == 2
    assert first["transition_requests_created"] == 2
    assert first["transition_cards_created"] == 2
    assert first["delivery_gaps"] == 0
    assert [(row["reached_temperature"], row["target_temperature"]) for row in cards] == [
        (33.0, 34.0), (34.0, 35.0),
    ]
    assert repeated["new_card_count"] == 0
    assert repeated["transition_cards_created"] == 2

    source_bridge_path = tmp_path / "source-bridge.json"
    _write(source_bridge_path, {
        "schema_version": "station_max_jump_source_bridge_v1",
        "updated_at_utc": "2026-08-26T05:34:00Z",
        "source_transition_candidates_observed": 1,
        "unsupported_transition_observations": 0,
        "intake_delivery_gap_rows": [{
            "station": "NZWN",
            "local_date": "2026-08-26",
            "reason_code": "TRANSITION_REQUEST_NOT_CREATED_AT_INTAKE",
        }],
    })
    with_intake_gap = run(
        **kwargs, source_bridge_state_path=source_bridge_path,
    )
    assert with_intake_gap["delivery_gaps"] == 1
    assert with_intake_gap["source_bridge_intake_delivery_gaps"] == 1
    assert with_intake_gap["delivery_gap_rows"][0]["delivery_stage"] == (
        "source_bridge_intake"
    )
