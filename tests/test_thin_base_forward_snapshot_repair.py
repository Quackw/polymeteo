from __future__ import annotations

from scripts.build_thin_base_forward_snapshot_repair import classify_repair


def test_classify_waits_for_market_topology_before_counting_forward_days() -> None:
    status, action = classify_repair(
        forward_days=1,
        remaining_days=6,
        topology_status="vanished_or_404",
        open_markets=0,
        integrity_status="critical",
        health_status="yellow",
        lane="weak_edge",
    )

    assert status == "wait_for_market_topology"
    assert "open market topology" in action


def test_classify_source_blocked_city_keeps_source_first() -> None:
    status, action = classify_repair(
        forward_days=1,
        remaining_days=6,
        topology_status="quote_rows_present",
        open_markets=8,
        integrity_status="warning",
        health_status="red",
        lane="closeout_blocked",
    )

    assert status == "source_first_then_forward"
    assert "closeout proof" in action


def test_classify_floor_met_routes_to_edge_review() -> None:
    status, action = classify_repair(
        forward_days=7,
        remaining_days=0,
        topology_status="quote_rows_present",
        open_markets=8,
        integrity_status="warning",
        health_status="yellow",
        lane="weak_edge",
    )

    assert status == "ready_for_edge_review"
    assert "edge" in action
