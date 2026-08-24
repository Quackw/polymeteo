from datetime import datetime, timezone
from pathlib import Path

from work.capture_transition_calibration_market_v1 import capture_cycle


def receipt():
    return {
        "status": "SCORED", "shadow_observation_id": "obs1", "station": "LTAC",
        "market_date": "2026-08-22", "decision_at_utc": "2026-08-22T10:00:00Z",
        "exact_next": {"token_id": "yes31", "side": "YES", "bucket_label": "31",
                       "condition_id": "0xmarket31", "market_id": "market-31"},
    }


def quote(target, timeout):
    return {
        **target, "request_started_at_utc": "2026-08-22T10:00:01Z",
        "received_at_utc": "2026-08-22T10:00:03Z", "book_timestamp": 1787392802000,
        "fetch_status": "ok", "error": "", "bids_top": [{"price": .4, "size": 20}],
        "asks_top": [{"price": .41, "size": 20}], "order_min_size": 5,
        "min_tick": .01, "book_hash": "h1", "book_asset_id": "yes31",
        "book_market": "0xmarket31",
    }


def test_first_post_decision_book_is_proven_and_get_only():
    state, completed = capture_cycle(
        [receipt()], {}, boundary_at_utc="2026-08-22T09:59:00Z", fetcher=quote,
        now=datetime(2026, 8, 22, 10, 0, 4, tzinfo=timezone.utc),
    )
    row = completed[0]
    assert row["status"] == "PROVEN"
    assert row["market_evidence"]["book_requested_at"] > row["decision_at_utc"]
    assert row["market_evidence"]["first_valid_causal_result"] is True
    assert row["market_evidence"]["asset_id"] == "yes31"
    assert row["market_evidence"]["book_market"] == "0xmarket31"
    assert row["safety"]["orders_sent"] is False
    assert state["safety"]["economic_authority"] is False


def test_predecision_or_one_sided_book_waits_with_full_attempt_lineage():
    def bad(target, timeout):
        value = quote(target, timeout)
        value["request_started_at_utc"] = "2026-08-22T09:59:59Z"
        value["asks_top"] = []
        return value

    first, completed = capture_cycle(
        [receipt()], {}, boundary_at_utc="2026-08-22T09:00:00Z", fetcher=bad,
        now=datetime(2026, 8, 22, 10, 0, 4, tzinfo=timezone.utc),
    )
    assert completed == []
    assert first["observations"]["obs1"]["status"] == "WAITING"
    second, _ = capture_cycle(
        [receipt()], first, boundary_at_utc="2026-08-22T09:00:00Z", fetcher=bad,
        now=datetime(2026, 8, 22, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert second["observations"]["obs1"]["attempt_count"] == 2


def test_market_capture_units_are_read_only_get_only_and_bounded():
    root = Path(__file__).parents[1]
    service = (root / "deploy/systemd/weather-transition-calibration-market-v1.service").read_text()
    assert "CPUQuota=10%" in service and "MemoryMax=128M" in service
    assert "capture_transition_calibration_market_v1.py" in service
    assert "order" not in service.split("ExecStart=", 1)[1].splitlines()[0].lower()
    assert "EnvironmentFile=" not in service


def test_late_start_expires_without_fetching_future_book():
    def forbidden(target, timeout):
        raise AssertionError("late observation must not fetch")

    state, completed = capture_cycle(
        [receipt()], {}, boundary_at_utc="2026-08-22T09:00:00Z", fetcher=forbidden,
        now=datetime(2026, 8, 22, 10, 6, 0, tzinfo=timezone.utc),
        max_latency_seconds=300,
    )
    assert completed[0]["status"] == "EXPIRED"
    assert completed[0]["reason_code"] == "POST_DECISION_MARKET_LATENCY_WINDOW_EXPIRED"
    assert state["observations"]["obs1"]["economic_action"] == "NONE"


def test_token_or_condition_mismatch_never_becomes_proven():
    def wrong_market(target, timeout):
        value = quote(target, timeout)
        value["book_asset_id"] = "different-token"
        value["book_market"] = "0xdifferent-market"
        return value

    state, completed = capture_cycle(
        [receipt()], {}, boundary_at_utc="2026-08-22T09:00:00Z", fetcher=wrong_market,
        now=datetime(2026, 8, 22, 10, 0, 4, tzinfo=timezone.utc),
    )
    assert completed == []
    attempt = state["observations"]["obs1"]["attempts"][0]
    assert attempt["valid"] is False
    assert attempt["book_asset_id"] == "different-token"
    assert attempt["expected_condition_id"] == "0xmarket31"
