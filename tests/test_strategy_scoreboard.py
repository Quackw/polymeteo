from scripts.polymeteo_2_0_strategy_scoreboard import (
    build_scoreboard_rows,
    summarize,
)


def test_strategy_scoreboard_groups_four_money_branches():
    rows = build_scoreboard_rows(
        weatherbot_rows=[
            {
                "icao": "RKSI",
                "city": "Seoul",
                "local_date": "2026-05-11",
                "bucket_c": 18,
                "v2_action": "YES_next_bucket_breakout",
                "side": "YES",
                "market_probability": 0.20,
                "closeout_result": "YES_win",
                "settlement_yes": True,
                "pnl_per_100": 400,
            },
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-11",
                "bucket_c": 29,
                "v2_action": "YES_ladder_hot",
                "side": "YES",
                "market_probability": 0.50,
                "closeout_result": "YES_lose",
                "settlement_yes": False,
                "pnl_per_100": -100,
            },
            {
                "icao": "TEST",
                "city": "Test",
                "local_date": "2026-05-11",
                "bucket_c": 25,
                "v2_action": "NO_candidate_tail",
                "side": "NO",
                "market_probability": 0.80,
                "closeout_result": "NO_win_real",
                "settlement_yes": False,
                "pnl_per_100": 100,
            },
        ],
        no_replay_rows_=[],
        no_avoid_rows=[
            {
                "icao": "EGLC",
                "city": "London",
                "local_date": "2026-05-10",
                "bucket_c": 14,
                "action": "avoid_yes",
                "avoid_effect": "saved",
                "settlement_yes": False,
                "market_probability": 0.35,
            }
        ],
    )
    summary = summarize(rows)

    assert summary["rows"] == 4
    assert summary["by_branch"]["yes_next_bucket_breakout"]["wins"] == 1
    assert summary["by_branch"]["yes_touched_bucket"]["losses"] == 1
    assert summary["by_branch"]["no_tail_overpriced"]["wins"] == 1
    assert summary["by_branch"]["avoid_bad_yes"]["wins"] == 1
    assert summary["by_branch"]["yes_next_bucket_breakout"]["sanity_pnl_per_100_total"] == 400
