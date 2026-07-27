from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck_v2 as weatherbuck_v2  # noqa: E402
import build_weatherbuck_market_first as market_first  # noqa: E402


def leg(rank: int, center: float, token: str, *, price: float = 0.2) -> dict:
    return {
        "rank": rank,
        "bucket": str(int(center)),
        "token_id": token,
        "interval_low_c": center - 0.5,
        "interval_high_c": center + 0.5,
        "entry_avg_ask": price,
        "entry_taker_fee_usd": 0.04,
        "entry_execution_passport": {
            "best_ask": price,
            "best_bid": price - 0.01,
            "spread": 0.01,
            "ask_depth_shares": 100.0,
            "bid_depth_shares": 120.0,
            "fully_filled": True,
        },
        "entry_weather_snapshot": {
            "date_aligned": True,
            "day_state": "BUILDING",
            "remaining_gain_c": 1.0,
        },
        "shares": 1.0 / price,
        "status": "OPEN",
    }


def source_case(opened_at: str, *, third_center: float = 31.0, settled: bool = False) -> dict:
    case = {
        "schema_version": "weatherbuck_market_first_case_v1",
        "city": "Test City",
        "station": "TEST",
        "date": "2026-07-27",
        "opened_at_utc": opened_at,
        "market_corridor": ["29", "30", "31"],
        "legs": [
            leg(1, 30.0, "leader", price=0.4),
            leg(2, 29.0, "second", price=0.3),
            leg(3, third_center, "third", price=0.2),
        ],
    }
    if settled:
        case.update(
            {
                "settlement_status": "SETTLED",
                "settled_at_utc": "2026-07-28T00:00:00+00:00",
                "settlement_token_prices": {"leader": 0.0, "second": 0.0, "third": 1.0},
            }
        )
    return case


def test_selects_only_third_rank_when_it_is_hotter() -> None:
    case = source_case("2026-07-27T10:05:00+00:00")

    selected, reason = weatherbuck_v2.classify_case(case)

    assert reason == "selected_hotter_rank_3"
    assert selected is not None
    assert selected["token_id"] == "third"


def test_does_not_hide_a_cooler_third_rank_observation() -> None:
    case = source_case("2026-07-27T10:05:00+00:00", third_center=28.0)

    selected, reason = weatherbuck_v2.classify_case(case)

    assert selected is None
    assert reason == "rank_3_not_hotter_than_rank_1"


def test_first_run_is_strictly_prospective() -> None:
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)
    old = source_case("2026-07-27T09:55:00+00:00")
    source = {"cases": {"old": old}}

    state, opened, observations = weatherbuck_v2.build(source, {}, now=now)

    assert not state["cases"]
    assert not opened
    assert observations["before_prospective_start"] == 1

    source["cases"]["new"] = source_case("2026-07-27T10:05:00+00:00")
    state, opened, _ = weatherbuck_v2.build(
        source,
        state,
        now=datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc),
    )
    assert list(state["cases"]) == ["new"]
    assert len(opened) == 1


def test_official_settlement_uses_hold_policy_after_costs() -> None:
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    source = {"cases": {"new": source_case("2026-07-27T10:05:00+00:00", settled=True)}}

    state, _, _ = weatherbuck_v2.build(source, prior, now=now)
    case = state["cases"]["new"]

    assert case["status"] == "SETTLED"
    assert case["hold_settlement_pnl_usd"] == 3.96


def test_historical_reference_is_separate_from_prospective_summary() -> None:
    settled = source_case("2026-07-26T10:05:00+00:00", settled=True)
    source = {"cases": {"historical": settled}}
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)

    state, opened, observations = weatherbuck_v2.build(source, {}, now=now)
    payload = weatherbuck_v2.report(state, source, opened, observations)

    assert payload["summary"]["prospective_cases"] == 0
    historical = payload["historical_reference"]["groups"]["hotter_rank_3_all"]
    assert historical["cases"] == 1
    assert historical["pnl_after_costs_usd"] == 3.96


def test_new_case_keeps_execution_weather_and_control_baskets() -> None:
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    source = {"cases": {"new": source_case("2026-07-27T10:05:00+00:00")}}
    day_state = {
        "TEST": {
            "date": "2026-07-27",
            "day_max": 29.0,
            "last_day_state_info": {
                "state": "BUILDING",
                "remaining_gain": 1.2,
                "hours_to_peak": 2.0,
            },
        }
    }

    state, _, _ = weatherbuck_v2.build(
        source,
        prior,
        day_state=day_state,
        now=datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc),
    )
    case = state["cases"]["new"]

    assert case["entry_execution_passport"]["fully_filled"] is True
    assert case["entry_weather_diagnostic"] == "heating_supported"
    assert len(case["control_baskets"]) == 3
    assert case["latest_weather_snapshot"]["heating_diagnostic"] == "heating_supported"
    assert case["latest_weather_snapshot"]["non_blocking"] is True


def test_parallel_exit_lanes_use_real_later_bid_and_hold_settlement() -> None:
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    case = source_case("2026-07-27T10:05:00+00:00")
    third = case["legs"][2]
    third["latest_exit_execution"] = {
        "captured_at_utc": "2026-07-27T10:20:00+00:00",
        "net_proceeds_usd": 1.4,
        "fully_filled": True,
        "visible_bid_depth_shares": 100.0,
    }
    third["peak_exit_execution"] = dict(third["latest_exit_execution"])
    source = {"cases": {"new": case}}

    state, _, _ = weatherbuck_v2.build(
        source,
        prior,
        now=datetime(2026, 7, 27, 10, 25, tzinfo=timezone.utc),
    )
    target = state["cases"]["new"]

    assert target["exit_lanes"]["quick"]["status"] == "EXITED"
    assert target["exit_lanes"]["profit_25"]["status"] == "EXITED"
    assert target["exit_lanes"]["profit_75"]["status"] == "OPEN"

    case.update(
        {
            "settlement_status": "SETTLED",
            "settled_at_utc": "2026-07-28T00:00:00+00:00",
            "settlement_token_prices": {"leader": 0.0, "second": 0.0, "third": 1.0},
        }
    )
    state, _, _ = weatherbuck_v2.build(
        source,
        state,
        now=datetime(2026, 7, 28, 0, 5, tzinfo=timezone.utc),
    )
    target = state["cases"]["new"]
    assert target["exit_lanes"]["hold"]["pnl_after_costs_usd"] == 3.96
    assert target["exit_lanes"]["profit_75"]["status"] == "SETTLED_FALLBACK"


def test_market_first_entry_passport_preserves_book_depth_and_fill() -> None:
    row = {
        "captured_at_utc": "2026-07-27T10:05:00+00:00",
        "book_hash": "book-1",
        "best_ask": 0.2,
        "best_bid": 0.18,
        "spread": 0.02,
        "asks_top": [{"price": 0.2, "size": 10.0}],
        "bids_top": [{"price": 0.18, "size": 12.0}],
        "ask_depth_usd": 2.0,
        "bid_depth_usd": 2.16,
        "fill_1usd": {
            "avg_price": 0.2,
            "shares": 5.0,
            "fully_filled": True,
        },
        "min_tick": 0.01,
        "order_min_size": 5.0,
    }

    passport = market_first.entry_execution_passport(row, 0.2, 5.0)

    assert passport["fully_filled"] is True
    assert passport["ask_depth_shares"] == 10.0
    assert passport["bid_depth_shares"] == 12.0
    assert passport["book_hash"] == "book-1"
