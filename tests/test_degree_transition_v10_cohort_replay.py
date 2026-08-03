import importlib.util
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "replay_degree_transition_v10_cohort.py"
SPEC = importlib.util.spec_from_file_location("v10_replay", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def candidate(role, side, probability, bid, ask, bucket):
    return {
        "comparison_role": role,
        "availability_status": "captured",
        "bucket": bucket,
        "bucket_low": bucket - .5,
        "bucket_high": bucket + .5,
        "side": side,
        "token_id": role,
        "observed_max": 25.0,
        "expected_probability": probability,
        "probability_yes": probability,
        "latest_bid": bid,
        "latest_ask": ask,
        "latest_bid_depth_usd": 10.0,
        "latest_ask_depth_usd": 10.0,
    }


def test_old_cohort_is_diagnostic_and_r3_scores_only_realized_roles():
    comparison = {
        "current_yes": candidate("current_yes", "YES", .60, .54, .56, 25),
        "current_no": candidate("current_no", "NO", .60, .42, .44, 25),
        "higher_step_1_yes": candidate("higher_step_1_yes", "YES", .25, .18, .20, 26),
        "higher_step_2_yes": candidate("higher_step_2_yes", "YES", .08, .04, .06, 27),
    }
    tracks = {
        role: {
            "entry_execution_status": "executable",
            "entry_price": row["latest_ask"],
        }
        for role, row in comparison.items()
    }
    results = {
        role: {
            "status": "officially_settled",
            "pnl": {"hold": value},
            "final_value_per_share": 1.0 if role == "current_yes" else 0.0,
        }
        for role, value in {
            "current_yes": .70,
            "current_no": -1.0,
            "higher_step_1_yes": -1.0,
            "higher_step_2_yes": -1.0,
        }.items()
    }
    position = {
        "city": "Buenos Aires",
        "market_date": "2026-07-31",
        "official_result_confirmed": True,
        "local_day_finished": True,
        "pnl": {"hold": -1.0},
        "entry_passport": {
            "weather_snapshot": {"observed_max_c": 21.0},
            "comparison_ladder_snapshot": comparison,
        },
        "comparison_tracks": tracks,
        "comparison_results": results,
    }

    payload = MODULE.replay({"closed": {"case": position}}, fee_rate=.05)

    assert payload["summary"]["official_cases"] == 1
    assert payload["summary"]["pre_repair_diagnostic_cases"] == 1
    assert payload["summary"]["source_aligned_v10_cases"] == 0
    # Legacy positions lack immutable quote timestamps. They remain visible but
    # cannot become executable evidence under the five-minute quote contract.
    assert payload["summary"]["r3_cases_with_realized_comparison"] == 0
    assert payload["summary"]["market_favorite_one_share_cases"] == 1
    assert payload["cases"][0]["market_favorite_one_share"]["shares"] == 1.0
    assert payload["cases"][0]["market_favorite_one_share"]["hard_price_filter"] is False
    assert payload["cases"][0]["causal_source_repair_proven"] is False
    assert payload["decision_influence"] is False
