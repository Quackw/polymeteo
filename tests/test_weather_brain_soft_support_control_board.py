from __future__ import annotations

from weather_brain_soft_support_control_board_fixtures import build_payload as build
from weather_brain_soft_support_control_board_fixtures import paper_row


def test_soft_support_waits_for_more_closes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(outcome="paper_pending_truth", city="Toronto", local_date="2026-06-13", side="NO", strategy_bucket=28, paper_timing_label="too_early_preheat", preflip_bucket_link_status="candidate_aligned", brain_verdict="brain_late_context", current_brain_verdict="brain_late_context", current_source_trust="late_context_only", weather_brain_gate="runner_visible_but_brain_uncertain", entry_price=0.18),
            paper_row(icao="KBKF", outcome="paper_pending_truth", city="Denver", local_date="2026-06-13", side="NO", strategy_bucket=29, paper_timing_label="too_early_preheat", preflip_bucket_link_status="primary_fallback_aligned", brain_verdict="brain_blocked_source", current_brain_verdict="brain_blocked_source", current_source_trust="source_repair_required", weather_brain_gate="runner_visible_but_brain_uncertain", entry_price=0.21),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_soft_support_closes"
    assert summary["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 2
    assert summary["source_quarantined_soft_rows"] == 0
    assert summary["source_quarantined_soft_icaos"] == []
    assert summary["soft_supported_closed_rows"] == 0
    assert summary["soft_closed_rows"] == 0
    assert summary["soft_pending_truth_rows"] == 2
    assert summary["current_soft_open_rows"] == 2
    assert summary["current_soft_open_icaos"] == ["CYYZ", "KBKF"]
    assert summary["current_soft_open_by_class"] == {
        "watch_only_uncertain_gate:runner_visible_but_brain_uncertain": 2
    }
    assert summary["current_soft_open_by_timing"] == {"too_early_preheat": 2}
    assert summary["current_soft_open_by_source_trust"] == {
        "late_context_only": 1,
        "source_repair_required": 1,
    }
    assert summary["current_soft_open_by_brain_verdict"] == {
        "brain_blocked_source": 1,
        "brain_late_context": 1,
    }
    assert payload["stage"] == "collecting_soft_support_closes"
    assert payload["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert payload["soft_supported_rows"] == 2
    assert payload["soft_supported_closed_rows"] == 0
    assert payload["current_soft_open_rows"] == 2
    assert summary["current_soft_open_by_link_status"] == {
        "candidate_aligned": 1,
        "primary_fallback_aligned": 1,
    }
    assert summary["current_soft_open_details"] == payload["current_soft_open_details"]
    assert summary["soft_supported_pending_truth_details"] == payload["current_soft_open_details"]
    assert summary["soft_pnl_usd"] == 0
    assert summary["rows_to_10"] == 10
    assert summary["rows_to_25"] == 25
    assert summary["rows_to_40"] == 40
    assert summary["promotion_not_tg_live"] is True
    assert summary["by_soft_class_decision"] == {"collect_more_before_class_judgment": 1}
    assert summary["soft_class_next_unlocks"] == [
        {
            "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "closed_rows": 0,
            "rows_to_10": 10,
            "rows_to_25": 25,
            "rows_to_40": 40,
            "decision": "collect_more_before_class_judgment",
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
        }
    ]
    assert payload["current_soft_open_details"] == [
        {
            "icao": "KBKF",
            "city": "Denver",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 29,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_outcome": "paper_pending_truth",
            "paper_soft_reason": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "paper_timing_label": "too_early_preheat",
            "preflip_bucket_link_status": "primary_fallback_aligned",
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "brain_verdict": "brain_blocked_source",
            "current_brain_verdict": "brain_blocked_source",
            "current_source_trust": "source_repair_required",
            "entry_price": 0.21,
        },
        {
            "icao": "CYYZ",
            "city": "Toronto",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 28,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_outcome": "paper_pending_truth",
            "paper_soft_reason": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "paper_timing_label": "too_early_preheat",
            "preflip_bucket_link_status": "candidate_aligned",
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "brain_verdict": "brain_late_context",
            "current_brain_verdict": "brain_late_context",
            "current_source_trust": "late_context_only",
            "entry_price": 0.18,
        },
    ]


def test_soft_support_validation_window_can_look_promising(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(1)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_validation_window"
    assert summary["soft_support_verdict"] == "soft_lane_promising"
    assert summary["soft_supported_closed_rows"] == 10
    assert summary["soft_closed_rows"] == 10
    assert summary["soft_supported_pnl_usd"] == 6.0
    assert summary["soft_pnl_usd"] == 6.0
    assert summary["soft_supported_win_rate"] == 0.8
    assert summary["soft_win_rate"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 15
    assert summary["rows_to_40"] == 30


def test_soft_support_edge_window_can_fail_on_city_concentration(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_weak"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["top_icao"] == "CYYZ"
    assert summary["top_icao_share"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 15


def test_soft_support_edge_window_can_pass_but_still_waits_for_40(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(7)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(3)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_pass_so_far"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_40"] == 15
    assert "40-row strict-review gate" in summary["next_action"]


def test_soft_support_promotion_window_can_become_strict_review_candidate_only(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(5)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_promotion_window"
    assert summary["soft_support_verdict"] == "soft_lane_candidate_for_strict_review"
    assert summary["soft_supported_closed_rows"] == 40
    assert summary["top_icao_share"] == 0.5
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 0
    assert payload["soft_classes"][0]["decision"] == "strict_review_candidate_only"
    assert payload["soft_classes"][0]["promotion_target"] == "strict_review_only"
    assert payload["soft_classes"][0]["promotion_not_tg_live"] is True


def test_soft_support_quarantines_source_blocked_soft_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="CYYZ", outcome="paper_pending_truth"),
            paper_row(icao="EFHK", outcome="paper_win", pnl=2.4),
        ],
        source_summary={"hard_source_repair_icaos": ["CYYZ"]},
        source_rows=[
            {
                "icao": "CYYZ",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 1
    assert summary["source_quarantined_soft_rows"] == 1
    assert summary["source_quarantined_soft_icaos"] == ["CYYZ"]
    assert summary["soft_supported_closed_rows"] == 1
    assert summary["soft_supported_pending_truth_rows"] == 0
    assert summary["current_soft_open_rows"] == 0
    assert summary["current_soft_open_icaos"] == []
    assert summary["rows_to_10"] == 9
    assert payload["source_paths"]["source_drilldown_json"].endswith("source.json")


def test_soft_support_surfaces_decision_snapshot_mismatch_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="EPWA",
                outcome="paper_pending_truth",
                soft_reason="core_market_not_confirming_strategy_paper_soft",
                city="Warsaw",
                local_date="2026-06-13",
                side="NO",
                strategy_bucket=25,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
                decision_snapshot_mismatch=True,
                paper_timing_label="too_early_preheat",
            )
        ],
    )

    summary = payload["summary"]
    assert summary["decision_snapshot_mismatch_rows"] == 1
    assert summary["decision_snapshot_mismatch_icaos"] == ["EPWA"]
    mismatch_check = [row for row in payload["rows"] if row["check"] == "soft_decision_snapshot_mismatch"][0]
    assert mismatch_check["status"] == "track"
    assert mismatch_check["current"] == {"rows": 1, "icaos": ["EPWA"]}
    assert payload["decision_snapshot_mismatch_details"] == [
        {
            "icao": "EPWA",
            "city": "Warsaw",
            "local_date": "2026-06-13",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 25,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_soft_reason": "core_market_not_confirming_strategy_paper_soft",
            "brain_verdict": "brain_late_context",
            "current_brain_verdict": "brain_uncertain",
            "current_source_trust": "low_or_watch_weather_trust",
            "paper_timing_label": "too_early_preheat",
            "weather_brain_gate": "strategy_contradicts_weather_brain",
        }
    ]


def test_soft_support_explains_zero_lane_from_upstream_money_lane_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                permission="paper_blocked_by_signal_state",
                soft_reason="",
                paper_timing_label="watch_only",
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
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
    assert summary["soft_zero_reason"] == "upstream_money_lane_rows_blocked_before_soft_support"
    assert summary["upstream_money_lane_rows"] == 5
    assert summary["upstream_money_lane_blocked_rows"] == 5
    assert summary["upstream_money_lane_actionable_blocked_rows"] == 4
    assert summary["upstream_money_lane_current_actionable_blocked_rows"] == 2
    assert summary["upstream_money_lane_current_repair_focus_rows"] == 1
    assert summary["upstream_money_lane_current_repair_focus_icaos"] == ["LTFM"]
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


def test_soft_support_refines_source_context_replay_when_source_preference_review_is_ready(tmp_path: Path) -> None:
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


def test_soft_support_refines_source_context_replay_when_observed_support_refresh_is_required(tmp_path: Path) -> None:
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


def test_soft_support_keeps_preflip_not_selected_rows_out_of_live_repair_focus_copy(tmp_path: Path) -> None:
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
                    "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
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
                    "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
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
        "SAEZ (SAEZ strategy_above_candidate_quote_missing_current); keep the remaining post-timing repair subset queued: "
        "KATL, KLGA"
    )


def test_soft_support_surfaces_source_shadowed_quality_subset_when_it_is_the_only_remaining_queue(
    tmp_path: Path,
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
    tmp_path: Path,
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
        "source_context_replay": 1,
        "source_preference_review_ready_after_window": 1,
    }


def test_soft_support_prefers_explicit_post_window_focus_over_partial_summary_snapshot(
    tmp_path: Path,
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
    tmp_path: Path,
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


def test_soft_support_current_focus_uses_explicit_row_flags_over_stale_summary_snapshot(
    tmp_path: Path,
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
        "strategy_above_candidate_quote_missing_current": 1
    }
