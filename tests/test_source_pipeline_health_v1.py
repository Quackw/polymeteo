from work.build_source_pipeline_health_v1 import SAFETY, build_report
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_runtime_green_does_not_hide_stale_weather_or_failed_fallback():
    minute = {
        "overall_status": "healthy",
        "sources": {
            "metar_noaa": {"status": "fresh", "consecutive_failures": 0},
            "metar_checkwx": {"status": "failed", "consecutive_failures": 18},
        },
        "cities": {
            "KBKF": {
                "status": "fresh", "metar_age_min": 66,
                "source_quality_grade": "D", "source_reliability_score": 0.0,
                "source_verification_ready": True,
            },
        },
    }
    report = build_report(minute, {"rows": []}, generated_at="2026-08-18T20:00:00+00:00")
    assert report["runtime_poll_status"] == "HEALTHY"
    assert report["status"] == "CORE_HEALTHY_WITH_WARNINGS"
    assert report["core_path_status"] == "CORE_HEALTHY"
    assert report["redundancy_status"] == "REDUNDANCY_DEGRADED"
    assert report["decision_status"] == "READY_NO_SOURCE_BLOCK"
    assert report["cities"]["KBKF"]["weather_observation_status"] == "STALE"
    assert report["cities"]["KBKF"]["observation_alert_class"] == "OBSERVATION_AGED"
    assert report["sources"]["metar_checkwx"]["pipeline_status"] == "DEGRADED"
    assert report["safety"] == SAFETY


def test_settlement_conflict_is_separate_from_fresh_observation():
    minute = {
        "overall_status": "healthy",
        "sources": {"metar_noaa": {"status": "fresh"}},
        "cities": {"KATL": {"status": "fresh", "metar_age_min": 4}},
    }
    authority = {"rows": [{
        "city": "Atlanta",
        "verdict": "BROKEN",
        "source_authority": {
            "market_station": "KATL", "authorized_max_c": 32.777778,
            "operational_max_c": 32.2222,
            "operational_only_source_controls_probability_surface": True,
        },
    }]}
    report = build_report(minute, authority, generated_at="2026-08-18T20:00:00+00:00")
    assert report["cities"]["KATL"]["weather_observation_status"] == "FRESH"
    assert report["settlement_authority"]["verdict_counts"] == {"BROKEN": 1}
    assert report["summary"]["operational_surface_conflict_count"] == 1
    assert report["status"] == "CORE_HEALTHY_WITH_WARNINGS"
    assert report["decision_status"] == "AUTHORITY_QUARANTINES_PRESENT"
    assert report["summary"]["authority_quarantined_stations"] == ["KATL"]
    assert report["semantics"]["observation_fresh_does_not_imply_settlement_authorized"] is True


def test_primary_failure_is_the_only_global_core_block():
    minute = {
        "overall_status": "degraded",
        "sources": {
            "metar_noaa": {"status": "failed", "consecutive_failures": 2},
            "metar_checkwx": {"status": "fresh", "consecutive_failures": 0},
        },
        "cities": {"KATL": {"status": "fresh", "metar_age_min": 4}},
    }
    report = build_report(minute, {"rows": []}, generated_at="2026-08-18T20:00:00+00:00")
    assert report["status"] == "CORE_UNHEALTHY"
    assert report["core_path_status"] == "CORE_UNHEALTHY"
    assert report["decision_status"] == "DECISION_BLOCKED_CORE_SOURCE"
    assert report["summary"]["degraded_core_sources"] == ["metar_noaa"]


def test_inactive_optional_surface_is_standby_not_healthy_or_degraded():
    minute = {
        "overall_status": "healthy",
        "sources": {
            "metar_noaa": {"status": "fresh"},
            "ltac_published_surface": {
                "status": "standby", "current_mode": "inactive_stale_day",
                "last_error": "forecast_date_mismatch",
            },
        },
        "cities": {},
    }
    report = build_report(minute, {"rows": []}, generated_at="2026-08-18T20:00:00+00:00")
    assert report["sources"]["ltac_published_surface"]["pipeline_status"] == "STANDBY"
    assert report["status"] == "CORE_HEALTHY"


def test_systemd_unit_can_bootstrap_its_dedicated_output_directory():
    unit = (ROOT / "deploy/systemd/weather-source-pipeline-health-v1.service").read_text()
    assert "ExecStartPre=+/usr/bin/install -d" in unit
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs\n" in unit
    assert "PrivateNetwork=true" in unit
    assert "decision" not in unit.lower()
