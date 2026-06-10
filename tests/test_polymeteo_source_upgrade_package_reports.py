from scripts.polymeteo_source_upgrade_package_reports import (
    build_city_reliability_rows,
    build_confidence_calibration_report,
    build_daily_report,
    build_upgrade_matrix_v2,
    flatten_backtest_suite,
)


def test_build_city_reliability_rows_merges_action_and_reliability_fields() -> None:
    rows = build_city_reliability_rows(
        [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "severity": "P0",
                "weak_source": "metar",
                "secondary_weak_source": "taf",
                "evidence_status": "needs_more_rows",
                "verification_rows": 3,
                "stale_metar_rate": 0.4,
                "quality_note": "thin sample",
            }
        ],
        {
            "RJTT": {
                "sample_size": 9,
                "usable_verified_sample_size": 7,
                "reliability_score": 0.72,
                "reliability_bucket": "watch",
                "weak_sample_flag": False,
                "stale_metar_rate": 0.2,
            }
        },
    )

    assert rows == [
        {
            "icao": "RJTT",
            "city": "Tokyo",
            "priority": "P0",
            "weak_source": "metar",
            "secondary_weak_source": "taf",
            "evidence_status": "needs_more_rows",
            "verification_rows": 9,
            "usable_verified_sample_size": 7,
            "reliability_score": 0.72,
            "reliability_bucket": "watch",
            "weak_sample_flag": False,
            "reliability_caution": None,
            "approx_rate_band_95": None,
            "stale_metar_rate": 0.2,
            "taf_support_rate": None,
            "wu_support_rate": None,
            "pws_support_rate": None,
            "nowcast_false_alarm_rate": None,
            "false_upside_after_closeout_rate": None,
            "quality_note": "thin sample",
        }
    ]


def test_flatten_backtest_suite_preserves_summary_and_calibration_row() -> None:
    rows = flatten_backtest_suite(
        {
            "summary": {"row_count": 12},
            "city_day_backtest": [{"scope": "city", "segment_value": "RJTT"}],
            "source_backtest": [{"scope": "source", "segment_value": "wu"}],
            "regime_backtest": [{"scope": "regime", "segment_value": "coastal"}],
            "confidence_calibration_comparison": {
                "row_count": 5,
                "avg_confidence_shift": -0.1,
                "overconfidence_rate_before": 0.4,
                "overconfidence_rate_after": 0.2,
            },
        }
    )

    assert rows[0] == {"scope": "overall", "segment": "all", "segment_value": "all", "row_count": 12}
    assert rows[-1]["scope"] == "confidence_calibration"
    assert rows[-1]["overconfidence_rate_after"] == 0.2


def test_build_upgrade_matrix_v2_uses_known_candidate_policy_and_fallback() -> None:
    rows = build_upgrade_matrix_v2(
        [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "failure_type": "stale_metar",
                "fix_first": "airport_obs",
                "severity": "P0",
                "decision_layer": "source",
            },
            {
                "icao": "XXXX",
                "city": "Unknown",
                "failure_type": "thin_sample",
                "fix_first": "collect_rows",
                "severity": "P2",
                "decision_layer": "sample",
            },
        ]
    )

    assert rows[0]["additional_source_needed"] == "higher-frequency airport obs"
    assert rows[0]["priority"] == "P0"
    assert rows[1]["additional_source_needed"] == "none yet"
    assert rows[1]["priority"] == "P2"


def test_confidence_and_daily_reports_keep_expected_sections() -> None:
    confidence_report = build_confidence_calibration_report(
        {
            "overall": {
                "row_count": 3,
                "excluded_row_count": 1,
                "avg_confidence_shift": -0.12,
                "overconfidence_rate_before": 0.5,
                "overconfidence_rate_after": 0.25,
            }
        }
    )
    assert "# Confidence calibration report" in confidence_report
    assert "Calibration-evaluable rows: **3**" in confidence_report
    assert "50.0% -> 25.0%" in confidence_report

    daily_report = build_daily_report(
        backfill_info={"appended": 2},
        diagnostics_result={},
        action_result={"action_rows": [{"icao": "RJTT", "severity": "P0"}]},
        verification_rows=[{"row_id": "1"}, {"row_id": "2"}],
        suite={"confidence_calibration_comparison": {"overconfidence_rate_before": 0.5, "overconfidence_rate_after": 0.25}},
        city_reliability_rows=[
            {
                "icao": "RJTT",
                "weak_source": "metar",
                "reliability_score": 0.8,
                "reliability_bucket": "good",
                "taf_support_rate": 0.7,
                "wu_support_rate": 0.6,
                "false_upside_after_closeout_rate": 0.1,
            }
        ],
        upgrade_rows=[
            {
                "icao": "RJTT",
                "current_weakness": "stale_metar",
                "source_fix_needed": "airport_obs",
                "additional_source_needed": "higher-frequency airport obs",
                "verification_test": "closeout",
                "priority": "P0",
            }
        ],
    )

    assert "# Source quality daily report" in daily_report
    assert "Verification rows currently stored: **2**" in daily_report
    assert "Highest-priority cities remain: **RJTT**" in daily_report
