from __future__ import annotations

from typing import Any, Mapping, Sequence


def _specific_source_replay_after_window_detail(
    *,
    source_runtime_flow_block_type: str | None,
    source_runtime_resolution_class: str | None,
    source_runtime_recommended_action: str | None,
    secondary: Sequence[str],
) -> dict[str, Any] | None:
    flow_block_type = (source_runtime_flow_block_type or "").strip()
    resolution_class = (source_runtime_resolution_class or "").strip()
    if (
        flow_block_type == "source_context_replay"
        and resolution_class == "observed_source_split_replay_required"
    ):
        return {
            "post_timing_primary_blocker_class": "observed_source_split_replay_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "replay observed-source split against bucket truth after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        flow_block_type == "closeout_replay"
        and resolution_class == "post_peak_closeout_replay_required"
    ):
        return {
            "post_timing_primary_blocker_class": "post_peak_closeout_replay_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "replay post-peak forecast against official observed bucket after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        flow_block_type == "regime_replay_with_timing_context"
        and resolution_class == "nocturnal_daymax_replay_required"
    ):
        return {
            "post_timing_primary_blocker_class": "nocturnal_daymax_replay_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "replay daytime heating versus overnight daymax context after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    return None


def strategy_not_selected_deferred_repair(
    secondary: Sequence[str],
    *,
    telegram_model_quality_only_upstream: bool,
) -> dict[str, str]:
    if telegram_model_quality_only_upstream and "fallback_probability_surface" in secondary:
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_model_quality_probability_surface",
            "post_timing_deferred_repair_next_action": "if alignment later matters, refresh the probability surface/model-quality path before treating the row as promotion-ready",
        }
    if (
        telegram_model_quality_only_upstream
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" in secondary
    ):
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_model_quality_core_probability_fragile",
            "post_timing_deferred_repair_next_action": "if alignment later matters, refresh model/core probability quality first and wait for weather trust to strengthen",
        }
    if "fallback_probability_surface" in secondary:
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_probability_surface",
            "post_timing_deferred_repair_next_action": "if alignment later matters, refresh the probability surface before treating the row as promotion-ready",
        }
    if "core_market_not_confirming_strategy" in secondary:
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_core_market_confirmation",
            "post_timing_deferred_repair_next_action": "if alignment later matters, improve core/market confirmation before treating the row as promotion-ready",
        }
    if "core_probability_too_low" in secondary and "fragile_weather_context" in secondary:
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_core_probability_fragile",
            "post_timing_deferred_repair_next_action": "if alignment later matters, wait for both core probability and weather trust to strengthen",
        }
    if "strategy_core_not_ready" in secondary or "missing_candidate_bucket" in secondary:
        return {
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_candidate_bucket",
            "post_timing_deferred_repair_next_action": "if alignment later matters, wait for the candidate bucket to form clearly before treating the row as promotion-ready",
        }
    return {
        "post_timing_deferred_repair_class": "strategy_mismatch_deferred_alignment_only",
        "post_timing_deferred_repair_next_action": "if alignment later matters, re-check the selected strategy bucket before treating the row as promotion-ready",
    }


def post_timing_detail(
    *,
    row: Mapping[str, Any],
    blockers: Sequence[str],
    timing_label: str,
    city_timing_status: str,
    weather_brain_gate: str,
    source_runtime_flow_block_type: str | None,
    source_runtime_resolution_class: str | None,
    source_runtime_recommended_action: str | None,
    source_runtime_clear_to_watch: bool,
    source_alert_scope: str,
    source_replay_priority: str,
    active_lane_exposure: bool,
    current_lane_exposure_state: str,
    source_shadow_only: bool,
    price_context_diagnostic_class: str,
    price_context_repair_class: str,
    timing_next_repair: str | None,
    strategy_decision: str,
    telegram_primary_next_action: str | None,
    telegram_model_quality_only: bool,
    telegram_model_quality_only_upstream: bool,
    watch_only_fragile_missing_bucket_context: bool,
    advisory_source_preference_shadow_only: bool,
    source_first_strategy_without_bucket: bool,
    source_first_strategy_without_bucket_next_action: str | None,
) -> dict[str, Any]:
    secondary = [
        blocker
        for blocker in blockers
        if blocker not in {"not_active_pre_flip_shape", "signal_state_not_active", "not_in_entry_window"}
    ]
    clear_to_watch_timing_wait_secondary = [
        blocker for blocker in secondary if blocker not in {"source_context_replay", "source_repair_required"}
    ]
    price_relevance_class = str(row.get("price_relevance_class") or "").strip()
    price_required_for_strict_watch = bool(row.get("price_required_for_strict_watch"))
    specific_source_replay_after_window = _specific_source_replay_after_window_detail(
        source_runtime_flow_block_type=source_runtime_flow_block_type,
        source_runtime_resolution_class=source_runtime_resolution_class,
        source_runtime_recommended_action=source_runtime_recommended_action,
        secondary=secondary,
    )
    if (
        source_runtime_flow_block_type == "bootstrap_or_watch"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_runtime_resolution_class in {None, "", "source_context_bypass_recorded", "policy_or_shadow_wait"}
        and current_lane_exposure_state in {"", "no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
    ):
        return {
            "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only after the window opens; do not treat advisory/bootstrap source context as a current repair queue",
            "post_timing_secondary_blockers": secondary,
        }
    if source_runtime_flow_block_type == "hard_source_background_repair":
        return {
            "post_timing_primary_blocker_class": "hard_source_truth_conflict_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "resolve hard source/truth conflict after the entry window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if source_runtime_flow_block_type == "runtime_source_background_repair":
        return {
            "post_timing_primary_blocker_class": "source_runtime_repair_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context after the entry window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "policy_or_shadow_wait"
    ):
        return {
            "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only until policy coverage and replayed nowcast agreement allow strict review",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_replay_priority == "watch"
        and not active_lane_exposure
        and not source_runtime_clear_to_watch
        and current_lane_exposure_state
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and (
            timing_label == "watch_only"
            or city_timing_status in {"preheat_wait", "preheat_watch_only"}
        )
    ):
        return {
            "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only after the window opens; do not queue operator source-preference review as a current money-lane repair while exposure stays timing-blocked",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "observed_source_split_replay_required"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_replay_priority in {"watch", "P2"}
        and not active_lane_exposure
        and not source_runtime_clear_to_watch
        and current_lane_exposure_state
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and timing_label == "too_early_preheat"
    ):
        return {
            "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only after the window opens; do not queue observed-source split replay as a current money-lane repair while exposure stays timing-blocked",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_flow_block_type == "timing_or_truth_wait"
        and source_runtime_resolution_class == "timing_wait"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_replay_priority == "watch"
        and not active_lane_exposure
        and not source_runtime_clear_to_watch
        and current_lane_exposure_state
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and (
            timing_label == "watch_only"
            or city_timing_status in {"preheat_wait", "preheat_watch_only"}
        )
    ):
        return {
            "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only after the window opens; do not queue watch-only timing/truth waits as a current money-lane repair while exposure stays timing-blocked",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_clear_to_watch
        and source_runtime_flow_block_type == "timing_or_truth_wait"
        and source_runtime_resolution_class == "timing_wait"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and not active_lane_exposure
        and current_lane_exposure_state
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and any(
            blocker in clear_to_watch_timing_wait_secondary
            for blocker in {
                "core_probability_too_low",
                "review_only_low_core_bridge",
                "core_market_not_confirming_strategy",
                "core_market_edge_unconfirmed",
                "strategy_core_not_ready",
                "candidate_core_not_ready",
                "missing_candidate_bucket",
                "missing_candidate_price",
                "strategy_not_money_lane",
            }
        )
    ):
        return {
            "post_timing_primary_blocker_class": "core_or_strategy_repair_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or telegram_primary_next_action
            or "inspect core/strategy blockers after the entry window opens",
            "post_timing_secondary_blockers": clear_to_watch_timing_wait_secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
        and "fragile_weather_context" in secondary
        and "missing_candidate_bucket" in secondary
        and "core_probability_too_low" not in secondary
        and "fallback_probability_surface" not in secondary
        and (
            "strategy_core_not_ready" in secondary
            or weather_brain_gate == "strategy_without_bucket"
        )
    ):
        return {
            "post_timing_primary_blocker_class": "fragile_weather_bucket_chase_after_window",
            "post_timing_primary_next_action": "do not chase bucket formation while weather context stays fragile and source preference remains review-only; wait for cleaner weather/context before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if source_first_strategy_without_bucket:
        return {
            "post_timing_primary_blocker_class": "source_runtime_repair_after_window",
            "post_timing_primary_next_action": source_first_strategy_without_bucket_next_action
            or source_runtime_recommended_action
            or "repair source/runtime first; only then rebuild the missing strategy bucket and re-evaluate fragile/core blockers",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
    ):
        return {
            "post_timing_primary_blocker_class": "source_preference_review_ready_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "operator-review the observed source preference after the entry window opens; keep TG/live suppressed",
            "post_timing_secondary_blockers": secondary,
        }
    if specific_source_replay_after_window is not None:
        return specific_source_replay_after_window
    if "source_context_replay" in secondary:
        return {
            "post_timing_primary_blocker_class": "source_context_replay_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source replay before treating the row as promotion-ready after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    shadow_source_repair_quote_gap_override = (
        "source_repair_required" in secondary
        and source_shadow_only
        and source_runtime_flow_block_type in {None, "", "bootstrap_or_watch"}
        and source_runtime_resolution_class
        in {None, "", "source_preference_review_ready", "policy_or_shadow_wait", "source_context_bypass_recorded"}
        and (
            price_context_diagnostic_class == "strategy_above_candidate_quote_missing"
            or price_context_repair_class
            in {
                "strategy_above_candidate_quote_missing_current",
                "strategy_above_candidate_quote_missing_late_or_historical",
            }
        )
    )
    if "source_repair_required" in secondary and not shadow_source_repair_quote_gap_override:
        return {
            "post_timing_primary_blocker_class": "source_runtime_repair_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context after the entry window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if source_runtime_flow_block_type in {
        "source_context_replay",
        "regime_replay_with_timing_context",
        "timing_or_truth_wait",
    } and not source_shadow_only:
        return {
            "post_timing_primary_blocker_class": "source_runtime_repair_after_window",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context after the entry window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        price_context_repair_class == "strategy_above_candidate_quote_missing_late_or_historical"
        and "missing_candidate_bucket" not in secondary
        and (strategy_decision == "lesson_only" or timing_label in {"late_hold", "too_late_entry"})
    ):
        return {
            "post_timing_primary_blocker_class": "timing_after_fact_or_late_context",
            "post_timing_primary_next_action": "wait for a fresh in-window row; current row is not a repair target",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        (
            price_context_diagnostic_class == "strategy_above_candidate_quote_missing"
            or price_context_repair_class
            in {
                "strategy_above_candidate_quote_missing_current",
                "strategy_above_candidate_quote_missing_late_or_historical",
            }
        )
        and price_relevance_class == "non_actionable:defaulted_price"
        and not price_required_for_strict_watch
        and "review_only_low_core_bridge" in secondary
        and (telegram_model_quality_only or telegram_model_quality_only_upstream)
    ):
        return {
            "post_timing_primary_blocker_class": "review_only_low_core_bridge_after_window",
            "post_timing_primary_next_action": telegram_primary_next_action
            or "keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge",
            "post_timing_secondary_blockers": secondary,
        }
    if price_context_diagnostic_class == "strategy_above_candidate_quote_missing" or price_context_repair_class in {
        "strategy_above_candidate_quote_missing_current",
        "strategy_above_candidate_quote_missing_late_or_historical",
    }:
        quote_missing_class = (
            "strategy_above_candidate_quote_missing_after_window"
            if price_context_repair_class == "strategy_above_candidate_quote_missing_late_or_historical"
            else "strategy_above_candidate_quote_missing_current"
        )
        return {
            "post_timing_primary_blocker_class": quote_missing_class,
            "post_timing_primary_next_action": (
                "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
                if quote_missing_class.endswith("_after_window")
                else "restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
            ),
            "post_timing_secondary_blockers": secondary,
        }
    if price_context_diagnostic_class == "candidate_bucket_mismatch" or price_context_repair_class in {
        "candidate_bucket_mismatch_current",
        "candidate_bucket_mismatch_late_or_historical",
    }:
        return {
            "post_timing_primary_blocker_class": price_context_repair_class
            or "candidate_bucket_mismatch_current",
            "post_timing_primary_next_action": timing_next_repair
            or "keep review-only until paper strategy bucket matches the selected candidate bucket before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if price_context_repair_class == "strategy_not_selected_by_preflip_alignment" or (
        "missing_candidate_bucket" in secondary
        and price_context_diagnostic_class == "strategy_not_selected_by_preflip_alignment"
    ):
        return {
            "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "post_timing_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "post_timing_secondary_blockers": secondary,
            **strategy_not_selected_deferred_repair(
                secondary,
                telegram_model_quality_only_upstream=telegram_model_quality_only_upstream,
            ),
        }
    if "review_only_low_core_bridge" in secondary:
        return {
            "post_timing_primary_blocker_class": "review_only_low_core_bridge_after_window",
            "post_timing_primary_next_action": "keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge",
            "post_timing_secondary_blockers": secondary,
        }
    model_quality_repair_context = telegram_model_quality_only and (
        "fallback_probability_surface" in secondary or "candidate_core_not_ready" in secondary
    )
    if (
        model_quality_repair_context
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" in secondary
        and "candidate_core_not_ready" in secondary
        and "core_market_not_confirming_strategy" in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_core_probability_fragile_after_window",
            "post_timing_primary_next_action": "refresh model/core probability quality first; keep the row review-only until candidate core confidence leaves late/source-blocked context, core-vs-market confirmation returns, and fragile weather context strengthens after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        model_quality_repair_context
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" in secondary
        and "core_market_not_confirming_strategy" in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_core_probability_fragile_after_window",
            "post_timing_primary_next_action": "refresh model/core probability quality first; keep the row review-only until core-vs-market confirmation and fragile weather context both strengthen after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        model_quality_repair_context
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" in secondary
        and "candidate_core_not_ready" in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_core_probability_fragile_after_window",
            "post_timing_primary_next_action": "refresh model/core probability quality first; keep the row review-only until candidate core confidence leaves late/source-blocked context and fragile weather context strengthens after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        model_quality_repair_context
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_core_probability_fragile_after_window",
            "post_timing_primary_next_action": "refresh model/core probability quality first; keep the row review-only until fragile weather context also strengthens after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if "core_probability_too_low" in secondary and "fragile_weather_context" in secondary:
        return {
            "post_timing_primary_blocker_class": "core_probability_fragile_review_after_window",
            "post_timing_primary_next_action": "keep the row review-only until both core probability and weather trust strengthen after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        telegram_model_quality_only
        and "fallback_probability_surface" in secondary
        and "core_probability_too_low" in secondary
        and "fragile_weather_context" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_probability_surface_after_window",
            "post_timing_primary_next_action": "refresh model/Herbie probability surface before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        telegram_model_quality_only
        and "fallback_probability_surface" in secondary
        and "fragile_weather_context" in secondary
        and "core_probability_too_low" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_probability_surface_fragile_after_window",
            "post_timing_primary_next_action": "refresh the model/Herbie probability surface and keep the row review-only until fragile weather context strengthens after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if "core_probability_too_low" in secondary and "fallback_probability_surface" in secondary:
        return {
            "post_timing_primary_blocker_class": "core_probability_low_after_window",
            "post_timing_primary_next_action": "raise core probability quality and refresh the model/Herbie surface before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        telegram_model_quality_only
        and "fallback_probability_surface" in secondary
        and "candidate_core_not_ready" in secondary
        and "core_probability_too_low" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_probability_surface_after_window",
            "post_timing_primary_next_action": "wait for a fresh in-window probability surface and candidate-core refresh before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if "fallback_probability_surface" in secondary:
        return {
            "post_timing_primary_blocker_class": "probability_surface_repair_after_window",
            "post_timing_primary_next_action": "refresh model/Herbie probability surface before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "fragile_weather_context" in secondary
        and "missing_candidate_bucket" in secondary
        and "fallback_probability_surface" not in secondary
        and "core_probability_too_low" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "fragile_weather_bucket_chase_after_window",
            "post_timing_primary_next_action": "do not chase bucket formation while weather context stays fragile; wait for cleaner weather/context before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "strategy_core_not_ready" in secondary
        and "missing_candidate_bucket" in secondary
        and "fallback_probability_surface" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "candidate_bucket_not_formed_after_window",
            "post_timing_primary_next_action": "wait for the selected candidate bucket to form clearly before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "missing_candidate_price" in secondary
        and "fallback_probability_surface" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "candidate_quote_missing_price_after_window",
            "post_timing_primary_next_action": "restore fresh candidate quote coverage before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "core_probability_too_low" in secondary
        and (
            "intraday_pending_bucket" in secondary
            or "actual_bucket_pending_intraday" in secondary
        )
        and "fallback_probability_surface" not in secondary
        and "fragile_weather_context" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "intraday_bucket_pending_after_window",
            "post_timing_primary_next_action": "wait for the first usable intraday bucket and stronger core probability before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        telegram_model_quality_only
        and "core_probability_too_low" in secondary
        and "core_market_not_confirming_strategy" in secondary
        and "fallback_probability_surface" not in secondary
        and "fragile_weather_context" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "model_quality_core_probability_market_confirmation_after_window",
            "post_timing_primary_next_action": "refresh model/core probability quality first and recover core-vs-market confirmation before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "core_probability_too_low" in secondary
        and "core_market_not_confirming_strategy" in secondary
        and "fallback_probability_surface" not in secondary
        and "fragile_weather_context" not in secondary
    ):
        return {
            "post_timing_primary_blocker_class": "core_probability_market_confirmation_after_window",
            "post_timing_primary_next_action": "raise core probability quality and recover core-vs-market confirmation before treating the row as promotion-ready",
            "post_timing_secondary_blockers": secondary,
        }
    if (
        "core_probability_too_low" in secondary
        and (
            "late_context_conflict" in secondary
            or "late_context_or_stale_observed_support" in secondary
        )
        and "core_market_not_confirming_strategy" not in secondary
        and "strategy_core_not_ready" not in secondary
        and "fallback_probability_surface" not in secondary
        and "fragile_weather_context" not in secondary
        and (
            strategy_decision == "lesson_only"
            or source_runtime_resolution_class == "timing_wait"
        )
    ):
        return {
            "post_timing_primary_blocker_class": "timing_after_fact_or_late_context",
            "post_timing_primary_next_action": "wait for a fresh in-window row; current row is not a repair target",
            "post_timing_secondary_blockers": secondary,
        }
    if "market_already_moved" in secondary:
        return {
            "post_timing_primary_blocker_class": "timing_after_fact_or_late_context",
            "post_timing_primary_next_action": "wait for a fresh in-window row; current row is not a repair target",
            "post_timing_secondary_blockers": secondary,
        }
    if "fragile_weather_context" in secondary:
        return {
            "post_timing_primary_blocker_class": "fragile_weather_review_after_window",
            "post_timing_primary_next_action": "keep the row review-only until weather/context evidence strengthens after the window opens",
            "post_timing_secondary_blockers": secondary,
        }
    if any(
        blocker in secondary
        for blocker in {
            "core_probability_too_low",
            "review_only_low_core_bridge",
            "core_market_not_confirming_strategy",
            "core_market_edge_unconfirmed",
            "strategy_core_not_ready",
            "candidate_core_not_ready",
            "missing_candidate_bucket",
            "missing_candidate_price",
            "strategy_not_money_lane",
        }
    ):
        return {
            "post_timing_primary_blocker_class": "core_or_strategy_repair_after_window",
            "post_timing_primary_next_action": telegram_primary_next_action
            or "inspect core/strategy blockers after the entry window opens",
            "post_timing_secondary_blockers": secondary,
        }
    return {
        "post_timing_primary_blocker_class": "pure_timing_wait",
        "post_timing_primary_next_action": "wait for the local entry window; no separate post-window repair is currently leading",
        "post_timing_secondary_blockers": secondary,
    }
