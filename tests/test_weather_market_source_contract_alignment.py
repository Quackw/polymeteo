from core.weather_market_source_contract import build_weather_market_source_contract


def target(station: str, bucket: int) -> dict:
    return {
        "icao": station,
        "local_date": "2026-08-03",
        "market_unit": "C",
        "bucket_c": bucket,
    }


def weather(station: str, wu_max: float, legacy_max: float) -> dict:
    return {
        "date_aligned": True,
        "current_temp_c": legacy_max,
        "observed_max_c": legacy_max,
        "source": "NOAA METAR",
        "wu_fast_current": {
            "station": station,
            "local_date": "2026-08-03",
            "source_status": "available",
            "observed_at_utc": "2026-08-03T14:20:00+00:00",
            "temp_c": wu_max,
            "running_daily_max_c": wu_max,
            "effective_running_daily_max_c": wu_max,
            "decision_influence": False,
        },
    }


def contract(station: str, bucket: int, wu_max: float, legacy_max: float) -> dict:
    return build_weather_market_source_contract(
        target(station, bucket),
        {},
        weather(station, wu_max, legacy_max),
        interval_market_unit={"low": bucket - 0.5, "high": bucket + 0.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )


def exact_source_target(station: str, bucket: int, provider: str) -> dict:
    result = target(station, bucket)
    slug = f"highest-temperature-in-test-on-august-3-2026-{station.lower()}"
    result.update({
        "event_slug": slug,
        "event_source_contract_required": True,
        "event_source_contract": {
            "icao": station,
            "local_date": "2026-08-03",
            "event_slug": slug,
            "polymarket_resolution_family": provider,
            "settlement_identity_ready": True,
            "settlement_identity_status": "MATCH",
            "contract_hash": "a" * 64,
        },
    })
    return result


def test_exact_noaa_contract_keeps_wu_diagnostic_only() -> None:
    result = build_weather_market_source_contract(
        exact_source_target("CYYZ", 30, "NOAA_WRH"),
        {},
        weather("CYYZ", 32.0, 30.0),
        interval_market_unit={"low": 29.5, "high": 30.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )
    assert result["event_source_contract_status"] == "PROVEN"
    assert result["event_source_contract_provider"] == "NOAA_WRH"
    assert result["market_reference_max_c"] == 30.0
    assert result["market_reference_source"] == "accumulated_noaa_metar"
    assert result["source_provenance"]["wu_fast_current"]["running_daily_max_c"] == 32.0
    assert result["source_provenance"]["wu_decision_influence"] is False


def test_exact_wu_contract_retains_wu_authority() -> None:
    result = build_weather_market_source_contract(
        exact_source_target("ZSJN", 31, "WU"),
        {},
        weather("ZSJN", 31.0, 30.0),
        interval_market_unit={"low": 30.5, "high": 31.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )
    assert result["event_source_contract_status"] == "PROVEN"
    assert result["market_reference_max_c"] == 31.0
    assert result["market_reference_source"] == "wu_fast_station_day_high_water"


def test_event_slug_mismatch_fails_closed_without_source_substitution() -> None:
    exact = exact_source_target("CYYZ", 30, "NOAA_WRH")
    exact["event_source_contract"]["event_slug"] = "different-event"
    result = build_weather_market_source_contract(
        exact,
        {},
        weather("CYYZ", 32.0, 30.0),
        interval_market_unit={"low": 29.5, "high": 30.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )
    assert result["event_source_contract_status"] == "EVENT_SOURCE_CONTRACT_UNPROVEN"
    assert result["market_reference_max_c"] is None
    assert result["source_status"] == "event_source_contract_unproven"
    assert result["physical_bucket_state"]["state"] == "date_mismatch"


def test_london_wu_29_controls_market_bucket_not_false_metar_31() -> None:
    result = contract("EGLC", 29, 29.0, 31.0)

    assert result["market_reference_max_c"] == 29.0
    assert result["physical_bucket_state"]["state"] == "inside_bucket"
    assert result["aviation_context"]["running_daily_max_c"] == 31.0
    assert result["aviation_context"]["station"] == "EGLC"
    assert result["aviation_context"]["decision_influence"] is False
    assert result["market_reference_source"] == "wu_fast_station_day_high_water"


def test_amsterdam_wu_31_controls_market_bucket_not_nonsettlement_32() -> None:
    result = contract("EHAM", 31, 31.0, 32.0)

    assert result["market_reference_max_c"] == 31.0
    assert result["physical_bucket_state"]["state"] == "inside_bucket"
    assert result["legacy_v9_weather_reference"]["observed_max_c"] == 32.0


def test_hko_contract_retains_vhhh_evidence_without_bucket_influence() -> None:
    facts = {
        "date_aligned": True,
        "hko_official_status": "verified_live_provisional",
        "hko_current_temp_c": 28.7,
        "hko_running_daily_max_c": 28.9,
        "hko_final_daily_max_c": None,
        "observation_utc": "2026-08-03T06:55:00+00:00",
        "source_snapshot_utc": "2026-08-03T07:00:00+00:00",
        "vhhh_current_temp_c": 30.5,
        "vhhh_running_daily_max_c": 31.0,
        "vhhh_date_aligned": True,
        "vhhh_observed_at_utc": "2026-08-03T06:50:00+00:00",
        "vhhh_running_max_contract_version": "vhhh_metar_only_running_max_v1",
        "vhhh_legacy_contamination_evidence": {"retained": True},
        "hka_regional_current_temp_c": 34.4,
        "hka_regional_daily_max_c": 34.4,
        "hko_vhhh_delta_c": -1.8,
        "hko_vhhh_running_max_delta_c": -2.1,
        "aviation_context": {
            "station": "VHHH",
            "decision_influence": False,
        },
    }

    result = build_weather_market_source_contract(
        target("HKO", 28),
        {},
        facts,
        interval_market_unit={"low": 28.0, "high": 29.0},
        captured_at_utc="2026-08-03T07:00:00+00:00",
    )

    assert result["market_reference_max_c"] == 28.9
    assert result["physical_bucket_state"]["state"] == "inside_bucket"
    assert result["market_station"] == "HKO"
    assert result["physical_pass_station"] == "HKO"
    assert result["settlement_station"] == "HKO"
    assert result["hko_current_temp_c"] == 28.7
    assert result["hko_running_daily_max_c"] == 28.9
    assert result["hko_final_daily_max_c"] is None
    assert result["vhhh_current_temp_c"] == 30.5
    assert result["vhhh_running_daily_max_c"] == 31.0
    assert result["vhhh_date_aligned"] is True
    assert result["vhhh_observed_at_utc"] == "2026-08-03T06:50:00+00:00"
    assert result["vhhh_running_max_contract_version"] == (
        "vhhh_metar_only_running_max_v1"
    )
    assert result["vhhh_legacy_contamination_evidence"] == {"retained": True}
    assert result["hko_vhhh_delta_c"] == -1.8
    assert result["hko_vhhh_running_max_delta_c"] == -2.1
    assert result["vhhh_decision_influence"] is False
    assert result["aviation_context"]["decision_influence"] is False


def test_busan_reached_38_makes_current_38_not_a_higher_degree() -> None:
    result = contract("RKPK", 38, 38.0, 37.0)

    assert result["market_reference_max_c"] == 38.0
    assert result["physical_bucket_state"]["state"] == "inside_bucket"
    assert result["source_roles"]["official_settlement"] == (
        "weather_underground_daily_history_summary"
    )


def test_wrong_date_wu_is_retained_but_cannot_move_milan_bucket() -> None:
    facts = weather("LIMC", 36.0, 36.0)
    facts["wu_fast_current"]["local_date"] = "2026-08-01"
    result = build_weather_market_source_contract(
        target("LIMC", 36),
        {},
        facts,
        interval_market_unit={"low": 35.5, "high": 36.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )

    assert result["source_status"] == "date_mismatch"
    assert result["market_reference_max_c"] is None
    assert result["physical_bucket_state"]["state"] == "date_mismatch"
    assert result["source_provenance"]["wu_fast_current"]["local_date"] == "2026-08-01"


def test_empty_wu_placeholder_does_not_suppress_fresh_metar_fallback() -> None:
    facts = {
        "date_aligned": True,
        "current_temp_c": 30.0,
        "observed_max_c": 31.0,
        "observation_utc": "2026-08-04T11:20:00+00:00",
        "source_snapshot_utc": "2026-08-04T11:20:00+00:00",
        "source": "NOAA METAR",
        "wu_fast_current": {
            "station": "LTFM",
            "local_date": "2026-08-04",
            "source_status": "source_missing",
            "decision_influence": False,
        },
    }
    result = build_weather_market_source_contract(
        {
            "icao": "LTFM",
            "local_date": "2026-08-04",
            "market_unit": "C",
            "bucket_c": 31,
        },
        {},
        facts,
        interval_market_unit={"low": 30.5, "high": 31.5},
        captured_at_utc="2026-08-04T11:25:00+00:00",
    )

    assert result["source_status"] == "metar_running_max_available"
    assert result["market_reference_max_c"] == 31.0
    assert result["market_reference_source"] == "accumulated_metar"
    assert result["aviation_context"]["station"] == "LTFM"
    assert result["physical_bucket_state"]["state"] == "inside_bucket"


def test_official_final_wins_without_erasing_higher_operational_observation() -> None:
    facts = weather("EHAM", 32.0, 32.0)
    result = build_weather_market_source_contract(
        target("EHAM", 31),
        {
            "last_wu_history_confirm": {
                "target_local_date": "2026-08-03",
                "source_summary_max_c": 31.0,
                "source_confirmed_intraday": True,
                "finalized": True,
                "confirm_status": "final_published",
                "fetched_at_utc": "2026-08-03T20:00:00+00:00",
            }
        },
        facts,
        interval_market_unit={"low": 30.5, "high": 31.5},
        captured_at_utc="2026-08-03T20:05:00+00:00",
    )

    assert result["market_final_daily_max_c"] == 31.0
    assert result["market_reference_max_c"] == 31.0
    assert result["operational_running_daily_max_c"] == 32.0
    assert result["official_history_running_daily_max_c"] == 31.0
    assert result["market_reference_source"] == "wu_daily_history_final"


def test_open_daily_summary_conflict_cannot_override_station_day_maximum() -> None:
    facts = weather("OEJN", 37.0, 38.0)
    facts["wu_fast_current"]["temp_max_24h_native"] = 38.0
    result = build_weather_market_source_contract(
        target("OEJN", 37),
        {
            "last_wu_history_confirm": {
                "target_local_date": "2026-08-03",
                "source_summary_max_c": 38.0,
                "source_confirmed_intraday": True,
                "finalized": False,
                "confirm_status": "current_day_summary_open",
                "fetched_at_utc": "2026-08-03T14:24:00+00:00",
            }
        },
        facts,
        interval_market_unit={"low": 36.5, "high": 37.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )

    assert result["market_reference_max_c"] == 37.0
    assert result["market_reference_source"] == "wu_fast_station_day_high_water"
    assert result["official_history_running_daily_max_c"] == 38.0
    assert result["official_history_finalized"] is False
    assert result["source_status"] == "operational_fast_available_history_conflict"
    assert result["source_provenance"]["wu_fast_current"]["temp_max_24h_native"] == 38.0


def test_intraday_settlement_proof_is_retained_without_changing_current_bucket() -> None:
    facts = weather("EHAM", 20.0, 22.0)
    proof = {
        "status": "PROVEN",
        "station": "EHAM",
        "local_date": "2026-08-03",
        "native_unit": "C",
        "station_day_max_native": 19.0,
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "query_role": "settlement",
        "decision_influence": False,
    }
    facts["wu_intraday_settlement_station_observation"] = proof

    result = build_weather_market_source_contract(
        target("EHAM", 20),
        {},
        facts,
        interval_market_unit={"low": 19.5, "high": 20.5},
        captured_at_utc="2026-08-03T14:25:00+00:00",
    )

    assert result["market_reference_max_c"] == 20.0
    assert result["market_reference_source"] == "wu_fast_station_day_high_water"
    assert result["wu_intraday_settlement_station_observation"] == proof
    assert result["source_provenance"][
        "wu_intraday_settlement_station_observation"
    ] == proof
    assert result["wu_intraday_settlement_station_observation"][
        "decision_influence"
    ] is False


def test_istanbul_observation_age_cannot_be_hidden_by_fresh_fetch() -> None:
    facts = {
        "date_aligned": True,
        "current_temp_c": 30.0,
        "observed_max_c": 30.0,
        "observation_utc": "2026-08-04T14:20:00+00:00",
        "source_snapshot_utc": "2026-08-04T14:57:10+00:00",
        "source": "NOAA METAR",
    }
    result = build_weather_market_source_contract(
        {
            "icao": "LTFM",
            "local_date": "2026-08-04",
            "market_unit": "C",
            "bucket_c": 30,
        },
        {},
        facts,
        interval_market_unit={"low": 29.5, "high": 30.5},
        captured_at_utc="2026-08-04T14:58:00+00:00",
    )

    assert result["schema_version"] == "weather_market_source_contract_v2"
    assert result["source_age_minutes"] == 38.0
    assert result["observation_age_minutes"] == 38.0
    assert result["fetch_age_minutes"] == 0.833


def test_wu_observation_and_atomic_fetch_ages_are_separate() -> None:
    facts = weather("LTAC", 31.0, 32.0)
    result = build_weather_market_source_contract(
        target("LTAC", 31),
        {},
        facts,
        interval_market_unit={"low": 30.5, "high": 31.5},
        captured_at_utc="2026-08-03T14:58:00+00:00",
    )

    assert result["observation_age_minutes"] == 38.0
    assert result["fetch_age_minutes"] == 0.0
