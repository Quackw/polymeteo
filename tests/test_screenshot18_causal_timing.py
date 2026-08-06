from __future__ import annotations

from work.build_screenshot18_causal_timing import reconstruct_row


def atomic():
    return {
        "captured_at_utc": "2026-07-30T19:08:15Z",
        "historical_replay_provenance": {
            "replay_source_mode": "strict_settlement_aligned",
            "strict_settlement_source_aligned": True,
            "diagnostic_only": False,
            "causal_weather_captured_at_utc": "2026-07-30T19:04:20Z",
        },
        "events": [{
            "icao": "KATL", "local_date": "2026-07-30", "city": "Atlanta",
            "weather": {"current_temp_c": 31.6, "running_daily_max_c": 31.7},
        }],
    }


def profiles():
    return {
        "generated_at_utc": "2026-07-28T16:15:00Z",
        "profiles_are_official_clean": True,
        "source_window": {"end_local_date": "2026-07-27"},
        "stations": {"KATL": {
            "sample_count": 6, "p10_local": "13:19",
            "median_peak_local": "14:27", "p90_local": "15:51",
        }},
    }


def test_strict_causal_timing_uses_only_frozen_source_and_profile():
    row, reason = reconstruct_row(atomic(), profiles())

    assert reason is None
    assert row["station"] == "KATL"
    assert row["local_date"] == "2026-07-30"
    assert row["strict_settlement_source_aligned"] is True
    assert row["diagnostic_only"] is False
    assert row["official_result_used"] is False
    assert row["weather_variable_scope"] == "current_and_running_max_only"


def test_strict_causal_timing_rejects_future_weather_and_profile_window():
    future_weather = atomic()
    future_weather["historical_replay_provenance"][
        "causal_weather_captured_at_utc"
    ] = "2026-07-30T19:09:00Z"
    assert reconstruct_row(future_weather, profiles())[1] == "weather_future_leakage"

    noncausal_profiles = profiles()
    noncausal_profiles["source_window"]["end_local_date"] = "2026-07-30"
    assert reconstruct_row(atomic(), noncausal_profiles)[1] == (
        "peak_profile_source_window_not_causal"
    )


def test_strict_causal_timing_rejects_diagnostic_input():
    payload = atomic()
    payload["historical_replay_provenance"].update({
        "replay_source_mode": "legacy_operational_diagnostic",
        "strict_settlement_source_aligned": False,
        "diagnostic_only": True,
    })

    assert reconstruct_row(payload, profiles())[1] == "not_strict_source_aligned_input"
