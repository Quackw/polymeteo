from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "work"))

import build_weatherbuck2_city_passports as passports  # noqa: E402


def test_passport_keeps_early_latest_weather_and_official_result_separate() -> None:
    early = {
        "rows": [
            {
                "station": "TEST",
                "city": "Test City",
                "market_date": "2026-07-29",
                "bucket": "30C",
                "model_explanation": {
                    "snapshot_at_utc": "2026-07-29T06:00:00+00:00",
                    "model_values_c": [29.8, 30.2, 30.0],
                    "model_center_c": 30.0,
                    "model_spread_c": 0.4,
                    "bucket_probability": 0.4,
                    "model_snapshot": [
                        {
                            "model": "ifs",
                            "source_family": "ECMWF_IFS",
                            "fresh": True,
                            "value_c": 30.2,
                        }
                    ],
                },
                "early_vs_latest_model": {
                    "latest_choice_bucket": "31C",
                    "leader_changed": True,
                    "center_shift_c": 0.8,
                    "candidates": [{"bucket_label": "31C", "model_probability_proxy": 0.5}],
                },
                "current_plus_1_plus_2_ladder": {"baskets": []},
            }
        ]
    }
    wb2 = {
        "cases": [
            {
                "station": "TEST",
                "city": "Test City",
                "date": "2026-07-29",
                "selected_leg": {"bucket": "30C", "token_id": "old"},
                "settlement_status": "SETTLED",
                "settlement_truth_c": 30.0,
                "settlement_token_prices": {"old": 1.0},
                "hold_settlement_pnl_usd": 1.0,
                "latest_dynamic_heating": {
                    "intraday_scenarios": [{"name": "CLOUD_CLEARING"}]
                },
            }
        ]
    }

    result = passports.build(early, wb2)

    row = result["passports"][0]
    assert result["summary"]["officially_closed_rows"] == 1
    assert row["early_model"]["model_center_c"] == 30.0
    assert row["latest_model"]["choice_bucket"] == "31C"
    assert row["official_result"]["winning_bucket"] == "30C"
    assert "latest_revision_did_not_help" in row["error_labels"]
    assert row["entry_filter"] is False
    score = result["source_scorecards"]["global|ECMWF_IFS"]
    assert score["official_cases"] == 1
    assert score["weight_status"] == "INSUFFICIENT_CASES_SHADOW_ONLY"
