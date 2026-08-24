from decimal import Decimal

from core.transition_calibration_latency_v1 import (
    build_latency_observation, summarize_latency,
)


def identity():
    return {
        "edge_observation_id": "e1", "station": "LTAC",
        "station_local_date": "2026-08-22", "generation_id": "g1",
    }


def clocks(**changes):
    value = {
        "source_observed_at_utc": "2026-08-22T10:00:00Z",
        "source_ingested_at_utc": "2026-08-22T10:00:01Z",
        "transition_detected_at_utc": "2026-08-22T10:00:02Z",
        "probability_decided_at_utc": "2026-08-22T10:00:03Z",
        "book_requested_at_utc": "2026-08-22T10:00:04Z",
        "market_snapshot_at_utc": "2026-08-22T10:00:05Z",
        "book_received_at_utc": "2026-08-22T10:00:06Z",
        "edge_observed_at_utc": "2026-08-22T10:00:07Z",
    }
    value.update(changes)
    return value


def test_complete_component_latency_is_deterministic_and_non_economic():
    value = build_latency_observation(identity(), clocks())
    assert value["status"] == "ACCEPTED"
    assert value["durations_seconds"]["source_to_edge_seconds"] == "7.0"
    assert value["durations_seconds"]["transition_to_probability_seconds"] == "1.0"
    assert value["durations_seconds"]["transition_to_ready_seconds"] == "5.0"
    assert value["safety"]["order_path_allowed"] is False
    assert value == build_latency_observation(identity(), clocks())


def test_transition_to_ready_over_contract_is_visible_and_rejected():
    value = build_latency_observation(
        identity(),
        clocks(edge_observed_at_utc="2026-08-22T10:05:03Z"),
        max_transition_to_ready_seconds=Decimal("300"),
    )
    assert value["status"] == "REJECTED"
    assert value["reason_code"] == "TRANSITION_TO_READY_LATENCY_EXCEEDED"
    assert value["durations_seconds"]["transition_to_ready_seconds"] == "301.0"
    assert value["max_transition_to_ready_seconds"] == "300"


def test_missing_and_impossible_clocks_are_not_silently_dropped():
    missing = clocks()
    missing.pop("source_ingested_at_utc")
    assert build_latency_observation(identity(), missing)["status"] == "WAITING"
    invalid = clocks(source_ingested_at_utc="2026-08-22T09:59:59Z")
    assert build_latency_observation(identity(), invalid)["reason_code"] == "LATENCY_CLOCK_ORDER_INVALID"


def test_latency_summary_shows_accepted_waiting_and_invalid_counts():
    accepted = build_latency_observation(identity(), clocks())
    waiting_clocks = clocks()
    waiting_clocks.pop("edge_observed_at_utc")
    waiting = build_latency_observation({**identity(), "edge_observation_id": "e2"}, waiting_clocks)
    invalid = build_latency_observation(
        {**identity(), "edge_observation_id": "e3"},
        clocks(book_received_at_utc="2026-08-22T10:00:02Z"),
    )
    report = summarize_latency([accepted, waiting, invalid])
    assert report["status_counts"] == {
        "ACCEPTED": 1, "WAITING": 1, "INVALID": 1, "REJECTED": 0,
    }
    assert report["metrics"]["source_to_edge_seconds"]["median_seconds"] == "7.0"


def test_venue_last_update_may_predate_request_without_breaking_causality():
    value = build_latency_observation(
        identity(), clocks(market_snapshot_at_utc="2026-08-22T09:59:50Z")
    )
    assert value["status"] == "ACCEPTED"
    assert value["durations_seconds"]["book_last_update_age_at_request_seconds"] == "14.0"


def test_first_seen_and_bridge_clocks_split_pre_transition_latency() -> None:
    value = build_latency_observation(
        identity(),
        clocks(
            source_first_seen_at_utc="2026-08-22T10:00:00.5Z",
            bridge_emitted_at_utc="2026-08-22T10:00:01.5Z",
        ),
    )
    assert value["status"] == "ACCEPTED"
    assert value["durations_seconds"]["source_to_first_seen_seconds"] == "0.5"
    assert value["durations_seconds"]["first_seen_to_weather_snapshot_seconds"] == "0.5"
    assert value["durations_seconds"]["weather_snapshot_to_bridge_seconds"] == "0.5"
    assert value["durations_seconds"]["bridge_to_edge_seconds"] == "5.5"
    assert value["clock_semantics"]["source_ingested_at_utc"] == (
        "weather_snapshot_captured_at_utc"
    )


def test_impossible_first_seen_or_bridge_clock_is_rejected() -> None:
    before_observation = build_latency_observation(
        identity(), clocks(source_first_seen_at_utc="2026-08-22T09:59:59Z")
    )
    assert before_observation["reason_code"] == (
        "SOURCE_FIRST_SEEN_CLOCK_ORDER_INVALID"
    )
    after_edge = build_latency_observation(
        identity(), clocks(bridge_emitted_at_utc="2026-08-22T10:00:08Z")
    )
    assert after_edge["reason_code"] == "BRIDGE_EMITTED_CLOCK_ORDER_INVALID"


def test_missing_new_observability_clocks_does_not_rewrite_legacy_rows() -> None:
    value = build_latency_observation(identity(), clocks())
    assert value["status"] == "ACCEPTED"
    assert value["clock_semantics"]["source_first_seen_at_utc"] == "NO_EVIDENCE"
    assert "source_to_first_seen_seconds" not in value["durations_seconds"]
