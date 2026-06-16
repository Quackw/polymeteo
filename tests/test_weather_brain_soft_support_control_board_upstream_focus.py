from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_soft_support_control_board_fixtures import build_payload as build


def test_soft_support_explains_zero_lane_from_upstream_money_lane_blockers(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "permission": "paper_blocked_by_signal_state",
                "soft_reason": "",
                "paper_timing_label": "watch_only",
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 5,
            "paper_money_lane_blocked_rows": 5,
            "paper_money_lane_actionable_blocked_rows": 4,
            "paper_money_lane_current_actionable_blocked_rows": 2,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["LTFM"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "LTFM",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
                    "paper_timing_label": "entry_window",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["LTFM"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "LTFM",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
                    "paper_timing_label": "entry_window",
                }
            ],
            "paper_money_lane_post_window_repair_focus_rows": 2,
            "paper_money_lane_post_window_repair_focus_icaos": ["KLGA", "SBGR"],
            "paper_money_lane_post_window_repair_focus_details": [
                {
                    "icao": "KLGA",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "too_early_preheat",
                    "post_window_repair_class": "strategy_mismatch_deferred_model_quality_probability_surface",
                },
                {
                    "icao": "SBGR",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "too_early_preheat",
                    "post_window_repair_class": "model_quality_core_probability_fragile_after_window",
                },
            ],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"timing": 3, "brain": 1},
            "by_money_lane_actionable_reason_group": {"timing_watch_only:cancelled": 3, "watch_only_brain_uncertain": 1},
            "by_money_lane_actionable_timing": {"watch_only": 3, "too_early_preheat": 1},
            "by_money_lane_current_actionable_blocker_class": {"timing": 1, "brain": 1},
            "by_money_lane_current_actionable_reason_group": {
                "timing_too_early_preheat:cancelled": 1,
                "watch_only_brain_uncertain": 1,
            },
            "by_money_lane_current_actionable_timing": {"too_early_preheat": 1, "entry_window": 1},
            "by_money_lane_current_repair_focus_blocker_class": {"brain": 1},
            "by_money_lane_current_repair_focus_reason_group": {"watch_only_brain_uncertain": 1},
            "by_money_lane_current_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_current_live_repair_focus_blocker_class": {"brain": 1},
            "by_money_lane_current_live_repair_focus_reason_group": {"watch_only_brain_uncertain": 1},
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_post_window_repair_focus_class": {
                "strategy_mismatch_deferred_model_quality_probability_surface": 1,
                "model_quality_core_probability_fragile_after_window": 1,
            },
            "by_money_lane_post_window_repair_focus_reason_group": {
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 1,
                "after_fact_market_already_moved": 1,
            },
            "by_money_lane_post_window_repair_focus_timing": {"too_early_preheat": 2},
        },
    )

    summary = payload["summary"]
    assert summary["soft_supported_rows"] == 0
    assert summary["verdict"] == "wait_more_soft_support_closes"
    assert summary["soft_zero_reason"] == "upstream_money_lane_rows_blocked_before_soft_support"
    assert summary["upstream_money_lane_rows"] == 5
    assert summary["upstream_money_lane_blocked_rows"] == 5
    assert summary["upstream_money_lane_actionable_blocked_rows"] == 4
    assert summary["upstream_money_lane_current_actionable_blocked_rows"] == 2
    assert summary["upstream_money_lane_current_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_current_repair_focus_icaos"] == ["LTFM"]
    assert summary["current_repair_focus_rows"] == 1
    assert summary["current_repair_focus_icaos"] == ["LTFM"]
    assert payload["upstream_money_lane_current_repair_focus_rows"] == 1
    assert payload["upstream_money_lane_current_repair_focus_icaos"] == ["LTFM"]
    assert payload["current_repair_focus_rows"] == 1
    assert payload["current_repair_focus_icaos"] == ["LTFM"]
    assert summary["upstream_money_lane_current_repair_focus_details"] == [
        {
            "icao": "LTFM",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
            "paper_timing_label": "entry_window",
        }
    ]
    assert summary["upstream_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_current_live_repair_focus_icaos"] == ["LTFM"]
    assert summary["current_live_repair_focus_rows"] == 1
    assert summary["current_live_repair_focus_icaos"] == ["LTFM"]
    assert payload["upstream_money_lane_current_live_repair_focus_rows"] == 1
    assert payload["upstream_money_lane_current_live_repair_focus_icaos"] == ["LTFM"]
    assert payload["current_live_repair_focus_rows"] == 1
    assert payload["current_live_repair_focus_icaos"] == ["LTFM"]
    assert summary["upstream_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "LTFM",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
            "paper_timing_label": "entry_window",
        }
    ]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 2
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == ["KLGA", "SBGR"]
    assert summary["post_window_repair_focus_rows"] == 2
    assert summary["post_window_repair_focus_icaos"] == ["KLGA", "SBGR"]
    assert payload["upstream_money_lane_post_window_repair_focus_rows"] == 2
    assert payload["upstream_money_lane_post_window_repair_focus_icaos"] == ["KLGA", "SBGR"]
    assert payload["post_window_repair_focus_rows"] == 2
    assert payload["post_window_repair_focus_icaos"] == ["KLGA", "SBGR"]
    assert summary["upstream_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KLGA",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "strategy_mismatch_deferred_model_quality_probability_surface",
        },
        {
            "icao": "SBGR",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "model_quality_core_probability_fragile_after_window",
        },
    ]
    assert summary["upstream_money_lane_zero_reason"] is None
    assert summary["upstream_money_lane_actionable_blocker_class_counts"] == {"timing": 3, "brain": 1}
    assert summary["upstream_money_lane_actionable_reason_group_counts"] == {
        "timing_watch_only:cancelled": 3,
        "watch_only_brain_uncertain": 1,
    }
    assert summary["upstream_money_lane_actionable_timing_counts"] == {
        "watch_only": 3,
        "too_early_preheat": 1,
    }
    assert summary["upstream_money_lane_current_actionable_blocker_class_counts"] == {"timing": 1, "brain": 1}
    assert summary["upstream_money_lane_current_actionable_reason_group_counts"] == {
        "timing_too_early_preheat:cancelled": 1,
        "watch_only_brain_uncertain": 1,
    }
    assert summary["upstream_money_lane_current_actionable_timing_counts"] == {
        "too_early_preheat": 1,
        "entry_window": 1,
    }
    assert summary["upstream_money_lane_current_repair_focus_blocker_class_counts"] == {"brain": 1}
    assert summary["upstream_money_lane_current_repair_focus_reason_group_counts"] == {
        "watch_only_brain_uncertain": 1
    }
    assert summary["upstream_money_lane_current_repair_focus_timing_counts"] == {
        "entry_window": 1
    }
    assert summary["upstream_money_lane_current_live_repair_focus_blocker_class_counts"] == {"brain": 1}
    assert summary["upstream_money_lane_current_live_repair_focus_reason_group_counts"] == {
        "watch_only_brain_uncertain": 1
    }
    assert summary["upstream_money_lane_current_live_repair_focus_timing_counts"] == {
        "entry_window": 1
    }
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {
        "strategy_mismatch_deferred_model_quality_probability_surface": 1,
        "model_quality_core_probability_fragile_after_window": 1,
    }
    assert summary["upstream_money_lane_post_window_repair_focus_reason_group_counts"] == {
        "no_strategy_bucket_alignment_and_core_market_not_confirming": 1,
        "after_fact_market_already_moved": 1,
    }
    assert summary["upstream_money_lane_post_window_repair_focus_timing_counts"] == {
        "too_early_preheat": 2
    }
    assert "KLGA, SBGR" in summary["next_action"]
    assert summary["upstream_money_lane_top_blocker_class"] == "timing"
    assert summary["upstream_money_lane_top_reason_group"] == "timing_watch_only:cancelled"
    assert summary["upstream_money_lane_top_timing_label"] == "watch_only"
    assert summary["upstream_money_lane_current_top_blocker_class"] == "brain"
    assert summary["upstream_money_lane_current_top_reason_group"] == "timing_too_early_preheat:cancelled"
    assert summary["upstream_money_lane_current_top_timing_label"] == "entry_window"
    assert summary["upstream_money_lane_current_repair_focus_top_blocker_class"] == "brain"
    assert summary["upstream_money_lane_current_repair_focus_top_reason_group"] == "watch_only_brain_uncertain"
    assert summary["upstream_money_lane_current_repair_focus_top_timing_label"] == "entry_window"
    assert summary["upstream_money_lane_current_live_repair_focus_top_blocker_class"] == "brain"
    assert summary["upstream_money_lane_current_live_repair_focus_top_reason_group"] == "watch_only_brain_uncertain"
    assert summary["upstream_money_lane_current_live_repair_focus_top_timing_label"] == "entry_window"
    assert summary["upstream_money_lane_interpretation"] == (
        "Most current money-lane rows are already in watch-only cancelled timing state; "
        "this is a real timing/policy blocker, not a soft-lane accounting bug."
    )
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
        "LTFM (LTFM watch_only_brain_uncertain); keep the remaining post-timing repair subset queued: KLGA, SBGR"
    )


def test_soft_support_refines_source_context_replay_when_source_preference_review_is_ready(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["UUWW"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "UUWW",
                    "local_date": "2026-06-15",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["UUWW"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "UUWW",
                    "local_date": "2026-06-15",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
        },
        source_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "UUWW",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "source_preference_review_ready_current",
        }
    ]
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing operator review/repair work on 1 live row(s): "
        "UUWW (UUWW source_preference_review_ready_current)"
    )


def test_soft_support_refines_source_context_replay_when_observed_support_refresh_is_required(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["EHAM"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "EHAM",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["EHAM"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "EHAM",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
        },
        source_rows=[
            {
                "icao": "EHAM",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_support_refresh_required",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "EHAM",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "observed_support_refresh_current",
        }
    ]
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
        "EHAM (EHAM observed_support_refresh_current)"
    )


def test_soft_support_refines_source_context_replay_when_observed_source_split_replay_is_required(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["CYYZ"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["CYYZ"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "source_context_replay",
                }
            ],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "paper_money_lane_source_shadowed_quality_focus_rows": 0,
            "paper_money_lane_source_shadowed_quality_focus_icaos": [],
            "paper_money_lane_source_shadowed_quality_focus_details": [],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"timing": 1},
            "by_money_lane_actionable_reason_group": {"after_fact_market_already_moved": 1},
            "by_money_lane_actionable_timing": {"entry_window": 1},
            "by_money_lane_current_actionable_blocker_class": {"timing": 1},
            "by_money_lane_current_actionable_reason_group": {"after_fact_market_already_moved": 1},
            "by_money_lane_current_actionable_timing": {"entry_window": 1},
            "by_money_lane_current_repair_focus_blocker_class": {"timing": 1},
            "by_money_lane_current_repair_focus_reason_group": {"after_fact_market_already_moved": 1},
            "by_money_lane_current_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_current_live_repair_focus_blocker_class": {"timing": 1},
            "by_money_lane_current_live_repair_focus_reason_group": {"after_fact_market_already_moved": 1},
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
        source_rows=[
            {
                "icao": "CYYZ",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "observed_source_split_replay_required",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "CYYZ",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "observed_source_split_replay_current",
        }
    ]
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
        "CYYZ (CYYZ observed_source_split_replay_current)"
    )


def test_soft_support_keeps_preflip_not_selected_rows_out_of_live_repair_focus_copy(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 4,
            "paper_money_lane_blocked_rows": 4,
            "paper_money_lane_actionable_blocked_rows": 4,
            "paper_money_lane_current_actionable_blocked_rows": 2,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["SAEZ"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "SAEZ",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "review_only_low_core_bridge_current",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["SAEZ"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "SAEZ",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "review_only_low_core_bridge_current",
                }
            ],
            "paper_money_lane_post_window_repair_focus_rows": 2,
            "paper_money_lane_post_window_repair_focus_icaos": ["KATL", "KLGA"],
            "paper_money_lane_post_window_repair_focus_details": [
                {
                    "icao": "KATL",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_runtime_repair_after_window",
                },
                {
                    "icao": "KLGA",
                    "local_date": "2026-06-14",
                    "diagnostic_blocker_class": "bucket_alignment",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "entry_window",
                    "post_window_repair_class": "strategy_mismatch_deferred_model_quality_probability_surface",
                },
            ],
            "paper_money_lane_source_shadowed_quality_focus_rows": 0,
            "paper_money_lane_source_shadowed_quality_focus_icaos": [],
            "paper_money_lane_source_shadowed_quality_focus_details": [],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"timing": 2, "brain": 1, "bucket_alignment": 1},
            "by_money_lane_actionable_reason_group": {
                "timing_watch_only:cancelled": 2,
                "strategy_bucket_not_primary_or_runner": 1,
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 1,
            },
            "by_money_lane_actionable_timing": {"watch_only": 2, "entry_window": 2},
            "by_money_lane_current_actionable_blocker_class": {"brain": 1, "bucket_alignment": 1},
            "by_money_lane_current_actionable_reason_group": {
                "strategy_bucket_not_primary_or_runner": 1,
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 1,
            },
            "by_money_lane_current_actionable_timing": {"entry_window": 2},
            "by_money_lane_current_repair_focus_blocker_class": {"brain": 1},
            "by_money_lane_current_repair_focus_reason_group": {"strategy_bucket_not_primary_or_runner": 1},
            "by_money_lane_current_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_current_live_repair_focus_blocker_class": {"brain": 1},
            "by_money_lane_current_live_repair_focus_reason_group": {"strategy_bucket_not_primary_or_runner": 1},
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_post_window_repair_focus_class": {
                "source_runtime_repair_after_window": 1,
                "strategy_mismatch_deferred_model_quality_probability_surface": 1,
            },
            "by_money_lane_post_window_repair_focus_reason_group": {
                "timing_watch_only:cancelled": 1,
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 1,
            },
            "by_money_lane_post_window_repair_focus_timing": {"watch_only": 1, "entry_window": 1},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_current_live_repair_focus_icaos"] == ["SAEZ"]
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == ["KATL", "KLGA"]
    assert summary["upstream_money_lane_source_shadowed_quality_focus_icaos"] == []
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
        "SAEZ (SAEZ review_only_low_core_bridge_current); keep the remaining post-timing repair subset queued: "
        "KATL, KLGA"
    )


def test_soft_support_surfaces_source_shadowed_quality_subset_when_it_is_the_only_remaining_queue(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "paper_money_lane_source_shadowed_quality_focus_rows": 0,
            "paper_money_lane_source_shadowed_quality_focus_icaos": [],
            "paper_money_lane_source_shadowed_quality_focus_details": [],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"timing": 2},
            "by_money_lane_actionable_reason_group": {"timing_watch_only:cancelled": 2},
            "by_money_lane_actionable_timing": {"watch_only": 2},
            "by_money_lane_current_actionable_blocker_class": {"timing": 1},
            "by_money_lane_current_actionable_reason_group": {"timing_watch_only:cancelled": 1},
            "by_money_lane_current_actionable_timing": {"watch_only": 1},
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
            "by_money_lane_source_shadowed_quality_focus_class": {},
            "by_money_lane_source_shadowed_quality_focus_reason_group": {},
            "by_money_lane_source_shadowed_quality_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_source_shadowed_quality_focus_rows"] == 0
    assert summary["upstream_money_lane_source_shadowed_quality_focus_icaos"] == []
    assert summary["upstream_money_lane_source_shadowed_quality_focus_details"] == []
    assert summary["upstream_money_lane_source_shadowed_quality_focus_class_counts"] == {}
    assert summary["upstream_money_lane_source_shadowed_quality_focus_reason_group_counts"] == {}
    assert summary["upstream_money_lane_source_shadowed_quality_focus_timing_counts"] == {}
    assert summary["upstream_money_lane_source_shadowed_quality_focus_top_class"] is None
    assert summary["upstream_money_lane_source_shadowed_quality_focus_top_reason_group"] is None
    assert summary["upstream_money_lane_source_shadowed_quality_focus_top_timing_label"] is None
    assert summary["next_action"] == (
        "keep watch-only cancelled rows out of soft support; wait for fresh entry-window "
        "money-lane rows instead of repairing timing-cancelled rows (1 current-ish rows): "
        "top current blocker timing / timing_watch_only:cancelled"
    )


def test_soft_support_falls_back_to_explicit_paper_row_repair_flags_when_summary_is_stale(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "EPWA",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-15",
                "diagnostic_blocker_class": "source",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": True,
                "control_primary_blocker_class": "source_context_replay",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_context_replay",
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "observed_support_refresh_required",
            },
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-15",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_preference_review_ready_after_window",
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "source_preference_review_ready",
            },
        ],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 0,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_current_repair_focus_icaos"] == ["EPWA"]
    assert summary["upstream_money_lane_current_repair_focus_details"] == [
        {
            "icao": "EPWA",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "source",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "current_repair_focus_class": "source_context_replay",
        }
    ]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 2
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == ["EPWA", "SBGR"]
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {
        "source_context_replay_after_window": 1,
        "source_preference_review_ready_after_window": 1,
    }


def test_soft_support_prefers_explicit_post_window_focus_over_partial_summary_snapshot(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "WMKK",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "candidate_quote_missing_price_after_window",
            },
            {
                "icao": "RJTT",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_market_confirmation_after_window",
            },
        ],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 1,
            "paper_money_lane_post_window_repair_focus_icaos": ["RJTT"],
            "paper_money_lane_post_window_repair_focus_details": [
                {
                    "icao": "RJTT",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "too_early_preheat",
                    "post_window_repair_class": "core_probability_market_confirmation_after_window",
                }
            ],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {
                "core_probability_market_confirmation_after_window": 1,
            },
            "by_money_lane_post_window_repair_focus_reason_group": {
                "after_fact_market_already_moved": 1,
            },
            "by_money_lane_post_window_repair_focus_timing": {"too_early_preheat": 1},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 2
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == ["RJTT", "WMKK"]
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {
        "candidate_quote_missing_price_after_window": 1,
        "core_probability_market_confirmation_after_window": 1,
    }


def test_soft_support_excludes_source_policy_shadow_wait_from_explicit_post_window_focus(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "HKO",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
                "source_runtime_flow_block_type": "bootstrap_or_watch",
                "source_runtime_resolution_class": "source_context_bypass_recorded",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 0,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_details"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_reason_group_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_timing_counts"] == {}


def test_soft_support_excludes_review_only_low_core_bridge_from_explicit_post_window_focus(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "SAEZ",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "review_only_low_core_bridge_after_window",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 0,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_details"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_reason_group_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_timing_counts"] == {}


def test_soft_support_excludes_watch_only_review_only_quality_rows_from_explicit_post_window_focus(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_fragile_review_after_window",
            },
            {
                "icao": "KLGA",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_or_strategy_repair_after_window",
            },
        ],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 0,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_details"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_reason_group_counts"] == {}
    assert summary["upstream_money_lane_post_window_repair_focus_timing_counts"] == {}


def test_soft_support_current_focus_uses_explicit_row_flags_over_stale_summary_snapshot(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "NZWN",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "current_repair_allowed": False,
                "post_timing_repair_candidate": True,
                "control_primary_blocker_class": "timing_watch_only_wait",
                "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 0,
            "paper_money_lane_current_repair_focus_rows": 1,
            "paper_money_lane_current_repair_focus_icaos": ["NZWN"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "NZWN",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "source",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "current_repair_focus_class": "hard_source_background_repair",
                }
            ],
            "paper_money_lane_current_live_repair_focus_rows": 1,
            "paper_money_lane_current_live_repair_focus_icaos": ["NZWN"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "NZWN",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "source",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "hard_source_background_repair",
                }
            ],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {"source": 1},
            "by_money_lane_current_repair_focus_reason_group": {"timing_watch_only:cancelled": 1},
            "by_money_lane_current_repair_focus_timing": {"watch_only": 1},
            "by_money_lane_current_live_repair_focus_blocker_class": {"source": 1},
            "by_money_lane_current_live_repair_focus_reason_group": {"timing_watch_only:cancelled": 1},
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 1},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_current_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_current_repair_focus_details"] == []
    assert summary["upstream_money_lane_current_repair_focus_blocker_class_counts"] == {}
    assert summary["upstream_money_lane_current_repair_focus_reason_group_counts"] == {}
    assert summary["upstream_money_lane_current_repair_focus_timing_counts"] == {}
    assert summary["upstream_money_lane_current_live_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_current_live_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_current_live_repair_focus_details"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == ["NZWN"]
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {
        "strategy_above_candidate_quote_missing_after_window": 1
    }


def test_soft_support_excludes_explicit_post_window_lesson_only_rows(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "RKSI",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "local_date": "2026-06-17",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "candidate_bucket_mismatch_late_or_historical",
                "strategy_decision": "lesson_only",
                "promotion_target": "none",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_details"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_class_counts"] == {}


def test_soft_support_excludes_watch_only_current_focus_even_with_explicit_row_flags(
    tmp_path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            {
                "icao": "MMMX",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "local_date": "2026-06-16",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "entry_window",
                "strategy_decision": "watch_only",
                "current_repair_allowed": True,
                "post_timing_repair_candidate": True,
                "control_primary_blocker_class": "core_probability_fragile_review",
                "post_timing_primary_blocker_class": "core_probability_fragile_review",
            }
        ],
        paper_summary={
            "paper_money_lane_rows": 1,
            "paper_money_lane_blocked_rows": 1,
            "paper_money_lane_actionable_blocked_rows": 1,
            "paper_money_lane_current_actionable_blocked_rows": 1,
            "paper_money_lane_current_repair_focus_rows": 0,
            "paper_money_lane_current_repair_focus_icaos": [],
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_current_live_repair_focus_rows": 0,
            "paper_money_lane_current_live_repair_focus_icaos": [],
            "paper_money_lane_current_live_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_rows": 0,
            "paper_money_lane_post_window_repair_focus_icaos": [],
            "paper_money_lane_post_window_repair_focus_details": [],
            "by_money_lane_current_repair_focus_blocker_class": {},
            "by_money_lane_current_repair_focus_reason_group": {},
            "by_money_lane_current_repair_focus_timing": {},
            "by_money_lane_current_live_repair_focus_blocker_class": {},
            "by_money_lane_current_live_repair_focus_reason_group": {},
            "by_money_lane_current_live_repair_focus_timing": {},
            "by_money_lane_post_window_repair_focus_class": {},
            "by_money_lane_post_window_repair_focus_reason_group": {},
            "by_money_lane_post_window_repair_focus_timing": {},
        },
    )

    summary = payload["summary"]
    assert summary["upstream_money_lane_current_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_current_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_current_live_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_current_live_repair_focus_icaos"] == []
    assert summary["upstream_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["upstream_money_lane_post_window_repair_focus_icaos"] == []


def test_soft_support_next_action_deduplicates_live_focus_from_post_window_queue(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 2,
            "paper_money_lane_current_repair_focus_rows": 2,
            "paper_money_lane_current_repair_focus_icaos": ["CYYZ", "SAEZ"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "observed_source_split_replay_current",
                },
                {
                    "icao": "SAEZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "review_only_low_core_bridge_current",
                },
            ],
            "paper_money_lane_current_live_repair_focus_rows": 2,
            "paper_money_lane_current_live_repair_focus_icaos": ["CYYZ", "SAEZ"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "observed_source_split_replay_current",
                },
                {
                    "icao": "SAEZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "review_only_low_core_bridge_current",
                },
            ],
            "paper_money_lane_post_window_repair_focus_rows": 3,
            "paper_money_lane_post_window_repair_focus_icaos": ["CYYZ", "KATL", "KBKF"],
            "paper_money_lane_post_window_repair_focus_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "paper_timing_label": "entry_window",
                    "post_window_repair_class": "observed_source_split_replay_current",
                },
                {
                    "icao": "KATL",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_runtime_repair_after_window",
                },
                {
                    "icao": "KBKF",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_policy_shadow_wait_after_window",
                },
            ],
            "paper_money_lane_source_shadowed_quality_focus_rows": 0,
            "paper_money_lane_source_shadowed_quality_focus_icaos": [],
            "paper_money_lane_source_shadowed_quality_focus_details": [],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"timing": 1, "brain": 1},
            "by_money_lane_actionable_reason_group": {
                "after_fact_market_already_moved": 1,
                "strategy_bucket_not_primary_or_runner": 1,
            },
            "by_money_lane_actionable_timing": {"entry_window": 2},
            "by_money_lane_current_actionable_blocker_class": {"timing": 1, "brain": 1},
            "by_money_lane_current_actionable_reason_group": {
                "after_fact_market_already_moved": 1,
                "strategy_bucket_not_primary_or_runner": 1,
            },
            "by_money_lane_current_actionable_timing": {"entry_window": 2},
            "by_money_lane_current_repair_focus_blocker_class": {"timing": 1, "brain": 1},
            "by_money_lane_current_repair_focus_reason_group": {
                "after_fact_market_already_moved": 1,
                "strategy_bucket_not_primary_or_runner": 1,
            },
            "by_money_lane_current_repair_focus_timing": {"entry_window": 2},
            "by_money_lane_current_live_repair_focus_blocker_class": {"timing": 1, "brain": 1},
            "by_money_lane_current_live_repair_focus_reason_group": {
                "after_fact_market_already_moved": 1,
                "strategy_bucket_not_primary_or_runner": 1,
            },
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 2},
            "by_money_lane_post_window_repair_focus_class": {
                "observed_source_split_replay_current": 1,
                "source_runtime_repair_after_window": 1,
                "source_policy_shadow_wait_after_window": 1,
            },
            "by_money_lane_post_window_repair_focus_reason_group": {
                "after_fact_market_already_moved": 1,
                "timing_watch_only:cancelled": 2,
            },
            "by_money_lane_post_window_repair_focus_timing": {"entry_window": 1, "watch_only": 2},
        },
    )

    summary = payload["summary"]
    assert "CYYZ, SAEZ" in summary["next_action"]
    assert "queued: KATL, KBKF" in summary["next_action"]
    assert "queued: CYYZ" not in summary["next_action"]


def test_soft_support_prefers_current_live_repair_frontier_over_generic_post_window_queue(tmp_path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        paper_summary={
            "paper_money_lane_rows": 2,
            "paper_money_lane_blocked_rows": 2,
            "paper_money_lane_actionable_blocked_rows": 2,
            "paper_money_lane_current_actionable_blocked_rows": 2,
            "paper_money_lane_current_repair_focus_rows": 2,
            "paper_money_lane_current_repair_focus_icaos": ["KSEA", "KSFO"],
            "paper_money_lane_current_repair_focus_details": [
                {
                    "icao": "KSEA",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "price_context",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "candidate_bucket_mismatch_current",
                },
                {
                    "icao": "KSFO",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "price_context",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
                },
            ],
            "paper_money_lane_current_live_repair_focus_rows": 2,
            "paper_money_lane_current_live_repair_focus_icaos": ["KSEA", "KSFO"],
            "paper_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "KSEA",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "price_context",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "candidate_bucket_mismatch_current",
                },
                {
                    "icao": "KSFO",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "price_context",
                    "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                    "paper_timing_label": "entry_window",
                    "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
                },
            ],
            "paper_money_lane_post_window_repair_focus_rows": 3,
            "paper_money_lane_post_window_repair_focus_icaos": ["HKO", "KAUS", "KBKF"],
            "paper_money_lane_post_window_repair_focus_details": [
                {
                    "icao": "HKO",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_runtime_repair_after_window",
                },
                {
                    "icao": "KAUS",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_runtime_repair_after_window",
                },
                {
                    "icao": "KBKF",
                    "local_date": "2026-06-16",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "paper_timing_label": "watch_only",
                    "post_window_repair_class": "source_policy_shadow_wait_after_window",
                },
            ],
            "paper_money_lane_source_shadowed_quality_focus_rows": 0,
            "paper_money_lane_source_shadowed_quality_focus_icaos": [],
            "paper_money_lane_source_shadowed_quality_focus_details": [],
            "paper_money_lane_zero_reason": None,
            "by_money_lane_actionable_blocker_class": {"price_context": 2},
            "by_money_lane_actionable_reason_group": {
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 2,
            },
            "by_money_lane_actionable_timing": {"entry_window": 2},
            "by_money_lane_current_actionable_blocker_class": {"price_context": 2},
            "by_money_lane_current_actionable_reason_group": {
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 2,
            },
            "by_money_lane_current_actionable_timing": {"entry_window": 2},
            "by_money_lane_current_repair_focus_blocker_class": {"price_context": 2},
            "by_money_lane_current_repair_focus_reason_group": {
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 2,
            },
            "by_money_lane_current_repair_focus_timing": {"entry_window": 2},
            "by_money_lane_current_live_repair_focus_blocker_class": {"price_context": 2},
            "by_money_lane_current_live_repair_focus_reason_group": {
                "no_strategy_bucket_alignment_and_core_market_not_confirming": 2,
            },
            "by_money_lane_current_live_repair_focus_timing": {"entry_window": 2},
            "by_money_lane_post_window_repair_focus_class": {
                "source_runtime_repair_after_window": 2,
                "source_policy_shadow_wait_after_window": 1,
            },
            "by_money_lane_post_window_repair_focus_reason_group": {
                "timing_watch_only:cancelled": 3,
            },
            "by_money_lane_post_window_repair_focus_timing": {"watch_only": 3},
        },
    )

    summary = payload["summary"]
    assert (
        summary["next_action"]
        == "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 2 live row(s): "
        "KSEA, KSFO (KSEA candidate_bucket_mismatch_current; KSFO strategy_above_candidate_quote_missing_current); "
        "keep the remaining post-timing repair subset queued: HKO, KAUS, KBKF"
    )
