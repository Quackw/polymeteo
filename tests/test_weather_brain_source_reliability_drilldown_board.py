from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_source_reliability_drilldown_board as board


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_observed_source_split_detail_normalizes_f_bucket_and_prefers_exact_source() -> None:
    detail = board.observed_source_split_detail(
        {
            "metar_observed_temp_c": 20.0,
            "wu_observed_temp_c": 21.0,
            "pws_observed_temp_c": 22.2,
            "day_max_c": 22.3,
            "actual_bucket": 72,
            "actual_bucket_unit": "F",
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
            "pws_metar_delta_c": 2.2,
        }
    )

    assert detail["actual_bucket_unit"] == "F"
    assert detail["actual_bucket_c"] == 22.22
    assert detail["observed_source_exact_match_sources"] == ["pws"]
    assert detail["observed_source_preferred_source"] == "pws"
    assert "metar" in detail["observed_source_deweight_candidates"]
    assert "actual_bucket_unit_normalized" in detail["observed_source_split_tags"]
    assert "pws_matches_actual_bucket" in detail["observed_source_split_tags"]
    assert detail["observed_source_split_decision"] == "single_observed_source_matches_truth"
    assert "low_source_consistency" in detail["observed_source_split_tags"]
    assert detail["observed_source_split_sample_state"] == "current_snapshot_only"


def test_root_cause_records_taf_bypass_only_when_registry_allows_it() -> None:
    root, action = board.root_cause(
        source_row={"issues": "taf_missing"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 3},
        settlement_status="ok",
        settlement_issues=[],
        source_registry_row={"taf_context_policy": "support_only_optional"},
    )

    assert root == "taf_context_bypass_recorded"
    assert "support-only TAF bypass" in action

    hard_root, hard_action = board.root_cause(
        source_row={"issues": "taf_missing"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 3},
        settlement_status="ok",
        settlement_issues=[],
        source_registry_row={},
    )

    assert hard_root == "taf_missing"
    assert "restore or confirm missing TAF" in hard_action


def test_root_cause_routes_observed_divergence_before_generic_low_reliability() -> None:
    root, action = board.root_cause(
        source_row={"source_flags": "wu_metar_divergence"},
        response_row={},
        conflict_row={},
        source_truth_row={"scored_rows": 5},
        settlement_status="ok",
        settlement_issues=[],
    )

    assert root == "observed_source_preference_conflict"
    assert "durable observed-source preference" in action


def test_resolution_detail_keeps_nowcast_source_split_hard_and_non_auto() -> None:
    detail = board.resolution_detail(
        root_cause_name="nowcast_conflict",
        detail={
            "observed_source_split_class": "primary_metar_cold_backup_supports_daymax",
            "observed_source_split_tags": ["primary_metar_cold_vs_backups"],
            "source_reliability_sample_size": 12,
        },
    )

    assert detail["resolution_class"] == "observed_source_split_replay_required"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_hard_or_suppressed_until_observed_source_split_is_resolved"
    assert "METAR/WU/PWS split replay" in detail["minimum_evidence_target"]


def test_resolution_detail_routes_taf_conflict_into_observed_source_split_replay() -> None:
    detail = board.resolution_detail(
        root_cause_name="taf_conflict",
        detail={
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_split_tags": ["low_observation_trust", "wu_matches_daymax"],
            "source_reliability_sample_size": 11,
        },
    )

    assert detail["resolution_class"] == "observed_source_split_replay_required"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_hard_or_suppressed_until_observed_source_split_is_resolved"
    assert "noisy source" in detail["minimum_evidence_target"]


def test_resolution_detail_routes_taf_conflict_into_source_preference_review_when_durable() -> None:
    detail = board.resolution_detail(
        root_cause_name="taf_conflict",
        detail={
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_split_tags": ["low_observation_trust", "wu_matches_daymax"],
            "observed_source_split_decision": "multiple_observed_sources_match_truth",
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
            "observed_source_split_durable_rows_to_resolution": 0,
        },
    )

    assert detail["resolution_class"] == "source_preference_review_ready"
    assert detail["auto_unblock_allowed"] is False
    assert detail["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert "wu has durable observed-source support" in detail["minimum_evidence_target"]


def test_source_detail_for_nowcast_conflict_preserves_suppression_conditions() -> None:
    detail = board.source_detail(
        source_row={"source_flags": "nowcast_conflict", "freshest_source": "metar"},
        response_row={
            "source_flags": "pws_metar_divergence",
            "metar_observed_temp_c": 20.0,
            "wu_observed_temp_c": 21.0,
            "pws_observed_temp_c": 22.2,
            "actual_bucket": 72,
            "unit": "F",
            "pws_metar_delta_c": 2.2,
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
        },
        conflict_row={},
        root_cause_name="nowcast_conflict",
        tg_row={"row_state": "suppressed"},
        source_registry_row={"source_role": "primary", "taf_context_policy": "required"},
    )

    assert detail["data_gap_type"] == "nowcast_vs_observed_conflict"
    assert detail["promotion_safety_state"] == "blocked_until_nowcast_matches_observed_heating"
    assert "candidate has real market price, not defaulted price" in detail["unblock_conditions"]
    assert detail["tg_row_state"] == "suppressed"
    assert detail["source_role"] == "primary"
    assert detail["observed_source_preferred_source"] == "pws"


def test_lane_exposure_marks_active_tg_source_blocker_as_p0_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[],
        strict_rows=[{"blockers": []}],
        tg_row={"row_state": "telegram_candidate", "blockers": [{"blocker": "source_conflict"}]},
    )

    assert detail["current_lane_exposure_state"] == "telegram_candidate_exposed"
    assert detail["active_lane_exposure"] is True
    assert detail["source_alert_scope"] == "active_lane_source_blocker"
    assert detail["strict_signal_row_count"] == 1
    assert detail["telegram_blockers_seen"] == ["source_conflict"]


def test_lane_exposure_keeps_preheat_as_timing_block_not_active_source_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[{"paper_permission": "blocked_by_signal_state", "paper_timing_label": "preheat_wait"}],
        strict_rows=[{"blockers": ["late_timing_window"], "paper_timing_label": "preheat_wait"}],
        tg_row={"row_state": "suppressed"},
        city_timing_row={"timing_status": "preheat_wait", "recommended_action": "wait_for_entry_window"},
    )

    assert detail["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert detail["active_lane_exposure"] is False
    assert detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert detail["city_timing_blocks_active_exposure"] is True
    assert detail["paper_timing_labels_seen"] == ["preheat_wait"]


def test_lane_exposure_does_not_treat_trial_rows_as_active_supported_scope() -> None:
    detail = board.lane_exposure_detail(
        hard_source=True,
        paper_rows=[
            {
                "paper_permission": "paper_trial_weather_supported",
                "paper_outcome": "paper_pending_truth",
                "paper_timing_label": "watch_only",
            }
        ],
        strict_rows=[],
        tg_row={"row_state": "observe_blocked"},
    )

    assert detail["current_lane_exposure_state"] == "paper_blocked_by_signal_or_timing"
    assert detail["active_lane_exposure"] is False
    assert detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"


def test_nowcast_repair_routes_coherent_observed_support_to_direct_replay() -> None:
    detail = board.nowcast_repair_detail(
        {
            "fastest_source": "wu",
            "freshest_age_min": 3,
            "metar_age_min": 5,
            "wu_metar_delta_c": 0.3,
            "pws_metar_delta_c": 0.4,
            "source_consistency_score": 0.92,
            "pws_support_rate": 0.8,
            "pws_metar_divergence_rate": 0.1,
            "nearby_support_rate": 0.9,
        }
    )

    assert detail["nowcast_repair_class"] == "direct_nowcast_vs_observed_replay"
    assert detail["nowcast_repair_tags"] == ["coherent_observed_support"]
    assert "coherent WU/METAR/PWS observed trace" in detail["next_nowcast_repair_step"]


def test_nowcast_repair_requires_observed_refresh_for_stale_primary_support() -> None:
    detail = board.nowcast_repair_detail(
        {
            "source_flags": ["stale_metar"],
            "fastest_source": "metar",
            "freshest_age_min": 35,
            "metar_age_min": 35,
            "wu_metar_delta_c": 2.4,
            "source_consistency_score": 0.5,
        }
    )

    assert detail["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert "stale_observed_support" in detail["nowcast_repair_tags"]
    assert "refresh observed support" in detail["next_nowcast_repair_step"]


def test_observed_source_split_durable_detail_collects_more_samples_before_resolution() -> None:
    detail = board.observed_source_split_durable_detail(
        icao="KBKF",
        journal_payload={
            "samples": [
                {
                    "icao": "KBKF",
                    "recorded_at_utc": "2026-06-09T10:00:00Z",
                    "observed_source_exact_match_sources": ["wu"],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_errors_c": {"wu": 0.2, "metar": 2.0},
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "sample_key": "a",
                }
            ]
        },
        journal_path=None,
    )

    assert detail["observed_source_split_durable_sample_count"] == 1
    assert detail["observed_source_split_durable_rows_to_resolution"] == 2
    assert detail["observed_source_durable_decision"] == "collect_more_source_split_samples"
    assert detail["observed_source_split_journal_state"] == "current_payload_only"


def test_observed_source_split_durable_detail_marks_preferred_source_review_only() -> None:
    samples = []
    for index in range(3):
        samples.append(
            {
                "icao": "KBKF",
                "recorded_at_utc": f"2026-06-09T1{index}:00:00Z",
                "observed_source_exact_match_sources": ["wu"],
                "observed_source_closest_sources": ["wu"],
                "observed_source_errors_c": {"wu": 0.2, "metar": 1.8, "pws": 1.6},
                "observed_source_split_decision": "single_observed_source_matches_truth",
                "sample_key": f"sample-{index}",
            }
        )

    detail = board.observed_source_split_durable_detail(
        icao="KBKF",
        journal_payload={"samples": samples},
        journal_path=board.SOURCE_SPLIT_JOURNAL_JSON,
    )

    assert detail["observed_source_split_durable_sample_count"] == 3
    assert detail["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert detail["observed_source_durable_preferred_source"] == "wu"
    assert detail["observed_source_durable_deweight_candidates"] == ["metar", "pws"]
    assert detail["observed_source_split_journal_state"] == "durable_journal_active"


def test_add_source_split_sample_retains_latest_rows_not_lexicographic_tail() -> None:
    journal = {"samples": []}
    for index in range(500):
        assert board.add_source_split_sample(
            journal,
            {
                "sample_key": f"seed-{index}",
                "icao": "ZZZZ",
                "local_date": "2026-06-10",
                "recorded_at_utc": f"2026-06-10T10:{index // 60:02d}:{index % 60:02d}Z",
            },
        )

    assert board.add_source_split_sample(
        journal,
        {
            "sample_key": "sbgr-latest",
            "icao": "SBGR",
            "local_date": "2026-06-12",
            "recorded_at_utc": "2026-06-12T13:30:00Z",
        },
    )

    samples = journal["samples"]
    assert len(samples) == 500
    sample_keys = {sample["sample_key"] for sample in samples}
    assert "sbgr-latest" in sample_keys
    assert "seed-0" not in sample_keys


def test_hard_source_diagnostic_returns_empty_detail_for_non_hard_source() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=False,
        root_cause_name="nowcast_conflict",
        detail={"source_flags": ["nowcast_conflict"]},
    )

    assert detail == {
        "hard_source_diagnostic_class": None,
        "hard_source_diagnostic_components": [],
        "hard_source_operator_reason": None,
    }


def test_hard_source_diagnostic_keeps_observed_source_review_only() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="observed_source_preference_conflict",
        detail={
            "source_flags": ["wu_metar_divergence", "pws_metar_divergence"],
            "wu_metar_delta_c": 2.4,
            "pws_metar_delta_c": 2.1,
            "source_consistency_score": 0.4,
            "observation_trust_score": 0.9,
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert detail["hard_source_diagnostic_components"] == [
        "high_pws_metar_delta",
        "high_wu_metar_delta",
        "low_source_consistency",
        "pws_metar_divergence",
        "wu_metar_divergence",
    ]
    assert "operator-review evidence only" in detail["hard_source_operator_reason"]


def test_hard_source_diagnostic_marks_taf_conflict_as_observed_source_split_when_low_trust() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="taf_conflict",
        detail={
            "source_flags": ["nowcast_conflict", "taf_conflict", "stale_metar"],
            "source_consistency_score": 0.82,
            "observation_trust_score": 0.3,
            "observed_source_split_class": "observed_sources_coherent_low_trust",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_split_conflict"
    assert "choose or deweight the noisy source" in detail["hard_source_operator_reason"]


def test_hard_source_diagnostic_marks_taf_conflict_review_only_when_durable_source_preference_ready() -> None:
    detail = board.hard_source_diagnostic(
        hard_source=True,
        root_cause_name="taf_conflict",
        detail={
            "source_flags": ["nowcast_conflict", "taf_conflict", "stale_metar"],
            "source_consistency_score": 0.82,
            "observation_trust_score": 0.3,
            "observed_source_split_class": "observed_sources_coherent_low_trust",
            "observed_source_durable_decision": "preferred_source_candidate_review_only",
            "observed_source_durable_preferred_source": "wu",
        },
    )

    assert detail["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert "operator-review evidence only" in detail["hard_source_operator_reason"]


def test_build_payload_prefers_runtime_advisory_signal_over_stale_snapshot_hard_source(tmp_path: Path) -> None:
    calibration = write_json(
        tmp_path / "calibration.json",
        {
            "source_scoring_table": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "effective_grade": "D",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar",
                    "reliability_score": 56,
                }
            ],
            "city_trust_matrix": [{"icao": "SBGR", "telegram_candidate_risk": "high"}],
        },
    )
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "late_context_conflict_watch",
                    "effective_brain_grade": "C",
                    "issues": "medium_source_grade_C_advisory|late_context_conflict_advisory|preview_blocked",
                    "next_action": "review source and scan coverage before promotion",
                    "fastest_obs_age_min": 5.0,
                    "source_grade": "C",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar",
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {"rows": [{"icao": "SBGR", "conflict_class": "late_context_conflict_watch", "status": "warning"}]},
    )
    truth = write_json(tmp_path / "truth.json", {"rows": [{"source_name": "metar", "scored_rows": 10, "usable_hit_rate": 0.6}]})
    settle = write_json(tmp_path / "settle.json", {"rows": []})
    tg = write_json(tmp_path / "tg.json", {"rows": [{"icao": "SBGR", "row_state": "observe_blocked"}]})
    paper = write_json(
        tmp_path / "paper.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_outcome": "paper_pending_truth",
                    "paper_timing_label": "too_early_preheat",
                }
            ]
        },
    )
    strict = write_json(
        tmp_path / "strict.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "blockers": ["late_timing_window"],
                    "paper_timing_label": "too_early_preheat",
                }
            ]
        },
    )
    city_timing = write_json(
        tmp_path / "timing.json",
        {"rows": [{"icao": "SBGR", "timing_status": "preheat_wait", "recommended_action": "wait_preheat"}]},
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        city_timing_json=city_timing,
        source_registry_json=tmp_path / "registry.json",
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "late_context_conflict"
    assert row["source_hard_repair_required"] is False
    assert row["conflict_class"] == "late_context_conflict_watch"
    assert row["source_alert_scope"] == "watch_or_advisory_no_hard_source"
    assert row["current_flow_block_type"] == "timing_or_truth_wait"


def test_current_flow_block_detail_marks_hard_source_as_active_repair() -> None:
    detail = board.current_flow_block_detail(
        root_cause_name="nowcast_conflict",
        detail={},
        hard_source=True,
    )

    assert detail["current_flow_block_type"] == "hard_source_repair"
    assert "active hard blocker" in detail["current_flow_interpretation"]


def test_current_flow_block_detail_keeps_nocturnal_preheat_as_timing_context() -> None:
    detail = board.current_flow_block_detail(
        root_cause_name="nocturnal_daymax_taf_nowcast_conflict",
        detail={"day_state": "preheat"},
        hard_source=False,
    )

    assert detail["current_flow_block_type"] == "regime_replay_with_timing_context"
    assert "timing/regime context" in detail["current_flow_interpretation"]


def test_source_replay_queue_routes_hard_source_review_ready_to_operator_review() -> None:
    queue = board.source_replay_queue(
        root_cause_name="observed_source_preference_conflict",
        resolution_class="source_preference_review_ready",
        detail={"nowcast_repair_class": "direct_nowcast_vs_observed_replay"},
        hard_source=True,
    )

    assert queue == "hard_source_operator_review"
    assert board.source_replay_priority(queue=queue, hard_source=True) == "P1"


def test_source_replay_queue_routes_observed_support_refresh_as_p2() -> None:
    queue = board.source_replay_queue(
        root_cause_name="nowcast_conflict",
        resolution_class="observed_support_refresh_required",
        detail={"nowcast_repair_class": "repair_observed_support_before_nowcast_judgment"},
        hard_source=False,
    )

    assert queue == "observed_support_refresh"
    assert board.source_replay_priority(queue=queue, hard_source=False) == "P2"


def test_runtime_repair_next_action_detail_prefers_specific_progress_action_over_generic_clearance() -> None:
    action = board.runtime_repair_next_action_detail(
        clearance_row={"next_action": "repair source/runtime before clearing"},
        progress_row={"next_action": "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion"},
        worklist_row={"next_action": "brain_source_block_registration: register weather brain source block in runtime repair worklist"},
    )

    assert action == "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion"


def test_source_reliability_summary_exposes_current_evidence_gate_when_backfill_is_done() -> None:
    payload = board.build_source_reliability_summary(
        out_rows=[
            {
                "icao": "KSEA",
                "root_cause": "nowcast_conflict",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_queue": "hard_source_repair",
                "source_replay_priority": "P1",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "city_timing_status": "preheat_wait",
                "city_timing_recommended_action": "wait_preheat",
                "city_timing_blocks_active_exposure": True,
                "city_timing_timezone": "America/Los_Angeles",
                "city_timing_local_time": "2026-06-15T02:27:24-07:00",
                "city_timing_local_hour": 2.4567,
                "city_timing_entry_open_hour": 8.0,
                "city_timing_entry_close_hour": 16.5,
                "city_timing_minutes_until_entry_open": 332,
                "city_timing_minutes_until_entry_close": 842,
                "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
                "observed_source_split_sample_state": "current_snapshot_only",
                "observed_source_split_sample_count": 1,
                "observed_source_split_min_samples": 3,
                "observed_source_split_rows_to_resolution": 2,
                "observed_source_split_durable_sample_count": 12,
                "observed_source_split_durable_rows_to_resolution": 0,
                "observed_source_durable_decision": "closest_source_candidate_review_only",
                "suggested_source_repair_step": "refresh observed trace before nowcast promotion",
            }
        ],
        source_split_journal={"samples": [{"icao": "KSEA"} for _ in range(12)]},
        source_split_journal_json=board.SOURCE_SPLIT_JOURNAL_JSON,
        source_split_backfill_enabled=True,
        source_split_backfill_added=0,
        backtest_snapshot_dir=board.BACKTEST_SNAPSHOT_DIR,
        source_split_backfill_max_files=14,
        source_split_backfill_icaos={"KSEA"},
    )

    assert payload["current_evidence_gate_details"] == [
        {
            "icao": "KSEA",
            "repair_queue": "hard_source_repair",
            "replay_priority": "P1",
            "root_cause": "nowcast_conflict",
            "blocking_gate": "local_timing_window_and_fresh_current_source_split",
            "historical_backfill_helpful": False,
            "current_lane_exposure_state": "strict_blocked_by_timing",
            "source_alert_scope": "quality_repair_no_current_signal_exposure",
            "city_timing_status": "preheat_wait",
            "city_timing_recommended_action": "wait_preheat",
            "city_timing_timezone": "America/Los_Angeles",
            "city_timing_local_time": "2026-06-15T02:27:24-07:00",
            "city_timing_local_hour": 2.4567,
            "city_timing_entry_open_hour": 8.0,
            "city_timing_entry_close_hour": 16.5,
            "city_timing_minutes_until_entry_open": 332,
            "city_timing_minutes_until_entry_close": 842,
            "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
            "observed_source_split_sample_state": "current_snapshot_only",
            "observed_source_split_sample_count": 1,
            "observed_source_split_min_samples": 3,
            "observed_source_split_rows_to_resolution": 2,
            "observed_source_split_durable_sample_count": 12,
            "observed_source_split_durable_rows_to_resolution": 0,
            "observed_source_durable_decision": "closest_source_candidate_review_only",
            "suggested_source_repair_step": "refresh observed trace before nowcast promotion",
        }
    ]


def test_source_repair_priority_item_preserves_operator_priority_and_policy() -> None:
    item = board.source_repair_priority_item(
        {
            "source_alert_scope": "active_lane_source_blocker",
            "icao": "KBKF",
            "root_cause": "nowcast_conflict",
            "repair_queue": "hard_source_repair",
            "current_flow_block_type": "hard_source_repair",
            "source_replay_priority": "P1",
            "next_action": "keep suppressed",
        }
    )

    assert item["priority"] == "P0"
    assert item["icao"] == "KBKF"
    assert item["tg_policy"] == "keep_suppressed_until_full_strict_gate_clean"
    assert item["next_action"] == "keep suppressed"


def test_post_peak_closeout_repair_detail_keeps_clean_observed_closeout_as_wait() -> None:
    detail = board.post_peak_closeout_repair_detail(
        {
            "observed_source_exact_match_sources": ["wu"],
            "observed_source_split_tags": ["wu_matches_daymax"],
            "freshest_age_min": 5,
            "day_state": "peak_locked",
        }
    )

    assert detail["post_peak_closeout_repair_class"] == "clean_observed_closeout_wait"
    assert "observed_sources_match_closeout_bucket" in detail["post_peak_closeout_repair_tags"]
    assert "no source repair" in detail["next_post_peak_closeout_repair_step"]


def test_taf_conflict_repair_detail_deweights_stale_primary_when_backup_is_fresh() -> None:
    detail = board.taf_conflict_repair_detail(
        {
            "source_flags": ["taf_conflict"],
            "actual_bucket": 78,
            "metar_age_min": 31,
            "freshest_age_min": 4,
        }
    )

    assert detail["taf_conflict_repair_class"] == "taf_reconcile_with_stale_primary_deweighted"
    assert "primary_metar_stale" in detail["taf_conflict_repair_tags"]
    assert "fresh WU/PWS support" in detail["next_taf_conflict_repair_step"]


def test_preview_policy_detail_routes_missing_policy_coverage() -> None:
    detail = board.preview_policy_detail(
        {
            "preview_blocking_reason": "nightly policy rows are missing",
            "preview_blocking_gates": "policy_missing",
        }
    )

    assert detail["preview_policy_class"] == "policy_coverage_missing"
    assert "restore policy/maturity coverage" in detail["next_preview_policy_step"]


def test_policy_artifact_detail_reports_exact_missing_artifact_gaps() -> None:
    detail = board.policy_artifact_detail(
        icao="KBKF",
        positioning_icaos={"KSEA"},
        city_status_icaos={"KBKF"},
        readiness_rows=[],
        maturity_icaos=set(),
    )

    assert detail == {
        "policy_artifact_state": "policy_artifact_gap",
        "policy_artifact_gaps": [
            "current_positioning_matrix",
            "confidence_activation_readiness",
            "city_promotion_or_maturity",
        ],
    }


def test_settlement_status_for_icao_prioritizes_hardest_settlement_state() -> None:
    status, issues = board.settlement_status_for_icao(
        {
            "rows": [
                {"icao": "KBKF", "source_match_status": "match", "issues": "ok"},
                {"icao": "KBKF", "source_match_status": "mismatch", "issues": "source_a; source_b"},
                {"icao": "KSEA", "source_match_status": "event_missing", "issues": ["other"]},
            ]
        },
        "KBKF",
    )

    assert status == "settlement_mismatch"
    assert issues == ["ok", "source_a", "source_b"]


def test_settlement_status_for_icao_marks_all_matches_clean() -> None:
    status, issues = board.settlement_status_for_icao(
        {
            "rows": [
                {"icao": "KBKF", "source_match_status": "match", "issues": ""},
                {"icao": "KBKF", "source_match_status": "match", "issues": []},
            ]
        },
        "KBKF",
    )

    assert status == "settlement_match"
    assert issues == []


def test_build_payload_keeps_runtime_repair_holdout_visible_without_calibration_candidate(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "fastest_obs_age_min": 5.0,
                    "effective_brain_grade": "D",
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "weak_runtime_source_repair",
                    "repair_status": "still_blocked",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "hard_source_conflict",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "next_action": "collect fresh runtime sample before reconsidering source trust",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "hard_source_conflict",
                    "hard_source_live_blocked": False,
                    "issues": ["preview_blocked", "source_conflict"],
                    "next_action": "brain_source_block_registration: register weather brain source block in runtime repair worklist",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "hold_repair",
                    "clearance_blockers": ["runtime_not_fresh_enough", "runtime_grade_not_AB"],
                    "next_action": "repair source/runtime before clearing",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["operational_status"] == "blocked"
    assert row["source_hard_repair_required"] is True
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["current_flow_block_type"] == "hard_source_background_repair"
    assert row["runtime_repair_lane"] == "weak_runtime_source_repair"
    assert row["runtime_repair_status"] == "still_blocked"
    assert row["runtime_repair_priority"] == "P1"
    assert row["runtime_repair_clearance_verdict"] == "hold_repair"
    assert row["runtime_repair_blockers"] == ["runtime_not_fresh_enough", "runtime_grade_not_AB"]
    assert row["runtime_repair_next_action"] == "collect fresh runtime sample before reconsidering source trust"
    assert row["next_action"] == "collect fresh runtime sample before reconsidering source trust"


def test_build_payload_marks_runtime_hold_without_active_lane_as_background_runtime_repair(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "fastest_obs_age_min": 5.0,
                    "effective_brain_grade": "D",
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "brain_source_block_registration",
                    "repair_status": "still_blocked",
                    "priority": "P2",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "brain_source_block_registration",
                    "priority": "P2",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "next_action": "brain_source_block_registration: register weather brain source block in runtime repair worklist",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "hold_repair",
                    "clearance_blockers": ["runtime_not_fresh_enough", "runtime_grade_not_AB"],
                    "next_action": "repair source/runtime before clearing",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["source_hard_repair_required"] is False
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["current_flow_block_type"] == "runtime_source_background_repair"
    assert row["next_action"] == "brain_source_block_registration: register weather brain source block in runtime repair worklist"
    assert payload["summary"]["background_runtime_source_repair_icaos"] == ["SBGR"]


def test_build_payload_downgrades_stale_snapshot_hard_source_after_runtime_clearance(tmp_path: Path) -> None:
    calibration = write_json(
        tmp_path / "calibration.json",
        {
            "source_scoring_table": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "effective_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "SBGR", "telegram_candidate_risk": "high"}],
        },
    )
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "status": "warning",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "late_context_conflict_watch",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "source_flags": "nowcast_conflict|stale_metar",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5.0,
                    "metar_age_min": 30.0,
                    "wu_age_min": 5.0,
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                }
            ]
        },
    )
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "monitor_ok",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "monitor_ok",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "issues": ["late_context_conflict_advisory", "preview_blocked"],
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "clear_to_watch",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["operational_status"] == "conditional"
    assert row["source_hard_repair_required"] is False
    assert row["source_alert_scope"] == "watch_or_advisory_no_hard_source"
    assert row["current_flow_block_type"] == "timing_or_truth_wait"
    assert row["promotion_block_type"] == "timing_or_late_context_wait"


def test_build_payload_uses_clearance_and_conflict_board_to_override_stale_response_hard_source(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles 🇺🇸",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "status": "warning",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "conflict_class": "advisory_nowcast_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles 🇺🇸",
                    "clearance_verdict": "clear_to_watch",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=empty_rows,
        source_repair_worklist_json=empty_rows,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KLAX")
    assert row["source_hard_repair_required"] is False
    assert row["conflict_class"] == "advisory_nowcast_conflict"
    assert row["source_alert_scope"] == "watch_or_advisory_no_hard_source"
