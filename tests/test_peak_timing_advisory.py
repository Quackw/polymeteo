from datetime import datetime, timezone

import pytest

from core.peak_timing_advisory import (
    build_peak_timing_advisory,
    classify_weather_market_timing,
    detect_first_sustained_repricing,
    evaluate_window_action,
)


def sample(day: str, peak: str, station: str = "KDAL") -> dict:
    return {
        "local_date": day,
        "settlement_station": station,
        "first_reached_local": peak,
        "official_confirmed": True,
        "official_confirmed_at_utc": f"{day}T23:00:00Z",
    }


def test_layer_is_non_blocking_and_uses_only_past_official_samples() -> None:
    result = build_peak_timing_advisory(
        icao="KDAL",
        city="Dallas",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T18:00:00Z",
        historical_samples=[
            sample("2026-07-25", "15:00"),
            sample("2026-07-26", "15:20"),
            sample("2026-07-28", "10:00"),
            {**sample("2026-07-24", "12:00"), "official_confirmed": False},
        ],
    )
    assert result["sample_count"] == 2
    assert result["expected_peak_local"]["p50"] == "15:10"
    assert result["advisory_only"] is True
    assert result["non_blocking"] is True
    assert result["decision_influence"] is False
    assert result["close_permission"] is False
    assert result["orders_allowed"] is False
    assert result["telegram_allowed"] is False
    assert result["risk_change_allowed"] is False


def test_station_mismatch_protects_hko_from_vhhh_history() -> None:
    result = build_peak_timing_advisory(
        icao="HKO",
        settlement_station="HKO",
        city="Hong Kong",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T04:00:00Z",
        historical_samples=[sample("2026-07-27", "14:00", station="VHHH")],
    )
    assert result["sample_count"] == 0
    assert result["fallback_used"] is True
    assert "settlement_station_mismatch" in result["rejected_sample_reasons"]


def test_sparse_history_produces_a_wide_window() -> None:
    result = build_peak_timing_advisory(
        icao="SAEZ",
        city="Buenos Aires",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T14:00:00Z",
        historical_samples=[sample("2026-07-27", "15:00", station="SAEZ")],
    )
    assert result["expected_peak_local"] == {
        "p10": "13:00",
        "p50": "15:00",
        "p90": "17:00",
    }
    assert result["confidence"] == "low"


def test_post_rain_reheating_extends_center_without_blocking() -> None:
    result = build_peak_timing_advisory(
        icao="RPLL",
        city="Manila",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T04:00:00Z",
        historical_samples=[sample("2026-07-27", "14:00", station="RPLL")],
        physical_context={
            "recent_precipitation_60m": True,
            "fifth_layer_verdict": "HEATING_CONTINUES",
            "satellite_cloud_change_signal": "clearing",
        },
    )
    assert result["physical_adjustment_minutes"] == 60
    assert result["uncertainty_widening_minutes"] == 40
    assert "post_rain_reheating_possible" in result["uncertainty_reasons"]
    assert result["non_blocking"] is True
    assert {
        item["code"] for item in result["timing_anomalies"]
    } >= {"POST_RAIN_REHEATING", "EARLY_HEATING_AHEAD_OF_WINDOW"}
    assert all(
        item["blocking"] is False
        and item["decision_influence"] is False
        for item in result["timing_anomalies"]
    )


def test_city_observed_range_is_reported_without_becoming_a_gate() -> None:
    result = build_peak_timing_advisory(
        icao="KORD",
        city="Chicago",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:00:00Z",
        historical_profile={
            "official_clean": True,
            "source_end_local_date": "2026-07-27",
            "profile_generated_at_utc": "2026-07-28T08:00:00Z",
            "profile_basis": "city_history",
            "sample_count": 5,
            "median_peak_local": "13:37",
            "p10_local": "09:46",
            "p90_local": "16:27",
            "observed_min_peak_local": "10:16",
            "observed_median_peak_local": "13:37",
            "observed_max_peak_local": "15:57",
            "observed_spread_minutes": 341,
            "timing_variability": "high",
        },
    )
    assert result["historical_peak_range_local"] == {
        "earliest": "10:16",
        "median": "13:37",
        "latest": "15:57",
        "spread_minutes": 341,
        "variability": "high",
        "basis": "city_observations",
    }
    assert result["non_blocking"] is True
    assert result["decision_influence"] is False


def test_city_passport_is_observational_and_cannot_enable_trading() -> None:
    result = build_peak_timing_advisory(
        icao="RJTT",
        city="Tokyo",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T03:00:00Z",
        historical_profile={
            "official_clean": True,
            "source_end_local_date": "2026-07-27",
            "profile_generated_at_utc": "2026-07-28T01:00:00Z",
            "sample_count": 3,
            "median_peak_local": "13:41",
            "city_passport": {
                "passport_version": 1,
                "city": "Tokyo",
                "settlement_station": "RJTT",
                "timing_basis": "city_history",
                "market_patterns_to_compare": ["next_degree_wins_after_deep_dip"],
                "orders_allowed": True,
                "decision_influence": True,
            },
        },
    )
    passport = result["city_passport"]
    assert passport["city"] == "Tokyo"
    assert passport["market_patterns_to_compare"] == [
        "next_degree_wins_after_deep_dip"
    ]
    assert passport["advisory_only"] is True
    assert passport["non_blocking"] is True
    assert passport["decision_influence"] is False
    assert passport["orders_allowed"] is False
    assert passport["telegram_allowed"] is False


def test_cooling_does_not_erase_recorded_maximum() -> None:
    result = build_peak_timing_advisory(
        icao="KDAL",
        city="Dallas",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T17:00:00Z",
        historical_samples=[sample("2026-07-27", "15:00", station="KDAL")],
        physical_context={
            "current_temp_c": 34.1,
            "observed_max_c": 35.0,
            "precip_mm_h": 2.0,
        },
    )
    codes = {item["code"] for item in result["timing_anomalies"]}
    assert "COOLING_AFTER_RECORDED_MAX" in codes
    assert "WEATHER_SHOCK_CAN_CAP_NEXT_BUCKET" in codes
    assert result["close_permission"] is False


def test_dst_is_resolved_by_station_timezone() -> None:
    result = build_peak_timing_advisory(
        icao="EGLC",
        city="London",
        local_date="2026-07-28",
        as_of_utc=datetime(2026, 7, 28, 13, 0, tzinfo=timezone.utc),
        historical_samples=[sample("2026-07-27", "15:00", station="EGLC")],
    )
    # London is UTC+1 in July, so local 14:00 is inside the wide sparse window.
    assert result["phase"] == "EXPECTED_PEAK_WINDOW"
    assert result["minutes_to_peak"]["p50"] == 60


def test_clean_profile_is_cutoff_safe_and_preserves_real_sample_count() -> None:
    result = build_peak_timing_advisory(
        icao="KATL",
        city="Atlanta",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:30:00Z",
        historical_profile={
            "official_clean": True,
            "source_end_local_date": "2026-07-27",
            "profile_generated_at_utc": "2026-07-28T08:00:00Z",
            "sample_count": 6,
            "median_peak_local": "14:27",
        },
    )
    assert result["sample_count"] == 6
    assert result["profile_sample_count"] == 6
    assert result["expected_peak_local"]["p50"] == "14:27"
    assert result["confidence"] == "medium"
    assert result["watch_window_local"] == {
        "prepare_start": "12:27",
        "intensive_start": "13:27",
        "center": "14:27",
        "intensive_end": "15:27",
        "review_end": "16:57",
    }
    assert result["watch_status"] == "PREPARE_WINDOW"
    assert result["attention_level"] == "elevated"
    assert result["observation_priority"] is True


def test_same_day_profile_is_rejected_as_future_information() -> None:
    result = build_peak_timing_advisory(
        icao="KATL",
        city="Atlanta",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:00:00Z",
        historical_profile={
            "official_clean": True,
            "source_end_local_date": "2026-07-28",
            "profile_generated_at_utc": "2026-07-28T08:00:00Z",
            "sample_count": 99,
            "median_peak_local": "14:27",
        },
    )
    assert result["fallback_used"] is True
    assert "profile_not_cutoff_safe_or_not_clean" in result[
        "rejected_sample_reasons"
    ]


def test_future_source_cutoff_is_rejected() -> None:
    with pytest.raises(ValueError, match="cannot be after"):
        build_peak_timing_advisory(
            icao="KATL",
            city="Atlanta",
            local_date="2026-07-28",
            as_of_utc="2026-07-28T16:00:00Z",
            source_cutoff_utc="2026-07-28T16:01:00Z",
        )


def test_unconfirmed_at_cutoff_history_is_not_used() -> None:
    historical = sample("2026-07-27", "14:00", station="KATL")
    historical["official_confirmed_at_utc"] = "2026-07-28T18:00:00Z"
    result = build_peak_timing_advisory(
        icao="KATL",
        city="Atlanta",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:00:00Z",
        historical_samples=[historical],
    )
    assert result["sample_count"] == 0
    assert "official_confirmation_not_known_at_cutoff" in result[
        "rejected_sample_reasons"
    ]


def test_forecast_without_issue_time_is_not_used() -> None:
    result = build_peak_timing_advisory(
        icao="KATL",
        city="Atlanta",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:00:00Z",
        forecast_peak_local="18:00",
    )
    assert result["forecast_peak_local"] is None
    assert "forecast_not_known_at_cutoff" in result["rejected_sample_reasons"]


def test_unknown_timezone_is_explicit_and_never_prioritized() -> None:
    result = build_peak_timing_advisory(
        icao="XXXX",
        city="Unknown",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T16:00:00Z",
    )
    assert result["timezone_status"] == "unknown"
    assert result["watch_status"] == "TIMEZONE_UNKNOWN"
    assert result["phase"] == "UNCERTAIN"
    assert result["observation_priority"] is False


def test_weather_market_relation_is_explicit() -> None:
    weather_first = classify_weather_market_timing(
        first_peak_utc="2026-07-27T18:30:00Z",
        first_sustained_market_move_utc="2026-07-27T20:00:00Z",
    )
    market_first = classify_weather_market_timing(
        first_peak_utc="2026-07-27T18:30:00Z",
        first_sustained_market_move_utc="2026-07-27T16:00:00Z",
    )
    synced = classify_weather_market_timing(
        first_peak_utc="2026-07-27T18:30:00Z",
        first_sustained_market_move_utc="2026-07-27T18:45:00Z",
    )
    assert weather_first["relation"] == "WEATHER_AHEAD_OF_MARKET"
    assert market_first["relation"] == "MARKET_AHEAD_OF_WEATHER"
    assert synced["relation"] == "SYNCHRONIZED"


def test_sustained_repricing_ignores_a_single_spike() -> None:
    rows = [
        {"captured_at_utc": "2026-07-27T10:00:00Z", "price": 0.20},
        {"captured_at_utc": "2026-07-27T10:05:00Z", "price": 0.22},
        {"captured_at_utc": "2026-07-27T10:10:00Z", "price": 0.70},
        {"captured_at_utc": "2026-07-27T10:15:00Z", "price": 0.25},
        {
            "captured_at_utc": "2026-07-27T10:20:00Z",
            "price": 0.55,
            "book_hash": "proof",
            "best_bid": 0.54,
            "best_ask": 0.56,
            "bid_depth_usd": 20,
            "ask_depth_usd": 20,
        },
        {
            "captured_at_utc": "2026-07-27T10:25:00Z",
            "price": 0.58,
            "book_hash": "proof-2",
            "best_bid": 0.57,
            "best_ask": 0.59,
            "bid_depth_usd": 20,
            "ask_depth_usd": 20,
        },
    ]
    result = detect_first_sustained_repricing(rows)
    assert result["status"] == "detected"
    assert result["first_sustained_at_utc"] == "2026-07-27T10:20:00+00:00"
    assert result["book_hash"] == "proof"


def test_repricing_without_executable_book_is_not_confirmed() -> None:
    result = detect_first_sustained_repricing(
        [
            {"captured_at_utc": "2026-07-27T10:00:00Z", "price": 0.20},
            {"captured_at_utc": "2026-07-27T10:05:00Z", "price": 0.21},
            {"captured_at_utc": "2026-07-27T10:10:00Z", "price": 0.60},
            {"captured_at_utc": "2026-07-27T10:15:00Z", "price": 0.62},
        ]
    )
    assert result["status"] == "not_detected"
    assert result["first_sustained_at_utc"] is None


def test_reheating_keeps_observation_priority_after_main_window() -> None:
    result = build_peak_timing_advisory(
        icao="RPLL",
        city="Manila",
        local_date="2026-07-28",
        as_of_utc="2026-07-28T07:45:00Z",
        historical_profile={
            "official_clean": True,
            "source_end_local_date": "2026-07-27",
            "profile_generated_at_utc": "2026-07-28T06:00:00Z",
            "sample_count": 3,
            "median_peak_local": "11:28",
        },
        physical_context={
            "recent_precipitation_60m": True,
            "fifth_layer_verdict": "HEATING_CONTINUES",
            "satellite_cloud_change_signal": "clearing",
        },
    )
    assert result["watch_status"] == "REHEATING_EXTENSION"
    assert result["attention_level"] == "high"
    assert result["observation_priority"] is True
    assert result["decision_influence"] is False


def test_window_action_marks_late_entry_without_blocking_it() -> None:
    result = evaluate_window_action(
        watch_start_utc="2026-07-27T18:00:00Z",
        watch_end_utc="2026-07-27T21:00:00Z",
        entry_utc="2026-07-27T20:20:00Z",
        first_sustained_market_move_utc="2026-07-27T19:45:00Z",
        first_peak_utc="2026-07-27T20:40:00Z",
    )
    assert result["entry_timing"] == "ENTRY_AFTER_MARKET_MOVE"
    assert result["entry_minus_market_move_minutes"] == 35
    assert result["entry_minus_peak_minutes"] == -20
    assert result["advisory_only"] is True
    assert result["decision_influence"] is False
