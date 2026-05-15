import json

from scripts.polymeteo_2_0_yes_lr_replay import build_payload


def test_yes_lr_replay_labels_wins_traps_and_correct_no_trades(tmp_path):
    history = tmp_path / "yes_lr.jsonl"
    closeouts = tmp_path / "closeouts.jsonl"
    history.write_text(
        "\n".join(
            json.dumps(row)
            for row in [
                {
                    "generated_at_utc": "2026-05-10T09:00:00+00:00",
                    "icao": "TEST",
                    "city": "Test",
                    "local_date": "2026-05-10",
                    "bucket_c": 20,
                    "action": "YES_ladder_hot",
                    "market_probability": 0.25,
                    "yes_lr_state": "YES_HOT",
                },
                {
                    "generated_at_utc": "2026-05-10T09:10:00+00:00",
                    "icao": "TEST",
                    "city": "Test",
                    "local_date": "2026-05-10",
                    "bucket_c": 21,
                    "action": "YES_next_bucket_breakout",
                    "market_probability": 0.20,
                    "yes_lr_state": "YES_NEXT",
                },
                {
                    "generated_at_utc": "2026-05-10T09:20:00+00:00",
                    "icao": "TEST",
                    "city": "Test",
                    "local_date": "2026-05-10",
                    "bucket_c": 22,
                    "action": "YES_value_watch",
                    "market_probability": 0.10,
                    "blockers": ["value_watch_not_breakout"],
                },
                {
                    "generated_at_utc": "2026-05-10T09:30:00+00:00",
                    "icao": "TEST",
                    "city": "Test",
                    "local_date": "2026-05-10",
                    "bucket_c": 23,
                    "action": "YES_ladder_hot",
                    "market_probability": 0.10,
                    "flags": ["source_conflict"],
                    "yes_lr_state": "YES_HOT",
                },
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    closeouts.write_text(
        json.dumps(
            {
                "icao": "TEST",
                "date_local": "2026-05-10",
                "day_max": 20.0,
                "has_day_max": True,
                "audit_status": "finalized",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = build_payload(history_jsonl=history, closeout_jsonl=closeouts)
    results = {
        (row["bucket_c"], row["action"]): row["yes_lr_replay_result"]
        for row in payload["rows"]
    }

    assert results[(20, "YES_ladder_hot")] == "YES_LR_win"
    assert results[(21, "YES_next_bucket_breakout")] == "YES_LR_trap"
    assert results[(22, "YES_value_watch")] == "YES_LR_no_trade_correct"
    assert results[(23, "YES_ladder_hot")] == "YES_LR_source_conflict"
    assert payload["summary"]["clean_trade_closed_setups"] == 2
    assert payload["summary"]["clean_trade_pnl_per_100_total"] == 200.0


def test_yes_lr_replay_marks_blocked_winner_as_late(tmp_path):
    history = tmp_path / "yes_lr.jsonl"
    closeouts = tmp_path / "closeouts.jsonl"
    history.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-10T09:00:00+00:00",
                "icao": "TEST",
                "city": "Test",
                "local_date": "2026-05-10",
                "bucket_c": 20,
                "action": "YES_value_watch",
                "market_probability": 0.05,
                "blockers": ["value_watch_not_breakout"],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    closeouts.write_text(
        json.dumps(
            {
                "icao": "TEST",
                "date_local": "2026-05-10",
                "day_max": 20.0,
                "has_day_max": True,
                "audit_status": "finalized",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = build_payload(history_jsonl=history, closeout_jsonl=closeouts)

    assert payload["rows"][0]["yes_lr_replay_result"] == "YES_LR_late"
    assert payload["summary"]["missed_winners"] == 1
