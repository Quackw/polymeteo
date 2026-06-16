from __future__ import annotations

from typing import Any, Mapping, Sequence


def _derived_secondary_blockers_from_row(row: Mapping[str, Any]) -> list[str]:
    factors = {
        str(item).strip()
        for item in (row.get("timing_allowed_failure_factors") or [])
        if str(item).strip()
    }
    market_verdict = str(row.get("preflip_candidate_market_verdict") or "").strip()
    probability_method = str(row.get("preflip_candidate_probability_method") or "").strip()
    derived: list[str] = []

    if (
        market_verdict == "core_probability_too_low"
        or "core_probability_low" in factors
        or "market:core_probability_too_low" in factors
    ):
        derived.append("core_probability_too_low")
    if "fragile_weather_context" in factors or bool(row.get("telegram_fragile_weather_context")):
        derived.append("fragile_weather_context")
    if market_verdict == "core_market_edge_unconfirmed" or "market:core_market_edge_unconfirmed" in factors:
        derived.append("core_market_not_confirming_strategy")
    if "fallback" in probability_method:
        derived.append("fallback_probability_surface")
    if (
        row.get("preflip_candidate_next_bucket") in (None, "")
        and (
            str(row.get("weather_brain_gate") or "").strip() == "strategy_without_bucket"
            or str(row.get("price_context_market_status") or "").strip() == "no_candidate_bucket"
            or str(row.get("price_context_candidate_bucket_source") or "").strip() == "missing_candidate"
        )
    ):
        derived.append("missing_candidate_bucket")
    return derived


def _source_specific_secondary_blockers(source_row: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(source_row, Mapping):
        return []
    extras: list[str] = []
    root_cause = str(source_row.get("root_cause") or "").strip()
    data_gap_type = str(source_row.get("data_gap_type") or "").strip()
    components = [
        str(item).strip()
        for item in (
            source_row.get("hard_source_diagnostic_components")
            or source_row.get("components")
            or []
        )
        if str(item).strip()
    ]
    for item in [root_cause, *components, data_gap_type]:
        if item and item not in extras:
            extras.append(item)
    return extras


def _normalize_source_secondary_blockers(
    blockers: Sequence[str],
    *,
    source_runtime_resolution_class: str | None,
) -> list[str]:
    out: list[str] = []
    for raw in blockers:
        blocker = str(raw).strip()
        if not blocker:
            continue
        if source_runtime_resolution_class == "source_preference_review_ready" and blocker in {
            "source_context_replay",
            "source_repair_required",
        }:
            blocker = "source_preference_review_ready"
        if blocker in out:
            continue
        out.append(blocker)
    return out


def watch_focus_detail(
    row: Mapping[str, Any],
    *,
    telegram_blockers: Sequence[str],
    telegram_model_quality_only: bool,
    telegram_model_quality_only_upstream: bool,
    telegram_primary_next_action: str | None,
    source_row: Mapping[str, Any] | None,
    source_runtime_flow_block_type: str | None,
    source_runtime_resolution_class: str | None,
    source_runtime_recommended_action: str | None,
) -> dict[str, Any]:
    timing_label = str(row.get("paper_timing_label") or "").strip()
    city_timing_status = str(row.get("city_timing_status") or row.get("timing_status") or "").strip()
    timing_next_repair = str(row.get("timing_allowed_next_repair") or "").strip() or None
    timing_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
    effective_flow_blocker_class = str(row.get("effective_flow_blocker_class") or "").strip()
    diagnostic_blocker_class = str(row.get("diagnostic_blocker_class") or "").strip()
    strategy_decision = str(row.get("strategy_decision") or "").strip()
    weather_brain_gate = str(row.get("weather_brain_gate") or "").strip()
    diagnostic_reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
    diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "").strip()
    strategy_bucket_missing_class = str(row.get("strategy_bucket_missing_class") or "").strip()
    preflip_bucket_link_status = str(row.get("preflip_bucket_link_status") or "").strip()
    alignment_reason = str(row.get("alignment_reason") or "").strip()
    row_blockers = {
        str(item).strip()
        for item in (row.get("blockers") or [])
        if str(item).strip()
    }
    blockers = [str(item).strip() for item in telegram_blockers if str(item).strip()]
    derived_blockers = _derived_secondary_blockers_from_row(row)
    if not blockers:
        blockers = derived_blockers
    else:
        seen = set(blockers)
        for item in derived_blockers:
            if item in seen:
                continue
            blockers.append(item)
            seen.add(item)
    source_specific = _source_specific_secondary_blockers(source_row)
    source_runtime_clear_to_watch = (
        isinstance(source_row, Mapping)
        and str(source_row.get("runtime_repair_clearance_verdict") or "").strip() == "clear_to_watch"
    ) or (
        isinstance(source_row, Mapping)
        and str(source_row.get("runtime_repair_status") or "").strip() == "repair_ready_to_clear_to_watch"
    )
    if source_specific and (
        "source_repair_required" in blockers
        or source_runtime_flow_block_type
        in {
            "hard_source_background_repair",
            "runtime_source_background_repair",
            "source_context_replay",
            "regime_replay_with_timing_context",
            "timing_or_truth_wait",
        }
    ) and not (
        source_runtime_flow_block_type == "timing_or_truth_wait"
        and source_runtime_clear_to_watch
    ):
        seen = set(blockers)
        for item in source_specific:
            if item in seen:
                continue
            blockers.append(item)
            seen.add(item)
    blockers = _normalize_source_secondary_blockers(
        blockers,
        source_runtime_resolution_class=source_runtime_resolution_class,
    )
    source_first_secondary = [
        blocker
        for blocker in blockers
        if blocker not in {"not_active_pre_flip_shape", "signal_state_not_active", "not_in_entry_window"}
    ]
    source_diagnostic_class = str(row.get("source_diagnostic_class") or "").strip()
    source_repair_class = str(row.get("source_repair_class") or "").strip()
    source_alert_scope = (
        str(source_row.get("source_alert_scope") or "").strip()
        if isinstance(source_row, Mapping)
        else ""
    )
    current_lane_exposure_state = (
        str(source_row.get("current_lane_exposure_state") or "").strip()
        if isinstance(source_row, Mapping)
        else ""
    )
    source_replay_priority = (
        str(source_row.get("source_replay_priority") or "").strip()
        if isinstance(source_row, Mapping)
        else ""
    )
    active_lane_exposure = (
        bool(source_row.get("active_lane_exposure"))
        if isinstance(source_row, Mapping)
        else False
    )
    price_context_diagnostic_class = str(row.get("price_context_diagnostic_class") or "").strip()
    price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
    timing_allowed_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
    timing_allowed_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
    source_shadow_only = source_repair_class in {
        "",
        "clean_source",
        "source_advisory_shadow",
        "source_repair_required_shadow",
    }
    source_first = any(
        [
            source_runtime_flow_block_type in {"hard_source_background_repair", "runtime_source_background_repair"},
            str(row.get("current_source_trust") or "").strip() == "source_repair_required",
            source_diagnostic_class == "source_repair_required",
        ]
    )
    strategy_without_bucket = any(
        [
            weather_brain_gate == "strategy_without_bucket",
            diagnostic_reason_group == "strategy_without_bucket",
            diagnostic_subclass == "strategy_without_bucket",
            strategy_bucket_missing_class not in {"", "none"},
            preflip_bucket_link_status == "missing_strategy_bucket",
            alignment_reason == "strategy row has no concrete bucket for weather-brain alignment",
        ]
    )
    source_first_strategy_without_bucket = source_first and strategy_without_bucket
    source_first_strategy_without_bucket_next_action = (
        "repair source/runtime first; only then rebuild the missing strategy bucket and re-evaluate fragile/core blockers"
        if source_first_strategy_without_bucket
        else None
    )
    watch_only_fragile_missing_bucket_context = (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
        and "fragile_weather_context" in blockers
        and "missing_candidate_bucket" in blockers
        and "core_probability_too_low" not in blockers
        and "fallback_probability_surface" not in blockers
        and (
            "strategy_core_not_ready" in blockers
            or weather_brain_gate == "strategy_without_bucket"
        )
    )
    advisory_source_preference_shadow_only = (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
        and source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_replay_priority == "watch"
        and not active_lane_exposure
        and current_lane_exposure_state in {"no_current_lane_exposure", "strict_blocked_by_gate_or_policy"}
    )
    shadow_wait_no_active_exposure = (
        source_alert_scope == "watch_or_advisory_no_hard_source"
        and source_replay_priority == "watch"
        and not active_lane_exposure
        and not source_runtime_clear_to_watch
        and current_lane_exposure_state in {"no_current_lane_exposure", "strict_blocked_by_timing"}
        and source_runtime_flow_block_type in {"source_context_replay", "timing_or_truth_wait"}
        and source_runtime_resolution_class in {"source_preference_review_ready", "timing_wait", "policy_or_shadow_wait"}
    )

    def strategy_not_selected_deferred_repair(secondary: Sequence[str]) -> dict[str, str]:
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

    def post_timing_detail() -> dict[str, Any]:
        secondary = [
            blocker
            for blocker in blockers
            if blocker not in {"not_active_pre_flip_shape", "signal_state_not_active", "not_in_entry_window"}
        ]
        clear_to_watch_timing_wait_secondary = [
            blocker for blocker in secondary if blocker not in {"source_context_replay", "source_repair_required"}
        ]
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
        if "source_context_replay" in secondary:
            return {
                "post_timing_primary_blocker_class": "source_context_replay_after_window",
                "post_timing_primary_next_action": source_runtime_recommended_action
                or "repair source replay before treating the row as promotion-ready after the window opens",
                "post_timing_secondary_blockers": secondary,
            }
        if "source_repair_required" in secondary:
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
        if source_diagnostic_class not in {"", "clean_source", "source_check_unavailable"} and not source_shadow_only:
            return {
                "post_timing_primary_blocker_class": "source_diagnostic_repair_after_window",
                "post_timing_primary_next_action": source_runtime_recommended_action
                or "repair source diagnostic conflicts after the entry window opens",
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
        if price_context_diagnostic_class == "strategy_above_candidate_quote_missing" or price_context_repair_class in {
            "strategy_above_candidate_quote_missing_current",
            "strategy_above_candidate_quote_missing_late_or_historical",
        }:
            return {
                "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
                "post_timing_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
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
                or "align paper strategy bucket with the selected candidate bucket before treating the row as promotion-ready",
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
                **strategy_not_selected_deferred_repair(secondary),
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
                str(row.get("strategy_decision") or "").strip() == "lesson_only"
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

    if (
        timing_label in {"too_early_preheat", "watch_only"}
        or city_timing_status in {"preheat_wait", "preheat_watch_only"}
    ) and shadow_wait_no_active_exposure:
        return {
            "control_primary_blocker_class": "timing_watch_only_wait",
            "control_primary_next_action": "wait for a real local entry window before treating strategy/core/source gaps as current blockers",
            "control_secondary_blockers": blockers,
            **post_timing_detail(),
        }
    if timing_label == "too_early_preheat" or city_timing_status == "preheat_wait":
        return {
            "control_primary_blocker_class": "timing_preheat_wait",
            "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
            "control_secondary_blockers": blockers,
            **post_timing_detail(),
        }
    if timing_label == "waiting_near_peak_confirmation":
        return {
            "control_primary_blocker_class": "timing_waiting_near_peak_confirmation",
            "control_primary_next_action": "wait for near-peak confirmation before treating source/price repairs as current blockers",
            "control_secondary_blockers": blockers,
            **post_timing_detail(),
        }
    if (
        timing_label == "watch_only" or city_timing_status in {"sniper_window_watch", "preheat_watch_only"}
    ) and (
        watch_only_fragile_missing_bucket_context
        or source_runtime_flow_block_type
        not in {
            "source_context_replay",
            "regime_replay_with_timing_context",
            "runtime_source_background_repair",
            "hard_source_background_repair",
        }
    ):
        return {
            "control_primary_blocker_class": "timing_watch_only_wait",
            "control_primary_next_action": "wait for a real local entry window before treating strategy/core/source gaps as current blockers",
            "control_secondary_blockers": blockers,
            **post_timing_detail(),
        }
    if timing_label in {"late_hold", "too_late_entry"} or city_timing_status in {
        "post_close_block",
        "late_watch_only",
        "late_local_time_for_tg_watch",
    } or "market_already_moved" in blockers:
        return {
            "control_primary_blocker_class": "timing_after_fact_or_late_context",
            "control_primary_next_action": "wait for a fresh in-window row; keep this row as after-fact or late-context learning only",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "timing_after_fact_or_late_context",
            "post_timing_primary_next_action": "wait for a fresh in-window row; current row is not a repair target",
            "post_timing_secondary_blockers": blockers,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "policy_or_shadow_wait"
    ):
        return {
            "control_primary_blocker_class": "timing_policy_shadow_wait",
            "control_primary_next_action": "wait for a real local entry window; keep shadow/review-only policy in place until source replay evidence is strong enough",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "source_policy_shadow_wait",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only until policy coverage and replayed nowcast agreement allow strict review",
            "post_timing_secondary_blockers": blockers,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "source_preference_review_ready"
        and not (
            advisory_source_preference_shadow_only
            and (
                diagnostic_blocker_class == "core_market"
                or effective_flow_blocker_class == "core_market"
                or "core_probability_too_low" in blockers
                or (
                    timing_allowed_failure_class == "candidate_bucket_mismatch"
                    and timing_allowed_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
                )
            )
        )
    ):
        return {
            "control_primary_blocker_class": "source_preference_review_ready_current",
            "control_primary_next_action": source_runtime_recommended_action
            or "operator-review the observed source preference before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": source_first_secondary,
            "post_timing_primary_blocker_class": "source_preference_review_ready_current",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "operator-review the observed source preference before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": source_first_secondary,
        }
    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "observed_support_refresh_required"
    ):
        return {
            "control_primary_blocker_class": "observed_support_refresh_current",
            "control_primary_next_action": source_runtime_recommended_action
            or "refresh observed support before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "observed_support_refresh_current",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "refresh observed support before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": blockers,
        }
    if source_runtime_flow_block_type in {"source_context_replay", "regime_replay_with_timing_context"}:
        if advisory_source_preference_shadow_only and (
            diagnostic_blocker_class == "core_market"
            or effective_flow_blocker_class == "core_market"
            or "core_probability_too_low" in blockers
            or (
                timing_allowed_failure_class == "candidate_bucket_mismatch"
                and timing_allowed_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
            )
        ):
            pass
        else:
            return {
                "control_primary_blocker_class": "source_context_replay",
                "control_primary_next_action": source_runtime_recommended_action
                or "repair source replay before treating this row as a current money-lane repair candidate",
                "control_secondary_blockers": blockers,
                "post_timing_primary_blocker_class": "source_context_replay",
                "post_timing_primary_next_action": source_runtime_recommended_action
                or "repair source replay before treating this row as a current money-lane repair candidate",
                "post_timing_secondary_blockers": blockers,
            }
    if source_runtime_flow_block_type == "hard_source_background_repair":
        return {
            "control_primary_blocker_class": "hard_source_background_repair",
            "control_primary_next_action": source_runtime_recommended_action
            or "resolve hard source/truth conflict before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": source_first_secondary,
            "post_timing_primary_blocker_class": "hard_source_background_repair",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "resolve hard source/truth conflict before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": source_first_secondary,
        }
    if source_runtime_flow_block_type == "runtime_source_background_repair":
        return {
            "control_primary_blocker_class": "source_runtime_background_repair",
            "control_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": source_first_secondary,
            "post_timing_primary_blocker_class": "source_runtime_background_repair",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": source_first_secondary,
        }
    if (
        "gate_not_allowed_for_strict_signal" in row_blockers
        and diagnostic_blocker_class == "passed"
        and effective_flow_blocker_class == "passed"
    ) or (
        not telegram_blockers
        and str(row.get("paper_permission") or "").startswith("paper_blocked_")
    ):
        return {
            "control_primary_blocker_class": "strict_review_gate_block",
            "control_primary_next_action": telegram_primary_next_action
            or timing_next_repair
            or "keep the row in strict-review gate state until current blockers become operator-actionable",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strict_review_gate_block",
            "post_timing_primary_next_action": telegram_primary_next_action
            or timing_next_repair
            or "keep the row in strict-review gate state until current blockers become operator-actionable",
            "post_timing_secondary_blockers": blockers,
        }
    if (
        telegram_blockers
        and timing_allowed_failure_class == "candidate_bucket_mismatch"
        and timing_allowed_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
    ):
        return {
            "control_primary_blocker_class": "candidate_bucket_mismatch_current",
            "control_primary_next_action": timing_next_repair
            or "align paper strategy bucket with the current candidate bucket before strict review",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "candidate_bucket_mismatch_current",
            "post_timing_primary_next_action": timing_next_repair
            or "align paper strategy bucket with the current candidate bucket before strict review",
            "post_timing_secondary_blockers": blockers,
        }
    if price_context_diagnostic_class == "strategy_above_candidate_quote_missing" or price_context_repair_class in {
        "strategy_above_candidate_quote_missing_current",
        "strategy_above_candidate_quote_missing_late_or_historical",
    }:
        return {
            "control_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
            "control_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
            "post_timing_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
            "post_timing_secondary_blockers": blockers,
        }
    if effective_flow_blocker_class == "non_actionable_preflip_not_selected":
        return {
            "control_primary_blocker_class": "non_actionable_preflip_not_selected_current",
            "control_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "post_timing_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "post_timing_secondary_blockers": blockers,
            **strategy_not_selected_deferred_repair(blockers),
        }
    if price_context_repair_class == "strategy_not_selected_by_preflip_alignment" or (
        "missing_candidate_bucket" in blockers
        and price_context_diagnostic_class == "strategy_not_selected_by_preflip_alignment"
    ):
        return {
            "control_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "control_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "post_timing_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "post_timing_secondary_blockers": blockers,
            **strategy_not_selected_deferred_repair(blockers),
        }
    if "source_repair_required" in blockers:
        return {
            "control_primary_blocker_class": "source_repair_required",
            "control_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "source_repair_required",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source/runtime context before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": blockers,
        }
    if "source_context_replay" in blockers:
        return {
            "control_primary_blocker_class": "source_context_replay",
            "control_primary_next_action": source_runtime_recommended_action
            or "repair source replay before treating this row as a current money-lane repair candidate",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "source_context_replay",
            "post_timing_primary_next_action": source_runtime_recommended_action
            or "repair source replay before treating this row as a current money-lane repair candidate",
            "post_timing_secondary_blockers": blockers,
        }
    if "fragile_weather_context" in blockers and "core_probability_too_low" in blockers:
        return {
            "control_primary_blocker_class": "core_probability_fragile_review",
            "control_primary_next_action": "keep the row review-only until both core probability and weather trust strengthen",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "core_probability_fragile_review",
            "post_timing_primary_next_action": "keep the row review-only until both core probability and weather trust strengthen",
            "post_timing_secondary_blockers": blockers,
        }
    if "fallback_probability_surface" in blockers and telegram_model_quality_only:
        return {
            "control_primary_blocker_class": "model_quality_probability_surface",
            "control_primary_next_action": "refresh model/Herbie probability surface before treating the row as promotion-ready",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "model_quality_probability_surface",
            "post_timing_primary_next_action": "refresh model/Herbie probability surface before treating the row as promotion-ready",
            "post_timing_secondary_blockers": blockers,
        }
    if "fragile_weather_context" in blockers:
        return {
            "control_primary_blocker_class": "fragile_weather_review",
            "control_primary_next_action": "keep the row review-only until weather/context evidence strengthens",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "fragile_weather_review",
            "post_timing_primary_next_action": "keep the row review-only until weather/context evidence strengthens",
            "post_timing_secondary_blockers": blockers,
        }
    if diagnostic_blocker_class == "core_market" or effective_flow_blocker_class == "core_market":
        return {
            "control_primary_blocker_class": "core_market_confirmation_gap_current",
            "control_primary_next_action": telegram_primary_next_action
            or "improve core/market confirmation before strict review; do not weaken TG gate",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "core_market_confirmation_gap_current",
            "post_timing_primary_next_action": telegram_primary_next_action
            or "improve core/market confirmation before strict review; do not weaken TG gate",
            "post_timing_secondary_blockers": blockers,
        }
    if "core_probability_too_low" in blockers:
        return {
            "control_primary_blocker_class": "core_probability_low",
            "control_primary_next_action": telegram_primary_next_action
            or "raise core probability quality before treating this row as promotion-ready",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "core_probability_low",
            "post_timing_primary_next_action": telegram_primary_next_action
            or "raise core probability quality before treating this row as promotion-ready",
            "post_timing_secondary_blockers": blockers,
        }
    return {
        "control_primary_blocker_class": diagnostic_blocker_class or effective_flow_blocker_class or timing_failure_class or timing_allowed_core_repair_class or "passed",
        "control_primary_next_action": telegram_primary_next_action or timing_next_repair or "no active blocker",
        "control_secondary_blockers": blockers,
        "post_timing_primary_blocker_class": diagnostic_blocker_class or effective_flow_blocker_class or timing_failure_class or timing_allowed_core_repair_class or "passed",
        "post_timing_primary_next_action": telegram_primary_next_action or timing_next_repair or "no active blocker",
        "post_timing_secondary_blockers": blockers,
        "source_first_strategy_without_bucket": source_first_strategy_without_bucket,
        "source_first_strategy_without_bucket_next_action": source_first_strategy_without_bucket_next_action,
    }
