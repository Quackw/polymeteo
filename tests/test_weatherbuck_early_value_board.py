from __future__ import annotations

import sys
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck_early_value_board as board  # noqa: E402


def edge_payload() -> dict:
    return {
        "trades": {
            "nzwn": {
                "opportunity_id": "NZWN|2026-07-29|12",
                "station": "NZWN",
                "city": "Wellington",
                "market_date": "2026-07-29",
                "bucket": "12",
                "token_id": "12-token",
                "opened_at_utc": "2026-07-28T00:10:50+00:00",
                "paper_stake_usd": 1.0,
                "entry_avg_ask": 0.0195944,
                "entry_ask_depth_usd": 33889.0,
                "entry_model_probability": 0.2582356487,
                "entry_model_edge": 0.2386412487,
                "entry_market_normalized_probability": 0.0179245283,
                "hypotheses": ["PROBABILITY_VALUE", "LADDER_IMBALANCE"],
                "entry_model_context": {
                    "model_values_c": [12.93, 11.423],
                    "model_center_c": 12.1765,
                    "model_spread_c": 1.507,
                    "weather_source_evidence": {
                        "date_aligned": False,
                        "fresh": False,
                        "verification_ready": False,
                    },
                },
                "latest_executable_pnl_usd": 42.0,
                "best_executable_pnl_usd": 45.0,
            }
        }
    }


def weatherbuck_payload() -> dict:
    return {
        "cases": {
            "NZWN|2026-07-29": {
                "station": "NZWN",
                "date": "2026-07-29",
                "dynamic_mark_pnl_usd": 43.42089,
                "entry_total_cost_usd": 1.049,
                "legs": [
                    {
                        "bucket": "12",
                        "token_id": "12-token",
                        "peak_net_proceeds_usd": 48.76287,
                    }
                ],
            }
        }
    }


def flip_payload() -> dict:
    return {
        "positions": [
            {
                "market_date": "2026-07-29",
                "bucket": 12.0,
                "settlement_station": "NZWN",
                "physical_confirmation": {
                    "confirmed": True,
                    "settlement_station": "NZWN",
                    "captured_at_utc": "2026-07-29T02:20:35+00:00",
                },
            }
        ]
    }


def timing_payload() -> dict:
    key = "NZWN|2026-07-29|12-token"
    return {
        "quotes_by_token": {
            key: [
                {
                    "bucket_label": "12",
                    "bucket_c": 12,
                    "market_unit": "C",
                    "captured_at_utc": "2026-07-28T00:11:00+00:00",
                    "best_bid": 0.01,
                    "best_ask": 0.02,
                },
                {
                    "bucket_label": "12",
                    "bucket_c": 12,
                    "market_unit": "C",
                    "captured_at_utc": "2026-07-28T00:16:00+00:00",
                    "best_bid": 0.03,
                    "best_ask": 0.04,
                },
                {
                    "bucket_label": "12",
                    "bucket_c": 12,
                    "market_unit": "C",
                    "captured_at_utc": "2026-07-28T00:21:00+00:00",
                    "best_bid": 0.50,
                    "best_ask": 0.55,
                },
            ],
            "NZWN|2026-07-29|13-token": [
                {
                    "bucket_label": "13",
                    "bucket_c": 13,
                    "market_unit": "C",
                    "captured_at_utc": "2026-07-28T00:21:00+00:00",
                    "best_bid": 0.20,
                    "best_ask": 0.24,
                }
            ],
            "NZWN|2026-07-29|14-token": [
                {
                    "bucket_label": "14",
                    "bucket_c": 14,
                    "market_unit": "C",
                    "captured_at_utc": "2026-07-28T00:21:00+00:00",
                    "best_bid": 0.04,
                    "best_ask": 0.06,
                }
            ],
        },
        "first_sustained_repricing_by_token": {
            key: {
                "status": "detected",
                "first_sustained_at_utc": "2026-07-28T00:21:00+00:00",
                "best_bid": 0.50,
                "best_ask": 0.55,
            }
        },
    }


def test_wellington_early_value_is_visible_and_joined_to_later_weather() -> None:
    payload = board.build(
        edge_payload(),
        weatherbuck_payload(),
        flip_payload(),
        timing_payload(),
    )

    assert payload["summary"]["early_value_observations"] == 1
    assert payload["summary"]["strong_early_value_observations"] == 1
    assert payload["summary"]["later_physically_confirmed"] == 1
    row = payload["rows"][0]
    assert row["priority"] == "strong_early_value"
    assert row["model_explanation"]["forecast_stage"] == (
        "forecast_only_before_target_weather"
    )
    assert row["model_explanation"]["probability_to_price_ratio"] == 13.1791
    assert row["latest_executable_pnl_usd"] == 43.42089
    assert row["best_executable_pnl_usd"] == 47.71387
    assert row["physically_confirmed_later"] is True
    assert row["source_layers"]["market_timeline_joined"] is True
    assert row["market_timeline"]["quote_count"] == 3
    assert row["market_timeline"]["min_best_ask"] == 0.02
    assert row["market_timeline"]["max_best_bid"] == 0.50
    assert row["market_timeline"]["under_5c_observed_window"]["observations"] == 2
    assert row["market_timeline"]["first_sustained_repricing"][
        "first_sustained_at_utc"
    ] == "2026-07-28T00:21:00+00:00"
    assert payload["summary"]["market_timelines_joined"] == 1
    assert payload["summary"]["first_sustained_repricings_joined"] == 1
    ladder = row["current_plus_1_plus_2_ladder"]
    assert ladder["status"] == "joined"
    assert ladder["market_unit"] == "C"
    assert ladder["native_step_sizes"] == [1.0, 1.0]
    assert [basket["bucket_label"] for basket in ladder["baskets"]] == [
        "12",
        "13",
        "14",
    ]
    assert payload["summary"]["adjacent_ladders_joined"] == 1
    assert payload["summary"]["complete_current_plus_1_plus_2_ladders"] == 1
    comparison = row["old_vs_three_step_comparison"]
    assert comparison["old_selected_bucket"] == "12"
    assert comparison["new_model_choice_bucket"] == "12"
    assert comparison["changed_from_old"] is False
    assert comparison["direct_bottom_value_visible"] is True
    assert [candidate["bucket_label"] for candidate in comparison["candidates"]] == [
        "12",
        "13",
        "14",
    ]
    assert comparison["candidates"][0]["price_evidence"] == (
        "original_executable_entry"
    )
    assert comparison["candidates"][1]["price_evidence"] == (
        "latest_observation_not_original_entry"
    )
    assert comparison["decision_influence"] is False
    assert payload["summary"]["old_vs_three_step_compared"] == 1
    assert payload["summary"]["three_step_model_choice_changed"] == 0
    assert payload["summary"]["direct_bottom_value_visible"] == 1
    assert row["telegram_allowed"] is False
    assert row["live_trading_allowed"] is False


def test_all_probability_value_rows_remain_in_census() -> None:
    payload = edge_payload()
    second = dict(payload["trades"]["nzwn"])
    second.update(
        {
            "opportunity_id": "weak",
            "station": "TEST",
            "city": "Weak",
            "bucket": "15",
            "token_id": "weak",
            "entry_avg_ask": 0.20,
            "entry_model_probability": 0.22,
            "entry_model_edge": 0.02,
        }
    )
    payload["trades"]["weak"] = second

    report = board.build(payload, {}, {})

    assert report["summary"]["early_value_observations"] == 2
    assert report["summary"]["strong_early_value_observations"] == 1
    assert {row["priority"] for row in report["rows"]} == {
        "strong_early_value",
        "early_value_observation",
    }


def test_native_fahrenheit_ladder_uses_actual_two_degree_steps() -> None:
    timing = {
        "quotes_by_token": {
            f"KDAL|2026-07-29|{value}-token": [
                {
                    "bucket_label": str(value),
                    "bucket_c": value,
                    "captured_at_utc": "2026-07-29T12:00:00+00:00",
                    "best_bid": 0.10,
                    "best_ask": 0.12,
                }
            ]
            for value in (98, 100, 102)
        }
    }
    ladders = board.market_ladder_lookup(timing)
    result = board.adjacent_ladder(
        "KDAL",
        "2026-07-29",
        "98-token",
        "98",
        {"market_unit": "F"},
        ladders,
        board.market_timing_lookup(timing),
    )

    assert result["market_unit"] == "F"
    assert result["native_step_sizes"] == [2.0, 2.0]
    assert [row["bucket_label"] for row in result["baskets"]] == [
        "98",
        "100",
        "102",
    ]


def test_three_step_view_moves_weak_wellington_11c_choice_to_12c() -> None:
    edge = edge_payload()
    trade = edge["trades"]["nzwn"]
    trade.update(
        {
            "opportunity_id": "NZWN|2026-07-29|11",
            "bucket": "11",
            "token_id": "11-token",
            "entry_avg_ask": 0.0072248,
            "entry_model_probability": 0.176111,
            "entry_model_edge": 0.1688862,
        }
    )
    timing = timing_payload()
    timing["quotes_by_token"] = {
        "NZWN|2026-07-29|11-token": [
            {
                "bucket_label": "11",
                "bucket_c": 11,
                "market_unit": "C",
                "captured_at_utc": "2026-07-28T00:11:00+00:00",
                "best_bid": 0.005,
                "best_ask": 0.008,
            }
        ],
        **timing["quotes_by_token"],
    }

    payload = board.build(edge, {}, {}, timing)
    comparison = payload["rows"][0]["old_vs_three_step_comparison"]

    assert comparison["old_selected_bucket"] == "11"
    assert comparison["new_model_choice_bucket"] == "12"
    assert comparison["new_model_choice_role"] == "plus_1_step"
    assert comparison["changed_from_old"] is True
    assert comparison["higher_step_preferred_by_model"] is True
    assert comparison["decision_influence"] is False
    assert payload["summary"]["three_step_model_choice_changed"] == 1


def test_early_row_is_rechecked_with_latest_model_snapshot() -> None:
    edge = edge_payload()
    early = edge["trades"]["nzwn"]
    early["entry_model_context"]["snapshot_at_utc"] = (
        "2026-07-28T00:10:00+00:00"
    )
    later = dict(early)
    later["opportunity_id"] = "NZWN|2026-07-29|14"
    later["bucket"] = "14"
    later["token_id"] = "14-token"
    later["opened_at_utc"] = "2026-07-28T12:01:00+00:00"
    later["entry_model_context"] = {
        "snapshot_at_utc": "2026-07-28T12:01:00+00:00",
        "model_values_c": [13.2, 13.4],
        "model_center_c": 13.3,
        "model_spread_c": 0.2,
        "weather_source_evidence": {
            "date_aligned": False,
            "fresh": True,
        },
    }
    edge["trades"]["later"] = later

    payload = board.build(edge, {}, {}, timing_payload())
    row = next(
        item for item in payload["rows"] if item["opportunity_id"].endswith("|12")
    )
    revision = row["early_vs_latest_model"]

    assert revision["latest_snapshot_at_utc"] == "2026-07-28T12:01:00+00:00"
    assert revision["latest_choice_bucket"] == "13"
    assert revision["leader_changed"] is True
    assert revision["selected_bucket_still_leader"] is False
    assert revision["center_shift_c"] > 1.0


def test_live_day_state_supersedes_stale_paper_snapshot() -> None:
    edge = edge_payload()
    edge["trades"]["nzwn"]["entry_model_context"]["snapshot_at_utc"] = (
        "2026-07-28T00:10:00+00:00"
    )
    day_state = {
        "NZWN": {
            "date": "2026-07-29",
            "model_cycle_updated_at": "2026-07-29T01:55:00+00:00",
            "model_maxes": {
                "ecmwf_ifs025": 13.2,
                "gfs_seamless": 13.4,
                "icon_seamless": 13.3,
            },
            "model_max_avg": 13.3,
            "model_max_range": 0.2,
            "last_source_qc_info": {"source_quality_grade": "A"},
        }
    }

    payload = board.build(
        edge,
        {},
        {},
        timing_payload(),
        day_state,
    )
    row = payload["rows"][0]
    revision = row["early_vs_latest_model"]

    assert revision["latest_snapshot_at_utc"] == "2026-07-29T01:55:00+00:00"
    assert revision["latest_choice_bucket"] == "13"
    assert revision["model_values_c"] == [13.2, 13.4, 13.3]
    assert row["source_layers"]["latest_model_source"] == "live_day_state"
    assert payload["summary"]["live_model_rechecks_joined"] == 1


def test_live_day_state_joins_tomorrow_and_day_after_model_snapshots() -> None:
    day_state = {
        "NZWN": {
            "date": "2026-07-29",
            "model_cycle_updated_at": "2026-07-29T01:55:00+00:00",
            "model_maxes": {"gfs_seamless": 12.0},
            "model_maxes_by_day": {
                "0": {"gfs_seamless": 12.0},
                "1": {"gfs_seamless": 13.0, "icon_seamless": 13.4},
                "2": {"gfs_seamless": 14.0, "icon_seamless": 14.6},
            },
        }
    }

    lookup = board.live_model_context_lookup(day_state)

    assert lookup[("NZWN", "2026-07-29")]["model_values_c"] == [12.0]
    assert lookup[("NZWN", "2026-07-30")]["model_values_c"] == [13.0, 13.4]
    assert lookup[("NZWN", "2026-07-31")]["model_values_c"] == [14.0, 14.6]
    assert (
        lookup[("NZWN", "2026-07-30")]["model_family_contract"][
            "forecast_day_offset"
        ]
        == 1
    )
    assert (
        lookup[("NZWN", "2026-07-31")]["weather_source_evidence"][
            "forecast_day_offset"
        ]
        == 2
    )


def test_official_exact_token_payout_is_forwarded_to_early_paper() -> None:
    weatherbuck = weatherbuck_payload()
    case = weatherbuck["cases"]["NZWN|2026-07-29"]
    case["settlement_status"] = "SETTLED"
    case["settlement_token_prices"] = {"12-token": 1.0}

    payload = board.build(
        edge_payload(),
        weatherbuck,
        flip_payload(),
        timing_payload(),
    )

    assert payload["rows"][0]["official_token_payout"] == 1.0
