from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck_v2 as weatherbuck_v2  # noqa: E402
import build_weatherbuck_market_first as market_first  # noqa: E402


def test_hko_weather_snapshot_uses_hko_not_hotter_vhhh() -> None:
    snapshot = weatherbuck_v2.current_weather_snapshot(
        {
            "rows": {
                "HKO": {"fields": {"current_temp_c": 30.5}},
                "VHHH": {"fields": {"current_temp_c": 30.5}},
            }
        },
        {"HKO": {"date": "2026-08-03", "day_max": 30.5}},
        "HKO",
        "2026-08-03",
        captured_at_utc="2026-08-03T07:00:00+00:00",
        hko_official={
            "date": "2026-08-03",
            "live_source_status": "live_provisional_available",
            "final_source_status": "final_not_published",
            "observed_at_utc": "2026-08-03T06:55:00+00:00",
            "age_minutes": 5,
            "hko_current_temp_c": 28.9,
            "hko_running_daily_max_c": 28.9,
            "vhhh_current_temp_c": 30.5,
            "vhhh_running_daily_max_c": 30.5,
            "hko_vhhh_delta_c": -1.6,
        },
    )

    assert snapshot["current_temp_c"] == 28.9
    assert snapshot["observed_max_c"] == 28.9
    assert snapshot["vhhh_current_temp_c"] == 30.5
    assert snapshot["vhhh_decision_influence"] is False
    assert snapshot["physical_pass_station"] == "HKO"
    assert snapshot["bucket_rule"] == "one_decimal_floor"


def test_hko_missing_or_wrong_date_is_saved_but_never_falls_back_to_vhhh() -> None:
    base_aviation = {"rows": {"HKO": {"fields": {"current_temp_c": 30.5}}}}
    base_day_state = {"HKO": {"date": "2026-08-03", "day_max": 30.5}}

    missing = weatherbuck_v2.current_weather_snapshot(
        base_aviation,
        base_day_state,
        "HKO",
        "2026-08-03",
        captured_at_utc="2026-08-03T07:00:00+00:00",
    )
    wrong_date = weatherbuck_v2.current_weather_snapshot(
        base_aviation,
        base_day_state,
        "HKO",
        "2026-08-03",
        captured_at_utc="2026-08-03T07:00:00+00:00",
        hko_official={
            "date": "2026-08-02",
            "live_source_status": "live_provisional_available",
            "hko_current_temp_c": 28.9,
            "hko_running_daily_max_c": 28.9,
        },
    )

    assert missing["source_missing"] is True
    assert missing["current_temp_c"] is None
    assert missing["observed_max_c"] is None
    assert wrong_date["date_aligned"] is False
    assert wrong_date["current_temp_c"] is None
    assert wrong_date["observed_max_c"] is None


def test_hko_stale_live_source_cannot_confirm_dynamic_weather() -> None:
    snapshot = weatherbuck_v2.current_weather_snapshot(
        {},
        {},
        "HKO",
        "2026-08-03",
        captured_at_utc="2026-08-03T07:00:00+00:00",
        hko_official={
            "date": "2026-08-03",
            "live_source_status": "live_provisional_stale",
            "age_minutes": 90,
            "hko_current_temp_c": 28.9,
            "hko_running_daily_max_c": 28.9,
        },
    )

    assert snapshot["fresh"] is False
    assert snapshot["current_temp_c"] is None
    assert snapshot["hko_current_temp_c"] == 28.9
    assert snapshot["observed_max_c"] == 28.9
    assert weatherbuck_v2.entry_evidence_mode(snapshot) == "FORECAST_OR_WEATHER_MISSING"


def test_partial_depth_is_preserved_without_executing_a_full_replacement() -> None:
    sold = weatherbuck_v2._sequential_sell(
        [{"price": 0.42, "size": 2.0}],
        6.0,
    )
    bought = weatherbuck_v2._sequential_buy(
        [{"price": 0.08, "size": 4.0}],
        1.0,
    )

    assert sold["executable"] is False
    assert sold["partial_fill"] is True
    assert sold["filled_shares"] == 2.0
    assert sold["unfilled_shares"] == 4.0
    assert sold["gross_proceeds_usd"] == 0.84
    assert sold["levels_used"] == [{"price": 0.42, "shares": 2.0}]
    assert bought["executable"] is False
    assert bought["partial_fill"] is True
    assert bought["shares"] == 4.0
    assert bought["unspent_cash_usd"] > 0.0
    assert bought["levels_used"] == [{"price": 0.08, "shares": 4.0}]


def test_dynamic_book_view_keeps_fixed_stake_fill_proof_not_full_ladder() -> None:
    view = weatherbuck_v2.dynamic_book_view(
        {
            "captured_at_utc": "2026-08-03T12:00:00+00:00",
            "best_bid": 0.3,
            "best_ask": 0.4,
            "spread": 0.1,
            "bid_depth_usd": 30.0,
            "ask_depth_usd": 50.0,
            "asks_top": [
                {"price": 0.4, "size": 1.0},
                {"price": 0.41, "size": 99.0},
                {"price": 0.9, "size": 999.0},
            ],
            "unrelated_large_field": "must not enter WeatherBuck state",
        }
    )

    assert view["best_ask"] == 0.4
    assert view["asks_top"] == [
        {"price": 0.4, "size": 1.0},
        {"price": 0.41, "size": pytest.approx((1.0 - 0.4) / 0.41)},
    ]
    assert "unrelated_large_field" not in view
    assert weatherbuck_v2._dynamic_book_evidence(
        view, now=datetime(2026, 8, 3, 12, 1, tzinfo=timezone.utc)
    )["paper_buy_1usd"]["executable"] is True


def test_jsonl_reader_keeps_only_bounded_fresh_tail(tmp_path: Path) -> None:
    journal = tmp_path / "fifth.jsonl"
    journal.write_text(
        "".join(f'{{"row": {number}}}\n' for number in range(8)),
        encoding="utf-8",
    )

    rows = weatherbuck_v2.read_jsonl(journal, max_rows=3)

    assert [row["row"] for row in rows] == [5, 6, 7]


def test_jsonl_reader_uses_byte_tail_before_row_tail(tmp_path: Path) -> None:
    journal = tmp_path / "large-fifth.jsonl"
    journal.write_text(
        '{"row": 1, "padding": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}\n'
        '{"row": 2, "padding": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}\n'
        '{"row": 3, "padding": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}\n',
        encoding="utf-8",
    )

    rows = weatherbuck_v2.read_jsonl(journal, max_rows=3, max_bytes=75)

    # The partial first line is discarded.  The fresh complete observation is
    # kept without reading the old archive portion.
    assert [row["row"] for row in rows] == [3]


def test_atomic_json_streams_compact_valid_payload(tmp_path: Path) -> None:
    output = tmp_path / "state.json"
    payload = {"rows": [{"city": "Київ", "value": number} for number in range(20)]}

    weatherbuck_v2.atomic_json(output, payload)

    assert weatherbuck_v2.read_json(output) == payload
    assert "\n  " not in output.read_text(encoding="utf-8")
    assert not output.with_name(output.name + ".incoming").exists()


def test_runtime_compaction_keeps_recent_window_and_trade_evidence() -> None:
    weather_rows = [
        {
            "captured_at_utc": f"2026-07-29T10:{minute:02d}:00+00:00",
            "current_temp_c": 30.0 + minute / 100.0,
        }
        for minute in range(60)
    ]
    fifth_rows = [
        {"recorded_at_utc": f"2026-07-29T10:{minute:02d}:00+00:00"}
        for minute in range(60)
    ]
    rotation_rows = [
        {"captured_at_utc": f"2026-07-29T10:{minute:02d}:00+00:00"}
        for minute in range(60)
    ]
    last_weather = dict(weather_rows[-1])
    state = {
        "cases": {
            "case": {
                "weather_timeline": weather_rows,
                "latest_weather_snapshot": last_weather,
                "fifth_layer_management_timeline": fifth_rows,
                "latest_fifth_layer_management": dict(fifth_rows[-1]),
                "entry_execution_passport": {"fully_filled": True},
                "settlement_evidence": {"official": True},
                "dynamic_rotation_lane": {
                    "observations": rotation_rows,
                    "replacements": [{"old_exit": {"net_proceeds_usd": 1.2}}],
                },
            }
        }
    }

    removed = weatherbuck_v2.compact_runtime_state(state)
    case = state["cases"]["case"]

    assert len(case["weather_timeline"]) == weatherbuck_v2.WEATHER_TIMELINE_LIMIT
    assert len(case["fifth_layer_management_timeline"]) == (
        weatherbuck_v2.WEATHER_TIMELINE_LIMIT
    )
    assert len(case["dynamic_rotation_lane"]["observations"]) == (
        weatherbuck_v2.ROTATION_OBSERVATION_LIMIT
    )
    assert case["latest_weather_snapshot"] is case["weather_timeline"][-1]
    assert case["entry_execution_passport"]["fully_filled"] is True
    assert case["settlement_evidence"]["official"] is True
    assert case["dynamic_rotation_lane"]["replacements"] == [
        {"old_exit": {"net_proceeds_usd": 1.2}}
    ]
    assert removed == {
        "weather_timeline": 60 - weatherbuck_v2.WEATHER_TIMELINE_LIMIT,
        "fifth_layer_management_timeline": (
            60 - weatherbuck_v2.WEATHER_TIMELINE_LIMIT
        ),
        "dynamic_rotation_observations": (
            60 - weatherbuck_v2.ROTATION_OBSERVATION_LIMIT
        ),
    }
    history = case["dynamic_rotation_lane"]["observation_history_summary"]
    assert history["observations"] == 60 - weatherbuck_v2.ROTATION_OBSERVATION_LIMIT
    assert history["raw_weather_and_books_preserved_in_source_journals"] is True
    assert state["runtime_compaction"]["entry_or_settlement_evidence_removed"] is False


def test_runtime_compaction_replaces_duplicate_observed_legs_with_source_receipt() -> None:
    state = {
        "observed_cases": {
            "KSEA|2026-08-05": {
                "classification": "selected_hotter_rank_3",
                "entry_legs": [
                    {
                        "rank": 1,
                        "bucket": "31",
                        "token_id": "yes-31",
                        "interval_low_c": 30.5,
                        "interval_high_c": 31.5,
                        "entry_avg_ask": 0.2,
                        "entry_best_bid": 0.18,
                        "large_unused_payload": {"levels": list(range(100))},
                    }
                ],
            }
        }
    }

    removed = weatherbuck_v2.compact_runtime_state(state)
    row = state["observed_cases"]["KSEA|2026-08-05"]

    assert "entry_legs" not in row
    assert row["entry_legs_receipt"] == [{
        "rank": 1,
        "bucket": "31",
        "token_id": "yes-31",
        "interval_low_c": 30.5,
        "interval_high_c": 31.5,
        "entry_avg_ask": 0.2,
        "entry_best_bid": 0.18,
    }]
    assert row["entry_legs_source_reference"] == {
        "source_filename": weatherbuck_v2.SOURCE_FILENAME,
        "source_case_key": "KSEA|2026-08-05",
        "full_source_observation_preserved": True,
    }
    assert removed["observed_case_full_entry_legs"] == 1


def test_runtime_compaction_keeps_only_last_timeline_row_for_settled_cases() -> None:
    weather_rows = [
        {"captured_at_utc": f"2026-08-16T06:{minute:02d}:00+00:00"}
        for minute in range(12)
    ]
    state = {
        "cases": {
            "settled": {
                "status": "SETTLED",
                "weather_timeline": weather_rows,
                "latest_weather_snapshot": dict(weather_rows[-1]),
                "entry_execution_passport": {"fully_filled": True},
                "settlement_evidence": {"official": True},
            }
        }
    }

    removed = weatherbuck_v2.compact_runtime_state(state)
    case = state["cases"]["settled"]

    assert case["weather_timeline"] == [weather_rows[-1]]
    assert case["latest_weather_snapshot"] is case["weather_timeline"][-1]
    assert case["entry_execution_passport"]["fully_filled"] is True
    assert case["settlement_evidence"]["official"] is True
    assert removed["weather_timeline"] == 11
    assert state["runtime_compaction"]["settled_case_history_limit"] == 1


def test_settled_dynamic_watch_without_position_closes_without_new_observation() -> None:
    source = source_case("2026-08-16T04:00:00+00:00")
    source.update({
        "settlement_status": "SETTLED",
        "settled_at_utc": "2026-08-16T07:00:00+00:00",
        "settlement_token_prices": {},
    })
    target = weatherbuck_v2.dynamic_watch_case(
        "TEST|2026-08-16",
        source,
        {
            "captured_at_utc": "2026-08-16T05:00:00+00:00",
            "current_temp_c": 30.0,
        },
    )
    timeline_before = list(target["weather_timeline"])

    weatherbuck_v2.update_dynamic_rotation_lane(
        target,
        source,
        {},
        None,
        now=datetime(2026, 8, 16, 7, 0, tzinfo=timezone.utc),
    )

    assert target["status"] == "SETTLED"
    assert target["dynamic_rotation_lane"]["status"] == (
        "SETTLED_NO_ACTIVE_POSITION"
    )
    assert target["weather_timeline"] == timeline_before
    assert target["paper_only"] is True
    assert target["live_order_allowed"] is False


def test_settled_dynamic_watch_with_position_keeps_official_payout_math() -> None:
    source = source_case("2026-08-16T04:00:00+00:00")
    source.update({
        "settlement_status": "SETTLED",
        "settled_at_utc": "2026-08-16T07:00:00+00:00",
        "settlement_token_prices": {"yes-31": 1.0},
    })
    target = weatherbuck_v2.dynamic_watch_case(
        "TEST|2026-08-16", source, {}
    )
    target["dynamic_rotation_lane"].update({
        "initial_total_cost_usd": 1.05,
        "active_position": {"token_id": "yes-31", "shares": 4.0},
    })

    assert weatherbuck_v2.settle_dynamic_watch(target, source) is True

    lane = target["dynamic_rotation_lane"]
    assert target["status"] == "SETTLED"
    assert lane["status"] == "SETTLED"
    assert lane["official_payout_usd"] == 4.0
    assert lane["settlement_pnl_after_costs_usd"] == 2.95


def test_dynamic_rotation_report_keeps_compacted_attempt_counts() -> None:
    result = weatherbuck_v2.dynamic_rotation_results([{
        "dynamic_rotation_lane": {
            "observation_history_summary": {"rotation_attempted": 7},
            "observations": [
                {"rotation_attempted": True},
                {"rotation_attempted": False},
            ],
            "replacements": [],
        }
    }])

    assert result["replacement_attempts"] == 8


def test_pruned_runtime_observations_are_archived_idempotently(tmp_path: Path) -> None:
    records = [{
        "group": "cases",
        "source_case_key": "KSEA|2026-08-05",
        "observation": {"captured_at_utc": "2026-08-05T20:00:00+00:00"},
    }]

    first = weatherbuck_v2.archive_runtime_observations(tmp_path, records)
    second = weatherbuck_v2.archive_runtime_observations(tmp_path, records)

    assert first["status"] == "archived"
    assert second["status"] == "already_archived"
    assert first["batch_id"] == second["batch_id"]
    archived = Path(first["path"]).read_text(encoding="utf-8")
    assert json.loads(archived) == records[0]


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
            "current_temp_c": center - 1.0,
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


def test_closeout_only_blocks_new_money_and_dynamic_cases() -> None:
    now = datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc)
    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "dynamic_heating_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
        "dynamic_heating_cases": {},
        "observed_cases": {},
    }
    source = {"cases": {"new": source_case("2026-07-27T10:05:00+00:00")}}

    state, opened, observations = weatherbuck_v2.build(
        source,
        prior,
        now=now,
        allow_new_entries=False,
    )

    assert state["cases"] == {}
    assert state["dynamic_heating_cases"] == {}
    assert opened == []
    assert observations["closeout_only_new_entry_blocked"] == 1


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
    assert portfolios["observed_current_yes_exact"]["hold_pnl_after_costs_usd"] == -1.04
    assert portfolios["observed_plus_1_yes_exact"]["hold_pnl_after_costs_usd"] == 3.96
    assert portfolios["observed_current_no_exact"]["status"] == "SETTLED"


def test_observed_ladder_never_invents_missing_plus_or_no_book() -> None:
    case = source_case("2026-07-27T10:05:00+00:00")
    case.pop("leader_no_control_leg")
    portfolios = weatherbuck_v2.observed_current_ladder_portfolios(
        case,
        {"current_temp_c": 30.0},
    )

    assert portfolios["observed_current_yes_exact"]["status"] == "OFFICIAL_PENDING"
    assert portfolios["observed_plus_2_yes_exact"]["status"] == "ENTRY_UNAVAILABLE"
    assert portfolios["observed_current_no_exact"]["status"] == "ENTRY_UNAVAILABLE"
    assert portfolios["observed_current_no_exact"]["observed_ladder_anchor"]["entry_filter"] is False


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
    assert case["entry_evidence_mode"] == "INTRADAY_SYNOPTIC"
    assert len(case["control_baskets"]) == 3
    assert case["latest_weather_snapshot"]["heating_diagnostic"] == "heating_supported"
    assert case["latest_weather_snapshot"]["non_blocking"] is True


def test_entry_evidence_mode_keeps_forecast_observations_but_labels_them() -> None:
    assert weatherbuck_v2.entry_evidence_mode(
        {"date_aligned": False, "fresh": False, "current_temp_c": None}
    ) == "FORECAST_OR_WEATHER_MISSING"
    assert weatherbuck_v2.entry_evidence_mode(
        {"date_aligned": True, "fresh": True, "current_temp_c": 28.0}
    ) == "INTRADAY_SYNOPTIC"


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


def test_parallel_entry_portfolios_are_non_blocking_and_cost_normalized() -> None:
    case = source_case("2026-07-27T10:05:00+00:00")
    selected = case["legs"][2]
    bias = {
        "strictly_prior_official_cases": 2,
        "median_model_error_c": 0.4,
        "fallback_without_history": False,
    }

    portfolios = weatherbuck_v2.entry_portfolios(case, selected, bias)

    assert set(portfolios) == {
        "market_rank_1_exact",
        "market_rank_2_exact",
        "market_rank_3_exact",
        "exact_hotter_rank_3",
        "adjacent_split",
        "leader_no_plus_hotter_yes",
        "prior_bias_corrected_exact",
        "model_most_probable_exact",
        "cheap_upper_exact",
        "lower_adjacent_exact",
        "upper_adjacent_exact",
        "observed_current_yes_exact",
        "observed_plus_1_yes_exact",
        "observed_plus_2_yes_exact",
        "observed_current_no_exact",
    }
    assert all(portfolio["paper_only"] is True for portfolio in portfolios.values())
    assert all(
        portfolio["paper_cash_usd"] == 1.0
        for portfolio in portfolios.values()
        if portfolio["status"] != "ENTRY_UNAVAILABLE"
    )
    assert portfolios["upper_adjacent_exact"]["status"] == "ENTRY_UNAVAILABLE"
    assert len(portfolios["adjacent_split"]["legs"]) == 2
    assert portfolios["market_rank_1_exact"]["paper_cash_usd"] == 1.0
    assert portfolios["market_rank_2_exact"]["paper_cash_usd"] == 1.0
    assert portfolios["market_rank_3_exact"]["paper_cash_usd"] == 1.0
    assert {leg["side"] for leg in portfolios["leader_no_plus_hotter_yes"]["legs"]} == {
        "YES",
        "NO",
    }
    assert portfolios["observed_current_yes_exact"]["legs"][0]["token_id"] == "leader"
    assert portfolios["observed_plus_1_yes_exact"]["legs"][0]["token_id"] == "third"
    assert portfolios["observed_plus_2_yes_exact"]["status"] == "ENTRY_UNAVAILABLE"
    assert portfolios["observed_current_no_exact"]["legs"][0]["token_id"] == "leader-no"
    assert portfolios["observed_current_no_exact"]["observed_ladder_anchor"]["entry_filter"] is False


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


def test_market_first_prefers_complete_atomic_book_generation(tmp_path) -> None:
    book_dir = tmp_path / "temperature_ladder_books"
    book_dir.mkdir()
    latest_rows = [
        {"token_id": "current"},
        {"token_id": "plus-1"},
        {"token_id": "plus-2"},
    ]
    (book_dir / "latest.json").write_text(
        json.dumps({"rows": latest_rows}),
        encoding="utf-8",
    )
    fallback = book_dir / "books_2026-07-31.jsonl"
    fallback.write_text('{"token_id":"stale-only"}\n', encoding="utf-8")

    rows = market_first.latest_complete_rows(tmp_path, fallback)

    assert rows == latest_rows


def test_weatherbuck_timers_preserve_raw_capture_and_stagger_heavy_v2() -> None:
    root = Path(__file__).resolve().parents[1]
    market_timer = (
        root / "ops/polymeteo/systemd/weather-weatherbuck-market-first.timer"
    ).read_text(encoding="utf-8")
    v2_timer = (
        root / "ops/polymeteo/systemd/weather-weatherbuck-v2.timer"
    ).read_text(encoding="utf-8")

    assert "OnCalendar=*-*-* *:19:00" in market_timer
    assert "OnCalendar=*-*-* *:02:00" in v2_timer


def test_market_first_service_is_canonical_paper_only_and_network_isolated() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root / "ops/polymeteo/systemd/weather-weatherbuck-market-first.service"
    ).read_text(encoding="utf-8")

    assert "build_weatherbuck_market_first.py --control-observation --closeout-only" in service
    assert "PrivateNetwork=true" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs" in service
    assert "MemoryMax=700M" in service


def test_fast_clear_heating_measures_30_60_90_minute_rates_without_filtering() -> None:
    timeline = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 29.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T10:30:00+00:00",
            "current_temp_c": 30.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 31.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
    ]
    timing = {"minutes_to_peak": {"p50": 60, "p90": 90}}

    result = weatherbuck_v2.dynamic_heating_diagnostic(timeline, timing)

    assert result["rates"]["rate_30m_c_per_hour"] == 2.0
    assert result["rates"]["rate_60m_c_per_hour"] == 2.0
    assert result["rapid_clear_heating"] is True
    assert result["projected_additional_heating_c_capped"] == 2.0
    assert result["entry_filter"] is False


def test_dynamic_heating_records_cloud_clearing_as_advisory_not_filter() -> None:
    timeline = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 28.0,
            "date_aligned": True,
            "cloud_cover_pct": 85.0,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T10:30:00+00:00",
            "current_temp_c": 29.0,
            "date_aligned": True,
            "cloud_cover_pct": 35.0,
            "cloud_cover_category": "FEW",
            "shortwave_change_30m_wm2": 75.0,
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 30.0,
            "date_aligned": True,
            "cloud_cover_pct": 20.0,
            "cloud_cover_category": "CLR",
            "shortwave_change_30m_wm2": 90.0,
            "precip_mm_h": 0.0,
        },
    ]

    result = weatherbuck_v2.dynamic_heating_diagnostic(
        timeline, {"minutes_to_peak": {"p50": 60, "p90": 90}}
    )

    assert "CLOUD_CLEARING" in {
        row["name"] for row in result["intraday_scenarios"]
    }
    assert result["shadow_reassessment"] == "REVIEW_CURRENT_AND_HIGHER_BASKETS"
    assert result["residual_heating_shadow"]["p50_additional_heating_c"] == 2.0
    assert result["entry_filter"] is False


def test_dynamic_heating_records_rain_cooling_without_closing_anything() -> None:
    timeline = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 31.0,
            "date_aligned": True,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T10:30:00+00:00",
            "current_temp_c": 30.0,
            "date_aligned": True,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 2.0,
            "phenomena": "TSRA",
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 29.5,
            "date_aligned": True,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 1.0,
            "phenomena": "TSRA",
        },
    ]

    result = weatherbuck_v2.dynamic_heating_diagnostic(timeline, {})

    assert "COOLING_OUTFLOW_OR_RAIN" in {
        row["name"] for row in result["intraday_scenarios"]
    }
    assert result["shadow_reassessment"] == "REVIEW_LOWER_BASKET"
    assert result["entry_filter"] is False


def test_dynamic_rotation_uses_real_bid_ask_depth_and_keeps_original_lane() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    source["legs"] = [
        leg(1, 33.0, "33", price=0.35),
        leg(2, 34.0, "34", price=0.31),
        leg(3, 32.0, "32", price=0.16),
    ]
    selected = source["legs"][2]
    target = weatherbuck_v2.prospective_case(
        "london",
        source,
        selected,
        {},
        {"median_model_error_c": 0.0},
    )
    target["weather_timeline"] = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 30.0,
            "observed_max_c": 30.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 32.0,
            "observed_max_c": 32.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
    ]
    now = datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc)

    def book(token: str, *, bid: float, ask: float) -> dict:
        return {
            "captured_at_utc": "2026-07-29T10:59:00+00:00",
            "bids_top": [{"price": bid, "size": 100.0}],
            "asks_top": [{"price": ask, "size": 100.0}],
            "token_id": token,
        }

    books = {
        ("TEST", "2026-07-27", "32"): book("32", bid=0.24, ask=0.26),
        ("TEST", "2026-07-27", "33"): book("33", bid=0.38, ask=0.40),
        ("TEST", "2026-07-27", "34"): book("34", bid=0.49, ask=0.51),
    }
    timing = {"minutes_to_peak": {"p50": 60, "p90": 90}}

    weatherbuck_v2.update_dynamic_rotation_lane(
        target,
        source,
        books,
        timing,
        now=now,
    )

    lane = target["dynamic_rotation_lane"]
    assert len(lane["replacements"]) == 1
    assert lane["active_position"]["token_id"] == "34"
    assert lane["replacements"][0]["old_exit"]["executable"] is True
    assert lane["replacements"][0]["new_entry"]["executable"] is True
    assert target["selected_leg"]["token_id"] == "32"
    assert target["exit_lanes"]["hold"]["status"] == "OFFICIAL_PENDING"
    assert target["latest_dynamic_heating"]["entry_filter"] is False


def test_fresh_books_supply_contiguous_current_plus_one_plus_two_ladder() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    source["date"] = "2026-07-29"
    source["legs"] = [
        leg(1, 31.0, "31", price=0.35),
        leg(2, 34.0, "34", price=0.31),
        leg(3, 36.0, "36", price=0.16),
    ]
    now = datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc)

    def live_book(token: str, probability: float, bid: float, ask: float) -> dict:
        center = float(token)
        return {
            "icao": "TEST",
            "local_date": "2026-07-29",
            "side": "YES",
            "token_id": token,
            "bucket_label": token,
            "bucket_c_normalized": center,
            "bucket_interval_c": {"low": center - 0.5, "high": center + 0.5},
            "market_unit": "C",
            "captured_at_utc": "2026-07-29T10:59:00+00:00",
            "best_bid": bid,
            "best_ask": ask,
            "spread": ask - bid,
            "bid_depth_usd": bid * 100.0,
            "ask_depth_usd": ask * 100.0,
            "bids_top": [{"price": bid, "size": 100.0}],
            "asks_top": [{"price": ask, "size": 100.0}],
            "model_features": {
                "exact_bucket_probability": {"probability": probability}
            },
        }

    books = weatherbuck_v2.latest_book_index(
        [
            live_book("31", 0.05, 0.30, 0.32),
            live_book("32", 0.15, 0.34, 0.36),
            live_book("33", 0.80, 0.38, 0.40),
        ],
        cutoff=now,
    )
    ladder = weatherbuck_v2.dynamic_ladder(
        source,
        {"projected_additional_heating_c_capped": 2.0},
        {"current_temp_c": 31.0, "observed_max_c": 31.0},
        books,
        now=now,
    )

    assert [row["role"] for row in ladder] == ["CURRENT", "PLUS_1", "PLUS_2"]
    assert [row["token_id"] for row in ladder] == ["31", "32", "33"]
    assert [row["book_evidence"]["best_ask"] for row in ladder] == [
        0.32,
        0.36,
        0.40,
    ]
    assert all(row["book_evidence"]["fresh"] is True for row in ladder)
    assert all(
        row["book_evidence"]["paper_buy_1usd"]["executable"] is True
        for row in ladder
    )
    assert all(row["observation_preserved"] is True for row in ladder)
    assert all(row["entry_filter"] is False for row in ladder)


def test_replacement_records_real_spreads_depth_and_both_fees() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    source["date"] = "2026-07-29"
    source["legs"] = [
        leg(1, 31.0, "31", price=0.35),
        leg(2, 34.0, "34", price=0.31),
        leg(3, 36.0, "36", price=0.16),
    ]
    target = weatherbuck_v2.prospective_case(
        "contiguous-live-ladder",
        source,
        source["legs"][0],
        {},
        {"median_model_error_c": 0.0},
    )
    target["weather_timeline"] = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 29.0,
            "observed_max_c": 29.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 31.0,
            "observed_max_c": 31.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
    ]
    now = datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc)

    def live_book(token: str, probability: float, bid: float, ask: float) -> dict:
        center = float(token)
        return {
            "icao": "TEST",
            "local_date": "2026-07-29",
            "side": "YES",
            "token_id": token,
            "bucket_label": token,
            "bucket_c_normalized": center,
            "bucket_interval_c": {"low": center - 0.5, "high": center + 0.5},
            "captured_at_utc": "2026-07-29T10:59:00+00:00",
            "best_bid": bid,
            "best_ask": ask,
            "spread": ask - bid,
            "bid_depth_usd": bid * 100.0,
            "ask_depth_usd": ask * 100.0,
            "bids_top": [{"price": bid, "size": 100.0}],
            "asks_top": [{"price": ask, "size": 100.0}],
            "model_features": {
                "exact_bucket_probability": {"probability": probability}
            },
        }

    books = weatherbuck_v2.latest_book_index(
        [
            live_book("31", 0.05, 0.30, 0.32),
            live_book("32", 0.15, 0.34, 0.36),
            live_book("33", 0.80, 0.38, 0.40),
        ],
        cutoff=now,
    )
    weatherbuck_v2.update_dynamic_rotation_lane(
        target,
        source,
        books,
        {"minutes_to_peak": {"p50": 60, "p90": 90}},
        now=now,
    )

    lane = target["dynamic_rotation_lane"]
    observation = lane["observations"][-1]
    economics = lane["replacements"][0]["replacement_economics"]
    assert lane["active_position"]["token_id"] == "33"
    assert observation["three_book_contract"] == {
        "roles": ["CURRENT", "PLUS_1", "PLUS_2"],
        "books_present": 3,
        "books_fresh": 3,
        "paper_buys_executable": 3,
        "all_observations_preserved": True,
        "entry_filter": False,
    }
    assert economics["old_best_bid"] == 0.30
    assert economics["old_spread"] == 0.02
    assert economics["new_best_ask"] == 0.40
    assert economics["new_spread"] == 0.02
    assert economics["old_exit_fee_usd"] > 0
    assert economics["new_entry_fee_usd"] > 0
    assert economics["total_switch_fees_usd"] > 0
    assert economics["uses_real_bid_ask"] is True
    assert economics["uses_visible_depth"] is True
    assert economics["entry_filter"] is False


def test_dynamic_rotation_does_not_fire_on_single_rainy_or_slow_observation() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    selected = source["legs"][2]
    target = weatherbuck_v2.prospective_case(
        "control",
        source,
        selected,
        {},
        {"median_model_error_c": 0.0},
    )
    target["weather_timeline"] = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 30.0,
            "date_aligned": True,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 1.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 30.5,
            "date_aligned": True,
            "cloud_cover_category": "BKN",
            "precip_mm_h": 1.0,
        },
    ]

    weatherbuck_v2.update_dynamic_rotation_lane(
        target,
        source,
        {},
        {"minutes_to_peak": {"p90": 90}},
        now=datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc),
    )

    assert target["dynamic_rotation_lane"]["replacements"] == []
    assert target["latest_dynamic_heating"]["rapid_clear_heating"] is False
    assert target["latest_dynamic_heating"]["entry_filter"] is False


def test_independent_dynamic_lane_opens_from_real_ask_without_changing_standard_rule() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    source["legs"] = [
        leg(1, 33.0, "33", price=0.35),
        leg(2, 34.0, "34", price=0.31),
        leg(3, 32.0, "32", price=0.16),
    ]
    target = weatherbuck_v2.dynamic_watch_case("london-like", source, {})
    target["weather_timeline"] = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 30.0,
            "observed_max_c": 30.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 32.0,
            "observed_max_c": 32.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
    ]
    books = {
        (
            "TEST",
            "2026-07-27",
            token,
        ): {
            "captured_at_utc": "2026-07-29T10:59:00+00:00",
            "bids_top": [{"price": bid, "size": 100.0}],
            "asks_top": [{"price": ask, "size": 100.0}],
            "token_id": token,
        }
        for token, bid, ask in (
            ("32", 0.24, 0.26),
            ("33", 0.38, 0.40),
            ("34", 0.49, 0.51),
        )
    }

    weatherbuck_v2.update_dynamic_rotation_lane(
        target,
        source,
        books,
        {"minutes_to_peak": {"p50": 60, "p90": 90}},
        now=datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc),
    )

    lane = target["dynamic_rotation_lane"]
    assert lane["status"] == "OPEN"
    assert lane["active_position"]["token_id"] == "34"
    assert lane["active_position"]["average_ask"] == 0.51
    assert lane["initial_total_cost_usd"] == 1.05
    assert lane["observations"][-1]["reason"] == (
        "dynamic_weather_entry_executed_with_real_ask"
    )
    assert target["entry_filter"] is False


def test_streamed_source_view_preserves_consumed_economics_and_nested_receipts() -> None:
    full_case = source_case("2026-07-27T10:05:00+00:00", settled=True)
    for item in full_case["legs"]:
        item["entry_model_features"] = {"unused": "x" * 10_000}
        item["entry_weather_snapshot"] = {
            "date_aligned": True,
            "fresh": True,
            "current_temp_c": 30.0,
            "observed_max_c": 30.0,
            "day_state": "BUILDING",
            "remaining_gain_c": 1.0,
            "unused_raw_weather": "y" * 10_000,
        }
        item["latest_exit_execution"] = {
            "captured_at_utc": "2026-07-27T10:06:00+00:00",
            "net_proceeds_usd": 1.25,
        }
        item["peak_exit_execution"] = {
            "captured_at_utc": "2026-07-27T10:07:00+00:00",
            "net_proceeds_usd": 1.50,
        }
    projected = weatherbuck_v2.compact_source_case(full_case)

    assert "entry_model_features" not in projected["legs"][0]
    assert projected["legs"][0]["entry_weather_snapshot"] == (
        full_case["legs"][0]["entry_weather_snapshot"]
    )
    assert projected["legs"][0]["entry_execution_passport"] == (
        full_case["legs"][0]["entry_execution_passport"]
    )
    assert projected["legs"][0]["latest_exit_execution"] == (
        full_case["legs"][0]["latest_exit_execution"]
    )

    prior = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    now = datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc)
    full_state, full_opened, full_observations = weatherbuck_v2.build(
        {"cases": {"case": full_case}}, json.loads(json.dumps(prior)), now=now
    )
    compact_state, compact_opened, compact_observations = weatherbuck_v2.build(
        {"cases": {"case": projected}}, json.loads(json.dumps(prior)), now=now
    )
    full_report = weatherbuck_v2.report(
        full_state,
        weatherbuck_v2.historical_reference({"case": full_case}),
        full_opened,
        full_observations,
    )
    compact_report = weatherbuck_v2.report(
        compact_state,
        weatherbuck_v2.historical_reference({"case": projected}),
        compact_opened,
        compact_observations,
    )
    assert compact_report["summary"] == full_report["summary"]
    assert compact_state["cases"]["case"]["hold_settlement_pnl_usd"] == (
        full_state["cases"]["case"]["hold_settlement_pnl_usd"]
    )
    assert compact_state["cases"]["case"]["entry_portfolios"] == (
        full_state["cases"]["case"]["entry_portfolios"]
    )


def test_streamed_source_and_book_containers_fail_closed_on_truncation(tmp_path: Path) -> None:
    valid_source = tmp_path / "source.json"
    valid_source.write_text(
        json.dumps({"cases": {"one": source_case("2026-07-27T10:05:00+00:00")}}),
        encoding="utf-8",
    )
    assert list(weatherbuck_v2.iter_json_mapping_field(valid_source, "cases"))[0][0] == "one"

    truncated = tmp_path / "truncated.json"
    truncated.write_text('{"rows":[{"token_id":"one"}', encoding="utf-8")
    with pytest.raises(ValueError, match="truncated|invalid"):
        list(weatherbuck_v2.iter_json_array_field(truncated, "rows"))

    truncated_after_container = tmp_path / "truncated_after_container.json"
    truncated_after_container.write_text('{"rows":[]', encoding="utf-8")
    with pytest.raises(ValueError, match="truncated|invalid"):
        list(weatherbuck_v2.iter_json_array_field(truncated_after_container, "rows"))

    malformed_cases = {
        "junk_after_array.json": '{"rows":[] BROKEN}',
        "wrong_type.json": '{"rows":"not-array","other":[{"token_id":"evil"}]}',
        "array_trailing_comma.json": '{"rows":[{"token_id":"one"},]}',
        "object_trailing_comma.json": '{"rows":[],}',
        "duplicate_top_level.json": '{"rows":[],"rows":[]}',
        "trailing_outer_data.json": '{"rows":[]} true',
    }
    for filename, payload in malformed_cases.items():
        path = tmp_path / filename
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(ValueError):
            list(weatherbuck_v2.iter_json_array_field(path, "rows"))

    nested = tmp_path / "nested_same_name.json"
    nested.write_text(
        json.dumps({
            "meta": {"rows": [{"token_id": "evil"}]},
            "rows": [{"token_id": "good"}],
        }),
        encoding="utf-8",
    )
    assert list(weatherbuck_v2.iter_json_array_field(nested, "rows")) == [
        {"token_id": "good"}
    ]


def test_compact_book_index_preserves_dynamic_ladder_and_replacement_economics() -> None:
    source = source_case("2026-07-29T09:00:00+00:00")
    source["date"] = "2026-07-29"
    source["legs"] = [
        leg(1, 31.0, "31", price=0.35),
        leg(2, 32.0, "32", price=0.31),
        leg(3, 33.0, "33", price=0.16),
    ]
    now = datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc)

    def row(token: str, probability: float, bid: float, ask: float) -> dict:
        center = float(token)
        return {
            "icao": "TEST",
            "local_date": "2026-07-29",
            "side": "YES",
            "token_id": token,
            "bucket_label": token,
            "bucket_c_normalized": center,
            "bucket_interval_c": {"low": center - 0.5, "high": center + 0.5},
            "market_unit": "C",
            "captured_at_utc": "2026-07-29T10:59:00+00:00",
            "best_bid": bid,
            "best_ask": ask,
            "spread": ask - bid,
            "bid_depth_usd": bid * 100.0,
            "ask_depth_usd": ask * 100.0,
            "bids_top": [{"price": bid, "size": 100.0}],
            "asks_top": [{"price": ask, "size": 100.0}],
            "weather_facts": {"unused_repeated_payload": "z" * 100_000},
            "model_features": {
                "aifs": {"unused": "z" * 10_000},
                "exact_bucket_probability": {"probability": probability},
            },
        }

    rows = [
        row("31", 0.05, 0.30, 0.32),
        row("32", 0.15, 0.34, 0.36),
        row("33", 0.80, 0.38, 0.40),
    ]
    raw_index = {
        (item["icao"], item["local_date"], item["token_id"]): item for item in rows
    }
    compact_index = weatherbuck_v2.latest_book_index(rows, cutoff=now)
    assert all("weather_facts" not in item for item in compact_index.values())
    assert all("aifs" not in item["model_features"] for item in compact_index.values())

    diagnostic = {"projected_additional_heating_c_capped": 2.0}
    weather = {"current_temp_c": 31.0, "observed_max_c": 31.0}
    assert weatherbuck_v2.dynamic_ladder(
        source, diagnostic, weather, compact_index, now=now
    ) == weatherbuck_v2.dynamic_ladder(
        source, diagnostic, weather, raw_index, now=now
    )

    compact_target = weatherbuck_v2.prospective_case(
        "compact", source, source["legs"][0], {}, {"median_model_error_c": 0.0}
    )
    raw_target = json.loads(json.dumps(compact_target))
    timeline = [
        {
            "captured_at_utc": "2026-07-29T10:00:00+00:00",
            "current_temp_c": 29.0,
            "observed_max_c": 29.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
        {
            "captured_at_utc": "2026-07-29T11:00:00+00:00",
            "current_temp_c": 31.0,
            "observed_max_c": 31.0,
            "date_aligned": True,
            "cloud_cover_category": "CLR",
            "precip_mm_h": 0.0,
        },
    ]
    compact_target["weather_timeline"] = json.loads(json.dumps(timeline))
    raw_target["weather_timeline"] = json.loads(json.dumps(timeline))
    timing = {"minutes_to_peak": {"p50": 60, "p90": 90}}
    weatherbuck_v2.update_dynamic_rotation_lane(
        compact_target, source, compact_index, timing, now=now
    )
    weatherbuck_v2.update_dynamic_rotation_lane(
        raw_target, source, raw_index, timing, now=now
    )
    assert compact_target["dynamic_rotation_lane"] == raw_target["dynamic_rotation_lane"]


def test_book_loader_streams_latest_rows_without_read_json(tmp_path: Path, monkeypatch) -> None:
    for directory in weatherbuck_v2.BOOK_DIRECTORIES:
        target = tmp_path / directory
        target.mkdir()
        (target / "latest.json").write_text(
            json.dumps({
                "rows": [{
                    "icao": "TEST",
                    "local_date": "2026-07-29",
                    "side": "YES",
                    "token_id": directory,
                    "captured_at_utc": "2026-07-29T10:59:00+00:00",
                    "bucket_c_normalized": 31.0,
                    "weather_facts": {"must_not_survive": "x" * 100_000},
                }]
            }),
            encoding="utf-8",
        )

    monkeypatch.setattr(
        weatherbuck_v2,
        "read_json",
        lambda path: (_ for _ in ()).throw(AssertionError(f"full read: {path}")),
    )
    books = weatherbuck_v2.load_compact_book_index(
        tmp_path,
        cutoff=datetime(2026, 7, 29, 11, 0, tzinfo=timezone.utc),
    )
    assert len(books) == 2
    assert all("weather_facts" not in item for item in books.values())


def test_runtime_state_loader_streams_large_mappings_with_exact_shape(tmp_path: Path) -> None:
    path = tmp_path / weatherbuck_v2.STATE_FILENAME
    payload = {
        "schema_version": weatherbuck_v2.SCHEMA_VERSION,
        "cases": {
            "case-a": {
                "weather_timeline": [
                    {"captured_at_utc": f"2026-08-09T10:{minute:02d}:00+00:00"}
                    for minute in range(30)
                ],
                "entry_execution_passport": {"fully_filled": True},
            }
        },
        "dynamic_heating_cases": {
            "case-b": {
                "fifth_layer_management_timeline": [
                    {"recorded_at_utc": f"2026-08-09T10:{minute:02d}:00+00:00"}
                    for minute in range(30)
                ]
            }
        },
        "observed_cases": {"case-a": {"count": 7}},
        "updated_at_utc": "2026-08-09T11:00:00+00:00",
    }
    path.write_text(json.dumps(payload), encoding="utf-8")

    streamed = weatherbuck_v2.load_runtime_state_working_view(path)

    assert streamed == payload
    expected = json.loads(json.dumps(payload))
    expected_archive: list[dict] = []
    actual_archive: list[dict] = []
    expected_removed = weatherbuck_v2.compact_runtime_state(
        expected, archived_observations=expected_archive
    )
    actual_removed = weatherbuck_v2.compact_runtime_state(
        streamed, archived_observations=actual_archive
    )
    assert streamed == expected
    assert actual_removed == expected_removed
    assert actual_archive == expected_archive


@pytest.mark.parametrize(
    "raw",
    [
        '{"cases":{},"cases":{}}',
        '{"cases":{"a":{},"a":{}}}',
        '{"cases":{},}',
        '{"cases":{}',
        '{"cases":[]} trailing',
    ],
)
def test_runtime_state_loader_fails_closed_on_invalid_or_ambiguous_json(
    tmp_path: Path, raw: str
) -> None:
    path = tmp_path / weatherbuck_v2.STATE_FILENAME
    path.write_text(raw, encoding="utf-8")

    with pytest.raises(ValueError):
        weatherbuck_v2.load_runtime_state_working_view(path)


def test_runtime_state_loader_does_not_use_full_file_read_text(
    tmp_path: Path, monkeypatch
) -> None:
    path = tmp_path / weatherbuck_v2.STATE_FILENAME
    path.write_text(
        json.dumps({
            "schema_version": weatherbuck_v2.SCHEMA_VERSION,
            "cases": {"case": {"entry_execution_passport": {"ok": True}}},
            "dynamic_heating_cases": {},
            "observed_cases": {},
        }),
        encoding="utf-8",
    )
    original = Path.read_text

    def guarded_read_text(target: Path, *args, **kwargs):
        if target == path:
            raise AssertionError("runtime state must not be loaded as one text buffer")
        return original(target, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)

    state = weatherbuck_v2.load_runtime_state_working_view(path)

    assert state["cases"]["case"]["entry_execution_passport"] == {"ok": True}
