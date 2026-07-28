from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck_v2 as weatherbuck_v2  # noqa: E402
import build_weatherbuck_market_first as market_first  # noqa: E402


def test_jsonl_reader_keeps_only_bounded_fresh_tail(tmp_path: Path) -> None:
    journal = tmp_path / "fifth.jsonl"
    journal.write_text(
        "".join(f'{{"row": {number}}}\n' for number in range(8)),
        encoding="utf-8",
    )

    rows = weatherbuck_v2.read_jsonl(journal, max_rows=3)

    assert [row["row"] for row in rows] == [5, 6, 7]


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
        "model_center_c": 30.7,
        "opened_at_utc": opened_at,
        "market_corridor": ["29", "30", "31"],
        "legs": [
            leg(1, 30.0, "leader", price=0.4),
            leg(2, 29.0, "second", price=0.3),
            leg(3, third_center, "third", price=0.2),
        ],
        "leader_no_control_leg": {
            **leg(1, 30.0, "leader-no", price=0.6),
            "side": "NO",
            "condition_id": "leader-condition",
        },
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


def test_cooler_case_is_kept_in_observation_census_without_money_entry() -> None:
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
        "observed_cases": {},
    }
    source = {
        "cases": {
            "manila": source_case(
                "2026-07-27T10:05:00+00:00",
                third_center=28.0,
            )
        }
    }

    state, opened, observations = weatherbuck_v2.build(
        source,
        prior,
        now=datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc),
    )
    payload = weatherbuck_v2.report(state, source, opened, observations)

    assert state["cases"] == {}
    assert state["observed_cases"]["manila"]["selected_for_money_paper"] is False
    assert payload["summary"]["prospective_cases"] == 0
    assert payload["summary"]["observed_city_cases"] == 1
    assert payload["observation_census"][0]["classification"] == (
        "rank_3_not_hotter_than_rank_1"
    )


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
    portfolios = case["entry_portfolios"]
    assert portfolios["exact_hotter_rank_3"]["hold_pnl_after_costs_usd"] == 3.96
    assert portfolios["adjacent_split"]["hold_pnl_after_costs_usd"] == 1.46
    assert portfolios["leader_no_plus_hotter_yes"]["status"] == "SETTLED"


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


def test_fifth_layer_advisory_is_cutoff_safe_and_cannot_close_any_lane() -> None:
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    source = {
        "cases": {
            "new": source_case("2026-07-27T10:05:00+00:00")
        }
    }
    fifth_rows = [
        {
            "icao": "TEST",
            "local_date": "2026-07-27",
            "recorded_at_utc": "2026-07-27T10:04:00+00:00",
            "source_cutoff_utc": "2026-07-27T10:04:00+00:00",
            "weather_snapshot": {
                "current_temp_c": 30,
                "observed_max_c": 30,
                "remaining_gain_c": 1,
            },
            "decision": {
                "verdict": "HEATING_CONTINUES",
                "paper_management_advisory": "protect_hold_lane",
                "observed_scenarios": ["late_solar_recovery"],
            },
        },
        {
            "icao": "TEST",
            "local_date": "2026-07-27",
            "recorded_at_utc": "2026-07-27T10:30:00+00:00",
            "source_cutoff_utc": "2026-07-27T10:30:00+00:00",
            "weather_snapshot": {"current_temp_c": 31},
            "decision": {"verdict": "COOLING_STARTED"},
        },
    ]

    state, _, _ = weatherbuck_v2.build(
        source,
        prior,
        fifth_rows=fifth_rows,
        now=datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc),
    )
    case = state["cases"]["new"]
    management = case["latest_fifth_layer_management"]

    assert management["paper_management_advisory"] == "protect_hold_lane"
    assert management["close_permission"] is False
    assert management["decision_influence"] is False
    assert management["observed_scenarios"] == ["late_solar_recovery"]
    assert all(
        lane["status"] in {"OPEN", "OFFICIAL_PENDING"}
        for lane in case["exit_lanes"].values()
    )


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


def test_four_entry_portfolios_are_non_blocking_and_cost_normalized() -> None:
    case = source_case("2026-07-27T10:05:00+00:00")
    selected = case["legs"][2]
    bias = {
        "strictly_prior_official_cases": 2,
        "median_model_error_c": 0.4,
        "fallback_without_history": False,
    }

    portfolios = weatherbuck_v2.entry_portfolios(case, selected, bias)

    assert set(portfolios) == {
        "exact_hotter_rank_3",
        "adjacent_split",
        "leader_no_plus_hotter_yes",
        "prior_bias_corrected_exact",
    }
    assert all(portfolio["paper_only"] is True for portfolio in portfolios.values())
    assert all(portfolio["paper_cash_usd"] == 1.0 for portfolio in portfolios.values())
    assert len(portfolios["adjacent_split"]["legs"]) == 2
    assert {leg["side"] for leg in portfolios["leader_no_plus_hotter_yes"]["legs"]} == {
        "YES",
        "NO",
    }


def test_station_bias_uses_only_strictly_prior_official_cases() -> None:
    target = source_case("2026-07-27T10:05:00+00:00")
    prior = source_case("2026-07-26T10:05:00+00:00", settled=True)
    prior["date"] = "2026-07-26"
    prior["settlement_truth_c"] = 31.2
    prior["model_center_c"] = 30.2
    future = source_case("2026-07-28T10:05:00+00:00", settled=True)
    future["date"] = "2026-07-28"
    future["settlement_truth_c"] = 20.0
    future["model_center_c"] = 40.0

    context = weatherbuck_v2.station_bias_context(
        {"prior": prior, "target": target, "future": future},
        target,
    )

    assert context["strictly_prior_official_cases"] == 1
    assert context["median_model_error_c"] == 1.0
    assert context["fallback_without_history"] is False


def test_market_first_preserves_executable_no_companion_for_pair() -> None:
    yes = {
        "condition_id": "condition-1",
        "side": "YES",
    }
    no = {
        "condition_id": "condition-1",
        "side": "NO",
        "bucket_label": "30",
        "token_id": "leader-no",
        "best_ask": 0.6,
        "best_bid": 0.58,
        "asks_top": [{"price": 0.6, "size": 10.0}],
        "bids_top": [{"price": 0.58, "size": 12.0}],
        "fill_1usd": {
            "avg_price": 0.6,
            "shares": 1.66666667,
            "fully_filled": True,
        },
        "model_features": {
            "bucket_interval_c": {"low": 29.5, "high": 30.5},
        },
    }

    companion = market_first.companion_outcome_row([yes, no], yes, "NO")
    control = market_first.control_leg_from_row(companion, rank=1)

    assert control is not None
    assert control["side"] == "NO"
    assert control["entry_execution_passport"]["fully_filled"] is True


def test_fast_tail_drops_possibly_partial_first_capture(tmp_path, monkeypatch) -> None:
    journal = tmp_path / "books.jsonl"
    journal.write_text("xx", encoding="utf-8")
    rows = [
        {"captured_at_utc": "2026-07-27T10:00:01Z", "icao": "AAA", "local_date": "2026-07-27"},
        {"captured_at_utc": "2026-07-27T10:00:02Z", "icao": "AAA", "local_date": "2026-07-27"},
        {"captured_at_utc": "2026-07-27T10:05:01Z", "icao": "BBB", "local_date": "2026-07-27"},
    ]
    monkeypatch.setattr(market_first.base, "read_jsonl", lambda _path, _limit: rows)

    recent = market_first.recent_complete_rows(journal, 1)

    assert recent == [rows[2]]


def test_weatherbuck_timers_follow_each_five_minute_book_capture() -> None:
    root = Path(__file__).resolve().parents[1]
    market_timer = (
        root / "ops/polymeteo/systemd/weather-weatherbuck-market-first.timer"
    ).read_text(encoding="utf-8")
    v2_timer = (
        root / "ops/polymeteo/systemd/weather-weatherbuck-v2.timer"
    ).read_text(encoding="utf-8")

    assert "OnCalendar=*-*-* *:02/5:00" in market_timer
    assert "OnCalendar=*-*-* *:04/5:00" in v2_timer
