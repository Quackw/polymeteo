from __future__ import annotations

from work.hko_source_roles import apply_hko_official_weather


def base_vhhh_facts() -> dict:
    return {
        "date_aligned": True,
        "fresh": True,
        "current_temp_c": 30.0,
        "observed_max_c": 30.5,
        "current_temp_market_unit": 30.0,
        "observed_max_market_unit": 30.5,
        "day_state": "PEAK_LOCKED",
        "temperature_phase": "past_peak",
        "remaining_gain_c": 0.0,
        "phenomena": ["TSRA"],
        "source": "AviationWX",
    }


def payload(*, age: float = 5, generated: str = "2026-08-01T07:00:00+00:00") -> dict:
    return {
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-01",
        "generated_at_utc": generated,
        "observed_at_utc": "2026-08-01T06:55:00+00:00",
        "age_minutes": age,
        "hko_current_temp_c": 27.3,
        "hko_running_daily_max_c": 28.9,
        "hko_reported_running_daily_max_c": 28.9,
        "hko_observation_derived_daily_max_c": 27.4,
        "hko_rollover_baseline_reported_max_c": 28.9,
        "hko_source_day_epoch_status": "rollover_unconfirmed_raw_retained",
        "hko_source_day_epoch_confirmed": False,
        "vhhh_current_temp_c": 30.5,
        "vhhh_running_daily_max_c": 30.5,
        "vhhh_date_aligned": True,
        "vhhh_observed_at_utc": "2026-08-01T06:50:00+00:00",
        "vhhh_observation_local_date": "2026-08-01",
        "vhhh_running_max_contract_version": "vhhh_metar_only_running_max_v1",
        "vhhh_legacy_contamination_evidence": {
            "reason": "legacy_hka_high_water_rejected",
        },
        "hko_vhhh_delta_c": -3.2,
        "hko_vhhh_running_max_delta_c": -1.6,
        "market_bucket": 28,
        "settlement_source_status": "verified_live_provisional",
        "live_source_status": "live_provisional_available",
        "final_source_status": "final_not_published",
        "live_source": "Hong Kong Observatory Regional Weather",
        "settlement_source": "HKO Daily Extract",
        "final_published": False,
        "aviation_context": {
            "station": "VHHH",
            "temp_c": 30.5,
            "decision_influence": False,
        },
    }


def test_hko_overlay_replaces_airport_temperature_and_phase() -> None:
    facts = apply_hko_official_weather(
        base_vhhh_facts(),
        station="HKO",
        market_date="2026-08-01",
        official_payload=payload(),
        reference_utc="2026-08-01T07:00:00+00:00",
    )

    assert facts["fresh"] is True
    assert facts["current_temp_c"] == 27.3
    assert facts["observed_max_c"] == 28.9
    assert facts["hko_reported_running_daily_max_c"] == 28.9
    assert facts["hko_observation_derived_daily_max_c"] == 27.4
    assert facts["hko_source_day_epoch_confirmed"] is False
    assert facts["official_market_bucket"] == 28
    assert facts["observation_source_station"] == "HKO"
    assert facts["source"] == "Hong Kong Observatory Regional Weather"
    assert facts["source_snapshot_utc"] == "2026-08-01T07:00:00+00:00"
    assert facts["source_quality_grade"] == "official_hko"
    assert facts["verification_ready"] is True
    assert facts["temperature_phase"] is None
    assert facts["day_state"] is None
    assert facts["vhhh_current_temp_c"] == 30.5
    assert facts["vhhh_running_daily_max_c"] == 30.5
    assert facts["vhhh_date_aligned"] is True
    assert facts["vhhh_observed_at_utc"] == "2026-08-01T06:50:00+00:00"
    assert facts["vhhh_running_max_contract_version"] == (
        "vhhh_metar_only_running_max_v1"
    )
    assert facts["vhhh_legacy_contamination_evidence"] == {
        "reason": "legacy_hka_high_water_rejected",
    }
    assert facts["hko_vhhh_delta_c"] == -3.2
    assert facts["hko_vhhh_running_max_delta_c"] == -1.6
    assert facts["vhhh_decision_influence"] is False
    assert facts["aviation_context"]["station"] == "VHHH"
    assert facts["aviation_context"]["decision_influence"] is False
    assert facts["aviation_context"]["legacy_day_state_context"]["temperature_phase"] == "past_peak"
    assert facts["aviation_context"]["legacy_day_state_context"]["decision_influence"] is False


def test_stale_hko_never_inherits_vhhh_freshness() -> None:
    stale = payload(age=50)
    stale["live_source_status"] = "live_provisional_stale"
    facts = apply_hko_official_weather(
        base_vhhh_facts(),
        station="HKO",
        market_date="2026-08-01",
        official_payload=stale,
        reference_utc="2026-08-01T07:00:00+00:00",
    )

    assert facts["fresh"] is False
    assert facts["observed_max_c"] == 28.9
    assert facts["temperature_phase"] is None
    assert facts["source"] == "Hong Kong Observatory Regional Weather"
    assert facts["verification_ready"] is False


def test_future_hko_snapshot_is_rejected_without_vhhh_fallback() -> None:
    facts = apply_hko_official_weather(
        base_vhhh_facts(),
        station="HKO",
        market_date="2026-08-01",
        official_payload=payload(generated="2026-08-01T07:01:00+00:00"),
        reference_utc="2026-08-01T07:00:00+00:00",
    )

    assert facts["date_aligned"] is False
    assert facts["fresh"] is False
    assert facts["current_temp_c"] is None
    assert facts["observed_max_c"] is None
    assert facts["hko_official_status"] == "future_official_snapshot_rejected"
    assert facts["temperature_phase"] is None
    assert facts["source"] is None
    assert facts["source_role"] == "hko_source_missing"
    assert facts["hko_current_temp_c"] is None
    assert facts["hko_running_daily_max_c"] is None
    assert facts["hko_final_daily_max_c"] is None
    assert facts["vhhh_running_daily_max_c"] == 30.5
    assert facts["vhhh_decision_influence"] is False
    assert facts["hko_vhhh_delta_c"] is None
    assert facts["hko_vhhh_running_max_delta_c"] is None
    assert facts["aviation_context"]["legacy_day_state_context"]["source"] == "AviationWX"


def test_mismatched_hko_date_is_explicit_source_missing() -> None:
    wrong = payload()
    wrong["date"] = "2026-07-31"
    wrong["vhhh_observation_local_date"] = "2026-07-31"
    facts = apply_hko_official_weather(
        base_vhhh_facts(),
        station="HKO",
        market_date="2026-08-01",
        official_payload=wrong,
        reference_utc="2026-08-01T07:00:00+00:00",
    )

    assert facts["date_aligned"] is False
    assert facts["fresh"] is False
    assert facts["observed_max_c"] is None
    assert facts["hko_official_status"] == "missing_or_date_mismatch"
    assert facts["source"] is None
    assert facts["vhhh_date_aligned"] is False
    assert facts["vhhh_running_daily_max_c"] == 30.5
    assert facts["hko_vhhh_delta_c"] is None
    assert facts["hko_vhhh_running_max_delta_c"] is None
    assert facts["aviation_context"]["decision_influence"] is False
