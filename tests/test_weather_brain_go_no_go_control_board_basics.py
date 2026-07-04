from __future__ import annotations

from pathlib import Path

from tests.weather_brain_go_no_go_control_board_fixtures import build, paper_row


def test_go_no_go_waits_for_more_supported_closes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", outcome="paper_pending_truth"),
            paper_row(icao="RKPK", outcome="paper_pending_truth"),
            paper_row(icao="RKSI", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_supported_closes"
    assert summary["go_no_go_verdict"] == "wait_more_supported_closes"
    assert summary["supported_closed_rows"] == 0
    assert summary["supported_pending_truth_rows"] == 3


def test_go_no_go_surfaces_untrusted_supported_price_before_waiting_closeout(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="WMKK",
                strategy="confirmed_bucket_lag",
                outcome="paper_untrusted_price",
                pnl=None,
            )
        ],
        closeout_summary={
            "strict_supported_rows": 1,
            "strict_closed_rows": 0,
            "ready_to_score_rows": 0,
            "untrusted_price_not_scored_rows": 1,
            "by_pending_reason": {"untrusted_price_not_scored": 1},
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_more_supported_closes"
    assert summary["supported_rows"] == 1
    assert summary["supported_closed_rows"] == 0
    assert summary["supported_closeout_untrusted_price_not_scored_rows"] == 1
    assert summary["supported_closeout_pending_reasons"] == {"untrusted_price_not_scored": 1}
    assert "entry price is untrusted" in summary["next_action"]


def test_go_no_go_keeps_top_level_compatibility_aliases(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", outcome="paper_win", pnl=2.0),
            paper_row(icao="RKPK", outcome="paper_pending_truth"),
        ],
        closeout_summary={
            "strict_supported_rows": 1,
            "strict_closed_rows": 1,
            "soft_closed_rows": 2,
        },
        soft_support_summary={
            "soft_supported_rows": 3,
            "soft_supported_closed_rows": 2,
            "soft_supported_pending_truth_rows": 1,
            "soft_supported_pnl_usd": 4.5,
            "soft_supported_win_rate": 0.5,
        },
        gap_summary={"p0_icaos": ["KBKF"], "p1_icaos": ["HKO"]},
        strict_signal_summary={
            "strict_paper_signal_candidates": 0,
            "candidate_icaos": [],
            "by_diagnostic_blocker_class": {"timing": 2},
            "by_source_repair_class": {"source_advisory_shadow": 1},
            "by_price_context_repair_class": {"strategy_above_candidate_quote_missing_current": 1},
            "by_effective_flow_blocker_class": {"bucket_alignment": 2},
            "timing_allowed_core_confirmation_by_repair_class": {
                "repair_strategy_bucket_quote_before_core_confirmation": 1
            },
            "by_underlying_repair_class": {"brain_active_current_confirmation": 1},
        },
    )

    summary = payload["summary"]
    assert payload["go_no_go_stage"] == summary["go_no_go_stage"] == summary["stage"]
    assert payload["stage"] == summary["stage"]
    assert payload["automation_verdict"] == summary["automation_verdict"]
    assert payload["go_no_go_verdict"] == summary["go_no_go_verdict"]
    assert payload["strict_supported_rows"] == summary["strict_supported_rows"] == 1
    assert payload["strict_closed_rows"] == summary["strict_closed_rows"] == 1
    assert payload["soft_supported_rows"] == summary["soft_supported_rows"] == 3
    assert payload["soft_closed_rows"] == summary["soft_closed_rows"] == 2
    assert payload["supported_closed_rows"] == summary["supported_closed_rows"] == 1
    assert payload["supported_pnl_usd"] == summary["supported_pnl_usd"] == 2.0
    assert payload["supported_win_rate"] == summary["supported_win_rate"] == 1.0
    assert payload["active_p0_icaos"] == summary["active_p0_icaos"] == ["KBKF"]
    assert payload["active_p1_icaos"] == summary["active_p1_icaos"] == ["HKO"]
    assert payload["background_quality_repair_icaos"] == summary["background_quality_repair_icaos"] == []
    assert payload["background_source_repair_icaos"] == summary["background_source_repair_icaos"] == []
    assert payload["current_money_lane_watch_icaos"] == summary["current_money_lane_watch_icaos"] == []
    assert summary["current_money_lane_watch_zero_reason"] == "no_current_money_lane_watch_rows"
    assert summary["current_money_lane_watch_zero_upstream_icaos"] == []
    assert summary["current_money_lane_watch_zero_next_action"] == (
        "wait for a fresh strict/watch-capable money-lane row or rebuild upstream boards if this remains empty unexpectedly"
    )
    assert payload["strict_paper_signal_candidates"] == summary["strict_paper_signal_candidates"] == 0
    assert payload["strict_candidate_icaos"] == summary["strict_candidate_icaos"] == []
    assert payload["filter_diagnostic_classes"] == summary["filter_diagnostic_classes"] == {"timing": 2}
    assert payload["source_repair_classes"] == summary["source_repair_classes"] == {
        "source_advisory_shadow": 1
    }
    assert payload["price_repair_classes"] == summary["price_repair_classes"] == {
        "strategy_above_candidate_quote_missing_current": 1
    }
    assert payload["bucket_repair_classes"] == summary["bucket_repair_classes"] == {
        "bucket_alignment": 2
    }
    assert payload["timing_repair_classes"] == summary["timing_repair_classes"] == {
        "repair_strategy_bucket_quote_before_core_confirmation": 1
    }
    assert payload["brain_repair_classes"] == summary["brain_repair_classes"] == {
        "brain_active_current_confirmation": 1
    }
    assert payload["next_action"] == summary["next_action"]


def test_go_no_go_distinguishes_empty_money_lane_from_waiting_closeout(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", strategy="yes_ladder_hot", outcome="paper_win", pnl=1.0),
            paper_row(icao="RKPK", strategy="yes_ladder_hot", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_supported_rows"
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["supported_rows"] == 0
    assert summary["supported_closed_rows"] == 0
    assert summary["research_supported_rows"] == 2
    assert "first money-lane supported paper row" in summary["next_action"]


def test_go_no_go_uses_soft_post_window_next_action_when_live_focus_is_empty(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        soft_support_summary={
            "next_action": (
                "keep watch-only cancelled rows out of soft support; "
                "queue the post-window repair subset (1 rows: KSEA) before widening soft support"
            ),
            "upstream_money_lane_current_live_repair_focus_rows": 0,
            "upstream_money_lane_current_repair_focus_rows": 0,
            "upstream_money_lane_post_window_repair_focus_rows": 1,
            "upstream_money_lane_post_window_repair_focus_icaos": ["KSEA"],
            "upstream_money_lane_source_shadowed_quality_focus_rows": 0,
        },
    )

    summary = payload["summary"]
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary["soft_support_next_action"] == (
        "keep watch-only cancelled rows out of soft support; "
        "queue the post-window repair subset (1 rows: KSEA) before widening soft support"
    )
    assert summary["soft_upstream_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["soft_upstream_money_lane_post_window_repair_focus_icaos"] == ["KSEA"]
    assert summary["soft_post_window_repair_focus_rows"] == 1
    assert summary["soft_post_window_repair_focus_icaos"] == ["KSEA"]
    assert summary["next_action"] == (
        "money-lane supported rows are still at 0; keep watch-only cancelled rows out of soft support; "
        "queue the post-window repair subset (1 rows: KSEA) before widening soft support"
    )


def test_go_no_go_explains_research_supported_closed_rows_outside_money_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="KMIA", strategy="yes_ladder_hot", outcome="paper_win", pnl=1.0),
            paper_row(icao="RKPK", strategy="yes_ladder_hot", outcome="paper_loss", pnl=-0.5),
            paper_row(icao="LFPG", strategy="yes_ladder_hot", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["supported_rows"] == 0
    assert summary["research_supported_rows"] == 3
    assert summary["research_supported_closed_rows"] == 2
    assert summary["research_supported_pending_truth_rows"] == 1
    assert summary["research_supported_wins"] == 1
    assert summary["research_supported_losses"] == 1
    assert summary["research_supported_pnl_usd"] == 0.5
    assert summary["research_supported_win_rate"] == 0.5
    assert summary["go_no_go_verdict"] == "wait_supported_rows"
    assert summary.get("research_supported_details") is None
    assert summary.get("counter_reconciliation_detail") is None
    assert summary["counter_reconciliation_status"] == "closeout_exists_outside_money_lane_counter"
    assert summary["counter_reconciliation"] == {
        "status": "closeout_exists_outside_money_lane_counter",
        "interpretation": "Closeout evidence exists, but the go/no-go money-lane counter is still zero because rows are research, strict-review backlog, or soft-supported evidence rather than accepted money-lane supported rows.",
        "next_action": "inspect excluded/review/soft classes before promoting any class into the money-lane counter",
        "money_lane_supported_rows": 0,
        "money_lane_supported_closed_rows": 0,
        "all_supported_rows": 3,
        "all_supported_closed_rows": 2,
        "research_supported_rows": 3,
        "research_supported_closed_rows": 2,
        "strict_review_backlog_closed_rows": 0,
        "strict_review_backlog_pending_rows": 0,
        "soft_supported_closed_rows": 0,
        "closeout_diagnostic_supported_closed_rows": None,
        "closeout_diagnostic_strict_closed_rows": None,
        "closeout_diagnostic_soft_closed_rows": None,
        "outside_money_lane_closed_sources": {
            "research_supported_closed": 2,
            "strict_review_backlog_closed": 0,
            "soft_supported_closed": 0,
            "closeout_diagnostic_supported_closed": 0,
            "closeout_diagnostic_strict_closed": 0,
            "closeout_diagnostic_soft_closed": 0,
        },
        "primary_outside_money_lane_reason": "research_supported_closed",
        "primary_outside_money_lane_count": 2,
    }
    assert summary["counter_reconciliation_primary_reason"] == "research_supported_closed"
    assert summary["counter_reconciliation_primary_count"] == 2


def test_go_no_go_explains_empty_strict_lane_waiting_review_thresholds(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_summary={
            "strict_review_backlog_rows": 2,
            "strict_review_backlog_closed_rows": 1,
            "strict_review_backlog_pending_rows": 1,
            "strict_review_backlog_closed_by_class": {"trial_money_lane_review_after_closeout": 1},
            "strict_review_backlog_class_decisions": {
                "trial_money_lane_review_after_closeout": {
                    "rows": 1,
                    "closed_rows": 1,
                    "pending_rows": 0,
                    "wins": 0,
                    "losses": 1,
                    "pnl_usd": -1.0,
                    "win_rate": 0.0,
                    "decision": "negative_bootstrap_do_not_promote",
                    "next_action": "keep out of TG/live and strict promotion; inspect loss rows before adding more flow",
                    "icaos": ["CYYZ"],
                }
            },
            "strict_review_backlog_loss_details": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-14",
                    "strategy": "confirmed_bucket_lag",
                    "paper_pnl_usd": -1.0,
                    "strict_review_backlog_class": "trial_money_lane_review_after_closeout",
                }
            ],
            "strict_review_backlog_details": [
                {"icao": "CYYZ", "outcome": "paper_win", "pnl_usd": 2.4},
                {"icao": "EFHK", "outcome": "paper_pending_truth", "pnl_usd": None},
            ],
        },
        soft_support_summary={
            "go_no_go_verdict": "wait_more_soft_support_closes",
            "next_action": (
                "keep watch-only cancelled rows out of soft support; focus active non-timing repairs on 1 live row(s): "
                "LTFM (LTFM watch_only_brain_uncertain); keep the remaining post-timing repair subset queued: KLGA"
            ),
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
    assert summary["strict_review_backlog_closed_by_class"] == {"trial_money_lane_review_after_closeout": 1}
    assert summary["strict_review_backlog_class_decisions"]["trial_money_lane_review_after_closeout"]["decision"] == (
        "negative_bootstrap_do_not_promote"
    )
    assert summary["strict_review_backlog_loss_details"] == [
        {
            "icao": "CYYZ",
            "local_date": "2026-06-14",
            "strategy": "confirmed_bucket_lag",
            "paper_pnl_usd": -1.0,
            "strict_review_backlog_class": "trial_money_lane_review_after_closeout",
        }
    ]
    assert summary["counter_reconciliation_primary_reason"] == "strict_review_backlog_closed"
    assert summary["counter_reconciliation_primary_count"] == 1
    assert summary["counter_reconciliation_outside_sources"]["strict_review_backlog_closed"] == 1
    assert summary["strict_review_next_unlocks"] == [
        {
            "class": "trial_money_lane_review_after_closeout",
            "closed_rows": 1,
            "pending_rows": 0,
            "wins": 0,
            "losses": 1,
            "pnl_usd": -1.0,
            "win_rate": 0.0,
            "decision": "negative_bootstrap_do_not_promote",
            "next_action": "keep out of TG/live and strict promotion; inspect loss rows before adding more flow",
            "rows_to_10": 9,
            "rows_to_25": 24,
            "rows_to_40": 39,
            "icaos": ["CYYZ"],
        }
    ]
