from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_source_reliability_drilldown_board as board


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path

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


def test_build_payload_refreshes_candidate_snapshot_from_current_response(tmp_path: Path) -> None:
    calibration = write_json(
        tmp_path / "calibration.json",
        {
            "source_scoring_table": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "effective_grade": "D",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing",
                    "issues": "weak_source_grade_D_live_block|obs_signal_stale_over_25m",
                    "freshest_source": "metar",
                    "freshest_age_min": 5.0,
                    "metar_age_min": 5.0,
                    "wu_age_min": 7.0,
                    "reliability_score": 55,
                }
            ],
            "city_trust_matrix": [{"icao": "KMIA", "telegram_candidate_risk": "high"}],
        },
    )
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "late_context_conflict_watch",
                    "effective_brain_grade": "C",
                    "source_grade": "C",
                    "source_reliability_score": 74,
                    "issues": "medium_source_grade_C_advisory|late_context_conflict_advisory|preview_blocked",
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_missing",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 0.0,
                    "metar_age_min": 22.0,
                    "wu_age_min": 0.0,
                    "actual_bucket": "83",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "81|82|83",
                    "day_state": "PRE_SUNRISE",
                    "temperature_phase": "morning_build",
                    "thermal_movement": "post_peak_or_stalling",
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {"rows": [{"icao": "KMIA", "conflict_class": "late_context_conflict_watch", "status": "warning"}]},
    )
    truth = write_json(tmp_path / "truth.json", {"rows": [{"source_name": "metar", "scored_rows": 10, "usable_hit_rate": 0.6}]})
    settle = write_json(tmp_path / "settle.json", {"rows": []})
    tg = write_json(tmp_path / "tg.json", {"rows": [{"icao": "KMIA", "row_state": "observe_blocked"}]})
    paper = write_json(tmp_path / "paper.json", {"rows": []})
    strict = write_json(tmp_path / "strict.json", {"rows": []})
    city_timing = write_json(tmp_path / "timing.json", {"rows": []})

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
    assert row["root_cause"] == "taf_missing"
    assert row["source_flags"] == ["consensus_sparse_support", "nowcast_conflict", "taf_missing"]
    assert row["fastest_source"] == "wu"
    assert row["metar_age_min"] == 22.0
    assert row["wu_age_min"] == 0.0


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

    assert action == "wait for fresh in-window context or repair stale observed support before promotion"


def test_runtime_repair_next_action_detail_prefers_specific_worklist_action_over_generic_progress() -> None:
    action = board.runtime_repair_next_action_detail(
        clearance_row={"next_action": "stale_actual_repair: refresh METAR/WU actual fact stream"},
        progress_row={"next_action": "stale_actual_repair: refresh METAR/WU actual fact stream"},
        worklist_row={"next_action": "stale_actual_repair: resolve nowcast vs observed heating path before Telegram readiness"},
    )

    assert action == "resolve nowcast vs observed heating path before Telegram readiness"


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


def test_source_reliability_summary_next_action_tracks_sampling_and_ready_to_clear_runtime_tails() -> None:
    payload = board.build_source_reliability_summary(
        out_rows=[
            {
                "icao": "LTAC",
                "source_hard_repair_required": False,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "runtime_repair_status": "collecting_clean_samples",
                "runtime_repair_clearance_verdict": "continue_sampling",
            },
            {
                "icao": "ZHHH",
                "source_hard_repair_required": False,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "runtime_repair_status": "collecting_clean_samples",
                "runtime_repair_clearance_verdict": "continue_sampling",
            },
            {
                "icao": "ZGSZ",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "runtime_repair_status": "repair_ready_to_clear_to_watch",
                "next_action": "move from repair queue to normal watch/shadow review",
            },
            {
                "icao": "KSFO",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "runtime_repair_status": "evidence_ready_for_review",
            },
        ],
        source_split_journal={"samples": []},
        source_split_journal_json=board.SOURCE_SPLIT_JOURNAL_JSON,
        source_split_backfill_enabled=False,
        source_split_backfill_added=0,
        backtest_snapshot_dir=None,
        source_split_backfill_max_files=14,
        source_split_backfill_icaos=None,
    )

    assert payload["next_action"] == (
        "collect required clean runtime/source samples for LTAC, ZHHH; "
        "separately clear ZGSZ, KSFO from repair queue to normal watch/shadow review"
    )


def test_source_reliability_summary_next_action_keeps_active_hard_source_priority() -> None:
    payload = board.build_source_reliability_summary(
        out_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
            },
            {
                "icao": "LTAC",
                "source_hard_repair_required": False,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "runtime_repair_status": "collecting_clean_samples",
                "runtime_repair_clearance_verdict": "continue_sampling",
            },
        ],
        source_split_journal={"samples": []},
        source_split_journal_json=board.SOURCE_SPLIT_JOURNAL_JSON,
        source_split_backfill_enabled=False,
        source_split_backfill_added=0,
        backtest_snapshot_dir=None,
        source_split_backfill_max_files=14,
        source_split_backfill_icaos=None,
    )

    assert payload["next_action"] == (
        "repair active hard source blockers first: KBKF; "
        "keep Telegram and strict-review promotion suppressed until source paths are clean"
    )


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
