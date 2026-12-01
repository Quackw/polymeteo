from dataclasses import asdict
from unittest.mock import patch

from analysis.aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather


def snap(**changes):
    base = dict(
        city="Moscow", icao="UUWW", local_date="2026-07-23",
        observed_at_utc="2026-07-23T13:20:00Z",
        source_cutoff_utc="2026-07-23T13:20:00Z",
        source_age_minutes=3, current_temp_c=21.0, observed_max_c=21.0,
        remaining_gain_c=0.8, trend_30m_c=0.4, cloud_category="FEW",
        shortwave_wm2=700, clear_sky_shortwave_wm2=850,
        humidity_pct=45, dew_point_c=9, wind_speed_kt=8,
        precip_mm_h=0, cape_jkg=100, lifted_index=2, t850_c=12,
        minutes_to_window_end=90,
    )
    base.update(changes)
    return AviationWeatherSnapshot(**base)


def test_clear_dry_rising_case_allows_shadow_review():
    result = evaluate_aviation_weather(snap())
    assert result.verdict == "HEATING_CONTINUES"
    assert result.recommended_gate == "allow_shadow_review"
    assert not result.hard_blocks


def test_rain_and_outflow_block_next_degree():
    result = evaluate_aviation_weather(snap(
        city="Kuala Lumpur", icao="WMKK", humidity_pct=91, dew_point_c=30,
        precip_mm_h=2.0, phenomena=("TSRA",), trend_30m_c=-0.6,
        current_temp_c=31.0, observed_max_c=32.0,
    ))
    assert result.verdict == "COOLING_STARTED"
    assert result.recommended_gate == "block_next_degree"
    assert any("precipitation" in item for item in result.hard_blocks)


def test_dense_cloud_and_weak_radiation_limit_heating():
    result = evaluate_aviation_weather(snap(
        cloud_category="OVC", low_cloud_pct=90, shortwave_wm2=160,
        trend_30m_c=0.0, remaining_gain_c=0.4,
    ))
    assert result.verdict == "HEATING_LIMITED"
    assert any("dense low cloud" in item for item in result.hard_blocks)


def test_sea_breeze_marks_cooling():
    result = evaluate_aviation_weather(snap(
        city="Istanbul", icao="LTFM", sea_breeze_arrived=True,
        trend_30m_c=-0.4, current_temp_c=26.1, observed_max_c=26.7,
    ))
    assert result.verdict == "COOLING_STARTED"
    assert any("marine breeze" in item for item in result.hard_blocks)


def test_stale_or_sparse_input_is_uncertain():
    sparse = AviationWeatherSnapshot(
        city="Taipei", icao="RCTP", local_date="2026-07-23",
        observed_at_utc="", source_cutoff_utc="", source_age_minutes=55,
        current_temp_c=33, observed_max_c=33,
    )
    result = evaluate_aviation_weather(sparse)
    assert result.verdict == "UNCERTAIN"
    assert result.recommended_gate == "observe_only"


def test_warm_layer_inversion_blocks_next_degree():
    result = evaluate_aviation_weather(snap(current_temp_c=10, observed_max_c=10, t850_c=13))
    assert result.verdict == "HEATING_LIMITED"
    assert any("inversion" in item for item in result.hard_blocks)


def test_native_f_market_still_uses_celsius_weather_physics():
    row = {
        "city": "Denver", "icao": "KBKF", "local_date": "2026-07-23",
        "market_unit": "F", "captured_at_utc": "2026-07-23T19:00:00Z",
        "weather_facts": {
            "current_temp_c": 30.6, "observed_max_c": 30.6,
            "remaining_gain_c": 0.7, "temperature_trend_30m_c": 0.4,
            "cloud_cover_category": "CLR", "wind_speed_knots": 7,
            "dewpoint_c": 7, "observation_age_minutes": 2,
            "precip_now_mm_h": 0, "cape": 50, "t850_c": 16,
        },
        "model_features": {"aviation_weather": {"shortwave_wm2": 720}},
    }
    result = evaluate_aviation_weather(AviationWeatherSnapshot.from_mapping(row))
    assert result.verdict == "HEATING_CONTINUES"


def test_sparse_consensus_is_informational_not_a_hard_conflict():
    row = {
        "city": "Hong Kong", "icao": "HKO", "local_date": "2026-07-24",
        "captured_at_utc": "2026-07-24T04:20:00Z",
        "weather_facts": {
            "current_temp_c": 32, "observed_max_c": 31,
            "remaining_gain_c": .8, "temperature_trend_30m_c": .4,
            "cloud_cover_category": "FEW", "wind_speed_knots": 6,
            "dewpoint_c": 24, "precip_now_mm_h": 0,
            "observation_age_minutes": 2,
            "source_conflict_flags": ["consensus_sparse_support"],
            "source_conflict": True,
        },
        "model_features": {"aviation_weather": {"shortwave_wm2": 700}},
    }
    snapshot = AviationWeatherSnapshot.from_mapping(row)
    result = evaluate_aviation_weather(snapshot)
    assert snapshot.source_conflict is False
    assert snapshot.source_conflict_severity == "informational"
    assert snapshot.observed_max_c == 32
    assert result.verdict == "HEATING_CONTINUES"


def test_forecast_enrichment_cannot_lower_observed_temperature_or_maximum():
    row = {
        "city": "Hong Kong", "icao": "VHHH", "local_date": "2026-07-25",
        "captured_at_utc": "2026-07-25T04:20:00Z",
        "weather_facts": {
            "current_temp_c": 34, "observed_max_c": 34,
            "remaining_gain_c": .8,
        },
        "model_features": {"aviation_weather": {
            "current_temp_c": 29, "observed_max_c": 30,
            "remaining_gain_c": 0,
        }},
    }
    snapshot = AviationWeatherSnapshot.from_mapping(row)
    assert snapshot.current_temp_c == 34
    assert snapshot.observed_max_c == 34
    assert snapshot.remaining_gain_c == .8


def test_snapshot_keeps_upstream_stalling_state_for_shadow_diagnostics():
    snapshot = AviationWeatherSnapshot.from_mapping({
        "city": "Paris", "icao": "LFPB", "local_date": "2026-07-27",
        "captured_at_utc": "2026-07-27T14:00:00Z",
        "weather_facts": {
            "day_state": "STALLING",
            "temperature_phase": "past_peak",
            "current_temp_c": 27,
            "observed_max_c": 27,
        },
    })
    assert snapshot.day_state == "STALLING"
    assert snapshot.temperature_phase == "past_peak"


def test_nowcast_conflict_reduces_confidence_without_forcing_uncertain():
    row = {
        "city": "Tokyo", "icao": "RJTT", "local_date": "2026-07-24",
        "captured_at_utc": "2026-07-24T04:20:00Z",
        "weather_facts": {
            "current_temp_c": 32, "observed_max_c": 32,
            "remaining_gain_c": .8, "temperature_trend_30m_c": .4,
            "cloud_cover_category": "FEW", "wind_speed_knots": 6,
            "dewpoint_c": 22, "precip_now_mm_h": 0,
            "observation_age_minutes": 2,
            "source_conflict_flags": ["consensus_sparse_support", "nowcast_conflict"],
        },
        "model_features": {"aviation_weather": {"shortwave_wm2": 700}},
    }
    snapshot = AviationWeatherSnapshot.from_mapping(row)
    result = evaluate_aviation_weather(snapshot)
    assert snapshot.source_conflict_severity == "medium"
    assert "weather sources conflict" not in result.hard_blocks
    assert result.verdict in {"HEATING_CONTINUES", "HEATING_LIMITED"}


def test_half_hour_station_gets_cadence_grace_not_a_hard_stale_block():
    result = evaluate_aviation_weather(snap(source_age_minutes=20.1))
    assert result.verdict == "HEATING_CONTINUES"
    assert not any("stale" in item for item in result.hard_blocks)
    assert any("cadence grace" in item for item in result.opposing_factors)


def test_observation_beyond_cadence_grace_remains_blocked():
    result = evaluate_aviation_weather(snap(source_age_minutes=30.1))
    assert result.verdict == "UNCERTAIN"
    assert any("stale" in item for item in result.hard_blocks)


def test_hourly_station_uses_its_observed_cadence_for_freshness():
    result = evaluate_aviation_weather(snap(
        source_age_minutes=40.1,
        observation_cadence_minutes=60,
        current_temp_c=38,
        observed_max_c=38,
        trend_30m_c=None,
        trend_60m_c=1.0,
        remaining_gain_c=0.7,
        cloud_category="FEW",
        shortwave_wm2=None,
        dew_point_c=20,
    ))
    assert result.verdict == "HEATING_CONTINUES"
    assert not any("stale" in item for item in result.hard_blocks)


def test_rapid_clearing_and_radiation_jump_support_continued_heating():
    result = evaluate_aviation_weather(snap(
        trend_30m_c=0.0,
        remaining_gain_c=0.5,
        cloud_cover_pct=25,
        shortwave_wm2=650,
        cloud_cover_change_30m_pct=-35,
        shortwave_change_30m_wm2=220,
    ))
    assert result.verdict == "HEATING_CONTINUES"
    assert any("rapid clearing" in item for item in result.supporting_factors)


def test_fresh_satellite_clearing_is_support_not_a_trade_block():
    result = evaluate_aviation_weather(snap(
        trend_30m_c=0.0,
        cloud_category="BKN",
        shortwave_wm2=None,
        satellite_cloud_proxy_pct=28,
        satellite_cloud_change_20m_pct=-27,
        satellite_age_minutes=5,
        satellite_observed_at_utc="2026-07-23T13:15:00Z",
        satellite_cloud_change_signal="RAPID_CLEARING",
        solar_elevation_deg=62,
    ))
    assert "satellite_cloud_clearing" in result.diagnostic_flags
    assert any(
        "satellite cloud field is clearing" in item
        for item in result.supporting_factors
    )
    assert not any("satellite" in item for item in result.hard_blocks)


def test_stale_satellite_proxy_cannot_support_heating():
    result = evaluate_aviation_weather(snap(
        satellite_cloud_proxy_pct=20,
        satellite_cloud_change_20m_pct=-40,
        satellite_age_minutes=24,
        satellite_cloud_change_signal="RAPID_CLEARING",
        solar_elevation_deg=62,
    ))
    assert "stale_satellite_cloud_context" in result.data_quality_flags
    assert "satellite_cloud_clearing" not in result.diagnostic_flags


def test_stale_physics_is_reported_and_not_used_as_confident_cooling_evidence():
    result = evaluate_aviation_weather(snap(
        physics_age_minutes=95,
        cloud_category="OVC",
        low_cloud_pct=95,
        shortwave_wm2=100,
        trend_30m_c=0.4,
    ))
    assert "stale_physics" in result.data_quality_flags
    assert not any("dense low cloud" in item for item in result.hard_blocks)
    assert result.verdict != "COOLING_STARTED"


def test_overnight_running_max_is_provisional_not_end_of_day_closeout():
    result = evaluate_aviation_weather(snap(
        local_time="00:09",
        time_of_day_phase="morning",
        temperature_phase="past_peak",
        closeout_mode=True,
        current_temp_c=10,
        observed_max_c=12,
        remaining_gain_c=0.0,
        trend_30m_c=0.0,
    ))
    assert result.thermal_phase == "PROVISIONAL_OVERNIGHT_CAP"
    assert "overnight_max_not_final" in result.data_quality_flags
    assert result.recommended_gate == "observe_only"


def test_manila_fast_live_heating_overrides_lagging_remaining_gain_estimate():
    result = evaluate_aviation_weather(snap(
        city="Manila",
        icao="RPLL",
        local_time="10:14",
        time_of_day_phase="morning",
        current_temp_c=31,
        observed_max_c=31,
        remaining_gain_c=0.2,
        trend_30m_c=1.0,
        trend_60m_c=2.0,
        cloud_category="SCT",
        shortwave_wm2=620,
        clear_sky_shortwave_wm2=760,
        humidity_pct=61,
        dew_point_c=23,
        precip_mm_h=0,
        phenomena=(),
        minutes_to_window_end=106,
    ))

    assert result.verdict == "HEATING_CONTINUES"
    assert result.remaining_gain_median_c >= 0.8
    assert "remaining_gain_understates_active_heating" in result.diagnostic_flags
    assert any(
        "overrides a lagging exhausted" in item
        for item in result.supporting_factors
    )


def test_low_remaining_gain_still_limits_heating_without_live_rise():
    result = evaluate_aviation_weather(snap(
        current_temp_c=31,
        observed_max_c=31,
        remaining_gain_c=0.2,
        trend_30m_c=0.1,
        trend_60m_c=0.2,
        cloud_category="BKN",
        shortwave_wm2=260,
        minutes_to_window_end=60,
    ))

    assert result.verdict == "HEATING_LIMITED"
    assert "remaining_gain_understates_active_heating" not in result.diagnostic_flags


def decision_without_observations(snapshot):
    with patch(
        "analysis.aviation_weather_decision.observe_weather_scenarios",
        return_value=[],
    ):
        return evaluate_aviation_weather(snapshot)


def assert_observation_does_not_change_decision(snapshot, expected_scenario):
    enhanced = evaluate_aviation_weather(snapshot)
    baseline = decision_without_observations(snapshot)
    assert expected_scenario in enhanced.observed_scenarios
    enhanced_payload = asdict(enhanced)
    baseline_payload = asdict(baseline)
    enhanced_payload.pop("observed_scenarios")
    baseline_payload.pop("observed_scenarios")
    assert enhanced_payload == baseline_payload


def test_jeddah_marine_cap_is_observed_without_changing_gate():
    snapshot = snap(
        city="Jeddah",
        icao="OEJN",
        current_temp_c=37.0,
        observed_max_c=37.2,
        trend_30m_c=0.0,
        remaining_gain_c=0.2,
        coastal_context_available=True,
        onshore_wind_alignment_deg=18,
        land_sea_temperature_contrast_c=6.0,
        sea_surface_temperature_c=31.0,
        sea_breeze_candidate=True,
        wind_speed_kt=11,
    )
    assert_observation_does_not_change_decision(
        snapshot,
        "coastal_marine_heating_cap",
    )


def test_miami_upper_step_cap_is_observed_without_changing_gate():
    snapshot = snap(
        city="Miami",
        icao="KMIA",
        current_temp_c=32.2,
        observed_max_c=32.2,
        trend_30m_c=0.0,
        remaining_gain_c=0.2,
        humidity_pct=72,
        dew_point_c=26,
    )
    assert_observation_does_not_change_decision(
        snapshot,
        "current_max_upper_step_cap_candidate",
    )


def test_chicago_lake_breeze_cap_is_observed_without_changing_gate():
    snapshot = snap(
        city="Chicago",
        icao="KORD",
        current_temp_c=29.0,
        observed_max_c=29.3,
        trend_30m_c=-0.1,
        remaining_gain_c=0.2,
        wind_direction_deg=85,
        wind_speed_kt=10,
    )
    assert_observation_does_not_change_decision(
        snapshot,
        "lake_breeze_heating_cap",
    )


def test_sao_paulo_reheat_is_observed_without_changing_gate():
    snapshot = snap(
        city="Sao Paulo",
        icao="SBGR",
        current_temp_c=27.8,
        observed_max_c=27.8,
        trend_15m_c=0.4,
        trend_30m_c=0.5,
        cloud_cover_pct=30,
        cloud_cover_change_30m_pct=-35,
        shortwave_wm2=620,
        shortwave_change_30m_wm2=210,
    )
    assert_observation_does_not_change_decision(
        snapshot,
        "post_cloud_clearing_reheat",
    )
