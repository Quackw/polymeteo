from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import truth_row, write_json

def test_source_drilldown_includes_current_hard_source_response_row(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    flags = "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|taf_conflict|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "ZBAA",
                    "city": "Beijing",
                    "source_name": "metar",
                    "operational_status": "trusted",
                    "source_conflict_class": "no_source_conflict",
                    "reliability_score": 88,
                }
            ],
            "city_trust_matrix": [],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "city": "Beijing",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "primary_observed_source": "metar",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 6,
                    "wu_age_min": 5,
                    "source_flags": flags,
                    "issues": "weak_source_grade_D_live_block|source_conflict|closeout_mode_active|preview_blocked",
                    "actual_bucket": "28",
                    "actual_bucket_scanned": True,
                    "wu_metar_delta_c": 3.0,
                    "source_consistency_score": 0.26,
                    "observation_trust_score": 0.7,
                }
            ]
        },
    )
    write_json(conflict, {"rows": []})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "ZBAA", "source_match_status": "match"}]})
    write_json(
        tg,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "row_state": "observe_blocked",
                    "blockers": [{"blocker": "not_in_entry_window"}],
                }
            ]
        },
    )
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_timing_label": "late_hold",
                }
            ]
        },
    )
    write_json(
        strict,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "paper_timing_label": "late_hold",
                    "blockers": ["not_strict_paper", "late_timing:late_hold", "late_local_time_for_tg_watch"],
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
        generated_at_utc="2026-06-09T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["icao"] == "ZBAA"
    assert row["root_cause"] == "taf_observed_source_divergence"
    assert row["source_gate_recommendation"] == "source_repair_required"
    assert row["source_hard_repair_required"] is True
    assert row["promotion_block_type"] == "hard_source_repair"
    assert row["source_replay_queue"] == "hard_source_repair"
    assert row["source_replay_priority"] == "P1"
    assert payload["summary"]["hard_source_repair_icaos"] == ["ZBAA"]
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P1": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P1"
    assert payload["summary"]["source_repair_priority_queue"][0]["icao"] == "ZBAA"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "hard_source_repair"
    assert payload["summary"]["source_repair_priority_queue"][0]["tg_policy"] == "keep_suppressed_until_full_strict_gate_clean"
    assert payload["summary"]["active_hard_source_repair_icaos"] == []
    assert payload["summary"]["background_hard_source_repair_icaos"] == ["ZBAA"]
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_watch_or_timing_icaos"] == []
    assert row["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert row["hard_source_diagnostic_class"] == "multi_source_truth_conflict"
    assert row["hard_source_operator_reason"].startswith("TAF, nowcast, and observed-source disagreement")
    assert row["hard_source_diagnostic_components"] == [
        "closeout_context",
        "forecast_above_observed_daymax",
        "high_wu_metar_delta",
        "low_source_consistency",
        "nowcast_conflict",
        "stale_nearby_support",
        "taf_conflict",
        "wu_metar_divergence",
    ]
    assert payload["summary"]["by_hard_source_diagnostic_class"] == {"multi_source_truth_conflict": 1}
    hard_detail = payload["summary"]["hard_source_repair_details"][0]
    assert hard_detail["icao"] == "ZBAA"
    assert hard_detail["root_cause"] == "taf_observed_source_divergence"
    assert hard_detail["diagnostic_class"] == "multi_source_truth_conflict"
    assert hard_detail["components"] == row["hard_source_diagnostic_components"]
    assert hard_detail["next_evidence_gate"] == "reconcile_taf_metar_wu_pws_against_active_bucket_truth"
    assert hard_detail["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert hard_detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert hard_detail["observed_source_split_class"] == "observed_sources_split"
    assert row["data_gap_type"] == "taf_plus_observed_source_divergence"
    assert row["resolution_class"] == "multi_source_replay_required"
    assert row["safe_policy_effect"] == "keep_hard_for_tg_until_multi_source_divergence_clears"
    assert row["auto_unblock_allowed"] is False
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["telegram_sent"] == 0


def test_source_drilldown_marks_durable_observed_source_preference_as_operator_review_ready(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 78,
                    "source_flags": flags,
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
                    "issues": "source_conflict|preview_blocked",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})
    write_json(
        journal,
        {
            "samples": [
                {
                    "sample_key": f"kbkf-{idx}",
                    "icao": "KBKF",
                    "local_date": f"2026-06-0{idx}",
                    "recorded_at_utc": f"2026-06-0{idx}T20:00:00+00:00",
                    "observed_source_exact_match_sources": ["wu"] if idx <= 4 else ["metar"],
                    "observed_source_closest_sources": ["wu"] if idx <= 4 else ["metar"],
                    "observed_source_errors_c": {"metar": 1.6, "wu": 0.4},
                }
                for idx in range(1, 6)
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
        generated_at_utc="2026-06-09T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "observed_source_preference_conflict"
    assert row["data_gap_type"] == "observed_source_preference_conflict"
    assert row["source_hard_repair_required"] is True
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["source_replay_queue"] == "hard_source_operator_review"
    assert row["repair_queue"] == "hard_source_operator_review"
    assert row["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["observed_source_split_durable_sample_count"] == 5
    assert row["observed_source_truth_exact_counts"] == {"metar": 1, "wu": 4}
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["telegram_sent"] == 0
    assert payload["summary"]["by_root_cause"] == {"observed_source_preference_conflict": 1}
    assert payload["summary"]["by_source_replay_queue"] == {"hard_source_operator_review": 1}
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P1": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P1"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "hard_source_operator_review"
    assert payload["summary"]["source_repair_priority_queue"][0]["tg_policy"] == "keep_suppressed_until_full_strict_gate_clean"


def test_source_drilldown_separates_intraday_pending_bucket_from_source_repair(tmp_path: Path) -> None:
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
                    "operational_status": "blocked",
                    "source_conflict_class": "grade_only_watch",
                    "reliability_score": 69,
                    "source_flags": "stale_metar|taf_missing",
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
                    "issues": "weak_source_grade_D_intraday_pending|actual_bucket_pending_intraday|preview_blocked",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_missing",
                    "source_conflict_class": "grade_only_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "fastest_obs_age_min": 4,
                    "fastest_obs_source": "wu",
                    "metar_age_min": 74,
                    "preview_blocking_gates": "closeout_review_required",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "grade_only_watch", "source_flags": "stale_metar|taf_missing"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "review_only"}]})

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
    assert row["root_cause"] == "intraday_pending_bucket"
    assert row["data_gap_type"] == "actual_bucket_pending_intraday"
    assert row["operational_status"] == "conditional"
    assert row["telegram_candidate_risk"] == "medium"
    assert row["promotion_safety_state"] == "waiting_for_first_usable_intraday_bucket"
    assert row["candidate_safety_rule"] == "suppress Telegram until first usable bucket, fresh timing, and real price"
    assert "first usable intraday actual bucket is visible" in row["unblock_conditions"]


def test_source_drilldown_writes_nowcast_unblock_conditions(tmp_path: Path) -> None:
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
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|stale_metar|wu_metar_soft_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
                    "metar_age_min": 34,
                    "wu_age_min": 4,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "KBKF", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory", "fastest_obs_source": "wu", "fastest_obs_age_min": 4}]})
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
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["source_hard_repair_required"] is False
    assert row["promotion_block_type"] == "advisory_source_replay_before_promotion"
    assert row["source_replay_queue"] == "observed_support_refresh"
    assert row["source_replay_priority"] == "P2"
    assert row["repair_queue"] == "observed_support_refresh"
    assert row["replay_priority"] == "P2"
    assert row["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
    assert payload["summary"]["observed_support_refresh_icaos"] == ["KBKF"]
    assert payload["summary"]["hard_source_repair_icaos"] == []
    assert payload["summary"]["active_hard_source_repair_icaos"] == []
    assert payload["summary"]["background_hard_source_repair_icaos"] == []
    assert payload["summary"]["source_watch_or_timing_icaos"] == ["KBKF"]
    assert payload["summary"]["source_watch_or_timing_by_flow_block"] == {"source_context_replay": 1}
    assert any(
        item["icao"] == "KBKF"
        and item["root_cause"] == "nowcast_conflict"
        and item["repair_queue"] == "observed_support_refresh"
        and item["replay_priority"] == "P2"
        and item["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
        and item["data_gap_type"] == "nowcast_vs_observed_conflict"
        for item in payload["summary"]["immediate_next_actions"]
    )
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P2": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P2"
    assert payload["summary"]["source_repair_priority_queue"][0]["icao"] == "KBKF"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "observed_support_refresh"
    assert payload["summary"]["source_repair_priority_queue"][0]["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
    assert row["data_gap_type"] == "nowcast_vs_observed_conflict"
    assert row["promotion_safety_state"] == "blocked_until_nowcast_matches_observed_heating"
    assert row["fastest_source"] == "wu"
    assert row["metar_age_min"] == 34
    assert row["wu_age_min"] == 4
    assert row["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert "stale_observed_support" in row["nowcast_repair_tags"]
    assert row["next_nowcast_repair_step"] == "refresh observed support and re-score nowcast against temperature trace"
    assert row["resolution_class"] == "observed_support_refresh_required"
    assert row["next_evidence_gate"] == "refresh_observed_trace_then_rescore_nowcast"
    assert row["auto_unblock_allowed"] is False
    assert "nowcast agrees with observed heating path or is downgraded as noisy" in row["unblock_conditions"]


def test_source_drilldown_keeps_trial_only_rows_out_of_active_lane_source_blockers(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    flags = "consensus_sparse_support|nearby_all_stale|nowcast_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "WMKK",
                    "city": "Kuala Lumpur",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 64,
                    "source_flags": flags,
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
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "primary_observed_source": "metar",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 27,
                    "metar_age_min": 27,
                    "source_flags": flags,
                    "issues": "medium_source_grade_C|obs_signal_stale_over_25m|preview_blocked|source_conflict",
                    "actual_bucket": "34",
                    "actual_bucket_scanned": True,
                    "wu_metar_delta_c": 0.0,
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.59,
                    "day_max_c": 34.0,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "WMKK", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "WMKK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "WMKK", "row_state": "observe_blocked"}]})
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "WMKK",
                    "paper_permission": "paper_trial_weather_supported",
                    "paper_outcome": "paper_pending_truth",
                    "paper_timing_label": "watch_only",
                }
            ]
        },
    )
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
        generated_at_utc="2026-06-13T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["current_lane_exposure_state"] in {
        "paper_blocked_by_signal_or_timing",
        "strict_blocked_by_timing",
    }
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["background_hard_source_repair_icaos"] == ["WMKK"]
