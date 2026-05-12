import json

from scripts.polymeteo_2_0_weatherbot_integration_closeout import build_payload


def test_weatherbot_closeout_scores_yes_no_and_avoid(tmp_path):
    signals = tmp_path / "signals.json"
    closeouts = tmp_path / "closeouts.jsonl"
    signals.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "TEST",
                        "city": "Test",
                        "local_date": "2026-05-10",
                        "bucket_c": 20,
                        "market_probability": 0.25,
                        "v2_action": "YES_value_watch",
                        "side": "YES",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test",
                        "local_date": "2026-05-10",
                        "bucket_c": 21,
                        "market_probability": 0.70,
                        "v2_action": "NO_candidate_tail",
                        "side": "NO",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test",
                        "local_date": "2026-05-10",
                        "bucket_c": 20,
                        "market_probability": 0.20,
                        "v2_action": "YES_ladder_hot",
                        "side": "YES",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test",
                        "local_date": "2026-05-10",
                        "bucket_c": 21,
                        "market_probability": 0.10,
                        "v2_action": "YES_next_bucket_breakout",
                        "side": "YES",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test",
                        "local_date": "2026-05-10",
                        "bucket_c": 22,
                        "market_probability": 0.80,
                        "v2_action": "avoid_yes_v2",
                        "side": "NO",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    closeouts.write_text(
        json.dumps(
            {
                "icao": "TEST",
                "local_date": "2026-05-10",
                "day_max": 20.0,
                "audit_status": "finalized",
                "consensus_status": "soft_confirmed",
                "has_day_max": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = build_payload(signals_json=signals, closeout_jsonl=closeouts, reference_date="2026-05-12")
    results = {(row["bucket_c"], row["v2_action"]): row["closeout_result"] for row in payload["rows"]}

    assert payload["summary"]["closed_unique"] == 5
    assert results[(20, "YES_value_watch")] == "YES_win"
    assert results[(20, "YES_ladder_hot")] == "YES_win"
    assert results[(21, "YES_next_bucket_breakout")] == "YES_lose"
    assert results[(21, "NO_candidate_tail")] == "NO_win_real"
    assert results[(22, "avoid_yes_v2")] == "avoid_saved"
    assert payload["summary"]["trade_replay_rows"] == 4
