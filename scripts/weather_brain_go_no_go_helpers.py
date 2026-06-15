from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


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


def _watch_focus_detail(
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
            and "core_probability_too_low" not in secondary
            and "fallback_probability_surface" not in secondary
        ):
            return {
                "post_timing_primary_blocker_class": "candidate_bucket_not_formed_after_window",
                "post_timing_primary_next_action": "wait for the selected candidate bucket to form clearly before treating the row as promotion-ready",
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
    if source_runtime_flow_block_type in {"source_context_replay", "regime_replay_with_timing_context"}:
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
        effective_flow_blocker_class == "non_actionable_preflip_not_selected"
        or timing_failure_class == "strategy_not_selected_by_preflip_alignment"
    ):
        return {
            "control_primary_blocker_class": "non_actionable_preflip_not_selected_current",
            "control_primary_next_action": timing_next_repair
            or "do not repair this paper row first; preflip selected a different strategy bucket",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "post_timing_primary_next_action": timing_next_repair
            or "do not repair this paper row first; preflip selected a different strategy bucket",
            "post_timing_secondary_blockers": blockers,
            **strategy_not_selected_deferred_repair(blockers),
        }
    if effective_flow_blocker_class == "core_market" or (
        not effective_flow_blocker_class
        and diagnostic_blocker_class == "core_market"
        and diagnostic_reason_group == "core_market_not_confirming_strategy"
    ):
        if (
            timing_allowed_failure_class == "candidate_bucket_mismatch"
            or timing_allowed_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
        ):
            return {
                "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                "control_primary_next_action": timing_next_repair
                or "align paper strategy bucket with current preflip candidate bucket before strict review",
                "control_secondary_blockers": blockers,
                "post_timing_primary_blocker_class": "candidate_bucket_mismatch_current",
                "post_timing_primary_next_action": timing_next_repair
                or "align paper strategy bucket with current preflip candidate bucket before strict review",
                "post_timing_secondary_blockers": blockers,
            }
        return {
            "control_primary_blocker_class": "core_market_confirmation_gap_current",
            "control_primary_next_action": timing_next_repair
            or "improve core/market confirmation before strict review; do not weaken TG gate",
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "core_market_confirmation_gap_current",
            "post_timing_primary_next_action": timing_next_repair
            or "improve core/market confirmation before strict review; do not weaken TG gate",
            "post_timing_secondary_blockers": blockers,
        }
    if timing_next_repair:
        return {
            "control_primary_blocker_class": "strict_review_gate_block",
            "control_primary_next_action": timing_next_repair,
            "control_secondary_blockers": blockers,
            "post_timing_primary_blocker_class": "strict_review_gate_block",
            "post_timing_primary_next_action": timing_next_repair,
            "post_timing_secondary_blockers": blockers,
        }
    return {
        "control_primary_blocker_class": "telegram_gate_blockers",
        "control_primary_next_action": telegram_primary_next_action
        or "inspect current blockers before changing any gate",
        "control_secondary_blockers": blockers,
        "post_timing_primary_blocker_class": "telegram_gate_blockers",
        "post_timing_primary_next_action": telegram_primary_next_action
        or "inspect current blockers before changing any gate",
        "post_timing_secondary_blockers": blockers,
        "source_first_strategy_without_bucket": source_first_strategy_without_bucket,
        "source_first_strategy_without_bucket_next_action": source_first_strategy_without_bucket_next_action,
    }


def current_money_lane_watchlist(
    strict_rows: Sequence[Mapping[str, Any]],
    money_strategies: set[str],
    telegram_blocker_by_icao: Mapping[str, Any],
    source_rows_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, Any]]:
    rows_ = [row for row in strict_rows if isinstance(row, Mapping)]
    watch_rows = [
        row
        for row in rows_
        if str(row.get("strategy") or "").strip() in money_strategies
        and not bool(row.get("strict_paper_signal_candidate"))
        and any(
            [
                str(row.get("current_brain_verdict") or "").strip(),
                str(row.get("current_source_trust") or "").strip(),
                str(row.get("paper_timing_label") or "").strip(),
                str(row.get("diagnostic_blocker_subclass") or "").strip(),
                bool(row.get("blockers")),
            ]
        )
    ]
    by_icao_latest: dict[str, Mapping[str, Any]] = {}

    def sort_key(row: Mapping[str, Any]) -> tuple[str, int, int, str]:
        timing_label = str(row.get("paper_timing_label") or "").strip()
        timing_priority = {
            "waiting_near_peak_confirmation": 0,
            "too_early_preheat": 1,
            "entry_window": 2,
            "late_hold": 3,
        }.get(timing_label, 4)
        return (
            str(row.get("local_date") or "").strip(),
            -timing_priority,
            0 if str(row.get("diagnostic_blocker_class") or "") != "passed" else 1,
            0 if str(row.get("paper_permission") or "") == "paper_sim_weather_supported_soft" else 1,
            str(row.get("strategy") or ""),
        )

    for row in watch_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        current = by_icao_latest.get(icao)
        if current is None or sort_key(row) > sort_key(current):
            by_icao_latest[icao] = row

    selected_rows = list(by_icao_latest.values())
    selected_rows.sort(key=lambda row: (str(row.get("icao") or ""), str(row.get("strategy") or "")))
    selected_rows.sort(
        key=lambda row: (
            {
                "waiting_near_peak_confirmation": 0,
                "too_early_preheat": 1,
                "entry_window": 2,
                "late_hold": 3,
            }.get(str(row.get("paper_timing_label") or "").strip(), 4),
            0 if str(row.get("diagnostic_blocker_class") or "") != "passed" else 1,
            0 if str(row.get("paper_permission") or "") == "paper_sim_weather_supported_soft" else 1,
        )
    )
    selected_rows.sort(key=lambda row: str(row.get("local_date") or "").strip(), reverse=True)

    def blocker_join(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
        joined = telegram_blocker_by_icao.get(str(row.get("icao") or "").strip().upper())
        if isinstance(joined, Mapping):
            candidates = [joined]
        elif isinstance(joined, Sequence):
            candidates = [item for item in joined if isinstance(item, Mapping)]
        else:
            candidates = []
        if not candidates:
            return None

        row_local_date = str(row.get("local_date") or "").strip()
        row_strategy = str(row.get("strategy") or "").strip()

        def matches(candidate: Mapping[str, Any]) -> bool:
            candidate_local_date = str(candidate.get("local_date") or "").strip()
            candidate_strategy = str(candidate.get("strategy") or "").strip()
            if row_local_date and candidate_local_date and candidate_local_date != row_local_date:
                return False
            if row_strategy and candidate_strategy and candidate_strategy != row_strategy:
                return False
            return True

        matched = [candidate for candidate in candidates if matches(candidate)]
        if not matched:
            return None

        matched.sort(
            key=lambda candidate: (
                0 if str(candidate.get("local_date") or "").strip() == row_local_date and row_local_date else 1,
                0 if str(candidate.get("strategy") or "").strip() == row_strategy and row_strategy else 1,
                0 if str(candidate.get("strategy") or "").strip() else 1,
            )
        )
        return matched[0]

    def source_join(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
        if not isinstance(source_rows_by_icao, Mapping):
            return None
        joined = source_rows_by_icao.get(str(row.get("icao") or "").strip().upper())
        return joined if isinstance(joined, Mapping) else None

    output: list[dict[str, Any]] = []
    for row in selected_rows[:limit]:
        blocker = blocker_join(row)
        source = source_join(row)
        weather_brain_gate = str(row.get("weather_brain_gate") or "").strip()
        diagnostic_reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
        diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "").strip()
        strategy_bucket_missing_class = str(row.get("strategy_bucket_missing_class") or "").strip()
        preflip_bucket_link_status = str(row.get("preflip_bucket_link_status") or "").strip()
        alignment_reason = str(row.get("alignment_reason") or "").strip()
        telegram_blockers = (
            [
                str(item.get("blocker"))
                for item in (blocker.get("blockers") or [])
                if isinstance(item, Mapping) and str(item.get("blocker") or "").strip()
            ]
            if blocker
            else (
                [str(item) for item in (row.get("telegram_blockers") or []) if str(item).strip()]
                if isinstance(row.get("telegram_blockers"), list)
                else []
            )
        )
        telegram_primary_next_action = blocker.get("primary_next_action") if blocker else row.get("telegram_primary_next_action")
        source_runtime_flow_block_type = source.get("current_flow_block_type") if source else None
        source_runtime_resolution_class = source.get("resolution_class") if source else None
        source_runtime_recommended_action = None
        if source and source_runtime_resolution_class == "source_preference_review_ready":
            source_runtime_recommended_action = source.get("next_evidence_gate")
        elif source and source_runtime_flow_block_type in {
            "hard_source_background_repair",
            "runtime_source_background_repair",
        }:
            source_runtime_recommended_action = source.get("runtime_repair_next_action") or source.get("next_action")
        if not (source_runtime_recommended_action and str(source_runtime_recommended_action).strip()):
            source_runtime_recommended_action = (
                source.get("recommended_action")
                if source and str(source.get("recommended_action") or "").strip()
                else (source.get("next_action") if source else None)
            )
        source_first = any(
            [
                source_runtime_flow_block_type in {"hard_source_background_repair", "runtime_source_background_repair"},
                str(row.get("current_source_trust") or "").strip() == "source_repair_required",
                str(row.get("source_diagnostic_class") or "").strip() == "source_repair_required",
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
        price_context_diagnostic_class = str(row.get("price_context_diagnostic_class") or "").strip()
        price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
        telegram_model_quality_only_upstream = (
            bool(blocker.get("model_quality_only"))
            if blocker
            else bool(row.get("telegram_model_quality_only"))
        )
        telegram_model_quality_only = telegram_model_quality_only_upstream
        telegram_model_quality_only_override_reason: str | None = None
        if telegram_model_quality_only and (
            price_context_diagnostic_class == "strategy_above_candidate_quote_missing"
            or price_context_repair_class
            in {
                "strategy_above_candidate_quote_missing_current",
                "strategy_above_candidate_quote_missing_late_or_historical",
                "strategy_not_selected_by_preflip_alignment",
            }
        ):
            telegram_model_quality_only = False
            telegram_model_quality_only_override_reason = (
                f"price_context_override:{price_context_repair_class or price_context_diagnostic_class}"
            )
        focus = _watch_focus_detail(
            row,
            telegram_blockers=telegram_blockers,
            telegram_model_quality_only=telegram_model_quality_only,
            telegram_model_quality_only_upstream=telegram_model_quality_only_upstream,
            telegram_primary_next_action=telegram_primary_next_action,
            source_row=source,
            source_runtime_flow_block_type=source_runtime_flow_block_type,
            source_runtime_resolution_class=source_runtime_resolution_class,
            source_runtime_recommended_action=source_runtime_recommended_action,
        )
        control_primary = str(focus.get("control_primary_blocker_class") or "")
        post_timing_primary = str(focus.get("post_timing_primary_blocker_class") or "")
        current_repair_allowed = control_primary not in {
            "timing_preheat_wait",
            "timing_waiting_near_peak_confirmation",
            "timing_watch_only_wait",
            "timing_after_fact_or_late_context",
            "timing_policy_shadow_wait",
        }
        post_timing_repair_candidate = post_timing_primary not in {
            "",
            "pure_timing_wait",
            "timing_after_fact_or_late_context",
            "source_policy_shadow_wait",
            "strategy_not_selected_by_preflip_alignment",
        }
        item = {
            "icao": str(row.get("icao") or "").strip().upper(),
            "city": row.get("city"),
            "local_date": row.get("local_date"),
            "strategy": row.get("strategy"),
            "paper_permission": row.get("paper_permission"),
            "effective_flow_blocker_class": row.get("effective_flow_blocker_class"),
            "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
            "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
            "strict_review_backlog_class": row.get("strict_review_backlog_class"),
            "current_brain_verdict": row.get("current_brain_verdict"),
            "current_source_trust": row.get("current_source_trust"),
            "paper_timing_label": row.get("paper_timing_label"),
            "city_timing_status": row.get("city_timing_status") or row.get("timing_status"),
            "price_context_diagnostic_class": row.get("price_context_diagnostic_class"),
            "price_context_repair_class": row.get("price_context_repair_class"),
            "preflip_candidate_next_bucket": row.get("preflip_candidate_next_bucket"),
            "preflip_primary_bucket": row.get("preflip_primary_bucket"),
            "preflip_candidate_probability_method": row.get("preflip_candidate_probability_method"),
            "preflip_candidate_core_confidence": row.get("preflip_candidate_core_confidence"),
            "preflip_model_quality_only": (
                blocker.get("preflip_model_quality_only")
                if blocker
                else row.get("preflip_model_quality_only")
            ),
            "price_context_bucket_delta": row.get("price_context_bucket_delta"),
            "price_context_primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
            "source_diagnostic_class": row.get("source_diagnostic_class"),
            "source_repair_class": row.get("source_repair_class"),
            "source_runtime_flow_block_type": source_runtime_flow_block_type,
            "source_runtime_resolution_class": source_runtime_resolution_class,
            "source_runtime_alert_scope": source.get("source_alert_scope") if source else None,
            "source_runtime_replay_priority": source.get("source_replay_priority") if source else None,
            "source_runtime_recommended_action": source_runtime_recommended_action,
            "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
            "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
            "timing_allowed_next_repair": row.get("timing_allowed_next_repair"),
            "telegram_row_state": blocker.get("row_state") if blocker else row.get("telegram_row_state"),
            "telegram_primary_next_action": telegram_primary_next_action,
            "telegram_blockers": telegram_blockers,
            "telegram_fragile_weather_context": (
                "fragile_weather_context"
                in {
                    str(item.get("blocker"))
                    for item in (blocker.get("blockers") or [])
                    if isinstance(item, Mapping)
                }
                if blocker
                else bool(row.get("telegram_fragile_weather_context"))
            ),
            "telegram_fallback_probability_surface": (
                "fallback_probability_surface"
                in {
                    str(item.get("blocker"))
                    for item in (blocker.get("blockers") or [])
                    if isinstance(item, Mapping)
                }
                if blocker
                else bool(row.get("telegram_fallback_probability_surface"))
            ),
            "telegram_preflip_model_quality_only": (
                blocker.get("preflip_model_quality_only")
                if blocker
                else row.get("telegram_preflip_model_quality_only")
            ),
            "telegram_model_quality_only_upstream": telegram_model_quality_only_upstream,
            "telegram_model_quality_only_override_reason": telegram_model_quality_only_override_reason,
            "telegram_model_quality_only": telegram_model_quality_only,
            **focus,
            "current_repair_allowed": current_repair_allowed,
            "current_repair_scope": "current" if current_repair_allowed else "wait_for_timing_window",
            "post_timing_repair_candidate": post_timing_repair_candidate,
            "blockers": row.get("blockers") if isinstance(row.get("blockers"), list) else [],
        }
        if row.get("weather_brain_gate") is not None:
            item["weather_brain_gate"] = row.get("weather_brain_gate")
        if row.get("diagnostic_blocker_reason_group") is not None:
            item["diagnostic_blocker_reason_group"] = row.get("diagnostic_blocker_reason_group")
        if row.get("alignment_reason") is not None:
            item["alignment_reason"] = row.get("alignment_reason")
        if row.get("strategy_bucket_missing_class") is not None:
            item["strategy_bucket_missing_class"] = row.get("strategy_bucket_missing_class")
        if row.get("preflip_bucket_link_status") is not None:
            item["preflip_bucket_link_status"] = row.get("preflip_bucket_link_status")
        if source_first_strategy_without_bucket:
            item["source_first_strategy_without_bucket"] = True
            item["source_first_strategy_without_bucket_next_action"] = (
                source_first_strategy_without_bucket_next_action
            )
        output.append(item)
    return output


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def summary_icao_list(summary_map: Mapping[str, Any], *keys: str) -> set[str]:
    out: set[str] = set()
    for key in keys:
        values = summary_map.get(key)
        if not isinstance(values, list):
            continue
        for item in values:
            icao = str(item or "").strip().upper()
            if icao:
                out.add(icao)
    return out


def source_gap_icaos(payload: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        gaps = {str(item) for item in (row.get("brain_gaps") or []) if str(item)}
        if icao and any("source" in gap or "taf" in gap or "nowcast" in gap for gap in gaps):
            out.add(icao)
    return out


def timing_suppressed_quality_repair_detail(
    raw_p1_icaos: Sequence[str],
    timing_payload: Mapping[str, Any],
    *,
    timing_suppressed_quality_repair_statuses: set[str],
) -> tuple[list[str], list[dict[str, Any]]]:
    timing_rows = rows_by_icao(timing_payload)
    suppressed: list[str] = []
    details: list[dict[str, Any]] = []
    for icao in sorted({str(item).strip().upper() for item in raw_p1_icaos if str(item).strip()}):
        row = timing_rows.get(icao)
        if not row:
            continue
        timing_status = str(row.get("timing_status") or row.get("city_timing_status") or "").strip()
        if timing_status not in timing_suppressed_quality_repair_statuses:
            continue
        suppressed.append(icao)
        details.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "timing_status": timing_status,
                "recommended_action": row.get("recommended_action"),
                "brain_verdict": row.get("brain_verdict"),
                "source_trust": row.get("source_trust"),
                "local_open_hour": row.get("local_open_hour"),
                "local_close_hour": row.get("local_close_hour"),
                "scope": "timing_suppressed_background_quality_repair",
                "next_action": "keep TG/strict suppressed; repair source/brain only when a fresh entry window makes it gate-relevant",
            }
        )
    return suppressed, details


def source_drilldown_present(payload: Mapping[str, Any]) -> bool:
    return bool(payload.get("summary") or rows(payload))


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def stage_name(
    *,
    supported_rows: int,
    closed_rows: int,
    validation_min_closed: int,
    edge_min_closed: int,
    promotion_min_closed: int,
) -> str:
    if supported_rows <= 0:
        return "collecting_supported_rows"
    if closed_rows < validation_min_closed:
        return "collecting_supported_closes"
    if closed_rows < edge_min_closed:
        return "validation_window"
    if closed_rows < promotion_min_closed:
        return "edge_window"
    return "promotion_window"


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "money_allowed_by_this_report": False,
    }
