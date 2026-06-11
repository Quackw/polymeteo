from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import truth_row, write_json

def test_source_drilldown_marks_shadow_only_nowcast_repair_class(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EFHK",
                    "city": "Helsinki",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 99,
                    "source_flags": "nowcast_conflict",
                    "freshest_source": "metar",
                    "freshest_age_min": 4,
                    "metar_age_min": 4,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "EFHK", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EFHK",
                    "source_flags": "nowcast_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_reason": "preview gate blocked: nightly policy keeps this city in shadow-only mode",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 4,
                    "metar_age_min": 4,
                    "wu_age_min": 5,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EFHK", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EFHK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EFHK", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "shadow_only_policy"
    assert row["next_preview_policy_step"] == "keep shadow-only until current policy/evidence allows strict-review promotion"
    assert row["nowcast_repair_class"] == "shadow_policy_nowcast_review"
    assert row["nowcast_repair_tags"] == ["forecast_conflict", "shadow_only_policy"]
    assert row["next_nowcast_repair_step"] == "keep shadow-only until nowcast/observed disagreement is replayed through current policy"


def test_source_drilldown_marks_missing_policy_nowcast_repair_class(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    positioning = tmp_path / "current_positioning_matrix.csv"
    city_status = tmp_path / "city_status_matrix.csv"
    readiness = tmp_path / "confidence_activation_readiness.csv"
    promotion = tmp_path / "city_promotion_review.csv"
    maturity = tmp_path / "city_maturity_report.csv"
    readiness.write_text(
        "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
        "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
        encoding="utf-8",
    )
    positioning.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    city_status.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    promotion.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "WMKK",
                    "city": "Kuala Lumpur",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|nearby_all_stale|stale_metar",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
                    "metar_age_min": 37,
                    "wu_age_min": 3,
                }
            ],
            "city_trust_matrix": [{"icao": "WMKK", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "WMKK",
                    "source_flags": "nowcast_conflict|nearby_all_stale|stale_metar",
                    "issues": "weak_source_grade_D_obs_support_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_reason": "preview gate blocked: nightly policy rows are missing for this city",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 37,
                    "wu_age_min": 3,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "WMKK", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "WMKK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "WMKK", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        positioning_csv=positioning,
        city_status_csv=city_status,
        readiness_csv=readiness,
        promotion_review_csv=promotion,
        maturity_report_csv=maturity,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "policy_coverage_missing"
    assert row["next_preview_policy_step"] == "restore policy/maturity coverage before judging this as source-ready"
    assert row["policy_artifact_state"] == "policy_artifact_gap"
    assert row["policy_artifact_gaps"] == [
        "current_positioning_matrix",
        "city_status_matrix",
        "city_promotion_or_maturity",
    ]
    assert row["nowcast_repair_class"] == "repair_policy_rows_before_nowcast_promotion"
    assert row["nowcast_repair_tags"] == [
        "forecast_conflict",
        "missing_nightly_policy_rows",
        "stale_observed_support",
        "weak_observed_support",
        "wu_leads_stale_metar",
    ]
    assert row["next_nowcast_repair_step"] == "restore nightly policy rows, then compare nowcast against fresh observed heating path"


def test_source_drilldown_marks_base_config_error_before_nowcast_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    positioning = tmp_path / "current_positioning_matrix.csv"
    city_status = tmp_path / "city_status_matrix.csv"
    readiness = tmp_path / "confidence_activation_readiness.csv"
    promotion = tmp_path / "city_promotion_review.csv"
    maturity = tmp_path / "city_maturity_report.csv"
    readiness.write_text(
        "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
        "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
        encoding="utf-8",
    )
    positioning.write_text("icao,city\nKBKF,Denver\n", encoding="utf-8")
    city_status.write_text("icao,city\nKBKF,Denver\n", encoding="utf-8")
    promotion.write_text("icao,city\n", encoding="utf-8")
    maturity.write_text(
        "icao,city,maturity_stage,trade_readiness,base_status,blocking_reason\n"
        "KBKF,Denver,blocked_or_unknown,blocked,BASE_CONFIG_ERROR,missing_hourly_archive|missing_daily_archive\n",
        encoding="utf-8",
    )
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 80,
                    "source_flags": "nowcast_conflict|stale_metar",
                    "freshest_source": "wu",
                    "freshest_age_min": 5,
                    "metar_age_min": 41,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": "weak_source_grade_D_obs_support_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_gates": "base_config_error",
                    "preview_blocking_reason": "preview gate blocked: city base/config/data contract is not ready: missing_hourly_archive|missing_daily_archive",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 41,
                    "wu_age_min": 5,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        positioning_csv=positioning,
        city_status_csv=city_status,
        readiness_csv=readiness,
        promotion_review_csv=promotion,
        maturity_report_csv=maturity,
        generated_at_utc="2026-06-09T05:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "base_config_error"
    assert row["next_preview_policy_step"] == "repair hourly/daily archive and forecast-error-memory contract before source or strict-review promotion"
    assert row["nowcast_repair_class"] == "repair_base_config_before_nowcast_promotion"
    assert "base_config_error" in row["nowcast_repair_tags"]
    assert row["next_nowcast_repair_step"] == "repair city base/config/data contract before judging nowcast against observed trace"


def test_source_drilldown_separates_late_context_from_true_nowcast_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|stale_metar|wu_metar_soft_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "thermal_issues": "missing_temperature_trace|after_peak_or_closeout",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 4,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "late_context_conflict_watch", "source_flags": "nowcast_conflict", "issues": "late_context_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "late_context_conflict"
    assert row["data_gap_type"] == "late_context_or_stale_observed_support"
    assert row["promotion_safety_state"] == "blocked_until_fresh_entry_window_context"
    assert row["thermal_issues"] == ["missing_temperature_trace", "after_peak_or_closeout"]
    assert "city is inside local entry window rather than post-peak/closeout context" in row["unblock_conditions"]


def test_source_drilldown_late_context_class_wins_over_stale_nowcast_advisory(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                    "freshest_source": "wu",
                    "freshest_age_min": 9,
                    "metar_age_min": 30,
                    "wu_age_min": 9,
                }
            ],
            "city_trust_matrix": [{"icao": "EPWA", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EPWA",
                    "source_conflict_class": "late_context_conflict_watch",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|late_context_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 2,
                    "metar_age_min": 24,
                    "wu_age_min": 2,
                }
            ]
        },
    )
    write_json(
        conflict,
        {
            "rows": [
                {
                    "icao": "EPWA",
                    "conflict_class": "late_context_conflict_watch",
                    "source_flags": "nowcast_conflict",
                    "issues": "nowcast_conflict_advisory",
                }
            ]
        },
    )
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EPWA", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EPWA", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "late_context_conflict"
    assert row["repair_queue"] == "timing_wait"
    assert row["replay_priority"] == "watch"
    assert row["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert row["data_gap_type"] == "late_context_or_stale_observed_support"

