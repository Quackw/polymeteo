from core.transition_calibration_canary_v1 import build_canary_readiness


BOUNDARY = "2026-08-22T10:00:00Z"
ZERO = {
    "live_orders": 0, "new_canonical_paper_positions": 0,
    "owner_mutations": 0, "canonical_portfolio_mutations": 0,
    "risk_mutations": 0,
}


def event(station="LTAC", day="2026-08-22", **changes):
    value = {
        "event_kind": "NATURAL_FORWARD", "station": station,
        "station_local_date": day, "edge_observation_id": f"{station}-{day}",
        "edge_observed_at_utc": "2026-08-22T10:05:00Z",
        "decision_at_utc": "2026-08-22T10:01:00Z",
        "edge_status": "ACCEPTED", "latency_status": "ACCEPTED",
        "economic_action": "NONE", "mutation_counters": dict(ZERO),
    }
    value.update(changes)
    return value


def test_no_boundary_is_not_started_and_synthetic_never_counts():
    assert build_canary_readiness([], activation_boundary_utc=None)["status"] == "NOT_STARTED"
    value = event(event_kind="SYNTHETIC")
    report = build_canary_readiness([value], activation_boundary_utc=BOUNDARY)
    assert report["canary_1"]["status"] == "WAITING_NATURAL_EVENT"


def test_same_station_day_does_not_become_canary_two():
    first = event()
    second = event(edge_observation_id="second", edge_observed_at_utc="2026-08-22T10:06:00Z")
    report = build_canary_readiness([first, second], activation_boundary_utc=BOUNDARY)
    assert report["canary_1"]["status"] == "VALIDATED"
    assert report["canary_2"]["status"] == "WAITING_NATURAL_EVENT"


def test_two_independent_natural_station_days_validate_without_mutations():
    report = build_canary_readiness(
        [event(), event(station="EDDM", day="2026-08-23", edge_observed_at_utc="2026-08-23T09:00:00Z")],
        activation_boundary_utc=BOUNDARY,
    )
    assert report["status"] == "VALIDATED"
    assert report["canary_2"]["station"] == "EDDM"
    assert report["validated_independent_station_days"] == 2


def test_mutation_or_missing_latency_fails_canary_and_preserves_reason_record():
    dirty = event(mutation_counters={**ZERO, "owner_mutations": 1})
    missing = event(station="EDDM", latency_status="WAITING")
    report = build_canary_readiness([dirty, missing], activation_boundary_utc=BOUNDARY)
    assert report["status"] == "WAITING_NATURAL_EVENT"
    assert len(report["failed_natural_events"]) == 1
    assert report["pending_natural_events"][0]["status"] == "WAITING_EVIDENCE"
