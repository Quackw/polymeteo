import json

from scripts.polymeteo_2_0_weatherbot_integration import build_payload


def test_weatherbot_integration_builds_shadow_rows(tmp_path):
    source = tmp_path / "edge.json"
    source.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "TEST",
                        "city": "Test City",
                        "local_date": "2026-05-12",
                        "bucket_c": 20,
                        "weather_probability": 0.60,
                        "market_probability": 0.40,
                        "truth_finality": "confirmed",
                        "warning_flags": "",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test City",
                        "local_date": "2026-05-12",
                        "bucket_c": 21,
                        "weather_probability": 0.10,
                        "market_probability": 0.40,
                        "truth_finality": "confirmed",
                        "warning_flags": "",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test City",
                        "local_date": "2026-05-12",
                        "bucket_c": 28,
                        "weather_probability": 0.20,
                        "market_probability": 0.25,
                        "observed_max_c": 28.0,
                        "forecast_tmax_c": 28.3,
                        "mean_true_tmax_c": 28.2,
                        "day_state": "STALLING",
                        "truth_finality": "provisional",
                        "warning_flags": "day_state_stalling",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test City",
                        "local_date": "2026-05-12",
                        "bucket_c": 29,
                        "weather_probability": 0.18,
                        "market_probability": 0.08,
                        "observed_max_c": 28.35,
                        "forecast_tmax_c": 29.1,
                        "mean_true_tmax_c": 28.8,
                        "day_state": "afternoon_build",
                        "truth_finality": "provisional",
                        "warning_flags": "",
                    },
                    {
                        "icao": "TEST",
                        "city": "Test City",
                        "local_date": "2026-05-12",
                        "bucket_c": 30,
                        "weather_probability": 0.18,
                        "market_probability": 0.08,
                        "observed_max_c": 29.35,
                        "forecast_tmax_c": 30.1,
                        "mean_true_tmax_c": 29.8,
                        "day_state": "afternoon_build",
                        "truth_finality": "provisional",
                        "warning_flags": "against_strong_market_leader",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(source_path=source)

    assert payload["mode"] == "shadow_only"
    assert payload["summary"]["shadow_rows"] >= 2
    assert {row["v2_action"] for row in payload["rows"]} >= {
        "YES_value_watch",
        "NO_candidate_tail",
        "YES_ladder_hot",
        "YES_next_bucket_breakout",
    }
    hot_rows = [row for row in payload["rows"] if row["v2_action"] == "YES_ladder_hot"]
    assert hot_rows[0]["ladder_legs"][0]["label"] == "hot_breakout"
    next_rows = [row for row in payload["rows"] if row["v2_action"] == "YES_next_bucket_breakout"]
    assert next_rows[0]["ladder_legs"][0]["label"] == "next_bucket_breakout"
    assert all(row["bucket_c"] != 30 for row in next_rows)
