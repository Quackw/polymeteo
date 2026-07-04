from __future__ import annotations

from pathlib import Path

from scripts import weather_brain_go_no_go_control_board as board
from tests.weather_brain_go_no_go_control_board_fixtures import build, paper_row, write_json


def test_go_no_go_explains_empty_strict_lane_waiting_review_thresholds(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="EFHK", strategy="pre_peak_stall_upper_NO", permission="paper_sim_weather_supported_soft", outcome="paper_win", pnl=2.4),
            paper_row(icao="CYYZ", strategy="pre_peak_stall_upper_NO", permission="paper_sim_weather_supported_soft", outcome="paper_pending_truth"),
        ],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "strict_review_backlog_rows": 2,
            "strict_review_backlog_closed_rows": 1,
            "strict_review_backlog_pending_rows": 1,
            "strict_review_backlog_pnl_usd": 2.4,
            "strict_review_backlog_win_rate": 1.0,
            "strict_review_backlog_icaos": ["CYYZ", "EFHK"],
            "strict_review_backlog_class_decisions": {
                "soft_money_lane_evidence_wait_10_25_40": {
                    "closed_rows": 1,
                    "pending_rows": 1,
                    "wins": 1,
                    "losses": 0,
                    "pnl_usd": 2.4,
                    "win_rate": 1.0,
                    "decision": "bootstrap_positive_collect_to_10",
                    "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
                    "icaos": ["CYYZ", "EFHK"],
                }
            },
        },
        soft_support_summary={
            "soft_support_verdict": "wait_more_soft_support_closes",
            "next_action": "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): LTFM (LTFM watch_only_brain_uncertain); keep the remaining post-timing repair subset queued: KLGA",
            "soft_supported_rows": 5,
            "soft_supported_closed_rows": 1,
            "soft_supported_pending_truth_rows": 4,
            "soft_supported_pnl_usd": 2.4483,
            "soft_supported_win_rate": 1.0,
            "soft_zero_reason": None,
            "upstream_money_lane_rows": 12,
            "upstream_money_lane_blocked_rows": 11,
            "upstream_money_lane_actionable_blocked_rows": 9,
            "upstream_money_lane_current_actionable_blocked_rows": 4,
            "upstream_money_lane_current_repair_focus_rows": 2,
            "upstream_money_lane_current_repair_focus_icaos": ["KLGA", "LTFM"],
            "upstream_money_lane_current_repair_focus_details": [
                {
                    "icao": "KLGA",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment",
                    "paper_timing_label": "too_early_preheat",
                },
                {
                    "icao": "LTFM",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
                    "paper_timing_label": "entry_window",
                },
            ],
            "upstream_money_lane_current_live_repair_focus_rows": 1,
            "upstream_money_lane_current_live_repair_focus_icaos": ["LTFM"],
            "upstream_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "LTFM",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
                    "paper_timing_label": "entry_window",
                }
            ],
            "upstream_money_lane_zero_reason": None,
            "upstream_money_lane_actionable_blocker_class_counts": {"timing": 6, "brain": 3},
            "upstream_money_lane_actionable_reason_group_counts": {"timing_watch_only:cancelled": 5, "watch_only_brain_uncertain": 2},
            "upstream_money_lane_actionable_timing_counts": {"watch_only": 5, "too_early_preheat": 2},
            "upstream_money_lane_current_actionable_blocker_class_counts": {"timing": 3, "brain": 1},
            "upstream_money_lane_current_actionable_reason_group_counts": {
                "timing_too_early_preheat:cancelled": 2,
                "no_strategy_bucket_alignment": 1,
                "watch_only_brain_uncertain": 1,
            },
            "upstream_money_lane_current_actionable_timing_counts": {"too_early_preheat": 3, "entry_window": 1},
            "upstream_money_lane_current_repair_focus_blocker_class_counts": {"timing": 1, "brain": 1},
            "upstream_money_lane_current_repair_focus_reason_group_counts": {
                "no_strategy_bucket_alignment": 1,
                "watch_only_brain_uncertain": 1,
            },
            "upstream_money_lane_current_repair_focus_timing_counts": {"too_early_preheat": 1, "entry_window": 1},
            "upstream_money_lane_current_live_repair_focus_blocker_class_counts": {"brain": 1},
            "upstream_money_lane_current_live_repair_focus_reason_group_counts": {
                "watch_only_brain_uncertain": 1,
            },
            "upstream_money_lane_current_live_repair_focus_timing_counts": {"entry_window": 1},
            "upstream_money_lane_top_blocker_class": "timing",
            "upstream_money_lane_top_reason_group": "timing_watch_only:cancelled",
            "upstream_money_lane_top_timing_label": "watch_only",
            "upstream_money_lane_current_top_blocker_class": "timing",
            "upstream_money_lane_current_top_reason_group": "timing_too_early_preheat:cancelled",
            "upstream_money_lane_current_top_timing_label": "too_early_preheat",
            "upstream_money_lane_current_repair_focus_top_blocker_class": "brain",
            "upstream_money_lane_current_repair_focus_top_reason_group": "no_strategy_bucket_alignment",
            "upstream_money_lane_current_repair_focus_top_timing_label": "entry_window",
            "upstream_money_lane_current_live_repair_focus_top_blocker_class": "brain",
            "upstream_money_lane_current_live_repair_focus_top_reason_group": "watch_only_brain_uncertain",
            "upstream_money_lane_current_live_repair_focus_top_timing_label": "entry_window",
            "upstream_money_lane_interpretation": "Most current money-lane rows are already in watch-only cancelled timing state; this is a real timing/policy blocker, not a soft-lane accounting bug.",
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
            "by_soft_class_decision": {"collect_more_before_class_judgment": 2},
            "soft_class_next_unlocks": [
                {
                    "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
                    "closed_rows": 1,
                    "rows_to_10": 9,
                    "rows_to_25": 24,
                    "rows_to_40": 39,
                    "decision": "collect_more_before_class_judgment",
                    "promotion_target": "strict_review_only",
                    "promotion_not_tg_live": True,
                }
            ],
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; keep watch-only cancelled rows out of soft support; "
        "focus active non-timing repairs on 1 live row(s): LTFM (LTFM watch_only_brain_uncertain); "
        "keep the remaining post-timing repair subset queued: KLGA"
    )
    assert summary["strict_lane_empty_reason"] == "waiting_strict_review_closeout_thresholds"
    assert summary["strict_review_backlog_rows"] == 2
    assert summary["strict_review_backlog_closed_rows"] == 1
    assert summary["strict_review_backlog_pending_rows"] == 1
    assert summary["strict_review_next_unlocks"] == [
        {
            "class": "soft_money_lane_evidence_wait_10_25_40",
            "decision": "bootstrap_positive_collect_to_10",
            "closed_rows": 1,
            "pending_rows": 1,
            "wins": 1,
            "losses": 0,
            "pnl_usd": 2.4,
            "win_rate": 1.0,
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
            "icaos": ["CYYZ", "EFHK"],
        }
    ]
    assert summary["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert summary["soft_support_next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
        "LTFM (LTFM watch_only_brain_uncertain); keep the remaining post-timing repair subset queued: KLGA"
    )
    assert summary["soft_upstream_money_lane_rows"] == 12
    assert summary["soft_upstream_money_lane_blocked_rows"] == 11
    assert summary["soft_upstream_money_lane_actionable_blocked_rows"] == 9
    assert summary["soft_upstream_money_lane_current_actionable_blocked_rows"] == 4
    assert summary["soft_upstream_money_lane_current_repair_focus_rows"] == 2
    assert summary["soft_upstream_money_lane_current_repair_focus_icaos"] == ["KLGA", "LTFM"]
    assert summary["soft_upstream_money_lane_current_repair_focus_details"] == [
        {
            "icao": "KLGA",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment",
            "paper_timing_label": "too_early_preheat",
        },
        {
            "icao": "LTFM",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
            "paper_timing_label": "entry_window",
        },
    ]
    assert summary["soft_upstream_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["soft_upstream_money_lane_current_live_repair_focus_icaos"] == ["LTFM"]
    assert summary["soft_upstream_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "LTFM",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
            "paper_timing_label": "entry_window",
        }
    ]
    assert summary["soft_upstream_money_lane_actionable_blocker_class_counts"] == {
        "timing": 6,
        "brain": 3,
    }
    assert summary["soft_upstream_money_lane_actionable_reason_group_counts"] == {
        "timing_watch_only:cancelled": 5,
        "watch_only_brain_uncertain": 2,
    }
    assert summary["soft_upstream_money_lane_actionable_timing_counts"] == {
        "watch_only": 5,
        "too_early_preheat": 2,
    }
    assert summary["soft_upstream_money_lane_current_actionable_blocker_class_counts"] == {
        "timing": 3,
        "brain": 1,
    }
    assert summary["soft_upstream_money_lane_current_actionable_reason_group_counts"] == {
        "timing_too_early_preheat:cancelled": 2,
        "no_strategy_bucket_alignment": 1,
        "watch_only_brain_uncertain": 1,
    }
    assert summary["soft_upstream_money_lane_current_actionable_timing_counts"] == {
        "too_early_preheat": 3,
        "entry_window": 1,
    }
    assert summary["soft_upstream_money_lane_current_repair_focus_blocker_class_counts"] == {
        "timing": 1,
        "brain": 1,
    }
    assert summary["soft_upstream_money_lane_current_repair_focus_reason_group_counts"] == {
        "no_strategy_bucket_alignment": 1,
        "watch_only_brain_uncertain": 1,
    }
    assert summary["soft_upstream_money_lane_current_repair_focus_timing_counts"] == {
        "too_early_preheat": 1,
        "entry_window": 1,
    }
    assert summary["soft_upstream_money_lane_current_live_repair_focus_blocker_class_counts"] == {
        "brain": 1,
    }
    assert summary["soft_upstream_money_lane_current_live_repair_focus_reason_group_counts"] == {
        "watch_only_brain_uncertain": 1,
    }
    assert summary["soft_upstream_money_lane_current_live_repair_focus_timing_counts"] == {
        "entry_window": 1,
    }
    assert summary["soft_upstream_money_lane_top_blocker_class"] == "timing"
    assert summary["soft_upstream_money_lane_top_reason_group"] == "timing_watch_only:cancelled"
    assert summary["soft_upstream_money_lane_top_timing_label"] == "watch_only"
    assert summary["soft_upstream_money_lane_current_top_blocker_class"] == "timing"
    assert summary["soft_upstream_money_lane_current_top_reason_group"] == "timing_too_early_preheat:cancelled"
    assert summary["soft_upstream_money_lane_current_top_timing_label"] == "too_early_preheat"
    assert summary["soft_upstream_money_lane_current_repair_focus_top_blocker_class"] == "brain"
    assert summary["soft_upstream_money_lane_current_repair_focus_top_reason_group"] == "no_strategy_bucket_alignment"
    assert summary["soft_upstream_money_lane_current_repair_focus_top_timing_label"] == "entry_window"
    assert summary["soft_upstream_money_lane_current_live_repair_focus_top_blocker_class"] == "brain"
    assert summary["soft_upstream_money_lane_current_live_repair_focus_top_reason_group"] == "watch_only_brain_uncertain"
    assert summary["soft_upstream_money_lane_current_live_repair_focus_top_timing_label"] == "entry_window"
    assert summary["soft_upstream_money_lane_interpretation"] == (
        "Most current money-lane rows are already in watch-only cancelled timing state; "
        "this is a real timing/policy blocker, not a soft-lane accounting bug."
    )


def test_go_no_go_prefers_source_runtime_tail_next_action_over_post_window_queue(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="EFHK",
                strategy="pre_peak_stall_upper_NO",
                permission="paper_sim_weather_supported_soft",
                outcome="paper_pending_truth",
            )
        ],
        soft_support_summary={
            "soft_support_verdict": "wait_more_soft_support_closes",
            "next_action": "keep watch-only cancelled rows out of soft support; queue the post-window repair subset (25 rows: EFHK, EGLC, EPWA, FACT, KATL) before widening soft support",
            "upstream_money_lane_current_live_repair_focus_rows": 0,
            "upstream_money_lane_current_repair_focus_rows": 2,
            "upstream_money_lane_post_window_repair_focus_rows": 25,
            "upstream_money_lane_source_shadowed_quality_focus_rows": 0,
        },
        source_runtime_tail_summary={
            "rows": 13,
            "by_root_cause": {
                "advisory_validation": 2,
                "runtime_source_conflict": 3,
                "weak_runtime_grade": 8,
            },
            "advisory_validation_icaos": ["KMIA", "SBGR"],
            "runtime_source_conflict_icaos": ["WMKK", "WSSS", "ZGSZ"],
            "weak_runtime_grade_icaos": ["CYYZ", "KATL", "KLAX", "KORD", "KSFO", "LEMD", "ZUUU"],
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; repair source-runtime tail first "
        "(13 rows: advisory_validation=2; runtime_source_conflict=3; weak_runtime_grade=8; "
        "focus KMIA, SBGR, WMKK, WSSS, ZGSZ)"
    )


def test_go_no_go_does_not_overprioritize_advisory_shadow_only_tail(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="KBKF",
                strategy="pre_peak_stall_upper_NO",
                permission="paper_sim_weather_supported_soft",
                outcome="paper_pending_truth",
            )
        ],
        soft_support_summary={
            "soft_support_verdict": "wait_more_soft_support_closes",
            "next_action": "keep watch-only cancelled rows out of soft support; queue the post-window repair subset (3 rows: KBKF, KLGA, SBGR) before widening soft support",
            "upstream_money_lane_current_live_repair_focus_rows": 0,
            "upstream_money_lane_current_repair_focus_rows": 0,
            "upstream_money_lane_post_window_repair_focus_rows": 3,
            "upstream_money_lane_source_shadowed_quality_focus_rows": 1,
        },
        source_runtime_tail_summary={
            "rows": 1,
            "by_root_cause": {
                "advisory_shadow_wait": 1,
            },
            "advisory_shadow_icaos": ["KBKF"],
            "advisory_validation_icaos": [],
            "runtime_source_conflict_icaos": [],
            "weak_runtime_grade_icaos": [],
            "actual_stream_repair_icaos": [],
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; keep watch-only cancelled rows out of soft support; "
        "queue the post-window repair subset (3 rows: KBKF, KLGA, SBGR) before widening soft support"
    )


def test_go_no_go_prefers_current_strict_effective_flow_frontier_over_post_window_queue(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="KBKF",
                strategy="pre_peak_stall_upper_NO",
                permission="paper_sim_weather_supported_soft",
                outcome="paper_pending_truth",
            )
        ],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"bucket_alignment": 2, "timing": 8},
        },
        strict_signal_rows=[
            {
                "icao": "KSEA",
                "city": "Seattle",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 68,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-16",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_next_bucket": 62,
                "preflip_primary_bucket": 61,
                "price_context_bucket_delta": -6,
                "price_context_primary_bucket_delta": -7,
                "timing_allowed_failure_class": "strategy_above_candidate_quote_missing",
                "timing_allowed_core_repair_class": "repair_strategy_bucket_quote_before_core_confirmation",
                "timing_allowed_next_repair": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                "entry_price_source": "default_entry_price",
                "entry_price_raw": None,
                "entry_price_defaulted": True,
            },
            {
                "icao": "KSFO",
                "city": "San Francisco",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 66,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-16",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_market_status": "market_watching_candidate",
                "preflip_candidate_next_bucket": 62,
                "preflip_primary_bucket": 61,
                "price_context_bucket_delta": -4,
                "price_context_primary_bucket_delta": -5,
                "timing_allowed_failure_class": "strategy_not_selected_by_preflip_alignment",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "do not repair this paper row first; preflip selected a different strategy bucket",
                "entry_price_source": "strategy_price",
                "entry_price_raw": 0.175,
                "entry_price_defaulted": False,
            },
        ],
        soft_support_summary={
            "soft_support_verdict": "wait_more_soft_support_closes",
            "next_action": "keep watch-only cancelled rows out of soft support; queue the post-window repair subset (18 rows: HKO, KAUS, KBKF, KDAL, KLAX) before widening soft support",
            "upstream_money_lane_current_live_repair_focus_rows": 0,
            "upstream_money_lane_current_repair_focus_rows": 0,
            "upstream_money_lane_post_window_repair_focus_rows": 18,
            "upstream_money_lane_source_shadowed_quality_focus_rows": 0,
        },
        source_runtime_tail_summary={
            "rows": 2,
            "by_root_cause": {"advisory_shadow_wait": 2},
            "advisory_shadow_icaos": ["KBKF", "SAEZ"],
            "advisory_validation_icaos": [],
            "runtime_source_conflict_icaos": [],
            "weak_runtime_grade_icaos": [],
            "actual_stream_repair_icaos": [],
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_icaos"] == ["KSEA", "KSFO"]
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; repair current strict effective-flow frontier first "
        "(2 ICAO(s): KSEA, KSFO; repair classes: strategy_above_candidate_quote_missing_current, "
        "strategy_not_selected_by_preflip_alignment)"
    )


def test_go_no_go_next_action_uses_concrete_strict_flow_worklist_when_available(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"brain": 1},
            "strict_flow_repair_worklist": [
                {
                    "priority": "P1",
                    "repair_class": "active_effective_flow:candidate_bucket_mismatch_current",
                    "affected_icaos": ["RJTT"],
                    "next_action": (
                        "resolve primary-vs-runner candidate selection before strict review; "
                        "strategy already matches primary bucket, but current runner candidate differs"
                    ),
                }
            ],
        },
        strict_signal_rows=[
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "watch_only_brain_uncertain",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-16",
            }
        ],
        soft_support_summary={
            "soft_support_verdict": "wait_more_soft_support_closes",
            "next_action": "keep watch-only cancelled rows out of soft support",
            "upstream_money_lane_current_live_repair_focus_rows": 0,
            "upstream_money_lane_current_repair_focus_rows": 0,
            "upstream_money_lane_post_window_repair_focus_rows": 0,
            "upstream_money_lane_source_shadowed_quality_focus_rows": 0,
        },
        source_runtime_tail_summary={
            "rows": 0,
            "by_root_cause": {},
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; repair current strict effective-flow frontier first "
        "(top repair: active_effective_flow:candidate_bucket_mismatch_current @ RJTT; "
        "resolve primary-vs-runner candidate selection before strict review; strategy already matches primary bucket, "
        "but current runner candidate differs)"
    )


def test_go_no_go_watchlist_keeps_source_shadow_and_replay_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_waiting_near_peak",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_waiting_near_peak_confirmation",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_bucket_hold_market_catchup",
                "current_source_trust": "bucket_hold_watch",
                "paper_timing_label": "waiting_near_peak_confirmation",
                "price_context_diagnostic_class": "strategy_above_candidate",
                "price_context_repair_class": "strategy_above_candidate_late_or_historical",
                "preflip_candidate_next_bucket": 21,
                "preflip_primary_bucket": 21,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_blocked_late",
                "price_context_bucket_delta": -1,
                "price_context_primary_bucket_delta": -1,
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "timing_allowed_failure_class": "other_strict_gate_block",
                "timing_allowed_core_repair_class": "inspect_other_core_gate_block",
                "timing_allowed_next_repair": "inspect blockers before changing any gate",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "recommended_action": "resolve TAF and observed-source divergence against active bucket truth before promotion",
            }
        ],
        telegram_blocker_rows=[],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["source_runtime_flow_block_type"] == "source_context_replay"
    assert row["source_runtime_alert_scope"] == "watch_or_advisory_no_hard_source"
    assert row["source_runtime_replay_priority"] == "P2"
    assert row["source_runtime_recommended_action"] == "resolve TAF and observed-source divergence against active bucket truth before promotion"


def test_go_no_go_post_timing_focus_keeps_source_shadow_from_masking_bucket_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "ZUUU",
                "city": "Chengdu",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_watch_only_brain_uncertain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "preflip_candidate_next_bucket": 34,
                "preflip_primary_bucket": 33,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_confidence_low",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "ZUUU",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "ZUUU",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["source_runtime_flow_block_type"] == "timing_or_truth_wait"
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["post_timing_primary_next_action"] == (
        "do not repair this paper row first; preflip selected a different strategy bucket"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert row["post_timing_deferred_repair_class"] == (
        "strategy_mismatch_deferred_model_quality_probability_surface"
    )
    assert row["post_timing_deferred_repair_next_action"] == (
        "if alignment later matters, refresh the probability surface/model-quality path before treating the row as promotion-ready"
    )
    assert row["telegram_model_quality_only_upstream"] is True
    assert (
        row["telegram_model_quality_only_override_reason"]
        == "price_context_override:strategy_not_selected_by_preflip_alignment"
    )
    assert row["telegram_model_quality_only"] is False
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "strategy_not_selected_by_preflip_alignment": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["ZUUU"]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_upstream_current_icaos"] == [
        "ZUUU"
    ]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_icaos"] == []
    assert payload["summary"]["current_money_lane_watch_model_quality_only_suppressed_current_icaos"] == [
        "ZUUU"
    ]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_suppressed_override_reason_counts"] == {
        "price_context_override:strategy_not_selected_by_preflip_alignment": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_suppressed_post_timing_icaos"] == [
        "ZUUU"
    ]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_suppressed_post_timing_primary_counts"] == {
        "strategy_not_selected_by_preflip_alignment": 1
    }
    assert payload["summary"]["current_money_lane_watch_strategy_not_selected_deferred_repair_icaos"] == [
        "ZUUU"
    ]
    assert payload["summary"]["current_money_lane_watch_strategy_not_selected_deferred_repair_counts"] == {
        "strategy_mismatch_deferred_model_quality_probability_surface": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {}


def test_go_no_go_post_timing_focus_breaks_out_strategy_mismatch_deferred_model_quality_core_probability_fragile(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KORD",
                "city": "Chicago",
                "local_date": "2026-06-13",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "source_advisory_shadow",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "timing_allowed_failure_class": "strategy_not_selected_by_preflip_alignment",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "do not repair this paper row first; preflip selected a different strategy bucket",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KORD",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["post_timing_deferred_repair_class"] == (
        "strategy_mismatch_deferred_model_quality_core_probability_fragile"
    )
    assert row["post_timing_deferred_repair_next_action"] == (
        "if alignment later matters, refresh model/core probability quality first and wait for weather trust to strengthen"
    )
    assert payload["summary"]["current_money_lane_watch_strategy_not_selected_deferred_repair_icaos"] == [
        "KORD"
    ]
    assert payload["summary"]["current_money_lane_watch_strategy_not_selected_deferred_repair_counts"] == {
        "strategy_mismatch_deferred_model_quality_core_probability_fragile": 1
    }


def test_go_no_go_post_timing_focus_breaks_out_runtime_source_background_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-05",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_missing_bucket",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "runtime_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "watch",
                "recommended_action": "restore freshness or keep city suppressed",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "restore freshness or keep city suppressed",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                ],
                "model_quality_only": False,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "source_runtime_repair_after_window"
    assert row["post_timing_primary_next_action"] == "restore freshness or keep city suppressed"
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "source_runtime_repair_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["SBGR"]


def test_go_no_go_post_timing_focus_breaks_out_hard_source_truth_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_blocked_source",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_watch_only",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "LLBG",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
                "recommended_action": "resolve TAF and observed-source divergence against active bucket truth before promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LLBG",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve TAF and observed-source divergence against active bucket truth before promotion",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
                "model_quality_only": False,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "hard_source_truth_conflict_after_window"
    assert row["post_timing_primary_next_action"] == (
        "resolve TAF and observed-source divergence against active bucket truth before promotion"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
        "candidate_core_not_ready",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "hard_source_truth_conflict_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["LLBG"]


def test_go_no_go_current_focus_breaks_out_runtime_source_background_repair_without_timing_mask(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-05",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "brain_source_block_runtime",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_missing_bucket",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "watch_only",
                "city_timing_status": "entry_window",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "runtime_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "watch",
                "recommended_action": "restore freshness or keep city suppressed",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "restore freshness or keep city suppressed",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                ],
                "model_quality_only": False,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "source_runtime_background_repair"
    assert row["control_primary_next_action"] == "restore freshness or keep city suppressed"
    assert row["control_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
    ]
    assert row["post_timing_primary_blocker_class"] == "source_runtime_background_repair"
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
    ]
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "source_runtime_background_repair": 1
    }


def test_go_no_go_current_focus_breaks_out_hard_source_background_repair_without_timing_mask(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EPWA",
                "city": "Warsaw",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "brain_source_block_runtime",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_blocked_source",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "watch_only",
                "city_timing_status": "entry_window",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "EPWA",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "runtime_repair_next_action": "weak_runtime_source_repair: resolve PWS/METAR local-hotspot divergence against observed heating path before promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EPWA",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                ],
                "model_quality_only": False,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "hard_source_background_repair"
    assert row["control_primary_next_action"] == (
        "weak_runtime_source_repair: resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"
    )
    assert row["control_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
    ]
    assert row["post_timing_primary_blocker_class"] == "hard_source_background_repair"
    assert row["post_timing_primary_next_action"] == (
        "weak_runtime_source_repair: resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
    ]
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "hard_source_background_repair": 1
    }


def test_go_no_go_current_focus_enriches_source_blockers_with_root_cause_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "brain_source_block_runtime",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_blocked_source",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "root_cause": "nowcast_conflict",
                "hard_source_diagnostic_components": [
                    "low_observation_trust",
                    "wu_metar_divergence",
                ],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KBKF",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                ],
                "model_quality_only": False,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "hard_source_background_repair"
    assert "source_repair_required" in row["control_secondary_blockers"]
    assert "nowcast_conflict" in row["control_secondary_blockers"]
    assert "low_observation_trust" in row["control_secondary_blockers"]
    assert "wu_metar_divergence" in row["control_secondary_blockers"]
    assert "strategy_core_not_ready" in row["control_secondary_blockers"]


def test_go_no_go_marks_source_first_strategy_without_bucket_for_sbgr(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "strategy_without_bucket",
                "diagnostic_blocker_subclass": "strategy_without_bucket",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_blocked_source",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "weather_brain_gate": "strategy_without_bucket",
                "alignment_reason": "strategy row has no concrete bucket for weather-brain alignment",
                "strategy_bucket_missing_class": "strategy_bucket_missing_trade_gap",
                "preflip_bucket_link_status": "missing_strategy_bucket",
                "price_context_diagnostic_class": "primary_fallback_aligned",
                "price_context_repair_class": "primary_fallback_aligned",
                "source_diagnostic_class": "source_repair_required",
                "source_repair_class": "source_repair_required_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
                "recommended_action": "replay daytime heating against overnight daymax before source promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
                "model_quality_only": False,
                "preflip_model_quality_only": True,
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    summary = payload["summary"]
    assert row["control_primary_blocker_class"] == "hard_source_background_repair"
    assert row["source_first_strategy_without_bucket"] is True
    assert row["source_first_strategy_without_bucket_next_action"] == (
        "repair source/runtime first; only then rebuild the missing strategy bucket and re-evaluate fragile/core blockers"
    )
    assert row["weather_brain_gate"] == "strategy_without_bucket"
    assert row["strategy_bucket_missing_class"] == "strategy_bucket_missing_trade_gap"
    assert row["preflip_bucket_link_status"] == "missing_strategy_bucket"
    assert summary["current_money_lane_watch_source_first_strategy_without_bucket_icaos"] == ["SBGR"]
    assert summary["current_money_lane_watch_source_first_strategy_without_bucket_primary_counts"] == {
        "hard_source_background_repair": 1
    }


def test_go_no_go_current_focus_breaks_out_source_policy_shadow_wait_from_source_context_replay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EFHK",
                "city": "Helsinki",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "EFHK",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "policy_or_shadow_wait",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "restore_policy_coverage_before_nowcast_promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EFHK",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["source_runtime_flow_block_type"] == "source_context_replay"
    assert row["source_runtime_resolution_class"] == "policy_or_shadow_wait"
    assert row["control_primary_blocker_class"] == "timing_policy_shadow_wait"
    assert row["control_primary_next_action"] == (
        "wait for a real local entry window; keep shadow/review-only policy in place until source replay evidence is strong enough"
    )
    assert row["post_timing_primary_blocker_class"] == "source_policy_shadow_wait"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "timing_policy_shadow_wait": 1
    }


def test_go_no_go_current_focus_breaks_out_source_preference_review_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "source",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "UUWW",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["source_runtime_flow_block_type"] == "source_context_replay"
    assert row["source_runtime_resolution_class"] == "source_preference_review_ready"
    assert row["control_primary_blocker_class"] == "source_preference_review_ready_current"
    assert row["control_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["control_secondary_blockers"] == [
        "source_preference_review_ready",
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_current"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "source_preference_review_ready_current": 1
    }


def test_go_no_go_advisory_source_preference_shadow_does_not_mask_core_market_current_focus(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "core_market",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "timing_allowed_failure_class": "core_probability_too_low",
                "timing_allowed_core_repair_class": "core_probability_repair_needed",
                "blockers": ["not_strict_paper", "diagnostic_not_passed", "gate_not_allowed_for_strict_signal"],
            }
        ],
        source_rows=[
            {
                "icao": "EHAM",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "active_lane_exposure": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EHAM",
                "row_state": "review_only",
                "primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                "blockers": [
                    {"blocker": "source_preference_review_ready"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "core_market_confirmation_gap_current"
    assert row["control_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["post_timing_primary_blocker_class"] == "core_market_confirmation_gap_current"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "core_market_confirmation_gap_current": 1
    }


def test_go_no_go_refines_observed_support_refresh_from_generic_source_context_replay(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "core_market",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed", "gate_not_allowed_for_strict_signal"],
            }
        ],
        source_rows=[
            {
                "icao": "EHAM",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_support_refresh_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "active_lane_exposure": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "next_evidence_gate": "refresh_observed_trace_then_rescore_nowcast",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EHAM",
                "row_state": "review_only",
                "primary_next_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "observed_support_refresh_current"
    assert row["control_primary_next_action"] == "resolve nowcast vs observed heating path before Telegram readiness"
    assert row["post_timing_primary_blocker_class"] == "observed_support_refresh_current"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "observed_support_refresh_current": 1
    }


def test_go_no_go_refines_observed_source_split_replay_from_generic_source_context_replay(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "CYYZ",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_source_split_replay_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "active_lane_exposure": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "data_gap_type": "nowcast_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "CYYZ",
                "row_state": "review_only",
                "primary_next_action": "resolve nowcast vs observed heating path before Telegram readiness",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "observed_source_split_replay_current"
    assert row["control_primary_next_action"] == "resolve nowcast vs observed heating path before Telegram readiness"
    assert row["post_timing_primary_blocker_class"] == "observed_source_split_replay_current"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "observed_source_split_replay_current": 1
    }


def test_go_no_go_post_timing_source_preference_review_ready_normalizes_stale_source_repair_blocker(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "data_gap_type": "taf_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_after_window"
    assert row["post_timing_secondary_blockers"] == [
        "source_preference_review_ready",
        "fallback_probability_surface",
        "review_only_low_core_bridge",
        "fragile_weather_context",
        "taf_conflict",
        "taf_vs_observed_conflict",
    ]


def test_go_no_go_watch_only_source_preference_review_ready_with_no_active_exposure_becomes_shadow_wait(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "LLBG",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "active_lane_exposure": False,
                "recommended_action": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "data_gap_type": "taf_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LLBG",
                "row_state": "observe_blocked",
                "primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["post_timing_primary_blocker_class"] == "source_policy_shadow_wait_after_window"
    assert row["post_timing_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "missing_candidate_bucket",
        "taf_conflict",
        "taf_vs_observed_conflict",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "source_policy_shadow_wait_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []


def test_go_no_go_post_timing_source_context_replay_beats_generic_fragile_cluster(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "primary_fallback_aligned",
                "price_context_repair_class": "primary_fallback_aligned_late_or_historical",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "regime_replay_with_timing_context",
                "resolution_class": "nocturnal_daymax_replay_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "nocturnal_daymax_replay_after_window"
    assert row["post_timing_primary_next_action"] == "resolve TAF vs observed heating path before bucket judgment"
    assert row["post_timing_secondary_blockers"] == [
        "source_context_replay",
        "strategy_core_not_ready",
        "fragile_weather_context",
    ]


def test_go_no_go_post_timing_refines_watch_only_observed_source_split_replay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RCSS",
                "city": "Taipei",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "RCSS",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_source_split_replay_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "active_lane_exposure": False,
                "recommended_action": "replay observed-source split against bucket truth",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RCSS",
                "row_state": "observe_blocked",
                "primary_next_action": "replay observed-source split against bucket truth",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "observed_source_split_replay_after_window"
    assert row["post_timing_primary_next_action"] == "replay observed-source split against bucket truth"
    assert row["post_timing_secondary_blockers"] == [
        "source_context_replay",
        "strategy_core_not_ready",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "observed_source_split_replay_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["RCSS"]


def test_go_no_go_post_timing_refines_closeout_replay_before_generic_late_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "diagnostic_blocker_subclass": "timing_late_hold:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "unknown",
                "city_timing_status": "post_close_block",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "LTFM",
                "source_hard_repair_required": False,
                "current_flow_block_type": "closeout_replay",
                "resolution_class": "post_peak_closeout_replay_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "recommended_action": "replay post-peak forecast against official observed bucket",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LTFM",
                "row_state": "observe_blocked",
                "primary_next_action": "replay post-peak forecast against official observed bucket",
                "blockers": [
                    {"blocker": "market_already_moved"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "post_peak_closeout_replay_after_window"
    assert row["post_timing_primary_next_action"] == "replay post-peak forecast against official observed bucket"
    assert row["post_timing_secondary_blockers"] == [
        "market_already_moved",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {}
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []


def test_go_no_go_post_timing_source_repair_required_beats_generic_fragile_cluster(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_blocked_source",
                "current_source_trust": "source_repair_required",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "post_close_block",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KBKF",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "source_runtime_repair_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for fresh in-window context or repair stale observed support before promotion"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
    ]


def test_go_no_go_post_timing_quote_gap_beats_shadow_source_repair_without_runtime_evidence(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KLAX",
                "city": "Los Angeles",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLAX",
                "row_state": "observe_blocked",
                "primary_next_action": "repair price/quote context first; do not promote until the selected strategy bucket is quoted",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "strategy_core_not_ready",
        "core_probability_too_low",
    ]


def test_go_no_go_watch_only_timing_wait_with_no_active_exposure_becomes_shadow_wait(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "OPKC",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "active_lane_exposure": False,
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "root_cause": "late_context_conflict",
                "data_gap_type": "late_context_or_stale_observed_support",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "late_context_conflict"},
                    {"blocker": "late_context_or_stale_observed_support"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["post_timing_primary_blocker_class"] == "source_policy_shadow_wait_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for fresh in-window context or repair stale observed support before promotion"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_repair_required",
        "late_context_conflict",
        "late_context_or_stale_observed_support",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "source_policy_shadow_wait_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []


def test_go_no_go_post_timing_observed_source_split_shadow_wait_stays_out_of_active_repair_queue(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_source_split_replay_required",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "active_lane_exposure": False,
                "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
                "root_cause": "taf_conflict",
                "data_gap_type": "taf_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KBKF",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve TAF vs observed heating path before bucket judgment",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "source_policy_shadow_wait_after_window"
    assert row["post_timing_primary_next_action"] == "resolve TAF vs observed heating path before bucket judgment"
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "source_policy_shadow_wait_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []


def test_go_no_go_current_focus_breaks_out_watch_only_timing_before_generic_telegram_gate_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EDDM",
                "city": "Munich",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "EDDM",
                "source_hard_repair_required": False,
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "keep conditional until source truth sample grows",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EDDM",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["control_primary_next_action"] == (
        "wait for a real local entry window before treating strategy/core/source gaps as current blockers"
    )
    assert row["post_timing_primary_blocker_class"] == "candidate_bucket_not_formed_after_window"
    assert payload["summary"]["current_money_lane_watch_current_primary_counts"] == {
        "timing_watch_only_wait": 1
    }


def test_go_no_go_post_timing_focus_preserves_quote_missing_bucket_repairs(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KSEA",
                "city": "Seattle",
                "local_date": "2026-06-13",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_primary_bucket": 77,
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KSEA",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "strategy_above_candidate_quote_missing_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["KSEA"]


def test_go_no_go_late_lesson_quote_gap_is_not_active_repair_without_missing_candidate_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LFPB",
                "city": "Paris / Le Bourget",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "strategy_decision": "lesson_only",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_late_hold:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "paper_timing_label": "late_hold",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LFPB",
                "row_state": "observe_blocked",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_after_fact_or_late_context"
    assert row["post_timing_primary_blocker_class"] == "timing_after_fact_or_late_context"
    assert row["post_timing_primary_next_action"] == "wait for a fresh in-window row; current row is not a repair target"
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []


def test_go_no_go_post_timing_focus_keeps_quote_missing_ahead_of_fragile_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RCSS",
                "city": "Taipei",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_next_bucket": 26,
                "preflip_primary_bucket": 25,
                "price_context_bucket_delta": -5,
                "price_context_primary_bucket_delta": -6,
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "RCSS",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RCSS",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert row["telegram_model_quality_only"] is False
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "strategy_above_candidate_quote_missing_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["RCSS"]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_icaos"] == []
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {}


def test_go_no_go_post_timing_focus_breaks_out_low_core_bridge_from_probability_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "OPKC",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "recommended_action": "resolve nowcast vs observed heating path before Telegram readiness",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "review_only_low_core_bridge_after_window"
    assert row["post_timing_primary_next_action"] == (
        "keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "review_only_low_core_bridge",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "review_only_low_core_bridge_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["OPKC"]


def test_go_no_go_post_timing_focus_breaks_out_core_probability_fragile_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "ZGSZ",
                "city": "Shenzhen",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "ZGSZ",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["current_repair_allowed"] is False
    assert row["current_repair_scope"] == "wait_for_timing_window"
    assert row["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["post_timing_repair_candidate"] is True
    assert row["post_timing_primary_next_action"] == (
        "keep the row review-only until both core probability and weather trust strengthen after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "core_probability_fragile_review_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["ZGSZ"]


def test_go_no_go_post_timing_focus_keeps_candidate_bucket_missing_ahead_of_low_probability(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "ZBAA",
                "city": "Beijing",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_permission": "paper_watch_only_brain_uncertain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "ZBAA",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "missing_candidate_bucket"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "candidate_bucket_not_formed_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for the selected candidate bucket to form clearly before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "missing_candidate_bucket",
        "core_probability_too_low",
    ]


def test_go_no_go_post_timing_focus_breaks_out_candidate_quote_missing_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "WMKK",
                "city": "Kuala Lumpur",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_watch_only",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "WMKK",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "missing_candidate_price"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "candidate_quote_missing_price_after_window"
    assert row["post_timing_primary_next_action"] == (
        "restore fresh candidate quote coverage before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_probability_too_low",
        "missing_candidate_price",
    ]


def test_go_no_go_post_timing_focus_breaks_out_intraday_pending_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_watch_only",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "truth_bucket_wait",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "intraday_pending_bucket"},
                    {"blocker": "actual_bucket_pending_intraday"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "intraday_bucket_pending_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for the first usable intraday bucket and stronger core probability before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_probability_too_low",
        "intraday_pending_bucket",
        "actual_bucket_pending_intraday",
    ]


def test_go_no_go_post_timing_focus_breaks_out_core_probability_market_confirmation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_watch_only",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RJTT",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "core_probability_market_confirmation_after_window"
    assert row["post_timing_primary_next_action"] == (
        "raise core probability quality and recover core-vs-market confirmation before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]


def test_go_no_go_post_timing_focus_marks_model_quality_core_market_confirmation_gap(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_permission": "paper_watch_only_brain_uncertain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RJTT",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_model_quality_only"] is True
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == (
        "model_quality_core_probability_market_confirmation_after_window"
    )
    assert row["post_timing_primary_next_action"] == (
        "refresh model/core probability quality first and recover core-vs-market confirmation before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "model_quality_core_probability_market_confirmation_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {
        "model_quality_core_probability_market_confirmation_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["RJTT"]


def test_go_no_go_post_timing_focus_preserves_late_bucket_mismatch_before_generic_core_market_confirmation(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "ZUCK",
                "city": "Chongqing",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "bootstrap_or_watch",
                "source_runtime_alert_scope": "watch_or_advisory_no_hard_source",
                "source_runtime_replay_priority": "watch",
                "source_runtime_resolution_class": "source_preference_review_ready",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_late_or_historical",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "ZUCK",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "candidate_bucket_mismatch_late_or_historical"
    assert row["post_timing_primary_next_action"] == (
        "keep review-only until paper strategy bucket matches the selected candidate bucket before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "candidate_bucket_mismatch_late_or_historical": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["ZUCK"]


def test_go_no_go_post_timing_focus_breaks_out_late_context_low_probability_lesson_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "NZWN",
                "city": "Wellington",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "timing_wait",
                "strategy_decision": "lesson_only",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "NZWN",
                "row_state": "observe_blocked",
                "primary_next_action": "inspect core/strategy blockers after the entry window opens",
                "blockers": [
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "late_context_conflict"},
                    {"blocker": "late_context_or_stale_observed_support"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "timing_after_fact_or_late_context"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh in-window row; current row is not a repair target"
    )
    assert row["post_timing_secondary_blockers"] == [
        "core_probability_too_low",
        "late_context_conflict",
        "late_context_or_stale_observed_support",
    ]


def test_go_no_go_timing_wait_clear_to_watch_suppresses_stale_source_context_secondaries(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "NZWN",
                "city": "Wellington",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "timing_wait",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "NZWN",
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "runtime_repair_clearance_verdict": "clear_to_watch",
                "runtime_repair_status": "repair_ready_to_clear_to_watch",
                "recommended_action": "move from repair queue to normal watch/shadow review",
                "runtime_repair_next_action": "move from repair queue to normal watch/shadow review",
                "root_cause": "late_context_conflict",
                "data_gap_type": "late_context_or_stale_observed_support",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "NZWN",
                "row_state": "observe_blocked",
                "primary_next_action": "inspect core/strategy blockers after the entry window opens",
                "blockers": [
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["control_secondary_blockers"] == ["core_probability_too_low"]
    assert row["post_timing_secondary_blockers"] == ["core_probability_too_low"]


def test_go_no_go_timing_wait_clear_to_watch_demotes_source_replay_and_surfaces_core_strategy_after_window(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RPLL",
                "city": "Manila",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "timing_wait",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "RPLL",
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "runtime_repair_clearance_verdict": "clear_to_watch",
                "runtime_repair_status": "cleared_persisted",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "active_lane_exposure": False,
                "recommended_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "root_cause": "late_context_conflict",
                "data_gap_type": "late_context_or_stale_observed_support",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RPLL",
                "row_state": "observe_blocked",
                "primary_next_action": "inspect core/strategy blockers after the entry window opens",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "core_or_strategy_repair_after_window"
    assert row["post_timing_primary_next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_probability_too_low",
    ]


def test_go_no_go_post_timing_focus_breaks_out_model_quality_core_probability_fragile_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KATL",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_model_quality_only"] is True
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "model_quality_core_probability_fragile_after_window"
    assert row["post_timing_primary_next_action"] == (
        "refresh model/core probability quality first; keep the row review-only until fragile weather context also strengthens after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "model_quality_core_probability_fragile_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {
        "model_quality_core_probability_fragile_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["KATL"]


def test_go_no_go_post_timing_focus_keeps_core_market_confirmation_visible_inside_sbgr_core_weather_gap(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["post_timing_primary_next_action"] == (
        "keep the row review-only until both core probability and weather trust strengthen after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
        "fragile_weather_context",
    ]


def test_go_no_go_post_timing_focus_mentions_candidate_core_not_ready_inside_model_quality_gap(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KORD",
                "city": "Chicago",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KORD",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "model_quality_core_probability_fragile_after_window"
    assert row["post_timing_primary_next_action"] == (
        "refresh model/core probability quality first; keep the row review-only until candidate core confidence leaves late/source-blocked context and fragile weather context strengthens after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "candidate_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
    ]


def test_go_no_go_post_timing_focus_marks_fragile_model_quality_probability_surface_gap(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "MMMX",
                "city": "Mexico City",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_after_fact_market_moved",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "post_close_block",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "telegram_model_quality_only_upstream": True,
                "telegram_fallback_probability_surface": True,
                "telegram_fragile_weather_context": True,
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "MMMX",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["post_timing_primary_blocker_class"] == "model_quality_probability_surface_fragile_after_window"
    assert row["post_timing_primary_next_action"] == (
        "refresh the model/Herbie probability surface and keep the row review-only until fragile weather context strengthens after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "model_quality_probability_surface_fragile_after_window": 1
    }


def test_go_no_go_post_timing_focus_breaks_out_core_probability_low_from_fallback_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "HKO",
                "city": "Hong Kong",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "HKO",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
        source_rows=[
            {
                "icao": "HKO",
                "current_flow_block_type": "bootstrap_or_watch",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "recommended_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_model_quality_only"] is True
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "source_policy_shadow_wait_after_window"
    assert row["post_timing_primary_next_action"] == (
        "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_probability_too_low",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "source_policy_shadow_wait_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == []
    assert payload["summary"]["current_money_lane_watch_current_detail_counts"] == {
        "timing_preheat_wait": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_icaos"] == ["HKO"]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_primary_counts"] == {
        "timing_preheat_wait": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_detail_counts"] == {
        "timing_preheat_wait": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_icaos"] == ["HKO"]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {
        "source_policy_shadow_wait_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_pure_timing_wait_icaos"] == []


def test_go_no_go_post_timing_model_quality_probability_surface_beats_generic_core_probability_low(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "CYYZ",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_model_quality_only"] is True
    assert row["post_timing_primary_blocker_class"] == "model_quality_probability_surface_after_window"
    assert row["post_timing_primary_next_action"] == (
        "refresh model/Herbie probability surface before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]


def test_go_no_go_post_timing_focus_breaks_out_model_quality_probability_surface(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_watch_only",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_model_quality_only"] is True
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "model_quality_probability_surface_fragile_after_window"
    assert row["post_timing_primary_next_action"] == (
        "refresh the model/Herbie probability surface and keep the row review-only until fragile weather context strengthens after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "candidate_core_not_ready",
        "fragile_weather_context",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "model_quality_probability_surface_fragile_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {
        "model_quality_probability_surface_fragile_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["OPKC"]


def test_go_no_go_post_timing_focus_breaks_out_fragile_weather_bucket_chase_cluster(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "primary_fallback_aligned",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "fragile_weather_bucket_chase_after_window"
    assert row["post_timing_primary_next_action"] == (
        "do not chase bucket formation while weather context stays fragile; wait for cleaner weather/context before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
    ]
    assert row["preflip_model_quality_only"] is None
    assert row["telegram_preflip_model_quality_only"] is None
    assert row["telegram_model_quality_only"] is False
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "fragile_weather_bucket_chase_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_secondary_blocker_counts"] == {
        "strategy_core_not_ready": 1,
        "fragile_weather_context": 1,
        "missing_candidate_bucket": 1,
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_secondary_blocker_set_counts"] == {
        "strategy_core_not_ready|fragile_weather_context|missing_candidate_bucket": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["SBGR"]


def test_go_no_go_post_timing_source_preference_review_ready_yields_to_fragile_missing_bucket_context(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "primary_fallback_aligned",
                "price_context_repair_class": "primary_fallback_aligned_late_or_historical",
                "price_context_market_status": "no_candidate_bucket",
                "price_context_candidate_bucket_source": "missing_candidate",
                "preflip_candidate_next_bucket": None,
                "weather_brain_gate": "strategy_without_bucket",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "data_gap_type": "taf_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                "blockers": [
                    {"blocker": "source_preference_review_ready"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "fragile_weather_bucket_chase_after_window"
    assert row["post_timing_primary_next_action"] == (
        "do not chase bucket formation while weather context stays fragile and source preference remains review-only; wait for cleaner weather/context before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_preference_review_ready",
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
        "taf_conflict",
        "taf_vs_observed_conflict",
    ]


def test_go_no_go_watch_only_source_preference_review_ready_yields_to_fragile_missing_bucket_context(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "primary_fallback_aligned",
                "price_context_repair_class": "primary_fallback_aligned_late_or_historical",
                "price_context_market_status": "market_already_prices_candidate_high",
                "price_context_candidate_bucket_source": "missing_candidate",
                "preflip_candidate_next_bucket": None,
                "weather_brain_gate": "strategy_without_bucket",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
                "root_cause": "taf_conflict",
                "data_gap_type": "taf_vs_observed_conflict",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve TAF vs observed heating path before bucket judgment",
                "blockers": [
                    {"blocker": "source_preference_review_ready"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["post_timing_primary_blocker_class"] == "fragile_weather_bucket_chase_after_window"
    assert row["post_timing_primary_next_action"] == (
        "do not chase bucket formation while weather context stays fragile and source preference remains review-only; wait for cleaner weather/context before treating the row as promotion-ready"
    )
    assert row["post_timing_secondary_blockers"] == [
        "source_preference_review_ready",
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
        "taf_conflict",
        "taf_vs_observed_conflict",
    ]


def test_go_no_go_post_timing_focus_prefers_core_probability_fragile_review_when_probability_gap_is_explicit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "primary_fallback_aligned",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "preflip_model_quality_only": True,
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["post_timing_primary_next_action"] == (
        "keep the row review-only until both core probability and weather trust strengthen after the window opens"
    )
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_probability_too_low",
        "fragile_weather_context",
        "missing_candidate_bucket",
    ]
    assert payload["summary"]["current_money_lane_watch_post_timing_primary_counts"] == {
        "core_probability_fragile_review_after_window": 1
    }
    assert payload["summary"]["current_money_lane_watch_post_timing_repair_icaos"] == ["SBGR"]
    focus = payload["summary"]["current_money_lane_watch_focus"][0]
    assert focus["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["current_repair_allowed"] is False
    assert row["current_repair_scope"] == "wait_for_timing_window"
    assert row["post_timing_repair_candidate"] is True


def test_go_no_go_does_not_join_mismatched_telegram_strategy_by_icao_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "primary_fallback_aligned",
                "price_context_repair_class": "primary_fallback_aligned",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "telegram_blockers": [],
                "telegram_primary_next_action": None,
                "telegram_row_state": None,
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "CYYZ",
                "local_date": "2026-06-14",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["telegram_blockers"] == []
    assert row["telegram_primary_next_action"] is None
    assert row["post_timing_primary_blocker_class"] == "pure_timing_wait"
    assert row["post_timing_secondary_blockers"] == []


def test_go_no_go_model_quality_only_icaos_exclude_strict_review_gate_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "NZWN",
                "city": "Wellington",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_sim_weather_supported_soft",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "passed",
                "diagnostic_blocker_class": "passed",
                "diagnostic_blocker_subclass": "passed",
                "strict_review_backlog_class": "soft_money_lane_evidence_wait_10_25_40",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "timing_allowed_failure_class": "soft_money_lane_wait_closeout",
                "timing_allowed_core_repair_class": "core_probability_repair_needed",
                "timing_allowed_next_repair": "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion",
                "blockers": ["not_strict_paper", "gate_not_allowed_for_strict_signal"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "NZWN",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "wait for model/core/market state to become active again",
                "model_quality_only": True,
                "blockers": [
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "strict_review_gate_block"
    assert row["telegram_model_quality_only"] is True
    assert payload["summary"]["current_money_lane_watch_current_detail_counts"] == {
        "soft_money_lane_wait_closeout": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_icaos"] == ["NZWN"]
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_primary_counts"] == {
        "strict_review_gate_block": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_current_detail_counts"] == {
        "soft_money_lane_wait_closeout": 1
    }
    assert payload["summary"]["current_money_lane_watch_model_quality_only_icaos"] == []
    assert payload["summary"]["current_money_lane_watch_model_quality_only_post_timing_primary_counts"] == {}


def test_go_no_go_downgrades_p1_when_source_drilldown_marks_no_current_lane_exposure(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": []},
        active_p0_drilldown_summary={"active_p0_icaos": [], "p1_icaos": ["NZWN"]},
        strict_signal_rows=[
            {
                "icao": "NZWN",
                "city": "Wellington",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_sim_weather_supported_soft",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "passed",
                "diagnostic_blocker_class": "passed",
                "diagnostic_blocker_subclass": "passed",
                "strict_review_backlog_class": "soft_money_lane_evidence_wait_10_25_40",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "timing_allowed_failure_class": "soft_money_lane_wait_closeout",
                "timing_allowed_core_repair_class": "core_probability_repair_needed",
                "timing_allowed_next_repair": "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion",
                "blockers": ["not_strict_paper", "gate_not_allowed_for_strict_signal"],
            }
        ],
        source_rows=[
            {
                "icao": "NZWN",
                "source_hard_repair_required": True,
                "active_lane_exposure": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "current_flow_block_type": "hard_source_background_repair",
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "NZWN",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "wait for model/core/market state to become active again",
                "model_quality_only": True,
                "blockers": [
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["NZWN"]
    assert summary["active_p1_icaos"] == []
    assert summary["background_quality_repair_icaos"] == ["NZWN"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["current_money_lane_watch_model_quality_only_current_icaos"] == ["NZWN"]


def test_go_no_go_markdown_surfaces_watchlist_and_source_runtime_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_waiting_near_peak",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_waiting_near_peak_confirmation",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_bucket_hold_market_catchup",
                "current_source_trust": "bucket_hold_watch",
                "paper_timing_label": "waiting_near_peak_confirmation",
                "price_context_diagnostic_class": "strategy_above_candidate",
                "price_context_repair_class": "strategy_above_candidate_late_or_historical",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "timing_allowed_next_repair": "inspect blockers before changing any gate",
                "telegram_row_state": "observe_blocked",
                "telegram_primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "telegram_blockers": ["fallback_probability_surface", "fragile_weather_context"],
                "telegram_fragile_weather_context": True,
                "telegram_fallback_probability_surface": True,
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
                "recommended_action": "resolve TAF and observed-source divergence against active bucket truth before promotion",
            }
        ],
    )

    text = board.render_markdown(payload)
    assert "## Current Money-Lane Watchlist" in text
    assert "`SBGR` `pre_peak_stall_upper_NO` `2026-06-12`" in text
    assert "source_repair=`source_advisory_shadow`" in text
    assert "source_runtime=`source_context_replay`" in text
    assert "fragile_weather=`True`" in text
    assert "fallback_surface=`True`" in text
    assert "Current money-lane watch focus" in text
    assert "control_focus=`timing_waiting_near_peak_confirmation`" in text
    assert "control_next=`wait for near-peak confirmation before treating source/price repairs as current blockers`" in text
    assert "Current money-lane watch post-timing primary counts" in text
    assert "resolve TAF and observed-source divergence against active bucket truth before promotion" in text


def test_go_no_go_reports_strict_effective_flow_timing_or_history_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"timing": 108, "historical_local_date": 51},
        },
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "local_date": "2026-06-09",
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "source",
            },
            {
                "icao": "CYYZ",
                "local_date": "2026-06-08",
                "effective_flow_blocker_class": "historical_local_date",
                "diagnostic_blocker_class": "brain",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_effective_flow_blocker_classes"] == {
        "historical_local_date": 51,
        "timing": 108,
    }
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["status"] == "pass"
    assert "wait for fresh local entry windows" in strict_flow_check["note"]


def test_go_no_go_reports_active_strict_effective_flow_repair_needed(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"brain": 2, "timing": 10},
        },
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-09",
                "strategy": "printed_bucket_market_lag",
                "side": "YES",
                "strategy_bucket": 20,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "sniper_window_watch",
                "city_timing_local_date": "2026-06-09",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "brain",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {"brain": 2}
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "strategy_bucket_not_primary_or_runner": 1
    }
    assert summary["strict_active_effective_flow_icaos"] == ["CYYZ"]
    assert len(summary["strict_active_effective_flow_details"]) == 1
    assert summary["strict_active_effective_flow_details"][0] == {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-06-09",
        "strategy": "printed_bucket_market_lag",
        "side": "YES",
        "strategy_bucket": 20,
        "paper_permission": "paper_blocked_by_weather_brain",
        "city_timing_status": "sniper_window_watch",
        "city_timing_local_date": "2026-06-09",
        "diagnostic_blocker_class": "brain",
        "effective_flow_blocker_class": "brain",
        "refined_repair_class": "strategy_bucket_not_primary_or_runner",
        "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
        "weather_brain_gate": "strategy_contradicts_weather_brain",
        "source_diagnostic_class": "source_advisory_conflict",
        "source_repair_class": None,
        "price_context_diagnostic_class": None,
        "price_context_repair_class": None,
        "price_context_market_status": None,
        "preflip_candidate_next_bucket": None,
        "preflip_primary_bucket": None,
        "price_context_bucket_delta": None,
        "price_context_primary_bucket_delta": None,
        "timing_allowed_failure_class": None,
        "timing_allowed_core_repair_class": None,
        "timing_allowed_next_repair": None,
        "entry_price_source": None,
        "entry_price_raw": None,
        "entry_price_defaulted": None,
    }
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["status"] == "track"
    assert strict_flow_check["current"]["active_repair_classes"] == {
        "strategy_bucket_not_primary_or_runner": 1
    }
    assert "repair listed active effective flow blockers" in strict_flow_check["note"]


def test_go_no_go_treats_observation_effective_flow_as_context_not_active_repair(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"bucket_alignment": 1, "observation": 1, "timing": 5},
        },
        strict_signal_rows=[
            {
                "icao": "VILK",
                "city": "Lucknow",
                "local_date": "2026-07-04",
                "strategy": "confirmed_bucket_lag",
                "side": "YES",
                "strategy_bucket": 34,
                "paper_permission": "paper_blocked_by_signal_state",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "city_timing_tg_allowed": True,
                "city_timing_local_date": "2026-07-04",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
            },
            {
                "icao": "ZUUU",
                "city": "Chengdu",
                "local_date": "2026-07-04",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 34,
                "paper_permission": "paper_observation_candidate",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "city_timing_tg_allowed": True,
                "city_timing_local_date": "2026-07-04",
                "diagnostic_blocker_class": "observation",
                "effective_flow_blocker_class": "observation",
                "diagnostic_blocker_reason_group": "paper_observation_brain_uncertain",
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_effective_flow_blocker_classes"] == {
        "bucket_alignment": 1,
        "observation": 1,
        "timing": 5,
    }
    assert summary["strict_active_effective_flow_blocker_classes"] == {"bucket_alignment": 1}
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "candidate_bucket_mismatch_current": 1
    }
    assert summary["strict_active_effective_flow_icaos"] == ["VILK"]


def test_go_no_go_preserves_refined_bucket_repair_classes_for_active_strict_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"bucket_alignment": 2},
        },
        strict_signal_rows=[
            {
                "icao": "KSEA",
                "city": "Seattle",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 68,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "clean_source",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_next_bucket": 62,
                "preflip_primary_bucket": 61,
                "price_context_bucket_delta": -6,
                "price_context_primary_bucket_delta": -7,
                "timing_allowed_failure_class": "strategy_above_candidate_quote_missing",
                "timing_allowed_core_repair_class": "repair_strategy_bucket_quote_before_core_confirmation",
                "timing_allowed_next_repair": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                "entry_price_source": "default_entry_price",
                "entry_price_raw": None,
                "entry_price_defaulted": True,
            },
            {
                "icao": "KSFO",
                "city": "San Francisco",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 66,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_market_status": "market_watching_candidate",
                "preflip_candidate_next_bucket": 62,
                "preflip_primary_bucket": 61,
                "price_context_bucket_delta": -4,
                "price_context_primary_bucket_delta": -5,
                "timing_allowed_failure_class": "strategy_not_selected_by_preflip_alignment",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "do not repair this paper row first; preflip selected a different strategy bucket",
                "entry_price_source": "strategy_price",
                "entry_price_raw": 0.175,
                "entry_price_defaulted": False,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {"bucket_alignment": 2}
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "strategy_above_candidate_quote_missing_current": 1,
        "strategy_not_selected_by_preflip_alignment": 1,
    }
    assert summary["strict_active_effective_flow_icaos"] == ["KSEA", "KSFO"]
    assert summary["strict_active_effective_flow_details"][0]["refined_repair_class"] == "strategy_above_candidate_quote_missing_current"
    assert summary["strict_active_effective_flow_details"][0]["preflip_candidate_next_bucket"] == 62
    assert summary["strict_active_effective_flow_details"][0]["price_context_bucket_delta"] == -6
    assert summary["strict_active_effective_flow_details"][0]["timing_allowed_next_repair"] == "restore quote coverage for selected strategy-above-runner bucket before strict review"
    assert summary["strict_active_effective_flow_details"][1]["refined_repair_class"] == "strategy_not_selected_by_preflip_alignment"


def test_go_no_go_refines_quarantine_wrapper_to_candidate_bucket_mismatch_when_timing_allows_repair(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"non_actionable_city_quarantine": 1},
        },
        strict_signal_rows=[
            {
                "icao": "EDDM",
                "city": "Munich",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 22,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-17",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "non_actionable_city_quarantine",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_current",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_next_bucket": 29,
                "preflip_primary_bucket": 28,
                "price_context_bucket_delta": 7,
                "price_context_primary_bucket_delta": 6,
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "entry_price_source": "default_entry_price",
                "entry_price_raw": None,
                "entry_price_defaulted": True,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {
        "non_actionable_city_quarantine": 1
    }
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "candidate_bucket_mismatch_current": 1
    }
    assert summary["strict_active_effective_flow_details"][0]["effective_flow_blocker_class"] == (
        "non_actionable_city_quarantine"
    )
    assert summary["strict_active_effective_flow_details"][0]["refined_repair_class"] == (
        "candidate_bucket_mismatch_current"
    )


def test_go_no_go_keeps_quarantine_timing_watch_out_of_active_strict_flow(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"non_actionable_city_quarantine": 1},
        },
        strict_signal_rows=[
            {
                "icao": "HKO",
                "city": "Hong Kong",
                "local_date": "2026-07-04",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 32,
                "paper_permission": "paper_blocked_by_signal_state",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "city_timing_tg_allowed": False,
                "city_timing_local_date": "2026-07-04",
                "strategy_decision": "review_only_city_quarantine",
                "diagnostic_blocker_class": "timing",
                "effective_flow_blocker_class": "non_actionable_city_quarantine",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "weather_brain_gate": "primary_visible_but_brain_uncertain",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_current",
                "price_context_market_status": "market_watching_candidate",
                "preflip_candidate_next_bucket": 33,
                "preflip_primary_bucket": 32,
                "price_context_bucket_delta": 1,
                "timing_allowed_failure_class": None,
                "timing_allowed_core_repair_class": None,
                "timing_allowed_next_repair": None,
                "entry_price_source": "default_entry_price",
                "entry_price_raw": None,
                "entry_price_defaulted": True,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_effective_flow_blocker_classes"] == {
        "non_actionable_city_quarantine": 1
    }
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_repair_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_uses_timing_factors_as_secondary_context_when_bucket_alignment_has_no_telegram_row(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"bucket_alignment": 1},
        },
        strict_signal_rows=[
            {
                "icao": "KLAX",
                "city": "Los Angeles",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 72,
                "paper_permission": "paper_blocked_by_weather_brain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-14",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "brain_strategy_contradicts_weather_brain",
                "effective_flow_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "source_diagnostic_class": "clean_source",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_current",
                "preflip_candidate_next_bucket": 79,
                "preflip_primary_bucket": 78,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_confidence_low",
                "preflip_candidate_core_probability": 0.243735,
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "price_context_bucket_delta": 7,
                "price_context_primary_bucket_delta": 6,
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_failure_factors": [
                    "brain:brain_uncertain",
                    "market:core_probability_too_low",
                    "core_probability_low",
                    "fragile_weather_context",
                    "candidate_bucket_mismatch",
                    "diagnostic:brain",
                    "gate:strategy_contradicts_weather_brain",
                    "missing_raw_price",
                    "permission_not_strict",
                ],
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "entry_price_source": "default_entry_price",
                "entry_price_raw": None,
                "entry_price_defaulted": True,
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            },
        ],
        telegram_blocker_rows=[],
    )

    focus = payload["summary"]["current_money_lane_watch_focus"]
    assert len(focus) == 1
    assert focus[0]["icao"] == "KLAX"
    assert focus[0]["control_primary_blocker_class"] == "strict_review_gate_block"
    assert focus[0]["control_secondary_blockers"] == [
        "core_probability_too_low",
        "fragile_weather_context",
        "fallback_probability_surface",
    ]


def test_go_no_go_current_core_market_yields_to_candidate_bucket_mismatch_when_strict_failure_says_alignment(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 36,
                "paper_permission": "paper_blocked_by_signal_state",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-15",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "effective_flow_blocker_class": "core_market",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_alert_scope": "watch_or_advisory_no_hard_source",
                "source_runtime_replay_priority": "watch",
                "source_runtime_resolution_class": "timing_wait",
                "source_runtime_recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "preflip_candidate_next_bucket": 33,
                "preflip_primary_bucket": 32,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_watch_only",
                "preflip_candidate_core_probability": 0.008235,
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "price_context_bucket_delta": -3,
                "price_context_primary_bucket_delta": -4,
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "blockers": ["not_strict_paper", "diagnostic_not_passed", "gate_not_allowed_for_strict_signal"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "core_market_edge_unconfirmed"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    focus = payload["summary"]["current_money_lane_watch_focus"]
    assert len(focus) == 1
    assert focus[0]["icao"] == "OPKC"
    assert focus[0]["control_primary_blocker_class"] == "candidate_bucket_mismatch_current"
    assert focus[0]["control_primary_next_action"] == (
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
    )
    assert focus[0]["post_timing_primary_blocker_class"] == "candidate_bucket_mismatch_current"

    watch = payload["summary"]["current_money_lane_watchlist"][0]
    assert watch["control_primary_blocker_class"] == "candidate_bucket_mismatch_current"
    assert watch["post_timing_primary_blocker_class"] == "candidate_bucket_mismatch_current"


def test_go_no_go_refines_current_core_market_into_candidate_bucket_mismatch_for_strict_effective_flow(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"core_market": 1},
        },
        strict_signal_rows=[
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 36,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-15",
                "diagnostic_blocker_class": "core_market",
                "effective_flow_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "price_context_market_status": "market_not_pricing_candidate_yet",
                "preflip_candidate_next_bucket": 33,
                "preflip_primary_bucket": 32,
                "price_context_bucket_delta": -3,
                "price_context_primary_bucket_delta": -4,
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                "entry_price_source": "strategy_price",
                "entry_price_raw": 0.06,
                "entry_price_defaulted": False,
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {"core_market": 1}
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "candidate_bucket_mismatch_current": 1
    }
    assert summary["strict_active_effective_flow_icaos"] == ["OPKC"]
    assert summary["strict_active_effective_flow_details"][0]["refined_repair_class"] == (
        "candidate_bucket_mismatch_current"
    )
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["current"]["active_repair_classes"] == {
        "candidate_bucket_mismatch_current": 1
    }


def test_go_no_go_refines_current_core_market_into_quote_coverage_for_strict_effective_flow(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"core_market": 1},
        },
        strict_signal_rows=[
            {
                "icao": "ZUCK",
                "city": "Chongqing",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 36,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-17",
                "diagnostic_blocker_class": "core_market",
                "effective_flow_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_next_bucket": 33,
                "preflip_primary_bucket": 32,
                "price_context_bucket_delta": -3,
                "price_context_primary_bucket_delta": -4,
                "entry_price_source": "strategy_price",
                "entry_price_raw": 0.06,
                "entry_price_defaulted": False,
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "active_flow_repair_needed"
    assert summary["strict_active_effective_flow_blocker_classes"] == {"core_market": 1}
    assert summary["strict_active_effective_flow_repair_classes"] == {
        "strategy_above_candidate_quote_missing_current": 1
    }
    assert summary["strict_active_effective_flow_icaos"] == ["ZUCK"]
    assert summary["strict_active_effective_flow_details"][0]["refined_repair_class"] == (
        "strategy_above_candidate_quote_missing_current"
    )
    strict_flow_check = [row for row in payload["rows"] if row["check"] == "strict_effective_flow"][0]
    assert strict_flow_check["current"]["active_repair_classes"] == {
        "strategy_above_candidate_quote_missing_current": 1
    }


def test_go_no_go_ignores_non_actionable_strategy_without_bucket_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"non_actionable_strategy_without_bucket": 1},
        },
        strict_signal_rows=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "local_date": "2026-06-12",
                "strategy": "thermal_missing_identity",
                "side": "WAIT",
                "strategy_bucket": None,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "sniper_window_watch",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "bucket_alignment",
                "effective_flow_blocker_class": "non_actionable_strategy_without_bucket",
                "diagnostic_blocker_reason_group": "strategy_without_bucket",
                "weather_brain_gate": "strategy_without_bucket",
                "source_diagnostic_class": "source_status_missing",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_ignores_non_actionable_research_strategy_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "by_effective_flow_blocker_class": {"non_actionable_research_strategy": 1},
        },
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 20,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-12",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "non_actionable_research_strategy",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_ignores_non_actionable_repair_focus_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "by_effective_flow_blocker_class": {"non_actionable_repair_focus_decision": 1},
        },
        strict_signal_rows=[
            {
                "icao": "KHOU",
                "city": "Houston",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 82,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-17",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "non_actionable_repair_focus_decision",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "weather_brain_gate": "strategy_without_current_core",
                "source_diagnostic_class": "source_clear_to_watch",
                "strategy_decision": "paper_rehearsal",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_ignores_non_actionable_preflip_not_selected_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "by_effective_flow_blocker_class": {"non_actionable_preflip_not_selected": 1},
        },
        strict_signal_rows=[
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-06-13",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 17,
                "paper_permission": "paper_blocked_by_weather_brain",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-13",
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "non_actionable_preflip_not_selected",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "source_diagnostic_class": "source_advisory_conflict",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_ignores_non_actionable_paper_rehearsal_bucket_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {
                "non_actionable_paper_rehearsal_bucket_mismatch": 2
            },
        },
        strict_signal_rows=[
            {
                "icao": "LFPB",
                "city": "Paris",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "strategy_decision": "paper_rehearsal",
                "side": "NO",
                "strategy_bucket": 23,
                "paper_permission": "paper_blocked_by_signal_state",
                "city_timing_status": "entry_window",
                "city_timing_local_date": "2026-06-15",
                "diagnostic_blocker_class": "core_market",
                "effective_flow_blocker_class": "non_actionable_paper_rehearsal_bucket_mismatch",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_current",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["strict_effective_flow_status"] == "timing_or_historical_only"
    assert summary["strict_active_effective_flow_blocker_classes"] == {}
    assert summary["strict_active_effective_flow_repair_classes"] == {}
    assert summary["strict_active_effective_flow_icaos"] == []
    assert summary["strict_active_effective_flow_details"] == []


def test_go_no_go_passes_validation_window_with_positive_sample(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKSI", outcome="paper_win", pnl=1.0) for _ in range(2)]
    rows += [paper_row(icao="OPKC", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "validation_window"
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"
    assert summary["supported_closed_rows"] == 10
    assert summary["supported_pnl_usd"] == 6.0
    assert summary["supported_win_rate"] == 0.8


def test_go_no_go_fails_edge_window_when_city_concentration_is_too_high(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "edge_window"
    assert summary["go_no_go_verdict"] == "edge_fail_stop"
    assert summary["supported_closed_rows"] == 25
    assert summary["top_icao"] == "KMIA"
    assert summary["top_icao_share"] == 0.8


def test_go_no_go_holds_when_quality_repairs_are_active(tmp_path: Path) -> None:
    rows = [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(12)]
    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["LLBG"], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["LLBG"]},
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "hold_quality_repairs"
    assert summary["active_p0_icaos"] == ["LLBG"]
    assert summary["source_blocked_icaos"] == ["LLBG"]
    assert summary["active_quality_repair_icaos"] == ["LLBG"]


def test_go_no_go_deduplicates_p1_source_repair_by_icao(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["ZBAA"]},
        temp_summary={"source_blocked_icaos": ["ZBAA"]},
    )

    summary = payload["summary"]
    assert summary["active_p1_icaos"] == ["ZBAA"]
    assert summary["source_blocked_icaos"] == ["ZBAA"]
    assert summary["active_quality_repair_icaos"] == ["ZBAA"]
    assert summary["active_quality_repair_count"] == 1
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_holds_on_two_distinct_quality_repairs(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["ZBAA"]},
        temp_summary={"source_blocked_icaos": ["KBKF"]},
    )

    summary = payload["summary"]
    assert summary["active_quality_repair_icaos"] == ["KBKF", "ZBAA"]
    assert summary["active_quality_repair_count"] == 2
    assert summary["go_no_go_verdict"] == "hold_quality_repairs"


def test_go_no_go_keeps_timing_suppressed_p1_as_background_quality_repair(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["KBKF", "OEJN", "RPLL", "SBGR"]},
        city_timing_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-10",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "OEJN",
                "city": "Jeddah",
                "local_date": "2026-06-10",
                "timing_status": "preheat_watch_only",
                "recommended_action": "paper_watch_only_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "RPLL",
                "city": "Manila",
                "local_date": "2026-06-10",
                "timing_status": "late_watch_only",
                "recommended_action": "late_watch_only_no_tg",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-10",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["active_p1_icaos"] == []
    assert summary["timing_suppressed_p1_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["background_quality_repair_icaos"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"
    assert summary["timing_suppressed_p1_details"][0]["scope"] == "timing_suppressed_background_quality_repair"
    quality_check = [row for row in payload["rows"] if row["check"] == "quality_repairs_clear"][0]
    assert quality_check["current"]["timing_suppressed_p1"] == ["KBKF", "OEJN", "RPLL", "SBGR"]
    assert quality_check["status"] == "pass"


def test_go_no_go_uses_source_drilldown_hard_repairs_when_present(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]
    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["KBKF", "EGLC"]},
        source_summary={"hard_source_repair_icaos": ["EGLC"]},
        source_rows=[
            {
                "icao": "EGLC",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
                "source_replay_priority": "P1",
            },
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "P2",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["source_drilldown_present"] is True
    assert summary["source_blocked_icaos"] == ["EGLC"]
    assert summary["legacy_source_blocked_icaos"] == ["EGLC", "KBKF"]
    assert summary["legacy_source_only_icaos"] == ["KBKF"]
    assert summary["legacy_source_block_policy_effect"] == "diagnostic_only_ignored_for_active_repairs_when_source_drilldown_present"
    assert summary["background_source_repair_icaos"] == []
    assert summary["source_replay_watch_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_icaos"] == ["EGLC"]
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_keeps_non_exposed_hard_source_repairs_as_background(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["EGLC", "ZBAA"]},
        source_summary={"hard_source_repair_icaos": ["EGLC", "ZBAA"], "active_lane_source_blocker_icaos": []},
        source_rows=[
            {
                "icao": "EGLC",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            },
            {
                "icao": "ZBAA",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            },
        ],
    )

    summary = payload["summary"]
    assert summary["source_blocked_icaos"] == []
    assert summary["legacy_source_blocked_icaos"] == ["EGLC", "ZBAA"]
    assert summary["legacy_source_only_icaos"] == []
    assert summary["hard_source_repair_icaos"] == ["EGLC", "ZBAA"]
    assert summary["background_source_repair_icaos"] == ["EGLC", "ZBAA"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_source_gap_p0_when_drilldown_marks_no_current_exposure(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["SBGR"], "p1_icaos": []},
        gap_rows=[
            {
                "icao": "SBGR",
                "brain_gaps": ["pending_truth", "taf_conflict_blocks_brain"],
            }
        ],
        temp_summary={"source_blocked_icaos": ["SBGR"]},
        source_summary={"hard_source_repair_icaos": ["SBGR"], "active_lane_source_blocker_icaos": []},
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": True,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["source_blocked_icaos"] == []
    assert summary["source_downgraded_from_p0_icaos"] == ["SBGR"]
    assert summary["background_source_repair_icaos"] == ["SBGR"]
    assert summary["background_quality_repair_icaos"] == ["SBGR"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_source_gap_p0_from_background_hard_source_schema(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["KBKF"], "p1_icaos": []},
        gap_rows=[
            {
                "icao": "KBKF",
                "brain_gaps": ["pending_truth", "taf_observed_source_divergence_blocks_brain"],
            }
        ],
        temp_summary={"source_blocked_icaos": ["KBKF"]},
        source_summary={
            "active_hard_source_repair_icaos": [],
            "background_hard_source_repair_icaos": ["KBKF"],
            "active_lane_source_blocker_icaos": [],
            "source_watch_or_timing_icaos": [],
        },
        source_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": True,
                "active_lane_exposure": False,
                "current_flow_block_type": "hard_source_background_repair",
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["source_blocked_icaos"] == []
    assert summary["background_source_repair_icaos"] == ["KBKF"]
    assert summary["source_downgraded_from_p0_icaos"] == ["KBKF"]
    assert summary["background_quality_repair_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_source_gap_p1_to_replay_watch_when_drilldown_clears_hard_source(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]
    gap_rows = [
        {
            "icao": "KBKF",
            "brain_gaps": ["pending_truth", "taf_conflict_blocks_brain"],
        }
    ]
    paper = tmp_path / "paper.json"
    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    source = tmp_path / "source.json"
    city_timing = tmp_path / "city_timing.json"
    truth = tmp_path / "truth.json"
    attribution = tmp_path / "attribution.json"
    curated = tmp_path / "curated.json"
    wide = tmp_path / "wide.json"
    money_lane = tmp_path / "money_lane.json"
    active_p0_drilldown = tmp_path / "active_p0_drilldown.json"
    write_json(paper, {"summary": {}, "rows": rows})
    write_json(gap, {"summary": {"p0_icaos": [], "p1_icaos": ["KBKF"]}, "rows": gap_rows})
    write_json(temp, {"summary": {"source_blocked_icaos": ["KBKF"]}, "rows": []})
    write_json(
        source,
        {
            "summary": {"hard_source_repair_icaos": []},
            "rows": [
                {
                    "icao": "KBKF",
                    "source_hard_repair_required": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_priority": "P2",
                }
            ],
        },
    )
    write_json(city_timing, {"summary": {}, "rows": []})
    write_json(truth, {"summary": {"quality": "waiting_for_truth", "scored_snapshots": 0, "usable_hit_rate": None}, "rows": []})
    write_json(attribution, {"summary": {"paper_pnl_usd": -2000.0}, "rows": []})
    write_json(curated, {"summary": {"paper_pnl_usd": 700.0}, "rows": []})
    write_json(wide, {"summary": {"paper_pnl_usd": -2500.0}, "rows": []})
    write_json(money_lane, {"summary": {"money_candidate_strategies": ["pre_peak_stall_upper_NO"]}, "rows": []})
    write_json(active_p0_drilldown, {"summary": {}, "rows": []})

    payload = board.build_payload(
        paper_json=paper,
        gap_json=gap,
        temp_json=temp,
        source_drilldown_json=source,
        active_p0_drilldown_json=active_p0_drilldown,
        city_timing_json=city_timing,
        truth_json=truth,
        attribution_json=attribution,
        curated_json=curated,
        wide_json=wide,
        money_lane_json=money_lane,
        generated_at_utc="2026-06-07T08:30:00+00:00",
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["KBKF"]
    assert summary["active_p1_icaos"] == []
    assert summary["legacy_source_only_icaos"] == ["KBKF"]
    assert summary["source_downgraded_from_p1_icaos"] == ["KBKF"]
    assert summary["source_replay_watch_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_uses_source_watch_or_timing_summary_for_replay_watch(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": [], "p1_icaos": ["KBKF"]},
        gap_rows=[
            {
                "icao": "KBKF",
                "brain_gaps": ["pending_truth", "taf_observed_source_divergence_blocks_brain"],
            }
        ],
        temp_summary={"source_blocked_icaos": ["KBKF"]},
        source_summary={
            "active_hard_source_repair_icaos": [],
            "background_hard_source_repair_icaos": [],
            "active_lane_source_blocker_icaos": [],
            "source_watch_or_timing_icaos": ["KBKF"],
        },
        source_rows=[
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "active_lane_exposure": False,
            }
        ],
    )

    summary = payload["summary"]
    assert summary["raw_active_p1_icaos"] == ["KBKF"]
    assert summary["active_p1_icaos"] == []
    assert summary["source_replay_watch_icaos"] == ["KBKF"]
    assert summary["source_downgraded_from_p1_icaos"] == ["KBKF"]
    assert summary["background_quality_repair_icaos"] == ["KBKF"]
    assert summary["active_quality_repair_count"] == 0


def test_go_no_go_prefers_active_p0_drilldown_over_gap_summary(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["EGLC"], "p1_icaos": []},
        source_summary={},
        active_p0_drilldown_summary={
            "active_p0_icaos": [],
            "p1_icaos": ["EGLC"],
        },
        active_p0_drilldown_rows=[
            {"icao": "EGLC", "diagnostic_lane": "bucket_vision_gap", "next_repair": "repair_primary_quote_coverage", "severity": "P1"}
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["raw_active_p1_icaos"] == ["EGLC"]
    assert summary["active_p1_icaos"] == ["EGLC"]
    assert summary["active_p0_by_diagnostic_lane"] == {}
    assert summary["active_p0_top_repairs"] == []
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_active_p0_lane_summary_uses_only_live_p0_rows(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["EFHK"], "p1_icaos": ["EGLC"]},
        active_p0_drilldown_summary={"active_p0_icaos": ["EFHK"], "p1_icaos": ["EGLC"]},
        active_p0_drilldown_rows=[
            {"icao": "EFHK", "diagnostic_lane": "bucket_vision_gap", "next_repair": "repair_primary_quote_coverage", "severity": "P0"},
            {"icao": "EGLC", "diagnostic_lane": "bucket_vision_gap", "next_repair": "repair_primary_quote_coverage", "severity": "P1"},
            {"icao": "KSFO", "diagnostic_lane": "quality_watch", "next_repair": "restore_weather_variable_inputs_or_mark_explanation_incomplete", "severity": "P1"},
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == ["EFHK"]
    assert summary["active_p1_icaos"] == ["EGLC"]
    assert summary["active_p0_by_diagnostic_lane"] == {"bucket_vision_gap": 1}
    assert summary["active_p0_top_repairs"] == [
        {"icao": "EFHK", "lane": "bucket_vision_gap", "next_repair": "repair_primary_quote_coverage", "severity": "P0"}
    ]


def test_go_no_go_downgrades_source_gap_p0_to_replay_watch_when_bootstrap_only(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["SBGR"], "p1_icaos": []},
        gap_rows=[
            {
                "icao": "SBGR",
                "brain_gaps": ["pending_truth", "taf_observed_source_divergence_blocks_brain"],
            }
        ],
        temp_summary={"source_blocked_icaos": ["SBGR"]},
        source_summary={
            "active_hard_source_repair_icaos": [],
            "background_hard_source_repair_icaos": [],
            "active_lane_source_blocker_icaos": [],
            "source_watch_or_timing_icaos": ["SBGR"],
        },
        source_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "active_lane_exposure": False,
                "current_lane_exposure_state": "no_current_lane_exposure",
                "current_flow_block_type": "bootstrap_or_watch",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["source_blocked_icaos"] == []
    assert summary["source_replay_watch_icaos"] == ["SBGR"]
    assert summary["source_downgraded_from_p0_icaos"] == ["SBGR"]
    assert summary["background_quality_repair_icaos"] == ["SBGR"]
    assert summary["current_money_lane_watch_icaos"] == []
    assert summary["current_money_lane_watch_zero_reason"] == "upstream_source_replay_watch_before_strict_row"
    assert summary["current_money_lane_watch_zero_upstream_icaos"] == ["SBGR"]
    assert summary["current_money_lane_watch_zero_next_action"] == (
        "repair source replay and candidate-bucket formation before expecting strict current money-lane watch rows"
    )
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_historical_preheat_p0_to_background_quality_repair(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["VILK"], "p1_icaos": []},
        active_p0_drilldown_summary={"active_p0_icaos": ["VILK"], "p1_icaos": []},
        active_p0_drilldown_rows=[
            {
                "icao": "VILK",
                "diagnostic_lane": "weather_reasoning_conflict",
                "next_repair": "refresh_probability_surface",
                "severity": "P0",
            }
        ],
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_effective_flow_blocker_class": {"historical_local_date": 1},
        },
        strict_signal_rows=[
            {
                "icao": "VILK",
                "local_date": "2026-06-08",
                "effective_flow_blocker_class": "historical_local_date",
                "diagnostic_blocker_class": "brain",
                "city_timing_status": "preheat_wait",
            }
        ],
        city_timing_rows=[
            {
                "icao": "VILK",
                "local_time": "2026-06-14T01:08:48+05:30",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["historical_timing_suppressed_p0_icaos"] == ["VILK"]
    assert summary["background_quality_repair_icaos"] == ["VILK"]
    assert summary["active_p0_by_diagnostic_lane"] == {}
    assert summary["active_p0_top_repairs"] == []
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_model_quality_only_non_money_lane_p0(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(6)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(6)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["VILK"], "p1_icaos": []},
        active_p0_drilldown_summary={"active_p0_icaos": ["VILK"], "p1_icaos": []},
        active_p0_drilldown_rows=[
            {
                "icao": "VILK",
                "diagnostic_lane": "surface_too_broad",
                "next_repair": "keep_uncertain_until_surface_concentrates",
                "severity": "P0",
                "model_quality_only": True,
                "strategy_inputs_used": False,
                "market_inputs_used": False,
            }
        ],
        strict_signal_rows=[
            {
                "icao": "VILK",
                "local_date": "2026-06-14",
                "strategy": "printed_bucket_market_lag_v2",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "timing",
                "effective_flow_blocker_class": "timing",
            },
            {
                "icao": "VILK",
                "local_date": "2026-06-08",
                "strategy": "post_peak_upper_NO",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "historical_local_date",
                "city_timing_status": "preheat_wait",
            },
        ],
        city_timing_rows=[
            {
                "icao": "VILK",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["model_quality_only_suppressed_p0_icaos"] == ["VILK"]


def test_go_no_go_downgrades_model_quality_only_timing_p0_to_background(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKSI", outcome="paper_loss", pnl=-1.0) for _ in range(4)]

    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["KATL"], "p1_icaos": []},
        active_p0_drilldown_summary={"active_p0_icaos": ["KATL"], "p1_icaos": []},
        active_p0_drilldown_rows=[
            {
                "icao": "KATL",
                "diagnostic_lane": "quality_watch",
                "next_repair": "keep_uncertain_until_surface_concentrates",
                "severity": "P0",
                "model_quality_only": True,
                "strategy_inputs_used": False,
                "market_inputs_used": False,
            }
        ],
        strict_signal_rows=[
            {
                "icao": "KATL",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "timing",
                "effective_flow_blocker_class": "timing",
                "city_timing_status": "post_close_block",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["model_quality_only_timing_only_suppressed_p0_icaos"] == ["KATL"]
    assert summary["background_quality_repair_icaos"] == ["KATL"]
    assert summary["active_quality_repair_count"] == 0
    assert summary["go_no_go_verdict"] == "validation_pass_so_far"


def test_go_no_go_downgrades_timing_suppressed_preflip_not_selected_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        gap_summary={"p0_icaos": ["KDAL", "KHOU"], "p1_icaos": []},
        active_p0_drilldown_summary={"active_p0_icaos": ["KDAL", "KHOU"], "p1_icaos": []},
        active_p0_drilldown_rows=[
            {
                "icao": "KDAL",
                "diagnostic_lane": "upper_no_quality_gap",
                "next_repair": "refresh current core confirmation",
                "severity": "P0",
                "model_quality_only": False,
                "strategy_inputs_used": True,
                "market_inputs_used": True,
            },
            {
                "icao": "KHOU",
                "diagnostic_lane": "upper_no_quality_gap",
                "next_repair": "refresh current core confirmation",
                "severity": "P0",
                "model_quality_only": False,
                "strategy_inputs_used": True,
                "market_inputs_used": True,
            },
        ],
        strict_signal_rows=[
            {
                "icao": "KDAL",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "non_actionable_preflip_not_selected",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "city_timing_status": "sniper_window_watch",
            },
            {
                "icao": "KHOU",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "city_timing_status": "preheat_wait",
            },
        ],
        city_timing_rows=[
            {
                "icao": "KDAL",
                "timing_status": "sniper_window_watch",
                "recommended_action": "wait_watch_window",
                "tg_timing_allowed": False,
            },
            {
                "icao": "KHOU",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["active_p0_icaos"] == []
    assert summary["preflip_not_selected_timing_suppressed_p0_icaos"] == ["KDAL", "KHOU"]
    assert summary["background_quality_repair_icaos"] == ["KDAL", "KHOU"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"


def test_go_no_go_watchlist_does_not_drop_current_money_lane_rows_due_to_small_limit(tmp_path: Path) -> None:
    strict_rows = []
    telegram_rows = []
    for idx in range(21):
        icao = f"K{idx:03d}"
        strict_rows.append(
            {
                "icao": icao,
                "city": f"City {idx}",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        )
        telegram_rows.append(
            {
                "icao": icao,
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                ],
            }
        )

    strict_rows.append(
        {
            "icao": "SBGR",
            "city": "Sao Paulo",
            "local_date": "2026-06-14",
            "strategy": "pre_peak_stall_upper_NO",
            "paper_permission": "paper_blocked_by_signal_state",
            "strict_paper_signal_candidate": False,
            "effective_flow_blocker_class": "timing",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
            "strict_review_backlog_class": "not_passed_diagnostic",
            "current_brain_verdict": "brain_uncertain",
            "current_source_trust": "low_or_watch_weather_trust",
            "paper_timing_label": "watch_only",
            "city_timing_status": "preheat_wait",
            "price_context_diagnostic_class": "primary_fallback_aligned",
            "price_context_repair_class": "primary_fallback_aligned",
            "source_diagnostic_class": "source_advisory_conflict",
            "source_repair_class": "source_advisory_shadow",
            "blockers": ["not_strict_paper", "diagnostic_not_passed"],
        }
    )
    telegram_rows.append(
        {
            "icao": "SBGR",
            "row_state": "observe_blocked",
            "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
            "model_quality_only": False,
            "blockers": [
                {"blocker": "not_active_pre_flip_shape"},
                {"blocker": "signal_state_not_active"},
                {"blocker": "not_in_entry_window"},
                {"blocker": "strategy_core_not_ready"},
                {"blocker": "fragile_weather_context"},
                {"blocker": "missing_candidate_bucket"},
            ],
        }
    )

    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=strict_rows,
        telegram_blocker_rows=telegram_rows,
    )

    summary = payload["summary"]
    assert "SBGR" in summary["current_money_lane_watch_icaos"]
    matched = next(row for row in summary["current_money_lane_watchlist"] if row["icao"] == "SBGR")
    assert matched["post_timing_primary_blocker_class"] == "fragile_weather_bucket_chase_after_window"


def test_go_no_go_counts_only_money_lane_rows_for_verdict(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="KMIA", strategy="pre_peak_stall_upper_NO", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="RKPK", strategy="confirmed_bucket_lag", outcome="paper_win", pnl=1.0) for _ in range(2)]
    rows += [paper_row(icao="RKSI", strategy="yes_ladder_hot", outcome="paper_win", pnl=1.0) for _ in range(8)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["supported_rows_all"] == 14
    assert summary["supported_closed_rows_all"] == 14
    assert summary["supported_closed_rows"] == 6
    assert summary["research_supported_rows"] == 8
    assert summary["research_supported_closed_rows"] == 8
    assert summary["go_no_go_verdict"] == "wait_more_supported_closes"
    assert summary["money_lane_strategies"] == ["confirmed_bucket_lag", "pre_peak_stall_upper_NO"]


def test_go_no_go_post_timing_after_fact_beats_generic_fragile_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KDAL",
                "city": "Dallas / Love Field",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "sniper_window_watch",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KDAL",
                "row_state": "observe_blocked",
                "primary_next_action": "wait for fresh in-window context or repair stale observed support before promotion",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "market_already_moved"},
                ],
            }
        ],
    )

    row = next(item for item in payload["summary"]["current_money_lane_watchlist"] if item["icao"] == "KDAL")
    assert row["control_primary_blocker_class"] == "timing_watch_only_wait"
    assert row["post_timing_primary_blocker_class"] == "timing_after_fact_or_late_context"
    assert row["post_timing_primary_next_action"] == "wait for a fresh in-window row; current row is not a repair target"


def test_go_no_go_post_timing_quote_gap_beats_review_only_low_core_bridge(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_late_or_historical",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "EHAM",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "model_quality_only": False,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = next(item for item in payload["summary"]["current_money_lane_watchlist"] if item["icao"] == "EHAM")
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
    )


def test_go_no_go_post_timing_non_actionable_defaulted_quote_gap_defers_to_review_only_bridge(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_watch_only:cancelled",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "watch_only",
                "city_timing_status": "preheat_wait",
                "price_diagnostic_class": "defaulted_price",
                "price_relevance_class": "non_actionable:defaulted_price",
                "price_required_for_strict_watch": False,
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "source_diagnostic_class": "source_advisory_conflict",
                "source_repair_class": "source_advisory_shadow",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "row_state": "review_only",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = next(item for item in payload["summary"]["current_money_lane_watchlist"] if item["icao"] == "SAEZ")
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "review_only_low_core_bridge_after_window"
    assert row["post_timing_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )


def test_go_no_go_watchlist_includes_price_context_bucket_fields(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "strict_paper_signal_candidate": False,
                "paper_timing_label": "entry_window",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "watch_only_brain_uncertain:primary_visible_but_brain_uncertain",
                "blockers": ["diagnostic_not_passed"],
                "strategy_bucket": 27,
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "price_context_candidate_bucket": 28,
                "price_context_primary_bucket": 27,
                "price_context_strategy_alignment_bucket": 27,
                "price_context_candidate_bucket_source": "runner_next",
                "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                "price_context_market_status": "market_watching_candidate",
                "price_context_bucket_delta": 1,
                "price_context_primary_bucket_delta": 0,
                "preflip_candidate_next_bucket": 28,
                "preflip_primary_bucket": 27,
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": (
                    "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                ),
                "telegram_blockers": ["strategy_core_not_ready", "core_market_not_confirming_strategy"],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["icao"] == "RJTT"
    assert row["control_primary_blocker_class"] == "candidate_bucket_mismatch_current"
    assert row["strategy_bucket"] == 27
    assert row["price_context_candidate_bucket"] == 28
    assert row["price_context_primary_bucket"] == 27
    assert row["price_context_strategy_alignment_bucket"] == 27
    assert row["price_context_candidate_bucket_source"] == "runner_next"
    assert row["price_context_candidate_bucket_link_status"] == "primary_fallback_mismatch"
    assert row["price_context_market_status"] == "market_watching_candidate"
    assert row["price_context_bucket_delta"] == 1
    assert row["price_context_primary_bucket_delta"] == 0
