from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import write_json


def test_source_drilldown_nowcast_conflict_uses_durable_source_preference_review(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|stale_metar|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "wu",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 96,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 1,
                    "metar_age_min": 23,
                    "wu_age_min": 1,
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
                    "source_flags": flags,
                    "issues": "nowcast_conflict_advisory|weak_source_grade_D_obs_support_advisory|preview_blocked",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 1,
                    "metar_age_min": 23,
                    "wu_age_min": 1,
                    "metar_observed_temp_c": 19.7,
                    "wu_observed_temp_c": 22.0,
                    "wu_metar_delta_c": 2.3,
                    "source_consistency_score": 0.7,
                    "observation_trust_score": 0.17,
                    "day_max_c": 22.0,
                    "actual_bucket": "70",
                    "actual_bucket_unit": "F",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_nowcast_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "wu", "scored_rows": 207, "usable_hit_rate": 0.65}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "blocked_pre_flip"}]})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "KBKF",
                    "recorded_at_utc": f"2026-06-09T1{idx}:00:00+00:00",
                    "observed_source_exact_match_sources": ["wu"],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_errors_c": {"metar": 2.0, "wu": 0.1},
                    "sample_key": f"sample-{idx}",
                }
                for idx in range(3)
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
        source_split_journal_json=journal,
        generated_at_utc="2026-06-09T16:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["source_replay_queue"] == "source_preference_review"
    assert row["replay_priority"] == "watch"
    assert row["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["auto_unblock_allowed"] is False
    assert row["telegram_sent"] == 0
    assert row["trading_logic_changed"] is False
    assert payload["summary"]["by_source_replay_queue"] == {"source_preference_review": 1}


def test_source_drilldown_splits_pws_metar_local_hotspot_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    flags = "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 78,
                    "source_flags": flags,
                    "freshest_source": "pws",
                    "freshest_age_min": 0,
                    "metar_age_min": 5,
                    "pws_age_min": 0,
                }
            ],
            "city_trust_matrix": [{"icao": "LLBG", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_flags": flags,
                    "issues": "medium_source_grade_C|source_conflict",
                    "pws_metar_delta_c": -5.0,
                    "source_consistency_score": 0.45,
                    "observation_trust_score": 0.58,
                    "pws_support_rate": 0.0,
                    "pws_metar_divergence_rate": 1.0,
                    "nearby_support_rate": 0.0,
                    "source_reliability_score": 0.014,
                    "source_reliability_sample_size": 1,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LLBG", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LLBG", "row_state": "observe_blocked"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert row["data_gap_type"] == "pws_metar_local_hotspot_divergence"
    assert row["promotion_safety_state"] == "blocked_until_local_hotspot_source_split_resolved"
    assert "PWS and METAR agree on the active bucket or the local hotspot source is explicitly deweighted" in row["unblock_conditions"]
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["pws_metar_delta_c"] == -5.0
    assert row["source_consistency_score"] == 0.45
    assert row["observation_trust_score"] == 0.58
    assert row["pws_support_rate"] == 0.0
    assert row["pws_metar_divergence_rate"] == 1.0
    assert row["source_reliability_score"] == 0.014
    assert row["source_reliability_sample_size"] == 1
    assert row["resolution_class"] == "source_split_validation_required"
    assert row["next_evidence_gate"] == "collect_pws_metar_support_sample_or_deweight_local_hotspot_source"
    assert row["auto_unblock_allowed"] is False
    assert row["safe_policy_effect"] == "keep_hard_until_source_split_is_validated"
    assert row["minimum_evidence_target"] == "at least 10 source-split samples or explicit PWS deweight rule with replay"
    assert row["trading_logic_changed"] is False
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_repair_waiting_for_timing_or_evidence_icaos"] == ["LLBG"]
    assert payload["summary"]["hard_source_repair_by_alert_scope"] == {
        "quality_repair_no_current_signal_exposure": 1
    }
    waiting_detail = payload["summary"]["source_repair_waiting_for_timing_or_evidence_details"][0]
    assert waiting_detail["icao"] == "LLBG"
    assert waiting_detail["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert waiting_detail["current_lane_exposure_state"] == "no_current_lane_exposure"
    assert waiting_detail["next_evidence_gate"] == "collect_pws_metar_support_sample_or_deweight_local_hotspot_source"
    assert waiting_detail["safe_policy_effect"] == "keep_hard_until_source_split_is_validated"
    assert waiting_detail["observed_source_split_class"] == "observed_sources_split"


def test_source_drilldown_refines_taf_plus_pws_conflict_into_local_hotspot_when_metar_is_durable(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence|taf_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 68,
                    "source_flags": flags,
                    "freshest_source": "pws",
                    "freshest_age_min": 1,
                    "metar_age_min": 12,
                    "pws_age_min": 1,
                }
            ],
            "city_trust_matrix": [{"icao": "LLBG", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_flags": flags,
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "actual_bucket": "25",
                    "actual_bucket_scanned": True,
                    "day_max_c": 25.0,
                    "metar_observation_key": "05:50Z|25.0",
                    "pws_observation_key": "2026-06-16T05:55:39Z|22.0",
                    "pws_metar_delta_c": -3.0,
                    "source_consistency_score": 0.35,
                    "observation_trust_score": 0.58,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LLBG", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LLBG", "row_state": "observe_blocked"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-10T09:00:00+00:00",
                    "local_date": "2026-06-10",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 3.0},
                },
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-11T09:00:00+00:00",
                    "local_date": "2026-06-11",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 2.0},
                },
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-12T09:00:00+00:00",
                    "local_date": "2026-06-12",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 4.0},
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
        paper_sim_json=paper,
        strict_signal_json=strict,
        source_split_journal_json=journal,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert row["recommended_action"] == "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["next_evidence_gate"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["hard_source_diagnostic_class"] == "pws_metar_local_hotspot_conflict"
    assert row["observed_source_durable_preferred_source"] == "metar"
    assert row["observed_source_durable_deweight_candidates"] == ["pws"]


def test_source_drilldown_downgrades_taf_observed_divergence_when_wu_is_durable(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|taf_conflict|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 77,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 9,
                    "metar_age_min": 19,
                    "wu_age_min": 9,
                }
            ],
            "city_trust_matrix": [{"icao": "LEMD", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LEMD",
                    "source_flags": flags,
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "actual_bucket": "23",
                    "actual_bucket_scanned": True,
                    "day_max_c": 23.0,
                    "metar_observed_temp_c": 19.0,
                    "wu_observed_temp_c": 21.0,
                    "wu_metar_delta_c": 2.0,
                    "source_consistency_score": 0.6,
                    "observation_trust_score": 0.7,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LEMD", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 4233, "usable_hit_rate": 0.5535}]})
    write_json(settle, {"rows": [{"icao": "LEMD", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LEMD", "row_state": "blocked_pre_flip"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-10T09:00:00+00:00",
                    "local_date": "2026-06-10",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 4.0, "wu": 2.0},
                },
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-11T09:00:00+00:00",
                    "local_date": "2026-06-11",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 5.0, "wu": 3.0},
                },
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-12T09:00:00+00:00",
                    "local_date": "2026-06-12",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 6.0, "wu": 4.0},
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
        paper_sim_json=paper,
        strict_signal_json=strict,
        source_split_journal_json=journal,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_observed_source_divergence"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["next_evidence_gate"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["observed_source_durable_deweight_candidates"] == ["metar"]


def test_source_drilldown_uses_city_timing_to_suppress_active_lane_source_blocker(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    timing = tmp_path / "timing.json"
    flags = "nowcast_conflict|source_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LTFM",
                    "city": "Istanbul",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 68,
                    "source_flags": flags,
                }
            ],
            "city_trust_matrix": [{"icao": "LTFM", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "source_flags": flags,
                    "issues": "source_conflict|preview_blocked",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "metar_observed_temp_c": 22.0,
                    "day_max_c": 23.0,
                    "actual_bucket": "23",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LTFM", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LTFM", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LTFM", "row_state": "observe_blocked"}]})
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "paper_permission": "paper_sim_weather_supported_soft",
                    "paper_timing_label": "late_hold",
                }
            ]
        },
    )
    write_json(strict, {"rows": [{"icao": "LTFM", "blockers": ["late_local_time_for_tg_watch"]}]})
    write_json(
        timing,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "timing_status": "post_close_block",
                    "recommended_action": "block_late_local_time",
                }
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
        paper_sim_json=paper,
        strict_signal_json=strict,
        city_timing_json=timing,
        generated_at_utc="2026-06-09T16:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is True
    assert row["city_timing_status"] == "post_close_block"
    assert row["city_timing_recommended_action"] == "block_late_local_time"
    assert row["city_timing_blocks_active_exposure"] is True
    assert row["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_repair_waiting_for_timing_or_evidence_icaos"] == ["LTFM"]
    waiting_detail = payload["summary"]["source_repair_waiting_for_timing_or_evidence_details"][0]
    assert waiting_detail["city_timing_status"] == "post_close_block"
    assert waiting_detail["city_timing_blocks_active_exposure"] is True
