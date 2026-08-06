from work.build_screenshot18_diagnostic_timing import reconstruct_row


def _profiles():
    return {
        "profiles_are_official_clean": True,
        "generated_at_utc": "2026-07-28T16:15:00+00:00",
        "source_window": {"end_local_date": "2026-07-27"},
        "stations": {
            "OPKC": {
                "sample_count": 3,
                "median_peak_local": "12:40",
                "p10_local": "11:43",
                "p90_local": "14:15",
            }
        },
    }


def _atomic():
    return {
        "captured_at_utc": "2026-07-31T07:00:00+00:00",
        "events": [{
            "icao": "OPKC",
            "city": "Karachi",
            "local_date": "2026-07-31",
            "weather": {"official_final_c": 99.0},
        }],
        "historical_replay_provenance": {
            "replay_source_mode": "legacy_operational_diagnostic",
            "diagnostic_only": True,
            "strict_settlement_source_aligned": False,
            "causal_weather_captured_at_utc": "2026-07-31T06:59:00+00:00",
            "diagnostic_operational_weather_context": {
                "icao": "OPKC",
                "local_date": "2026-07-31",
                "source_snapshot_utc": "2026-07-31T06:59:00+00:00",
                "observation_age_minutes": 10.0,
                "current_temp_c": 33.0,
                "observed_max_c": 33.0,
                "remaining_gain_c": 1.0,
                "trend_30m_c": 0.5,
                "cloud_cover_category": "FEW",
                "dewpoint_c": 24.0,
                "wind_speed_knots": 8.0,
                "phenomena": [],
                "date_aligned": True,
                "fresh": True,
                "verification_ready": True,
            },
        },
    }


def test_reconstructs_causal_diagnostic_timing_without_official_result():
    row, reason = reconstruct_row(_atomic(), _profiles())

    assert reason is None
    assert row["station"] == "OPKC"
    assert row["local_date"] == "2026-07-31"
    assert row["source_cutoff_utc"] == "2026-07-31T06:59:00+00:00"
    assert row["as_of_utc"] == "2026-07-31T07:00:00+00:00"
    assert row["fifth_layer_verdict"] == "HEATING_CONTINUES"
    assert row["diagnostic_only"] is True
    assert row["strict_settlement_source_aligned"] is False
    assert row["official_result_used"] is False
    assert "official_final_c" not in row


def test_rejects_weather_from_the_future():
    atomic = _atomic()
    atomic["historical_replay_provenance"][
        "causal_weather_captured_at_utc"
    ] = "2026-07-31T07:01:00+00:00"

    row, reason = reconstruct_row(atomic, _profiles())

    assert row is None
    assert reason == "weather_future_leakage"


def test_rejects_profile_not_known_at_weather_cutoff():
    profiles = _profiles()
    profiles["generated_at_utc"] = "2026-08-01T00:00:00+00:00"

    row, reason = reconstruct_row(_atomic(), profiles)

    assert row is None
    assert reason == "peak_profile_future_leakage"


def test_strict_input_is_not_relabelled_as_diagnostic():
    atomic = _atomic()
    atomic["historical_replay_provenance"][
        "replay_source_mode"
    ] = "strict_settlement_aligned"

    row, reason = reconstruct_row(atomic, _profiles())

    assert row is None
    assert reason == "not_operational_diagnostic_input"
