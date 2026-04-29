from __future__ import annotations

from analysis import project_london_eglc_readiness_blueprint as london


def test_quality_marks_wu_full_history_partial_when_only_sample_exists():
    daily = [
        {
            "date": "2026-04-01",
            "coverage_ratio": 1.0,
        },
        {
            "date": "2026-04-02",
            "coverage_ratio": 1.0,
        },
    ]
    crosscheck = [{"local_date": "2026-04-01", "wu_summary_max_c": "14.0"}]
    quality = london.quality_summary(daily, crosscheck)
    assert quality["metar_status"] == "READY"
    assert quality["wu_full_history_status"] == "PARTIAL_NEEDS_FETCH"
    assert quality["wu_sample_days"] == 1


def test_root_cause_keeps_wu_as_settlement_source_but_medium_confidence():
    comparison = [
        {"wu_minus_metar_c": "1.0"},
        {"wu_minus_metar_c": "0.0"},
        {"wu_minus_metar_c": "-1.0"},
    ]
    daily = [{"auto_obs": 2, "observations": 2}]
    station_rows = [
        {"station": "EGLC", "match_rate": "0.5", "sample_size": "10"},
        {"station": "WU London city", "match_rate": "1.0", "sample_size": "10"},
    ]
    root = london.root_cause_summary(comparison, daily, station_rows)
    assert root["settlement_source"] == "Wunderground EGLC daily history"
    assert root["best_station_candidate"] == "WU London city"
    assert root["root_cause_confidence"] == "MEDIUM"


def test_readiness_is_support_ready_not_trading_without_model_and_clob():
    readiness = london.readiness_decision(
        {"metar_status": "READY"},
        {"settlement_source": "Wunderground EGLC daily history"},
        [{"source": "openmeteo_gfs_seamless"}],
    )
    assert readiness["level"] == "support-ready"
    assert readiness["trading_status"] == "NOT_TRADING"
    assert not readiness["model_calibrated"]
    assert not readiness["clob_ready"]


def test_bucket_rounds_to_whole_celsius_market_bucket():
    assert london.bucket(10.49) == "10"
    assert london.bucket(10.50) == "11"
