import importlib.util
import json
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "work" / "capture_temperature_ladder_books.py"
SPEC = importlib.util.spec_from_file_location("ladder_books", PATH)
MODULE = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(MODULE)


def test_target_map_deduplicates_token_and_keeps_both_real_sides(tmp_path):
    rows = [
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "YES", "token_id": "yes", "bucket_label": "33"},
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "YES", "token_id": "yes", "bucket_label": "synthetic-alias"},
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "NO", "token_id": "no", "bucket_label": "33"},
    ]
    path = tmp_path / "cache.json"; path.write_text(json.dumps({"rows": rows}))
    targets = MODULE.load_targets(path, {"2026-07-10"})
    assert {row["token_id"] for row in targets} == {"yes", "no"}


def test_one_dollar_fill_walks_real_asks():
    fill = MODULE.simulate_one_dollar([{"price": .1, "size": 5}, {"price": .2, "size": 10}])
    assert fill["fully_filled"] is True
    assert fill["cost_usd"] == 1.0
    assert fill["avg_price"] == 0.13333333


def test_fahrenheit_bucket_is_normalized_before_model_relation():
    assert MODULE.normalized_bucket_c({"bucket_c": 86, "market_unit": "F"}) == 30.0
    assert MODULE.model_relation(30.2, 30.0, "YES") == "supports"
    assert MODULE.model_relation(30.2, 30.0, "NO") == "against"


def test_sell_walks_bid_levels_and_proves_full_exit():
    result = MODULE.simulate_sell_to_bids([{"price": .05, "size": 10}, {"price": .04, "size": 20}], 25)
    assert result["fully_filled"] is True
    assert result["avg_price"] == .044


def test_exact_bucket_probability_respects_fahrenheit_width():
    c = MODULE.exact_bucket_probability([30.0, 30.1], 30.0, "C")
    f = MODULE.exact_bucket_probability([30.0, 30.1], 30.0, "F")
    assert c["probability"] > f["probability"] > 0


def test_weather_snapshot_is_temporally_aligned_and_immutable():
    target = {"icao": "EFHK", "local_date": "2026-07-12"}
    states = {"EFHK": {"date": "2026-07-12", "day_max": 27, "day_max_time_local": "13:10", "last_good_metar": {"obs_dt": "2026-07-12T10:00:00+00:00", "temp_c": 26, "phenomena": ["TSRA"]}, "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak", "remaining_gain": .3, "trading_bias": "cancel_upper_tail"}, "last_source_qc_info": {"source_quality_grade": "A", "observation_trust_score": .9, "source_consistency_score": .95, "verification_ready_flag": True, "wu_present": True, "wu_age_min": 2, "wu_metar_delta": 0.1}}}
    fact = MODULE.weather_snapshot(target, states, "2026-07-12T10:10:00+00:00", "2026-07-12T10:09:00+00:00")
    assert fact["fresh"] is True
    assert fact["observed_max_c"] == 27
    assert fact["current_temp_c"] == 26
    assert fact["phenomena"] == ["TSRA"]
    assert fact["remaining_gain_c"] == .3
    assert fact["source_quality_grade"] == "A"
    assert fact["wu_present"] is True
    assert fact["wu_metar_delta_c"] == .1


def test_weather_snapshot_rejects_future_or_stale_observation():
    target = {"icao": "X", "local_date": "2026-07-12"}
    future = {"X": {"date": "2026-07-12", "last_good_metar": {"obs_dt": "2026-07-12T10:10:01+00:00", "temp_c": 20}}}
    fact = MODULE.weather_snapshot(target, future, "2026-07-12T10:00:00+00:00", None)
    assert fact["fresh"] is False


def test_weather_snapshot_uses_parser_age_when_observation_datetime_is_absent():
    target = {"icao": "KSFO", "local_date": "2026-07-30", "market_unit": "F"}
    states = {
        "KSFO": {
            "date": "2026-07-30",
            "day_max": 15.6,
            "day_max_time_local": "00:00",
            "last_good_metar": {
                "obs_dt": None,
                "obs_age_min": 21,
                "temp_c": 15.0,
            },
        }
    }
    fact = MODULE.weather_snapshot(
        target,
        states,
        "2026-07-30T14:24:00+00:00",
        "2026-07-30T14:23:00+00:00",
    )
    assert fact["fresh"] is True
    assert fact["observation_age_minutes"] == 21.0
    assert fact["observed_max_market_unit"] == 60.08


def test_fahrenheit_new_local_day_uses_fresh_current_as_running_max_floor():
    target = {
        "icao": "KAUS", "local_date": "2026-07-24", "market_unit": "F"
    }
    states = {
        "KAUS": {
            "date": "2026-07-24",
            "day_max": None,
            "last_good_metar": {
                "obs_dt": "2026-07-24T05:00:00+00:00",
                "temp_c": 27.8,
            },
        }
    }
    fact = MODULE.weather_snapshot(
        target, states, "2026-07-24T05:05:00+00:00", None
    )
    assert fact["fresh"] is True
    assert fact["observed_max_c"] == 27.8
    assert fact["observed_max_market_unit"] == 82.04
