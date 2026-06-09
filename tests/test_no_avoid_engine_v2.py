from forecast.no_avoid_engine_v2 import classify_no_avoid_v2


def test_no_candidate_tail_when_yes_is_overpriced_and_trust_clean():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 23,
            "weather_probability": 0.20,
            "market_probability": 0.45,
            "warning_flags": [],
            "truth_finality": "confirmed",
        }
    )

    assert decision.action == "NO_candidate_tail"
    assert decision.side == "NO"
    assert decision.edge_pp == 25.0


def test_avoid_yes_when_trust_flag_blocks_no_candidate():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 23,
            "weather_probability": 0.20,
            "market_probability": 0.45,
            "warning_flags": ["source_conflict"],
            "truth_finality": "confirmed",
        }
    )

    assert decision.action == "avoid_yes_v2"
    assert decision.reason == "yes_overpriced_but_trust_filter_blocks_no_trade"


def test_yes_value_watch_is_shadow_only():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 19,
            "weather_probability": 0.55,
            "market_probability": 0.30,
            "warning_flags": "",
        }
    )

    assert decision.action == "YES_value_watch"
    assert decision.side == "YES"


def test_yes_ladder_hot_when_observed_bucket_touched_and_market_lags():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 28,
            "weather_probability": 0.20,
            "market_probability": 0.25,
            "observed_max_c": 28.0,
            "forecast_tmax_c": 28.3,
            "mean_true_tmax_c": 28.2,
            "day_state": "STALLING",
            "warning_flags": "day_state_stalling",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "YES_ladder_hot"
    assert decision.side == "YES"
    assert decision.bucket_c == 28
    assert decision.edge_pp > 40.0


def test_touched_bucket_blocks_tail_no_even_when_model_is_cold():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 28,
            "weather_probability": 0.10,
            "market_probability": 0.80,
            "observed_max_c": 28.0,
            "forecast_tmax_c": 28.4,
            "day_state": "STALLING",
            "warning_flags": "",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "watch_only"
    assert decision.reason == "bucket_already_touched_blocks_tail_no"


def test_yes_next_bucket_breakout_when_boundary_is_near_and_market_lags():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 21,
            "weather_probability": 0.18,
            "market_probability": 0.08,
            "observed_max_c": 20.35,
            "forecast_tmax_c": 21.2,
            "mean_true_tmax_c": 20.8,
            "day_state": "afternoon_build",
            "warning_flags": "",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "YES_next_bucket_breakout"
    assert decision.side == "YES"
    assert decision.reason == "next_bucket_boundary_pressure_before_market_caught_up"
    assert decision.edge_pp > 35.0


def test_next_bucket_breakout_rejects_stalling_when_boundary_is_not_close():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 21,
            "weather_probability": 0.18,
            "market_probability": 0.08,
            "observed_max_c": 20.05,
            "forecast_tmax_c": 21.2,
            "day_state": "STALLING",
            "warning_flags": "day_state_stalling",
            "truth_finality": "provisional",
        }
    )

    assert decision.action != "YES_next_bucket_breakout"


def test_breached_lower_bucket_blocks_yes_value_watch():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 27,
            "weather_probability": 0.40,
            "market_probability": 0.05,
            "observed_max_c": 28.0,
            "warning_flags": "contract_below_observed_max",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "watch_only"
    assert decision.reason == "bucket_breached_by_observed_max_blocks_yes"


def test_strong_market_leader_blocks_next_bucket_breakout_without_extra_weather_override():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 21,
            "weather_probability": 0.18,
            "market_probability": 0.08,
            "observed_max_c": 20.35,
            "forecast_tmax_c": 21.2,
            "mean_true_tmax_c": 20.8,
            "day_state": "afternoon_build",
            "warning_flags": "against_strong_market_leader",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "watch_only"
    assert decision.reason == "strong_market_leader_requires_more_weather_override"


def test_strong_market_leader_allows_hot_yes_only_with_direct_touch_and_capped_weather():
    decision = classify_no_avoid_v2(
        {
            "bucket_c": 28,
            "weather_probability": 0.20,
            "market_probability": 0.25,
            "observed_max_c": 28.0,
            "forecast_tmax_c": 28.2,
            "mean_true_tmax_c": 28.1,
            "day_state": "STALLING",
            "warning_flags": "day_state_stalling;against_strong_market_leader",
            "truth_finality": "provisional",
        }
    )

    assert decision.action == "YES_ladder_hot"
    assert decision.reason == "observed_hot_bucket_touched_before_market_caught_up"
