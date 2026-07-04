"""Summary payload builders for the go/no-go control board."""

from __future__ import annotations

from typing import Any, Mapping


def build_summary_map(
    *,
    stage: str,
    verdict: str,
    next_action: str,
    active_p0: list[str],
    active_p1: list[str],
    raw_active_p1: list[str],
    source_blocked: list[str],
    legacy_source_blocked: list[str],
    legacy_source_only: list[str],
    legacy_source_block_policy_effect: str,
    source_present: bool,
    background_source_repair: list[str],
    source_replay_watch: list[str],
    source_gap_downgraded_from_p0: list[str],
    source_gap_downgraded_from_p1: list[str],
    historical_timing_suppressed_p0: list[str],
    model_quality_only_suppressed_p0: list[str],
    model_quality_only_timing_only_suppressed_p0: list[str],
    preflip_not_selected_timing_suppressed_p0: list[str],
    timing_suppressed_p1: list[str],
    timing_suppressed_p1_details: list[dict[str, Any]],
    hard_source_repair: list[str],
    background_quality_repair_icaos: list[str],
    active_quality_repair_icaos: list[str],
    active_repairs: int,
    supported_count: int,
    closed_count: int,
    supported_pending: int,
    wins: int,
    losses: int,
    win_rate: float | None,
    pnl: float,
    supported_all_count: int,
    closed_all_count: int,
    supported_pending_all: int,
    money_strategies: set[str],
    strategy_counts_all: Mapping[str, Any],
    money_supported_strategy_counts: Mapping[str, Any],
    research_supported_strategy_counts: Mapping[str, Any],
    research_supported_closed_strategy_counts: Mapping[str, Any],
    counter_reconciliation: Mapping[str, Any],
    research_supported: list[Mapping[str, Any]],
    research_supported_closed_details: list[dict[str, Any]],
    strict_empty_reason: str,
    strict_summary: Mapping[str, Any],
    strict_effective_flow: Mapping[str, Any],
    money_lane_watchlist: list[Mapping[str, Any]],
    current_money_lane_watch_focus: list[Mapping[str, Any]],
    watch_summary: Mapping[str, Any],
    active_p0_by_lane: Mapping[str, Any],
    active_p0_top_repairs: list[dict[str, Any]],
    closeout_summary: Mapping[str, Any],
    soft_summary: Mapping[str, Any],
    strict_unlocks: list[dict[str, Any]],
    missed_summary: Mapping[str, Any],
    research_supported_count: int,
    research_closed_count: int,
    research_pending: int,
    research_wins: int,
    research_losses: int,
    research_win_rate: float | None,
    research_pnl: float,
    distinct_closed_icaos: list[str],
    top_icao: str | None,
    top_icao_share: float | None,
    top_strategy: str | None,
    top_strategy_share: float | None,
    wide_summary: Mapping[str, Any],
    attribution_summary: Mapping[str, Any],
    curated_summary: Mapping[str, Any],
    truth_summary: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "stage": stage,
        "go_no_go_stage": stage,
        "go_no_go_verdict": verdict,
        "next_action": next_action,
        "active_p0_icaos": active_p0,
        "active_p1_icaos": active_p1,
        "raw_active_p1_icaos": raw_active_p1,
        "source_blocked_icaos": source_blocked,
        "legacy_source_blocked_icaos": legacy_source_blocked,
        "legacy_source_only_icaos": legacy_source_only,
        "legacy_source_block_policy_effect": legacy_source_block_policy_effect,
        "source_drilldown_present": source_present,
        "background_source_repair_icaos": background_source_repair,
        "source_replay_watch_icaos": source_replay_watch,
        "source_downgraded_from_p0_icaos": source_gap_downgraded_from_p0,
        "source_downgraded_from_p1_icaos": source_gap_downgraded_from_p1,
        "historical_timing_suppressed_p0_icaos": historical_timing_suppressed_p0,
        "model_quality_only_suppressed_p0_icaos": model_quality_only_suppressed_p0,
        "model_quality_only_timing_only_suppressed_p0_icaos": model_quality_only_timing_only_suppressed_p0,
        "preflip_not_selected_timing_suppressed_p0_icaos": preflip_not_selected_timing_suppressed_p0,
        "timing_suppressed_p1_icaos": timing_suppressed_p1,
        "timing_suppressed_p1_details": timing_suppressed_p1_details,
        "hard_source_repair_icaos": hard_source_repair,
        "background_quality_repair_icaos": background_quality_repair_icaos,
        "active_quality_repair_icaos": active_quality_repair_icaos,
        "active_quality_repair_count": active_repairs,
        "supported_rows": supported_count,
        "supported_closed_rows": closed_count,
        "supported_pending_truth_rows": supported_pending,
        "supported_wins": wins,
        "supported_losses": losses,
        "supported_win_rate": win_rate,
        "supported_pnl_usd": pnl,
        "supported_rows_all": supported_all_count,
        "supported_closed_rows_all": closed_all_count,
        "supported_pending_truth_rows_all": supported_pending_all,
        "money_lane_strategies": sorted(money_strategies),
        "supported_counter_scope": "supported_rows counts only paper_sim_weather_supported rows whose strategy is in money_lane_strategies; other supported rows are reported as research_supported_*",
        "supported_strategy_counts_all": strategy_counts_all,
        "money_supported_strategy_counts": money_supported_strategy_counts,
        "research_supported_strategy_counts": research_supported_strategy_counts,
        "research_supported_closed_strategy_counts": research_supported_closed_strategy_counts,
        "counter_reconciliation": counter_reconciliation,
        "counter_reconciliation_status": counter_reconciliation["status"],
        "counter_reconciliation_interpretation": counter_reconciliation["interpretation"],
        "counter_reconciliation_primary_reason": counter_reconciliation.get("primary_outside_money_lane_reason"),
        "counter_reconciliation_primary_count": counter_reconciliation.get("primary_outside_money_lane_count"),
        "counter_reconciliation_outside_sources": counter_reconciliation.get("outside_money_lane_closed_sources"),
        "money_lane_excluded_supported_rows": len(research_supported),
        "money_lane_excluded_supported_closed_rows": research_closed_count,
        "money_lane_excluded_strategies": sorted(
            {str(row.get("strategy") or "unknown").strip() or "unknown" for row in research_supported}
        ),
        "research_supported_closed_details": research_supported_closed_details,
        "strict_lane_empty_reason": strict_empty_reason,
        "strict_paper_signal_candidates": int(strict_summary.get("strict_paper_signal_candidates") or 0),
        "strict_candidate_icaos": strict_summary.get("candidate_icaos")
        if isinstance(strict_summary.get("candidate_icaos"), list)
        else [],
        "filter_diagnostic_classes": strict_summary.get("filter_diagnostic_classes")
        if isinstance(strict_summary.get("filter_diagnostic_classes"), Mapping)
        else strict_summary.get("by_diagnostic_blocker_class")
        if isinstance(strict_summary.get("by_diagnostic_blocker_class"), Mapping)
        else {},
        "source_repair_classes": strict_summary.get("source_repair_classes")
        if isinstance(strict_summary.get("source_repair_classes"), Mapping)
        else strict_summary.get("by_source_repair_class")
        if isinstance(strict_summary.get("by_source_repair_class"), Mapping)
        else {},
        "price_repair_classes": strict_summary.get("price_repair_classes")
        if isinstance(strict_summary.get("price_repair_classes"), Mapping)
        else strict_summary.get("by_price_context_repair_class")
        if isinstance(strict_summary.get("by_price_context_repair_class"), Mapping)
        else {},
        "bucket_repair_classes": strict_summary.get("bucket_repair_classes")
        if isinstance(strict_summary.get("bucket_repair_classes"), Mapping)
        else strict_summary.get("by_effective_flow_blocker_class")
        if isinstance(strict_summary.get("by_effective_flow_blocker_class"), Mapping)
        else {},
        "timing_repair_classes": strict_summary.get("timing_repair_classes")
        if isinstance(strict_summary.get("timing_repair_classes"), Mapping)
        else strict_summary.get("timing_allowed_core_confirmation_by_repair_class")
        if isinstance(strict_summary.get("timing_allowed_core_confirmation_by_repair_class"), Mapping)
        else {},
        "brain_repair_classes": strict_summary.get("brain_repair_classes")
        if isinstance(strict_summary.get("brain_repair_classes"), Mapping)
        else strict_summary.get("by_underlying_repair_class")
        if isinstance(strict_summary.get("by_underlying_repair_class"), Mapping)
        else {},
        "strict_effective_flow_status": strict_effective_flow["strict_effective_flow_status"],
        "strict_effective_flow_blocker_classes": strict_effective_flow["strict_effective_flow_blocker_classes"],
        "strict_active_effective_flow_blocker_classes": strict_effective_flow[
            "strict_active_effective_flow_blocker_classes"
        ],
        "strict_active_effective_flow_repair_classes": strict_effective_flow[
            "strict_active_effective_flow_repair_classes"
        ],
        "strict_active_effective_flow_icaos": strict_effective_flow["strict_active_effective_flow_icaos"],
        "strict_active_effective_flow_details": strict_effective_flow["strict_active_effective_flow_details"],
        "strict_effective_flow_next_action": strict_effective_flow["strict_effective_flow_next_action"],
        "current_money_lane_watchlist": money_lane_watchlist,
        "current_money_lane_watch_focus": current_money_lane_watch_focus,
        "current_money_lane_watch_current_primary_counts": watch_summary["current_primary_counts"],
        "current_money_lane_watch_current_detail_counts": watch_summary["current_detail_counts"],
        "current_money_lane_watch_model_quality_only_upstream_current_icaos": watch_summary[
            "model_quality_only_upstream_current_icaos"
        ],
        "current_money_lane_watch_model_quality_only_current_icaos": watch_summary[
            "model_quality_only_current_icaos"
        ],
        "current_money_lane_watch_model_quality_only_current_primary_counts": watch_summary[
            "model_quality_only_current_primary_counts"
        ],
        "current_money_lane_watch_model_quality_only_current_detail_counts": watch_summary[
            "model_quality_only_current_detail_counts"
        ],
        "current_money_lane_watch_model_quality_only_suppressed_current_icaos": watch_summary[
            "model_quality_only_suppressed_current_icaos"
        ],
        "current_money_lane_watch_model_quality_only_suppressed_override_reason_counts": watch_summary[
            "model_quality_only_suppressed_override_reason_counts"
        ],
        "current_money_lane_watch_source_first_strategy_without_bucket_icaos": watch_summary[
            "source_first_strategy_without_bucket_icaos"
        ],
        "current_money_lane_watch_source_first_strategy_without_bucket_primary_counts": watch_summary[
            "source_first_strategy_without_bucket_primary_counts"
        ],
        "current_money_lane_watch_model_quality_only_suppressed_post_timing_icaos": watch_summary[
            "model_quality_only_suppressed_post_timing_icaos"
        ],
        "current_money_lane_watch_post_timing_primary_counts": watch_summary["post_timing_primary_counts"],
        "current_money_lane_watch_post_timing_secondary_blocker_counts": watch_summary[
            "post_timing_secondary_blocker_counts"
        ],
        "current_money_lane_watch_post_timing_secondary_blocker_set_counts": watch_summary[
            "post_timing_secondary_blocker_set_counts"
        ],
        "current_money_lane_watch_post_timing_repair_icaos": watch_summary["post_timing_repair_icaos"],
        "current_money_lane_watch_model_quality_only_icaos": watch_summary["model_quality_only_watch_icaos"],
        "current_money_lane_watch_model_quality_only_post_timing_primary_counts": watch_summary[
            "model_quality_only_post_timing_primary_counts"
        ],
        "current_money_lane_watch_model_quality_only_suppressed_post_timing_primary_counts": watch_summary[
            "model_quality_only_suppressed_post_timing_primary_counts"
        ],
        "current_money_lane_watch_strategy_not_selected_deferred_repair_icaos": watch_summary[
            "strategy_not_selected_deferred_repair_icaos"
        ],
        "current_money_lane_watch_strategy_not_selected_deferred_repair_counts": watch_summary[
            "strategy_not_selected_deferred_repair_counts"
        ],
        "current_money_lane_watch_pure_timing_wait_icaos": watch_summary["pure_timing_wait_icaos"],
        "current_money_lane_watch_icaos": [
            item["icao"] for item in money_lane_watchlist if str(item.get("icao") or "").strip()
        ],
        "current_money_lane_watch_zero_reason": watch_summary["money_lane_watch_zero_reason"],
        "current_money_lane_watch_zero_upstream_icaos": watch_summary["money_lane_watch_zero_upstream_icaos"],
        "current_money_lane_watch_zero_next_action": watch_summary["money_lane_watch_zero_next_action"],
        "strict_flow_repair_worklist": strict_summary.get("strict_flow_repair_worklist")
        if isinstance(strict_summary.get("strict_flow_repair_worklist"), list)
        else [],
        "by_strict_flow_repair_class": strict_summary.get("by_strict_flow_repair_class")
        if isinstance(strict_summary.get("by_strict_flow_repair_class"), Mapping)
        else {},
        "strict_review_backlog_rows": int(strict_summary.get("strict_review_backlog_rows") or 0),
        "strict_review_backlog_closed_rows": int(strict_summary.get("strict_review_backlog_closed_rows") or 0),
        "strict_review_backlog_pending_rows": int(strict_summary.get("strict_review_backlog_pending_rows") or 0),
        "strict_review_backlog_pnl_usd": float(strict_summary.get("strict_review_backlog_pnl_usd") or 0.0),
        "strict_review_backlog_win_rate": strict_summary.get("strict_review_backlog_win_rate"),
        "strict_review_backlog_icaos": strict_summary.get("strict_review_backlog_icaos")
        if isinstance(strict_summary.get("strict_review_backlog_icaos"), list)
        else [],
        "strict_review_backlog_closed_by_class": strict_summary.get("strict_review_backlog_closed_by_class")
        if isinstance(strict_summary.get("strict_review_backlog_closed_by_class"), Mapping)
        else {},
        "strict_review_backlog_class_decisions": strict_summary.get("strict_review_backlog_class_decisions")
        if isinstance(strict_summary.get("strict_review_backlog_class_decisions"), Mapping)
        else {},
        "strict_review_backlog_loss_details": strict_summary.get("strict_review_backlog_loss_details")
        if isinstance(strict_summary.get("strict_review_backlog_loss_details"), list)
        else [],
        "strict_review_next_unlocks": strict_unlocks,
        "active_p0_by_diagnostic_lane": active_p0_by_lane,
        "active_p0_top_repairs": active_p0_top_repairs,
        "strict_supported_rows": int(closeout_summary.get("strict_supported_rows") or 0),
        "strict_closed_rows": int(closeout_summary.get("strict_closed_rows") or 0),
        "supported_closeout_ready_to_score_rows": int(closeout_summary.get("ready_to_score_rows") or 0),
        "supported_closeout_untrusted_price_not_scored_rows": int(
            closeout_summary.get("untrusted_price_not_scored_rows") or 0
        ),
        "supported_closeout_pending_reasons": closeout_summary.get("by_pending_reason")
        if isinstance(closeout_summary.get("by_pending_reason"), Mapping)
        else {},
        "soft_supported_rows": int(soft_summary.get("soft_supported_rows") or 0),
        "soft_supported_closed_rows": int(soft_summary.get("soft_supported_closed_rows") or 0),
        "soft_supported_pending_truth_rows": int(soft_summary.get("soft_supported_pending_truth_rows") or 0),
        "soft_supported_pnl_usd": float(soft_summary.get("soft_supported_pnl_usd") or 0.0),
        "soft_supported_win_rate": soft_summary.get("soft_supported_win_rate"),
        "soft_closed_rows": int(closeout_summary.get("soft_closed_rows") or 0),
        "soft_support_verdict": soft_summary.get("soft_support_verdict"),
        "soft_support_next_action": soft_summary.get("next_action"),
        "soft_zero_reason": soft_summary.get("soft_zero_reason"),
        "soft_rows_to_10": int(soft_summary.get("rows_to_10") or 0),
        "soft_rows_to_25": int(soft_summary.get("rows_to_25") or 0),
        "soft_rows_to_40": int(soft_summary.get("rows_to_40") or 0),
        "soft_promotion_target": soft_summary.get("promotion_target"),
        "soft_promotion_not_tg_live": bool(soft_summary.get("promotion_not_tg_live")),
        "soft_class_next_unlocks": soft_summary.get("soft_class_next_unlocks")
        if isinstance(soft_summary.get("soft_class_next_unlocks"), list)
        else [],
        "soft_class_decisions": soft_summary.get("by_soft_class_decision")
        if isinstance(soft_summary.get("by_soft_class_decision"), Mapping)
        else {},
        "soft_upstream_money_lane_rows": int(soft_summary.get("upstream_money_lane_rows") or 0),
        "soft_upstream_money_lane_blocked_rows": int(soft_summary.get("upstream_money_lane_blocked_rows") or 0),
        "soft_upstream_money_lane_actionable_blocked_rows": int(
            soft_summary.get("upstream_money_lane_actionable_blocked_rows") or 0
        ),
        "soft_upstream_money_lane_current_actionable_blocked_rows": int(
            soft_summary.get("upstream_money_lane_current_actionable_blocked_rows") or 0
        ),
        "soft_upstream_money_lane_current_repair_focus_rows": int(
            soft_summary.get("upstream_money_lane_current_repair_focus_rows") or 0
        ),
        "soft_upstream_money_lane_current_repair_focus_icaos": soft_summary.get(
            "upstream_money_lane_current_repair_focus_icaos"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_repair_focus_icaos"), list)
        else [],
        "soft_upstream_money_lane_current_repair_focus_details": soft_summary.get(
            "upstream_money_lane_current_repair_focus_details"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_repair_focus_details"), list)
        else [],
        "soft_upstream_money_lane_current_live_repair_focus_rows": int(
            soft_summary.get("upstream_money_lane_current_live_repair_focus_rows") or 0
        ),
        "soft_upstream_money_lane_current_live_repair_focus_icaos": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_icaos"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_live_repair_focus_icaos"), list)
        else [],
        "soft_upstream_money_lane_current_live_repair_focus_details": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_details"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_live_repair_focus_details"), list)
        else [],
        "soft_upstream_money_lane_post_window_repair_focus_rows": int(
            soft_summary.get("upstream_money_lane_post_window_repair_focus_rows") or 0
        ),
        "soft_upstream_money_lane_post_window_repair_focus_icaos": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_icaos"
        )
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_icaos"), list)
        else [],
        "soft_upstream_money_lane_post_window_repair_focus_details": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_details"
        )
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_details"), list)
        else [],
        "soft_upstream_money_lane_zero_reason": soft_summary.get("upstream_money_lane_zero_reason"),
        "soft_upstream_money_lane_actionable_blocker_class_counts": soft_summary.get(
            "upstream_money_lane_actionable_blocker_class_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_actionable_blocker_class_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_actionable_reason_group_counts": soft_summary.get(
            "upstream_money_lane_actionable_reason_group_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_actionable_reason_group_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_actionable_timing_counts": soft_summary.get(
            "upstream_money_lane_actionable_timing_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_actionable_timing_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_actionable_blocker_class_counts": soft_summary.get(
            "upstream_money_lane_current_actionable_blocker_class_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_actionable_blocker_class_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_actionable_reason_group_counts": soft_summary.get(
            "upstream_money_lane_current_actionable_reason_group_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_actionable_reason_group_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_actionable_timing_counts": soft_summary.get(
            "upstream_money_lane_current_actionable_timing_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_actionable_timing_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_repair_focus_blocker_class_counts": soft_summary.get(
            "upstream_money_lane_current_repair_focus_blocker_class_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_repair_focus_blocker_class_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_repair_focus_reason_group_counts": soft_summary.get(
            "upstream_money_lane_current_repair_focus_reason_group_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_repair_focus_reason_group_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_repair_focus_timing_counts": soft_summary.get(
            "upstream_money_lane_current_repair_focus_timing_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_repair_focus_timing_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_live_repair_focus_blocker_class_counts": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_blocker_class_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_live_repair_focus_blocker_class_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_live_repair_focus_reason_group_counts": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_reason_group_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_live_repair_focus_reason_group_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_current_live_repair_focus_timing_counts": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_timing_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_current_live_repair_focus_timing_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_post_window_repair_focus_class_counts": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_class_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_class_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_post_window_repair_focus_reason_group_counts": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_reason_group_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_reason_group_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_post_window_repair_focus_timing_counts": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_timing_counts"
        )
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_timing_counts"), Mapping)
        else {},
        "soft_upstream_money_lane_top_blocker_class": soft_summary.get("upstream_money_lane_top_blocker_class"),
        "soft_upstream_money_lane_top_reason_group": soft_summary.get("upstream_money_lane_top_reason_group"),
        "soft_upstream_money_lane_top_timing_label": soft_summary.get("upstream_money_lane_top_timing_label"),
        "soft_upstream_money_lane_current_top_blocker_class": soft_summary.get(
            "upstream_money_lane_current_top_blocker_class"
        ),
        "soft_upstream_money_lane_current_top_reason_group": soft_summary.get(
            "upstream_money_lane_current_top_reason_group"
        ),
        "soft_upstream_money_lane_current_top_timing_label": soft_summary.get(
            "upstream_money_lane_current_top_timing_label"
        ),
        "soft_upstream_money_lane_current_repair_focus_top_blocker_class": soft_summary.get(
            "upstream_money_lane_current_repair_focus_top_blocker_class"
        ),
        "soft_upstream_money_lane_current_repair_focus_top_reason_group": soft_summary.get(
            "upstream_money_lane_current_repair_focus_top_reason_group"
        ),
        "soft_upstream_money_lane_current_repair_focus_top_timing_label": soft_summary.get(
            "upstream_money_lane_current_repair_focus_top_timing_label"
        ),
        "soft_upstream_money_lane_current_live_repair_focus_top_blocker_class": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_top_blocker_class"
        ),
        "soft_upstream_money_lane_current_live_repair_focus_top_reason_group": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_top_reason_group"
        ),
        "soft_upstream_money_lane_current_live_repair_focus_top_timing_label": soft_summary.get(
            "upstream_money_lane_current_live_repair_focus_top_timing_label"
        ),
        "soft_upstream_money_lane_post_window_repair_focus_top_class": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_top_class"
        ),
        "soft_upstream_money_lane_post_window_repair_focus_top_reason_group": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_top_reason_group"
        ),
        "soft_upstream_money_lane_post_window_repair_focus_top_timing_label": soft_summary.get(
            "upstream_money_lane_post_window_repair_focus_top_timing_label"
        ),
        "soft_post_window_repair_focus_rows": int(
            soft_summary.get("post_window_repair_focus_rows")
            or soft_summary.get("upstream_money_lane_post_window_repair_focus_rows")
            or 0
        ),
        "soft_post_window_repair_focus_icaos": soft_summary.get("post_window_repair_focus_icaos")
        if isinstance(soft_summary.get("post_window_repair_focus_icaos"), list)
        else soft_summary.get("upstream_money_lane_post_window_repair_focus_icaos")
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_icaos"), list)
        else [],
        "soft_post_window_repair_focus_details": soft_summary.get("post_window_repair_focus_details")
        if isinstance(soft_summary.get("post_window_repair_focus_details"), list)
        else soft_summary.get("upstream_money_lane_post_window_repair_focus_details")
        if isinstance(soft_summary.get("upstream_money_lane_post_window_repair_focus_details"), list)
        else [],
        "soft_upstream_money_lane_interpretation": soft_summary.get("upstream_money_lane_interpretation"),
        "missed_opportunity_counter_scope": "diagnostic-only; does not affect money-lane, strict promotion, or TG/live eligibility",
        "missed_opportunity_rows": int(missed_summary.get("rows") or 0),
        "missed_opportunity_closed_rows": int(missed_summary.get("missed_opportunity_closed_rows") or 0),
        "blocked_seen_closed_rows": int(missed_summary.get("blocked_seen_closed_rows") or 0),
        "trial_diagnostic_closed_rows": int(missed_summary.get("trial_closed_rows") or 0),
        "missed_opportunity_missing_truth_source_rows": int(missed_summary.get("missing_truth_source_rows") or 0),
        "missed_opportunity_missing_closeout_rows": int(missed_summary.get("missing_closeout_rows") or 0),
        "missed_opportunity_pending_open_day_rows": int(missed_summary.get("pending_open_day_rows") or 0),
        "missed_opportunity_by_lane": missed_summary.get("by_lane")
        if isinstance(missed_summary.get("by_lane"), Mapping)
        else {},
        "missed_opportunity_by_status": missed_summary.get("by_closeout_status")
        if isinstance(missed_summary.get("by_closeout_status"), Mapping)
        else {},
        "missed_opportunity_lineage_missing_by_field": missed_summary.get("lineage_missing_by_field")
        if isinstance(missed_summary.get("lineage_missing_by_field"), Mapping)
        else {},
        "missed_opportunity_current_unjoinable_rows": int(missed_summary.get("current_unjoinable_rows") or 0),
        "missed_opportunity_historical_unrecoverable_rows": int(
            missed_summary.get("historical_unrecoverable_rows") or 0
        ),
        "missed_opportunity_current_unjoinable_lineage_gaps": missed_summary.get(
            "current_unjoinable_lineage_gaps"
        )
        if isinstance(missed_summary.get("current_unjoinable_lineage_gaps"), list)
        else [],
        "missed_opportunity_historical_unrecoverable_lineage_gaps": missed_summary.get(
            "historical_unrecoverable_lineage_gaps"
        )
        if isinstance(missed_summary.get("historical_unrecoverable_lineage_gaps"), list)
        else [],
        "missed_opportunity_next_action": missed_summary.get("next_action"),
        "research_supported_rows": research_supported_count,
        "research_supported_closed_rows": research_closed_count,
        "research_supported_pending_truth_rows": research_pending,
        "research_supported_wins": research_wins,
        "research_supported_losses": research_losses,
        "research_supported_win_rate": research_win_rate,
        "research_supported_pnl_usd": research_pnl,
        "distinct_closed_icaos": len(distinct_closed_icaos),
        "closed_icaos": distinct_closed_icaos,
        "top_icao": top_icao,
        "top_icao_share": top_icao_share,
        "top_strategy": top_strategy,
        "top_strategy_share": top_strategy_share,
        "wide_historical_pnl_usd": float(wide_summary.get("paper_pnl_usd") or 0.0),
        "broad_attribution_pnl_usd": float(attribution_summary.get("paper_pnl_usd") or 0.0),
        "curated_reference_pnl_usd": float(curated_summary.get("paper_pnl_usd") or 0.0),
        "truth_quality": truth_summary.get("quality"),
        "truth_scored_snapshots": truth_summary.get("scored_snapshots"),
        "truth_usable_hit_rate": truth_summary.get("usable_hit_rate"),
        "automation_verdict": verdict,
    }


def build_compatibility_aliases(summary_map: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "stage": summary_map["stage"],
        "automation_verdict": summary_map["automation_verdict"],
        "go_no_go_stage": summary_map["go_no_go_stage"],
        "go_no_go_verdict": summary_map["go_no_go_verdict"],
        "strict_supported_rows": summary_map["strict_supported_rows"],
        "soft_supported_rows": summary_map["soft_supported_rows"],
        "strict_closed_rows": summary_map["strict_closed_rows"],
        "soft_closed_rows": summary_map["soft_closed_rows"],
        "supported_closed_rows": summary_map["supported_closed_rows"],
        "supported_pnl_usd": summary_map["supported_pnl_usd"],
        "supported_win_rate": summary_map["supported_win_rate"],
        "active_p0_icaos": summary_map["active_p0_icaos"],
        "active_p1_icaos": summary_map["active_p1_icaos"],
        "background_quality_repair_icaos": summary_map["background_quality_repair_icaos"],
        "background_source_repair_icaos": summary_map["background_source_repair_icaos"],
        "current_money_lane_watch_icaos": summary_map["current_money_lane_watch_icaos"],
        "strict_paper_signal_candidates": summary_map["strict_paper_signal_candidates"],
        "strict_candidate_icaos": summary_map["strict_candidate_icaos"],
        "soft_post_window_repair_focus_rows": summary_map["soft_post_window_repair_focus_rows"],
        "soft_post_window_repair_focus_icaos": summary_map["soft_post_window_repair_focus_icaos"],
        "soft_post_window_repair_focus_details": summary_map["soft_post_window_repair_focus_details"],
        "filter_diagnostic_classes": summary_map["filter_diagnostic_classes"],
        "source_repair_classes": summary_map["source_repair_classes"],
        "price_repair_classes": summary_map["price_repair_classes"],
        "bucket_repair_classes": summary_map["bucket_repair_classes"],
        "timing_repair_classes": summary_map["timing_repair_classes"],
        "brain_repair_classes": summary_map["brain_repair_classes"],
        "next_action": summary_map["next_action"],
    }
