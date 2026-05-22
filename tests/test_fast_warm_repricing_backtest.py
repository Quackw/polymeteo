from __future__ import annotations

from scripts.fast_warm_repricing_backtest import fast_warm_rows, ladder_scenario_rows, scalp_scenario_rows


def test_fast_warm_rows_separates_exact_touch_and_ladder() -> None:
    rows = fast_warm_rows(
        [
            {
                "thermal_core_label": "fast_warm_breakout",
                "bucket_c": "24",
                "final_bucket_c": "25",
                "current_bucket_c": "23",
                "current_max_c": "23.4",
                "touched_next_bucket": "True",
            },
            {
                "thermal_core_label": "fast_warm_breakout",
                "bucket_c": "24",
                "final_bucket_c": "23",
                "current_bucket_c": "23",
                "current_max_c": "23.2",
                "touched_next_bucket": "False",
            },
            {
                "thermal_core_label": "post_peak_upper_NO",
                "bucket_c": "24",
                "final_bucket_c": "23",
                "current_bucket_c": "23",
            },
        ]
    )

    assert len(rows) == 2
    assert rows[0]["exact_hold_win"] is False
    assert rows[0]["touch_scalp_win"] is True
    assert rows[0]["ladder_next_next1_win"] is True
    assert rows[0]["overshot_next_bucket"] is True
    assert rows[1]["touch_scalp_win"] is False
    assert rows[1]["undershot_next_bucket"] is True


def test_scalp_scenarios_compute_breakeven_and_expectancy() -> None:
    rows = [
        {"touch_scalp_win": True},
        {"touch_scalp_win": True},
        {"touch_scalp_win": False},
    ]

    scenarios = scalp_scenario_rows(rows)
    row = next(item for item in scenarios if item["entry_yes_price"] == 0.05 and item["exit_yes_price_on_touch"] == 0.25)

    assert row["touch_rate"] == 0.6667
    assert row["breakeven_touch_rate"] == 0.2
    assert row["expected_roi_per_1usd_stake"] > 0


def test_ladder_scenarios_use_combined_cost_as_breakeven() -> None:
    rows = [
        {"ladder_next_next1_win": True},
        {"ladder_next_next1_win": False},
    ]

    scenarios = ladder_scenario_rows(rows)
    row = next(item for item in scenarios if item["assumed_each_leg_price"] == 0.10)

    assert row["total_ladder_cost"] == 0.2
    assert row["breakeven_ladder_win_rate"] == 0.2
    assert row["ladder_win_rate"] == 0.5
    assert row["expected_profit_per_1_set"] > 0
