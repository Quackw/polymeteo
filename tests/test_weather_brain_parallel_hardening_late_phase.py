from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from test_weather_brain_parallel_hardening_board import build, diagnostic_row, paper_row


def test_current_go_no_go_quality_focus_sorts_before_shadow_calibration(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "CYYZ",
                "priority": "P1",
                "domain": "forecast_calibration",
                "issue": "systematic_underforecast; quality=needs_penalty_or_review",
                "next_action": "apply as shadow confidence-cap candidate; validate by city/regime before any decision influence",
                "operator_decision_basis": "shadow confidence-cap evidence",
            },
            {
                "icao": "LIMC",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "candidate_selection_repair_class": "candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
        ],
    )

    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert quality_rows[0]["icao"] == "LIMC"
    assert quality_rows[0]["candidate_selection_repair_class"] == "candidate_bucket_mismatch_current"
    assert quality_rows[1]["icao"] == "CYYZ"
    assert payload["summary"]["candidate_selection_repair_rows"] == 1
    assert payload["summary"]["candidate_selection_repair_icaos"] == ["LIMC"]
    assert payload["summary"]["candidate_selection_repair_classes"] == {"candidate_bucket_mismatch_current": 1}
    assert payload["summary"]["candidate_selection_repair_actions"] == {
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review": 1
    }
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair top quality focus: P1 go_no_go_watch LIMC"
    )


def test_city_quarantine_quality_focus_is_review_context_not_top_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "EDDM",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "effective_flow_blocker_class": "non_actionable_city_quarantine",
                "candidate_selection_repair_class": "candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
            {
                "icao": "LIMC",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "effective_flow_blocker_class": "non_actionable_paper_rehearsal_bucket_mismatch",
                "candidate_selection_repair_class": "candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
            {
                "icao": "OPKC",
                "priority": "P1",
                "domain": "go_no_go_watch",
                "issue": "current:candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "candidate_selection_repair_class": "candidate_bucket_mismatch_current",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "operator_decision_basis": "strategy_not_selected_by_current_candidate",
            },
        ],
    )

    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert quality_rows[0]["icao"] == "OPKC"
    assert quality_rows[0]["quality_shadow"] is False
    assert quality_rows[1]["icao"] == "EDDM"
    assert quality_rows[1]["quality_shadow"] is True
    assert quality_rows[1]["effective_flow_blocker_class"] == "non_actionable_city_quarantine"
    assert quality_rows[2]["icao"] == "LIMC"
    assert quality_rows[2]["quality_shadow"] is True
    assert quality_rows[2]["effective_flow_blocker_class"] == "non_actionable_paper_rehearsal_bucket_mismatch"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair top quality focus: P1 go_no_go_watch OPKC"
    )


def test_late_weather_context_brain_gap_is_wait_context_not_top_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "KSEA",
                "priority": "P1",
                "domain": "brain_gap_repair",
                "issue": "temperature_trace_missing",
                "local_date": "2026-06-17",
                "next_action": "restore_temperature_trace_before_bucket_judgment",
                "operator_decision_basis": "brain_gap_repair; weather=late_weather_context_only",
            },
            {
                "icao": "LLBG",
                "priority": "P1",
                "domain": "current_probability_context",
                "issue": "core_market_not_confirming_strategy;fragile_weather_context",
                "next_action": "current-day Herbie/model probability surface is refreshed; keep TG/live strict until confirmation improves",
                "operator_decision_basis": "keep TG/live strict until core-vs-market and weather trust confirm promotion",
            },
        ],
    )

    quality_rows = [row for row in payload["rows"] if row["workstream"] == "quality_operator_focus"]
    assert quality_rows[0]["icao"] == "LLBG"
    assert quality_rows[0]["quality_review"] is True
    assert quality_rows[1]["icao"] == "KSEA"
    assert quality_rows[1]["quality_wait"] is True
    assert quality_rows[1]["quality_review"] is True
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "review quality focus: P1 current_probability_context LLBG"
    )


def test_shadow_calibration_quality_focus_is_not_worded_as_active_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "CYYZ",
                "priority": "P1",
                "domain": "forecast_calibration",
                "issue": "systematic_underforecast; quality=needs_penalty_or_review",
                "next_action": "apply as shadow confidence-cap candidate; validate by city/regime before any decision influence",
                "operator_decision_basis": "shadow confidence-cap evidence",
            }
        ],
    )

    quality_row = next(row for row in payload["rows"] if row["workstream"] == "quality_operator_focus")
    assert quality_row["quality_shadow"] is True
    assert quality_row["decision"] == "repair_quality_focus_before_promotion"
    assert payload["summary"]["operational_phase"] == "review_shadow_quality_calibration"
    assert "shadow calibration evidence" in payload["summary"]["operator_checkpoint"]
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "review shadow quality focus: P1 forecast_calibration CYYZ"
    )


def test_read_only_quality_queue_not_promotion_gate_is_review_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[],
        quality_rows=[
            {
                "icao": "MMMX",
                "priority": "P0",
                "domain": "brain_gap_repair",
                "issue": "runner_up_too_close;source_advisory_watch;surface_too_broad;truth_miss:wrong_bucket",
                "next_action": "validate_source_advisory_against_next_truth",
                "operator_decision_basis": (
                    "brain_gap_repair; repair=validate_source_advisory_against_next_truth; "
                    "read-only quality queue, not a promotion gate"
                ),
            }
        ],
    )

    quality_row = next(row for row in payload["rows"] if row["workstream"] == "quality_operator_focus")
    assert quality_row["quality_review"] is True
    assert quality_row["decision"] == "review_quality_focus_before_promotion"
    assert payload["summary"]["operational_phase"] == "review_quality_focus"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "review quality focus: P0 brain_gap_repair MMMX"
    )


def test_passive_source_sampling_does_not_block_strict_frontier_phase(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        source_quality_rows=[
            {
                "icao": "EDDM",
                "priority": "P2",
                "row_scope": "runtime_repair_execution",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "action": "monitor_clean_samples",
                "sample_blockers": [],
                "next_action": "wait for next clean-sample window at 2026-06-17T06:42:51+00:00; then refresh source runtime progress",
                "consecutive_pass": 4,
                "required_clean_samples": 6,
                "clean_samples_remaining": 2,
            }
        ],
        strict_flow_repairs=[
            {
                "affected_icaos": ["LTFM"],
                "bucket_contexts": [
                    {
                        "icao": "LTFM",
                        "strategy_bucket": 22,
                        "candidate_bucket": 29,
                        "bucket_path": "22->29",
                        "bucket_delta": 7,
                    }
                ],
                "gap": "bucket_alignment",
                "meaning": "strategy bucket and current candidate bucket diverge",
                "next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "priority": "P1",
                "repair_class": "active_effective_flow:bucket_alignment",
                "rows": 1,
            }
        ],
    )

    assert payload["summary"]["source_runtime_sampling_rows"] == 1
    assert payload["summary"]["source_runtime_blocking_rows"] == 0
    assert payload["summary"]["operational_phase"] == "repair_strict_effective_flow_frontier"
    assert payload["summary"]["operator_checkpoint"] == (
        "current strict effective-flow blocker must be repaired before strict paper candidates can appear"
    )
    strict_rows = [row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier"]
    assert strict_rows[0]["bucket_summary"] == "bucket 22->29, delta 7"
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "repair strict effective-flow frontier: active_effective_flow:bucket_alignment @ LTFM (bucket 22->29, delta 7)"
    )
    assert payload["summary"]["immediate_next_actions"][1].startswith(
        "continue source runtime sampling: EDDM (4/6 clean)"
    )


def test_soft_money_lane_closeout_frontier_is_wait_phase(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row()],
        strict_flow_repairs=[
            {
                "affected_icaos": ["LEMD"],
                "bucket_contexts": [
                    {
                        "icao": "LEMD",
                        "strategy_bucket": 35,
                        "candidate_bucket": 35,
                        "bucket_path": "35->35",
                        "bucket_delta": 0,
                    }
                ],
                "gap": "soft_money_lane_wait_closeout",
                "meaning": "soft supported row is pending closeout before strict-review promotion",
                "next_action": "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion",
                "priority": "P1",
                "repair_class": "timing_window_no_strict_candidate:soft_money_lane_wait_closeout",
                "rows": 1,
            }
        ],
    )

    assert payload["summary"]["operational_phase"] == "wait_soft_money_lane_closeout"
    assert payload["summary"]["operator_checkpoint"] == (
        "soft-supported money-lane row is pending closeout; keep paper-only until closed evidence reaches promotion thresholds"
    )
    strict_rows = [row for row in payload["rows"] if row["workstream"] == "strict_effective_flow_frontier"]
    assert strict_rows[0]["decision"] == "wait_for_soft_money_lane_closeout"
    assert strict_rows[0]["bucket_summary"] is None
    assert payload["summary"]["immediate_next_actions"][0].startswith(
        "wait on strict/soft closeout frontier: timing_window_no_strict_candidate:soft_money_lane_wait_closeout @ LEMD"
    )
    assert "bucket 35->35" not in payload["summary"]["immediate_next_actions"][0]


def test_replay_prior_is_context_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        diagnostic_rows=[diagnostic_row(lane="strict_supported")],
        paper_rows=[paper_row(icao="EFHK", strategy_bucket=20), paper_row(icao="LFPB", strategy_bucket=20)],
    )

    replay_rows = [row for row in payload["rows"] if row["workstream"] == "historical_replay_prior"]
    assert replay_rows[0]["decision"] == "use_as_context_only"
    assert replay_rows[0]["prior_verdict"] == "thin_prior_watch_only"
    assert replay_rows[0]["station_prior_context"] == "station_prior_available"
    assert replay_rows[0]["station_prior_verdict"] == "station_directional_context"
    assert replay_rows[0]["station_sample_n"] == 42
    assert payload["summary"]["replay_rows"] == 1
    assert payload["summary"]["replay_by_station_context"]["station_prior_available"] == 1
