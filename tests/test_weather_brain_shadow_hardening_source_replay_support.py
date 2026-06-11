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

def test_source_drilldown_marks_coherent_observed_sources_missing_truth_not_source_split(tmp_path: Path) -> None:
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
                    "icao": "SAEZ",
                    "city": "Buenos Aires",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 88,
                    "source_flags": "nowcast_conflict|taf_conflict",
                }
            ],
            "city_trust_matrix": [{"icao": "SAEZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "SAEZ",
                    "source_flags": "nowcast_conflict|taf_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "metar_observation_key": "12:00Z|8.0",
                    "wu_observation_key": "1781009858|8.0",
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.82,
                    "wu_metar_delta_c": 0.0,
                    "day_max_c": 11.0,
                    "actual_bucket": "11",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "SAEZ", "conflict_class": "advisory_nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 17, "usable_hit_rate": 0.58}]})
    write_json(settle, {"rows": [{"icao": "SAEZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "SAEZ", "row_state": "review_only"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T13:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is False
    assert row["observed_source_split_class"] == "observed_sources_coherent"
    assert row["observed_source_errors_c"] == {"metar": 3.0, "wu": 3.0}
    assert row["observed_source_signed_errors_c"] == {"metar": -3.0, "wu": -3.0}
    assert row["observed_source_split_decision"] == "observed_sources_coherent_but_miss_truth"
    assert "replay nowcast/daymax path" in row["observed_source_split_operator_decision"]


def test_source_drilldown_explains_primary_metar_cold_vs_backup_daymax_split(tmp_path: Path) -> None:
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
                    "icao": "EGLC",
                    "city": "London",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 34,
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence|wu_metar_divergence",
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence|wu_metar_divergence",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 29,
                    "wu_age_min": 3,
                    "pws_age_min": 9,
                    "metar_observation_key": "10:50Z|12.0",
                    "wu_observation_key": "1781003717|14.0",
                    "pws_observation_key": "2026-06-09T11:10:00Z|16.0",
                    "wu_metar_delta_c": 2.0,
                    "pws_metar_delta_c": 4.0,
                    "source_consistency_score": 0.22,
                    "observation_trust_score": 0.19,
                    "day_max_c": 16.0,
                    "actual_bucket": 16,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EGLC", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EGLC", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EGLC", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T11:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is True
    assert row["hard_source_diagnostic_class"] == "observed_source_split_conflict"
    assert row["resolution_class"] == "observed_source_split_replay_required"
    assert row["source_replay_queue"] == "hard_source_repair"
    assert row["source_replay_priority"] == "P1"
    assert row["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    assert "chooses or deweights the noisy source" in row["minimum_evidence_target"]
    assert row["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"
    assert row["observed_source_split_summary"] == "metar=12.0, wu=14.0, pws=16.0, day_max=16.0, actual_bucket=16.0"
    assert row["metar_observed_temp_c"] == 12.0
    assert row["wu_observed_temp_c"] == 14.0
    assert row["pws_observed_temp_c"] == 16.0
    assert "primary_metar_cold_vs_backups" in row["observed_source_split_tags"]
    assert "pws_matches_daymax" in row["observed_source_split_tags"]
    assert "deweight METAR" in row["suggested_source_repair_step"]
    assert payload["summary"]["by_observed_source_split_class"] == {
        "primary_metar_cold_backup_supports_daymax": 1
    }
    assert payload["summary"]["hard_source_repair_details"][0]["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"
    assert payload["summary"]["observed_source_split_repair_icaos"] == ["EGLC"]
    assert payload["summary"]["observed_source_split_repair_details"][0]["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    assert payload["summary"]["observed_source_split_replay_icaos"] == []
    assert payload["summary"]["immediate_next_actions"][0]["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"


def test_source_drilldown_normalizes_fahrenheit_actual_bucket_for_source_split(tmp_path: Path) -> None:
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
                    "source_conflict_class": "advisory_taf_mapping_conflict",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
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
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
                    "issues": "medium_source_grade_C_advisory|taf_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 27,
                    "metar_observation_key": "12:00Z|15.2",
                    "wu_observation_key": "1781003717|15.0",
                    "wu_metar_delta_c": -0.2,
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.59,
                    "day_max_c": 17.0,
                    "actual_bucket": 63,
                    "actual_bucket_scanned": True,
                    "unit": "F",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_taf_mapping_conflict"}]})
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
        generated_at_utc="2026-06-09T11:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["actual_bucket_unit"] == "F"
    assert row["actual_bucket_c"] == 17.22
    assert row["observed_source_split_class"] == "observed_sources_coherent"
    assert row["observed_source_split_summary"] == (
        "metar=15.2, wu=15.0, day_max=17.0, actual_bucket_market_F=63.0, actual_bucket_c=17.2"
    )
    assert "actual_bucket_unit_normalized" in row["observed_source_split_tags"]


def test_source_drilldown_marks_directionally_coherent_but_low_trust_support(tmp_path: Path) -> None:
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
                    "source_name": "wu",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 72,
                    "source_flags": "consensus_sparse_support|nowcast_conflict|stale_metar",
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
                    "source_flags": "consensus_sparse_support|nowcast_conflict|stale_metar",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 2,
                    "metar_age_min": 63,
                    "metar_observation_key": "10:58Z|15.2",
                    "wu_observation_key": "1781006377|14.0",
                    "wu_metar_delta_c": -1.2,
                    "source_consistency_score": 0.77,
                    "observation_trust_score": 0.3,
                    "day_max_c": 17.0,
                    "actual_bucket": 63,
                    "actual_bucket_scanned": True,
                    "unit": "F",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "wu", "scored_rows": 207, "usable_hit_rate": 0.6522}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T12:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["observed_source_split_class"] == "observed_sources_coherent_low_trust"
    assert "low_observation_trust" in row["observed_source_split_tags"]
    assert row["suggested_source_repair_step"] == (
        "observed sources are directionally coherent, but trust/support is too weak; "
        "refresh observed trace before nowcast promotion"
    )
    assert payload["summary"]["by_observed_source_split_class"] == {
        "observed_sources_coherent_low_trust": 1
    }


def test_source_drilldown_marks_wu_leads_stale_metar_as_observed_support_repair(tmp_path: Path) -> None:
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
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict",
                    "freshest_source": "wu",
                    "freshest_age_min": 10,
                    "metar_age_min": 21,
                    "wu_age_min": 10,
                }
            ],
            "city_trust_matrix": [{"icao": "EPWA", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "EPWA", "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict", "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked", "thermal_issues": "forecast_conflict", "fastest_obs_source": "wu", "metar_age_min": 21, "wu_age_min": 10}]})
    write_json(conflict, {"rows": [{"icao": "EPWA", "conflict_class": "advisory_nowcast_conflict", "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EPWA", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EPWA", "row_state": "blocked_pre_flip"}]})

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
    assert row["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert row["nowcast_repair_tags"] == ["forecast_conflict", "wu_leads_stale_metar"]
    assert row["next_nowcast_repair_step"] == "refresh observed support and re-score nowcast against temperature trace"


def test_source_drilldown_attaches_replay_evidence_to_direct_nowcast_queue(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    replay = tmp_path / "intraday_replay.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 78,
                    "source_flags": "consensus_mixed|nowcast_conflict",
                    "freshest_source": "metar",
                    "freshest_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_flags": "consensus_mixed|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 5,
                    "wu_age_min": 10,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EGLC", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EGLC", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EGLC", "row_state": "observe_blocked"}]})
    write_json(
        replay,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "local_date": "2026-06-08",
                    "replay_status": "truth_usable_hit",
                    "truth_audit_verdict": "exact_hit",
                    "truth_bucket": 17,
                    "bucket_error": 0,
                    "primary_path": [17],
                    "heating_path": ["accelerating"],
                },
                {
                    "icao": "EGLC",
                    "local_date": "2026-06-09",
                    "replay_status": "bucket_hold_waiting_near_peak_replay",
                    "truth_audit_verdict": "pending_truth",
                    "truth_bucket": None,
                    "bucket_error": None,
                    "primary_path": [17, 18],
                    "heating_path": ["preheat", "accelerating"],
                    "latest_primary_bucket": 18,
                    "latest_timing_class": "bucket_hold_waiting_near_peak",
                },
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        intraday_replay_json=replay,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_replay_queue"] == "direct_nowcast_replay"
    assert row["replay_evidence_state"] == "current_truth_pending"
    assert row["replay_closed_rows"] == 1
    assert row["replay_exact_rows"] == 1
    assert row["replay_current_primary_path"] == [17, 18]
    assert payload["summary"]["by_replay_evidence_state"] == {"current_truth_pending": 1}

