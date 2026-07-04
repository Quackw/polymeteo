from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Mapping

from scripts.weather_brain_paper_trade_io import safe_float
from scripts.weather_brain_paper_trade_lineage import lineage_summary

TIMING_ONLY_REASON_GROUPS = {
    "after_fact_market_already_moved",
    "waiting_near_peak_confirmation",
}
LIVE_REPAIR_TIMING_LABELS = {"entry_window"}
NON_ACTIONABLE_REPAIR_FOCUS_DECISIONS = {
    "lesson_only",
    "paper_rehearsal",
    "review_only_city_quarantine",
    "watch_only",
}
WATCH_ONLY_NON_ACTIONABLE_POST_WINDOW_CLASSES = {
    "core_probability_fragile_review_after_window",
    "fragile_weather_review_after_window",
    "core_or_strategy_repair_after_window",
    "model_quality_core_probability_fragile_after_window",
    "model_quality_probability_surface_after_window",
    "model_quality_probability_surface_fragile_after_window",
}
EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS = {
    "candidate_bucket_mismatch_current": "candidate_bucket_mismatch_late_or_historical",
    "core_or_strategy_repair": "core_or_strategy_repair_after_window",
    "core_probability_fragile_review": "core_probability_fragile_review_after_window",
    "fragile_weather_review": "fragile_weather_review_after_window",
    "source_context_replay": "source_context_replay_after_window",
    "strategy_above_candidate_quote_missing_current": "strategy_above_candidate_quote_missing_after_window",
}
SOURCE_RUNTIME_POST_WINDOW_FOCUS_CLASSES = {
    "observed_source_split_replay_after_window",
    "post_peak_closeout_replay_after_window",
    "nocturnal_daymax_replay_after_window",
}


def _is_source_repair_shadow(row: Mapping[str, Any]) -> bool:
    current_source_trust = str(row.get("current_source_trust") or "").strip()
    alignment_reason = str(row.get("alignment_reason") or "").strip()
    gate = str(row.get("weather_brain_gate") or "").strip()
    blockers = _telegram_blockers(row)
    source_blocker_present = "source_repair_required" in blockers
    return any(
        [
            current_source_trust == "source_repair_required",
            alignment_reason == "source_repair_required",
            gate == "blocked_by_weather_brain_repair",
            source_blocker_present and current_source_trust in {"", "unknown"},
        ]
    )


def _is_non_actionable_preflip_not_selected_focus(row: Mapping[str, Any]) -> bool:
    reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
    price_context_diagnostic_class = str(row.get("price_context_diagnostic_class") or "").strip()
    preflip_bucket_link_status = str(row.get("preflip_bucket_link_status") or "").strip()
    price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
    effective_flow_blocker_class = str(row.get("effective_flow_blocker_class") or "").strip()
    timing_allowed_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
    timing_allowed_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
    if price_context_repair_class == "strategy_not_selected_by_preflip_alignment":
        return True
    if effective_flow_blocker_class == "non_actionable_preflip_not_selected":
        return True
    if timing_allowed_failure_class == "strategy_not_selected_by_preflip_alignment":
        return True
    if reason_group == "no_strategy_bucket_alignment_and_core_market_not_confirming":
        if price_context_repair_class in {
            "candidate_bucket_mismatch_current",
            "strategy_above_candidate_quote_missing_current",
        }:
            return False
        if price_context_diagnostic_class == "strategy_above_candidate_quote_missing":
            return False
        if timing_allowed_failure_class == "candidate_bucket_mismatch":
            return False
        if timing_allowed_core_repair_class == "repair_bucket_alignment_before_core_confirmation":
            return False
        return True
    return (
        reason_group
        in {
            "no_strategy_bucket_alignment",
        }
        and preflip_bucket_link_status == "missing_strategy_bucket"
    )


def _is_non_actionable_repair_focus_decision(row: Mapping[str, Any]) -> bool:
    return str(row.get("strategy_decision") or "").strip() in NON_ACTIONABLE_REPAIR_FOCUS_DECISIONS


def _is_historical_repair_snapshot_cleared(row: Mapping[str, Any]) -> bool:
    return bool(row.get("historical_repair_snapshot_cleared"))


def _repair_focus_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("paper_timing_label") or ""),
            str(item.get("diagnostic_blocker_reason_group") or ""),
        ),
    ):
        current_repair_focus_class = str(row.get("price_context_repair_class") or "").strip()
        if current_repair_focus_class in {"", "ok", "strategy_not_selected_by_preflip_alignment"}:
            current_repair_focus_class = ""
        elif _non_actionable_quote_gap_review_bridge_current(row):
            current_repair_focus_class = "review_only_low_core_bridge_current"
        if not current_repair_focus_class:
            reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
            timing_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
            timing_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
            if (
                reason_group == "strategy_bucket_not_primary_or_runner"
                and str(row.get("preflip_bucket_link_status") or "").strip() == "strategy_above_candidate"
            ):
                if _non_actionable_quote_gap_review_bridge_current(row):
                    current_repair_focus_class = "review_only_low_core_bridge_current"
                else:
                    current_repair_focus_class = "strategy_above_candidate_quote_missing_current"
            elif (
                reason_group == "core_market_not_confirming_strategy"
            ):
                source_focus_class = _source_context_replay_focus_class(row)
                if source_focus_class:
                    current_repair_focus_class = source_focus_class
                elif (
                    timing_failure_class == "candidate_bucket_mismatch"
                    or timing_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
                ):
                    current_repair_focus_class = "candidate_bucket_mismatch_current"
                else:
                    current_repair_focus_class = _current_core_market_quality_repair_class(row) or ""
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                **(
                    {"current_repair_focus_class": current_repair_focus_class}
                    if current_repair_focus_class
                    else {}
                ),
            }
        )
    return details


def _current_bucket_alignment_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("strategy") or ""),
            str(item.get("diagnostic_blocker_reason_group") or ""),
        ),
    ):
        if str(row.get("diagnostic_blocker_class") or "").strip() != "bucket_alignment":
            continue
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "strategy_bucket": row.get("strategy_bucket"),
                "brain_primary_bucket": row.get("brain_primary_bucket"),
                "brain_runner_buckets": row.get("brain_runner_buckets"),
                "brain_verdict": row.get("brain_verdict"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
                "preflip_bucket_used_for_link": row.get("preflip_bucket_used_for_link"),
                "preflip_candidate_core_probability": row.get("preflip_candidate_core_probability"),
                "preflip_candidate_market_verdict": row.get("preflip_candidate_market_verdict"),
                "price_context_market_status": row.get("price_context_market_status"),
            }
        )
    return details


def _current_timing_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("paper_timing_label") or ""),
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("strategy") or ""),
        ),
    ):
        if str(row.get("diagnostic_blocker_class") or "").strip() != "timing":
            continue
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "preflip_signal_status": row.get("preflip_signal_status"),
                "preflip_signal_reasons": row.get("preflip_signal_reasons"),
                "city_timing_status": row.get("city_timing_status"),
                "city_timing_recommended_action": row.get("city_timing_recommended_action"),
                "city_timing_tg_allowed": row.get("city_timing_tg_allowed"),
                "telegram_row_state": row.get("telegram_row_state"),
                "strategy_bucket": row.get("strategy_bucket"),
                "brain_primary_bucket": row.get("brain_primary_bucket"),
                "brain_runner_buckets": row.get("brain_runner_buckets"),
                "brain_verdict": row.get("brain_verdict"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
                "preflip_candidate_core_probability": row.get("preflip_candidate_core_probability"),
                "preflip_candidate_market_verdict": row.get("preflip_candidate_market_verdict"),
            }
        )
    return details


def _counter_from_list_field(rows: list[Mapping[str, Any]], field: str) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for row in rows:
        values = row.get(field) or []
        if not isinstance(values, list):
            values = [values]
        for value in values:
            text = str(value).strip()
            if text:
                counter[text] += 1
    return dict(counter)


def _before_peak_hours_summary(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    values: list[float] = []
    for row in rows:
        for reason in row.get("preflip_signal_reasons") or []:
            match = re.search(r"before_peak:([0-9.]+)h", str(reason))
            if match:
                values.append(round(float(match.group(1)), 4))
    values.sort()
    return {
        "count": len(values),
        "min": values[0] if values else None,
        "max": values[-1] if values else None,
        "values": values,
    }


def _signal_reasons(row: Mapping[str, Any]) -> set[str]:
    return {
        str(item).strip()
        for item in (row.get("preflip_signal_reasons") or [])
        if str(item).strip()
    }


def _telegram_blockers(row: Mapping[str, Any]) -> set[str]:
    return {
        str(item).strip()
        for item in (row.get("telegram_blockers") or [])
        if str(item).strip()
    }


def _source_runtime_flow_block_type(row: Mapping[str, Any]) -> str:
    return str(row.get("source_runtime_flow_block_type") or "").strip()


def _source_runtime_resolution_class(row: Mapping[str, Any]) -> str:
    return str(row.get("source_runtime_resolution_class") or "").strip()


def _source_context_replay_focus_class(row: Mapping[str, Any]) -> str | None:
    if "source_context_replay" not in _telegram_blockers(row):
        return None
    flow_block_type = _source_runtime_flow_block_type(row)
    resolution_class = _source_runtime_resolution_class(row)
    if flow_block_type == "source_context_replay" and resolution_class == "source_preference_review_ready":
        return "source_preference_review_ready_current"
    if flow_block_type == "source_context_replay" and resolution_class == "observed_support_refresh_required":
        return "observed_support_refresh_current"
    if flow_block_type == "source_context_replay" and resolution_class == "observed_source_split_replay_required":
        return "observed_source_split_replay_current"
    if flow_block_type in {"", "source_context_replay"}:
        return "source_context_replay"
    return None


def _has_fragile_weather_context(row: Mapping[str, Any]) -> bool:
    return bool(row.get("telegram_fragile_weather_context")) or any(
        "fragile_weather_context" in reason for reason in _signal_reasons(row)
    ) or "fragile_weather_context" in _telegram_blockers(row)


def _has_fallback_probability_surface(row: Mapping[str, Any]) -> bool:
    return (
        bool(row.get("telegram_fallback_probability_surface"))
        or "fallback_probability_surface" in _telegram_blockers(row)
        or str(row.get("preflip_candidate_probability_method") or "").strip().startswith("fallback_")
    )


def _is_model_quality_only(row: Mapping[str, Any]) -> bool:
    return bool(
        row.get("preflip_model_quality_only")
        or row.get("telegram_preflip_model_quality_only")
        or row.get("telegram_model_quality_only_upstream")
    )


def _has_core_probability_too_low(row: Mapping[str, Any]) -> bool:
    return "core_probability_too_low" in _telegram_blockers(row) or any(
        "core_probability_too_low" in str(item).strip()
        for item in (row.get("preflip_strategy_core_blockers") or [])
        if str(item).strip()
    )


def _non_actionable_quote_gap_review_bridge_current(row: Mapping[str, Any]) -> bool:
    price_context_diagnostic_class = str(row.get("price_context_diagnostic_class") or "").strip()
    price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
    price_relevance_class = str(row.get("price_relevance_class") or "").strip()
    price_required_for_strict_watch = bool(row.get("price_required_for_strict_watch"))
    blockers = _telegram_blockers(row)
    return (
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
        and "review_only_low_core_bridge" in blockers
        and _is_model_quality_only(row)
    )


def _current_core_market_quality_repair_class(row: Mapping[str, Any]) -> str | None:
    fragile = _has_fragile_weather_context(row)
    fallback = _has_fallback_probability_surface(row)
    core_probability_low = _has_core_probability_too_low(row)
    if fallback and core_probability_low and fragile:
        return "core_market_probability_surface_core_probability_fragile_current"
    if fallback and fragile:
        return "core_market_probability_surface_fragile_current"
    if fallback and core_probability_low:
        return "core_market_probability_surface_core_probability_current"
    if core_probability_low and fragile:
        return "core_market_core_probability_fragile_current"
    if fallback:
        return "core_market_probability_surface_current"
    if core_probability_low:
        return "core_market_core_probability_current"
    if fragile:
        return "core_market_fragile_weather_context_current"
    return None


def _post_window_repair_class(row: Mapping[str, Any]) -> str | None:
    if str(row.get("post_timing_primary_blocker_class") or "").strip() in {
        "source_policy_shadow_wait_after_window",
        "review_only_low_core_bridge_after_window",
    }:
        return None
    if (
        str(row.get("source_runtime_flow_block_type") or "").strip() == "source_context_replay"
        and str(row.get("source_runtime_resolution_class") or "").strip() == "source_preference_review_ready"
        and str(row.get("source_runtime_alert_scope") or "").strip() == "watch_or_advisory_no_hard_source"
        and str(row.get("source_runtime_replay_priority") or "").strip() == "watch"
        and str(row.get("current_lane_exposure_state") or "").strip()
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and str(row.get("paper_timing_label") or "").strip() == "watch_only"
    ):
        return None
    if (
        str(row.get("source_runtime_flow_block_type") or "").strip() == "timing_or_truth_wait"
        and str(row.get("source_runtime_resolution_class") or "").strip() == "timing_wait"
        and str(row.get("source_runtime_alert_scope") or "").strip() == "watch_or_advisory_no_hard_source"
        and str(row.get("source_runtime_replay_priority") or "").strip() == "watch"
        and str(row.get("current_lane_exposure_state") or "").strip()
        in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and str(row.get("paper_timing_label") or "").strip() == "watch_only"
    ):
        return None
    if _is_non_actionable_repair_focus_decision(row):
        return None
    if _is_non_actionable_preflip_not_selected_focus(row):
        return None
    if _is_historical_repair_snapshot_cleared(row):
        return None
    reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
    if reason_group not in {
        "after_fact_market_already_moved",
        "no_strategy_bucket_alignment_and_core_market_not_confirming",
    }:
        return None
    fragile = _has_fragile_weather_context(row)
    fallback = _has_fallback_probability_surface(row)
    model_quality_only = _is_model_quality_only(row)
    core_probability_low = _has_core_probability_too_low(row)
    if reason_group == "no_strategy_bucket_alignment_and_core_market_not_confirming":
        if model_quality_only and fallback:
            return "strategy_mismatch_deferred_model_quality_probability_surface"
        if model_quality_only and core_probability_low and fragile:
            return "strategy_mismatch_deferred_model_quality_core_probability_fragile"
        if fallback:
            return "strategy_mismatch_deferred_probability_surface"
        if core_probability_low and fragile:
            return "strategy_mismatch_deferred_core_probability_fragile"
        return "strategy_mismatch_deferred_alignment_only"
    if model_quality_only and core_probability_low and fragile:
        return "model_quality_core_probability_fragile_after_window"
    if model_quality_only and fallback and fragile:
        return "model_quality_probability_surface_fragile_after_window"
    if model_quality_only and fallback:
        return "model_quality_probability_surface_after_window"
    if core_probability_low and fragile:
        return "core_probability_fragile_after_window"
    if fallback:
        return "probability_surface_repair_after_window"
    return None


def _source_shadowed_quality_repair_class(row: Mapping[str, Any]) -> str | None:
    if not _is_source_repair_shadow(row):
        return None
    fragile = _has_fragile_weather_context(row)
    fallback = _has_fallback_probability_surface(row)
    model_quality_only = _is_model_quality_only(row)
    core_probability_low = _has_core_probability_too_low(row)
    if model_quality_only and core_probability_low and fragile:
        return "model_quality_core_probability_fragile"
    if model_quality_only and fallback:
        return "model_quality_probability_surface"
    if core_probability_low and fragile:
        return "core_probability_fragile"
    if fallback:
        return "probability_surface_repair"
    return None


def _include_source_shadowed_quality_focus(row: Mapping[str, Any]) -> bool:
    if _source_shadowed_quality_repair_class(row) is None:
        return False
    timing_label = str(row.get("paper_timing_label") or "").strip()
    reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
    if timing_label in {"late_hold", "unknown", "watch_only"}:
        return False
    if reason_group in {
        "after_fact_market_already_moved",
        "timing_late_hold:not_active",
        "timing_watch_only:cancelled",
    }:
        return False
    return True


def _post_window_repair_focus_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("paper_timing_label") or ""),
            str(item.get("diagnostic_blocker_reason_group") or ""),
        ),
    ):
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "post_window_repair_class": _post_window_repair_class(row) or "unknown",
            }
        )
    return details


def _normalized_explicit_post_window_class(row: Mapping[str, Any]) -> str:
    repair_class = str(row.get("post_timing_primary_blocker_class") or "").strip()
    if not repair_class:
        return "unknown"
    return EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS.get(repair_class, repair_class)


def _is_non_actionable_watch_only_post_window_focus(
    row: Mapping[str, Any],
    post_window_class: str,
) -> bool:
    return (
        str(row.get("paper_timing_label") or "").strip() == "watch_only"
        and post_window_class in WATCH_ONLY_NON_ACTIONABLE_POST_WINDOW_CLASSES
    )


def _source_shadowed_quality_focus_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("paper_timing_label") or ""),
            str(item.get("diagnostic_blocker_reason_group") or ""),
        ),
    ):
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "source_shadowed_quality_repair_class": _source_shadowed_quality_repair_class(row) or "unknown",
            }
        )
    return details


def _explicit_post_window_focus_rows(rows: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    out: list[Mapping[str, Any]] = []
    for row in rows:
        if row.get("post_timing_repair_candidate") is not True:
            continue
        if str(row.get("paper_timing_label") or "").strip() in LIVE_REPAIR_TIMING_LABELS:
            continue
        explicit_post_window_class = _normalized_explicit_post_window_class(row)
        preserve_runtime_source_tail_focus = (
            explicit_post_window_class in SOURCE_RUNTIME_POST_WINDOW_FOCUS_CLASSES
        )
        if (
            _is_non_actionable_repair_focus_decision(row)
            and not preserve_runtime_source_tail_focus
        ):
            continue
        if _is_non_actionable_preflip_not_selected_focus(row):
            continue
        if _is_historical_repair_snapshot_cleared(row):
            continue
        if str(row.get("post_timing_primary_blocker_class") or "").strip() in {
            "",
            "pure_timing_wait",
            "timing_after_fact_or_late_context",
            "source_policy_shadow_wait_after_window",
            "review_only_low_core_bridge_after_window",
        }:
            continue
        if _is_non_actionable_watch_only_post_window_focus(
            row,
            explicit_post_window_class,
        ):
            continue
        out.append(row)
    return out


def _explicit_post_window_focus_details(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in sorted(
        rows,
        key=lambda item: (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or ""),
            str(item.get("paper_timing_label") or ""),
            str(item.get("diagnostic_blocker_reason_group") or ""),
        ),
    ):
        details.append(
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(
                    row.get("diagnostic_blocker_reason_group") or "unknown"
                ),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "post_window_repair_class": _normalized_explicit_post_window_class(row),
            }
        )
    return details


def summarize(
    rows_to_score: list[Mapping[str, Any]],
    *,
    strict_supported_permission: str,
    soft_supported_permission: str,
    trial_supported_permission: str,
    tradable_paper_permissions: set[str],
    simulated_paper_permissions: set[str],
    observation_permission: str = "paper_observation_candidate",
    money_lane_strategies: set[str] | None = None,
) -> dict[str, Any]:
    def nested_counter_by_strategy(
        rows_in: list[Mapping[str, Any]],
        field: str,
    ) -> dict[str, dict[str, int]]:
        grouped: dict[str, Counter[str]] = {}
        for row in rows_in:
            strategy = str(row.get("strategy") or "unknown")
            if field == "candidate_bucket_source":
                value = str(row.get("candidate_bucket_source") or row.get("preflip_bucket_used_source") or "unknown")
            else:
                value = str(row.get(field) or "unknown")
            grouped.setdefault(strategy, Counter())[value] += 1
        return {strategy: dict(counter) for strategy, counter in sorted(grouped.items())}

    currentish_timing_labels = {"entry_window", "too_early_preheat", "waiting_near_peak_confirmation"}
    money_lane = {str(item).strip() for item in (money_lane_strategies or set()) if str(item).strip()}
    supported = [row for row in rows_to_score if row.get("paper_permission") == strict_supported_permission]
    soft_supported = [row for row in rows_to_score if row.get("paper_permission") == soft_supported_permission]
    trial_supported = [row for row in rows_to_score if row.get("paper_permission") == trial_supported_permission]
    observation_candidates = [row for row in rows_to_score if row.get("paper_permission") == observation_permission]
    all_supported = [row for row in rows_to_score if row.get("paper_permission") in tradable_paper_permissions]
    all_simulated = [row for row in rows_to_score if row.get("paper_permission") in simulated_paper_permissions]
    blocked_rows = [row for row in rows_to_score if row.get("paper_permission") not in simulated_paper_permissions]
    strategy_without_bucket_rows = [
        row
        for row in blocked_rows
        if str(row.get("diagnostic_blocker_reason_group") or "") == "strategy_without_bucket"
        or str(row.get("diagnostic_blocker_subclass") or "") == "strategy_without_bucket"
        or str(row.get("weather_brain_gate") or "") == "strategy_without_bucket"
    ]
    actionable_blocked_rows = [
        row
        for row in blocked_rows
        if row not in strategy_without_bucket_rows
    ]
    money_lane_rows = [
        row
        for row in rows_to_score
        if str(row.get("strategy") or "").strip() in money_lane
    ]
    money_lane_blocked_rows = [
        row
        for row in blocked_rows
        if str(row.get("strategy") or "").strip() in money_lane
    ]
    money_lane_actionable_blocked_rows = [
        row
        for row in actionable_blocked_rows
        if str(row.get("strategy") or "").strip() in money_lane
    ]
    money_lane_current_actionable_blocked_rows = [
        row
        for row in money_lane_actionable_blocked_rows
        if str(row.get("paper_timing_label") or "").strip() in currentish_timing_labels
    ]
    money_lane_current_repair_focus_rows = [
        row
        for row in money_lane_current_actionable_blocked_rows
        if (
            not str(row.get("diagnostic_blocker_reason_group") or "").strip().startswith("timing_")
            and str(row.get("diagnostic_blocker_reason_group") or "").strip() not in TIMING_ONLY_REASON_GROUPS
            and not _is_non_actionable_preflip_not_selected_focus(row)
            and not _is_non_actionable_repair_focus_decision(row)
            and not _is_historical_repair_snapshot_cleared(row)
        )
    ]
    money_lane_current_live_repair_focus_rows = [
        row
        for row in money_lane_current_repair_focus_rows
        if str(row.get("paper_timing_label") or "").strip() in LIVE_REPAIR_TIMING_LABELS
    ]
    money_lane_post_window_repair_focus_rows = []
    for row in money_lane_current_actionable_blocked_rows:
        if str(row.get("paper_timing_label") or "").strip() in LIVE_REPAIR_TIMING_LABELS:
            continue
        post_window_class = _post_window_repair_class(row)
        if post_window_class is None:
            continue
        if _is_non_actionable_watch_only_post_window_focus(row, post_window_class):
            continue
        money_lane_post_window_repair_focus_rows.append(row)
    money_lane_source_shadowed_quality_focus_rows = [
        row
        for row in money_lane_actionable_blocked_rows
        if _include_source_shadowed_quality_focus(row)
    ]
    research_rows = [
        row
        for row in rows_to_score
        if money_lane and str(row.get("strategy") or "").strip() not in money_lane
    ]
    research_actionable_blocked_rows = [
        row
        for row in actionable_blocked_rows
        if money_lane and str(row.get("strategy") or "").strip() not in money_lane
    ]
    closed = [row for row in supported if row.get("paper_pnl_usd") is not None]
    soft_closed = [row for row in soft_supported if row.get("paper_pnl_usd") is not None]
    trial_closed = [row for row in trial_supported if row.get("paper_pnl_usd") is not None]
    observation_closed = [row for row in observation_candidates if row.get("paper_pnl_usd") is not None]
    all_closed = [row for row in all_supported if row.get("paper_pnl_usd") is not None]
    all_simulated_closed = [row for row in all_simulated if row.get("paper_pnl_usd") is not None]
    untrusted_price_rows = [
        row
        for row in rows_to_score
        if str(row.get("price_trust_status") or "").strip() == "untrusted"
        or str(row.get("paper_outcome") or "").strip() == "paper_untrusted_price"
    ]
    supported_untrusted_price_rows = [row for row in supported if row in untrusted_price_rows]
    money_lane_untrusted_price_rows = [row for row in money_lane_rows if row in untrusted_price_rows]
    wins = sum(1 for row in closed if row.get("paper_win") is True)
    losses = sum(1 for row in closed if row.get("paper_win") is False)
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    soft_wins = sum(1 for row in soft_closed if row.get("paper_win") is True)
    soft_losses = sum(1 for row in soft_closed if row.get("paper_win") is False)
    soft_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in soft_closed), 4)
    trial_wins = sum(1 for row in trial_closed if row.get("paper_win") is True)
    trial_losses = sum(1 for row in trial_closed if row.get("paper_win") is False)
    trial_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in trial_closed), 4)
    observation_wins = sum(1 for row in observation_closed if row.get("paper_win") is True)
    observation_losses = sum(1 for row in observation_closed if row.get("paper_win") is False)
    observation_pnl = round(
        sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in observation_closed),
        4,
    )
    all_wins = sum(1 for row in all_closed if row.get("paper_win") is True)
    all_losses = sum(1 for row in all_closed if row.get("paper_win") is False)
    all_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in all_closed), 4)
    all_simulated_wins = sum(1 for row in all_simulated_closed if row.get("paper_win") is True)
    all_simulated_losses = sum(1 for row in all_simulated_closed if row.get("paper_win") is False)
    all_simulated_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in all_simulated_closed), 4)
    by_preflip_bucket_used_source = Counter(str(row.get("preflip_bucket_used_source") or "unknown") for row in rows_to_score)
    by_preflip_bucket_link_status = Counter(str(row.get("preflip_bucket_link_status") or "unknown") for row in rows_to_score)
    by_source_board = Counter(str(row.get("source_board") or "unknown") for row in rows_to_score)
    by_strategy_bucket_missing_class = Counter(str(row.get("strategy_bucket_missing_class") or "none") for row in rows_to_score)
    by_strategy_all_rows = Counter(str(row.get("strategy") or "unknown") for row in rows_to_score)
    by_money_lane_strategy = Counter(str(row.get("strategy") or "unknown") for row in money_lane_rows)
    by_actionable_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown")
        for row in actionable_blocked_rows
    )
    by_money_lane_actionable_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown")
        for row in money_lane_actionable_blocked_rows
    )
    by_money_lane_strategy_actionable_blocker_class = nested_counter_by_strategy(
        money_lane_actionable_blocked_rows,
        "diagnostic_blocker_class",
    )
    by_money_lane_actionable_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_actionable_blocked_rows
    )
    by_money_lane_strategy_actionable_reason_group = nested_counter_by_strategy(
        money_lane_actionable_blocked_rows,
        "diagnostic_blocker_reason_group",
    )
    by_money_lane_strategy_preflip_bucket_link_status = nested_counter_by_strategy(
        money_lane_actionable_blocked_rows,
        "preflip_bucket_link_status",
    )
    by_money_lane_strategy_candidate_bucket_source = nested_counter_by_strategy(
        money_lane_actionable_blocked_rows,
        "candidate_bucket_source",
    )
    by_money_lane_actionable_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_actionable_blocked_rows
    )
    by_money_lane_current_actionable_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown")
        for row in money_lane_current_actionable_blocked_rows
    )
    by_money_lane_current_actionable_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_current_actionable_blocked_rows
    )
    by_money_lane_current_actionable_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_current_actionable_blocked_rows
    )
    money_lane_current_bucket_alignment_details = _current_bucket_alignment_details(
        money_lane_current_actionable_blocked_rows
    )
    money_lane_current_timing_details = _current_timing_details(
        money_lane_current_actionable_blocked_rows
    )
    by_money_lane_current_preflip_signal_reason = _counter_from_list_field(
        money_lane_current_actionable_blocked_rows,
        "preflip_signal_reasons",
    )
    by_money_lane_current_telegram_blocker = _counter_from_list_field(
        money_lane_current_actionable_blocked_rows,
        "telegram_blockers",
    )
    money_lane_current_before_peak_hours = _before_peak_hours_summary(
        money_lane_current_actionable_blocked_rows
    )
    by_money_lane_current_repair_focus_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown")
        for row in money_lane_current_repair_focus_rows
    )
    by_money_lane_current_repair_focus_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_current_repair_focus_rows
    )
    by_money_lane_current_repair_focus_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_current_repair_focus_rows
    )
    money_lane_current_repair_focus_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in money_lane_current_repair_focus_rows
            if str(row.get("icao") or "").strip()
        }
    )
    by_money_lane_current_live_repair_focus_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown")
        for row in money_lane_current_live_repair_focus_rows
    )
    by_money_lane_current_live_repair_focus_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_current_live_repair_focus_rows
    )
    by_money_lane_current_live_repair_focus_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_current_live_repair_focus_rows
    )
    money_lane_current_live_repair_focus_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in money_lane_current_live_repair_focus_rows
            if str(row.get("icao") or "").strip()
        }
    )
    money_lane_current_repair_focus_details = _repair_focus_details(money_lane_current_repair_focus_rows)
    money_lane_current_live_repair_focus_details = _repair_focus_details(money_lane_current_live_repair_focus_rows)
    money_lane_post_window_repair_focus_details = _post_window_repair_focus_details(
        money_lane_post_window_repair_focus_rows
    )
    money_lane_source_shadowed_quality_focus_details = _source_shadowed_quality_focus_details(
        money_lane_source_shadowed_quality_focus_rows
    )
    money_lane_post_window_repair_focus_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in money_lane_post_window_repair_focus_rows
            if str(row.get("icao") or "").strip()
        }
    )
    money_lane_source_shadowed_quality_focus_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in money_lane_source_shadowed_quality_focus_rows
            if str(row.get("icao") or "").strip()
        }
    )
    by_money_lane_post_window_repair_focus_class = Counter(
        str(_post_window_repair_class(row) or "unknown")
        for row in money_lane_post_window_repair_focus_rows
    )
    by_money_lane_source_shadowed_quality_focus_class = Counter(
        str(_source_shadowed_quality_repair_class(row) or "unknown")
        for row in money_lane_source_shadowed_quality_focus_rows
    )
    by_money_lane_post_window_repair_focus_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_post_window_repair_focus_rows
    )
    by_money_lane_source_shadowed_quality_focus_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown")
        for row in money_lane_source_shadowed_quality_focus_rows
    )
    by_money_lane_post_window_repair_focus_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_post_window_repair_focus_rows
    )
    by_money_lane_source_shadowed_quality_focus_timing = Counter(
        str(row.get("paper_timing_label") or "unknown")
        for row in money_lane_source_shadowed_quality_focus_rows
    )
    if not money_lane_post_window_repair_focus_rows:
        explicit_post_window_rows = _explicit_post_window_focus_rows(
            money_lane_actionable_blocked_rows
        )
        if explicit_post_window_rows:
            money_lane_post_window_repair_focus_rows = explicit_post_window_rows
            money_lane_post_window_repair_focus_details = _explicit_post_window_focus_details(
                explicit_post_window_rows
            )
            money_lane_post_window_repair_focus_icaos = sorted(
                {
                    str(row.get("icao") or "").strip().upper()
                    for row in explicit_post_window_rows
                    if str(row.get("icao") or "").strip()
                }
            )
            by_money_lane_post_window_repair_focus_class = Counter(
                _normalized_explicit_post_window_class(row)
                for row in explicit_post_window_rows
            )
            by_money_lane_post_window_repair_focus_reason_group = Counter(
                str(row.get("diagnostic_blocker_reason_group") or "unknown")
                for row in explicit_post_window_rows
            )
            by_money_lane_post_window_repair_focus_timing = Counter(
                str(row.get("paper_timing_label") or "unknown")
                for row in explicit_post_window_rows
            )
    lineage = lineage_summary(rows_to_score, run_today=datetime.now(timezone.utc).date())
    if money_lane and not money_lane_rows and rows_to_score:
        money_lane_zero_reason = "no_money_lane_strategy_rows_in_alignment_output"
    elif money_lane and money_lane_rows and not money_lane_actionable_blocked_rows and not all_supported:
        money_lane_zero_reason = "money_lane_rows_absent_from_tradable_supported_path"
    else:
        money_lane_zero_reason = None
    rows_missing_strategy_bucket = [
        row for row in rows_to_score if row.get("strategy_bucket_missing_class") not in (None, "", "none")
    ]
    return {
        "rows": len(rows_to_score),
        "raw_rows_before_dedup": sum(int(row.get("paper_case_duplicate_count") or 1) for row in rows_to_score),
        "duplicate_paper_cases": sum(1 for row in rows_to_score if int(row.get("paper_case_duplicate_count") or 1) > 1),
        "duplicate_rows_removed": sum(max(0, int(row.get("paper_case_duplicate_count") or 1) - 1) for row in rows_to_score),
        "paper_rows_with_strategy_bucket": len(rows_to_score) - len(rows_missing_strategy_bucket),
        "paper_rows_missing_strategy_bucket": len(rows_missing_strategy_bucket),
        "paper_supported_rows": len(supported),
        "paper_soft_supported_rows": len(soft_supported),
        "paper_trial_supported_rows": len(trial_supported),
        "paper_observation_candidate_rows": len(observation_candidates),
        "strict_supported_rows": len(supported),
        "soft_supported_rows": len(soft_supported),
        "trial_supported_rows": len(trial_supported),
        "observation_candidate_rows": len(observation_candidates),
        "paper_supported_rows_all": len(all_supported),
        "paper_simulated_rows_all": len(all_simulated),
        "paper_blocked_rows": len(blocked_rows),
        "paper_blocked_strategy_without_bucket_rows": len(strategy_without_bucket_rows),
        "paper_actionable_blocked_rows": len(actionable_blocked_rows),
        "paper_money_lane_rows": len(money_lane_rows),
        "paper_untrusted_price_rows": len(untrusted_price_rows),
        "paper_supported_untrusted_price_rows": len(supported_untrusted_price_rows),
        "paper_money_lane_untrusted_price_rows": len(money_lane_untrusted_price_rows),
        "paper_money_lane_blocked_rows": len(money_lane_blocked_rows),
        "paper_money_lane_actionable_blocked_rows": len(money_lane_actionable_blocked_rows),
        "paper_money_lane_current_actionable_blocked_rows": len(money_lane_current_actionable_blocked_rows),
        "paper_money_lane_current_repair_focus_rows": len(money_lane_current_repair_focus_rows),
        "paper_money_lane_current_repair_focus_icaos": money_lane_current_repair_focus_icaos,
        "paper_money_lane_current_repair_focus_details": money_lane_current_repair_focus_details,
        "paper_money_lane_current_live_repair_focus_rows": len(money_lane_current_live_repair_focus_rows),
        "paper_money_lane_current_live_repair_focus_icaos": money_lane_current_live_repair_focus_icaos,
        "paper_money_lane_current_live_repair_focus_details": money_lane_current_live_repair_focus_details,
        "paper_money_lane_post_window_repair_focus_rows": len(money_lane_post_window_repair_focus_rows),
        "paper_money_lane_post_window_repair_focus_icaos": money_lane_post_window_repair_focus_icaos,
        "paper_money_lane_post_window_repair_focus_details": money_lane_post_window_repair_focus_details,
        "paper_money_lane_source_shadowed_quality_focus_rows": len(
            money_lane_source_shadowed_quality_focus_rows
        ),
        "paper_money_lane_source_shadowed_quality_focus_icaos": (
            money_lane_source_shadowed_quality_focus_icaos
        ),
        "paper_money_lane_source_shadowed_quality_focus_details": (
            money_lane_source_shadowed_quality_focus_details
        ),
        "paper_money_lane_zero_reason": money_lane_zero_reason,
        "paper_research_rows": len(research_rows),
        "paper_research_actionable_blocked_rows": len(research_actionable_blocked_rows),
        "paper_closed_rows": len(closed),
        "paper_soft_closed_rows": len(soft_closed),
        "paper_trial_closed_rows": len(trial_closed),
        "paper_observation_closed_rows": len(observation_closed),
        "strict_closed_rows": len(closed),
        "soft_closed_rows": len(soft_closed),
        "trial_closed_rows": len(trial_closed),
        "observation_closed_rows": len(observation_closed),
        "supported_closed_rows": len(closed),
        "all_supported_closed_rows": len(all_closed),
        "paper_closed_rows_all": len(all_closed),
        "paper_simulated_closed_rows_all": len(all_simulated_closed),
        "paper_pending_truth_rows": sum(1 for row in supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_soft_pending_truth_rows": sum(1 for row in soft_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_trial_pending_truth_rows": sum(1 for row in trial_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_observation_pending_truth_rows": sum(
            1 for row in observation_candidates if row.get("paper_outcome") == "paper_pending_truth"
        ),
        "strict_pending_truth_rows": sum(1 for row in supported if row.get("paper_outcome") == "paper_pending_truth"),
        "soft_pending_truth_rows": sum(1 for row in soft_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "trial_pending_truth_rows": sum(1 for row in trial_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "observation_pending_truth_rows": sum(
            1 for row in observation_candidates if row.get("paper_outcome") == "paper_pending_truth"
        ),
        "supported_pending_truth_rows": sum(1 for row in supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_pending_truth_rows_all": sum(1 for row in all_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_simulated_pending_truth_rows_all": sum(1 for row in all_simulated if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_wins": wins,
        "paper_losses": losses,
        "paper_win_rate": round(wins / len(closed), 4) if closed else None,
        "paper_pnl_usd": pnl,
        "supported_win_rate": round(wins / len(closed), 4) if closed else None,
        "supported_pnl_usd": pnl,
        "paper_soft_wins": soft_wins,
        "paper_soft_losses": soft_losses,
        "paper_soft_win_rate": round(soft_wins / len(soft_closed), 4) if soft_closed else None,
        "paper_soft_pnl_usd": soft_pnl,
        "paper_trial_wins": trial_wins,
        "paper_trial_losses": trial_losses,
        "paper_trial_win_rate": round(trial_wins / len(trial_closed), 4) if trial_closed else None,
        "paper_trial_pnl_usd": trial_pnl,
        "paper_observation_wins": observation_wins,
        "paper_observation_losses": observation_losses,
        "paper_observation_win_rate": (
            round(observation_wins / len(observation_closed), 4) if observation_closed else None
        ),
        "paper_observation_pnl_usd": observation_pnl,
        "paper_wins_all": all_wins,
        "paper_losses_all": all_losses,
        "paper_win_rate_all": round(all_wins / len(all_closed), 4) if all_closed else None,
        "paper_pnl_usd_all": all_pnl,
        "paper_simulated_wins_all": all_simulated_wins,
        "paper_simulated_losses_all": all_simulated_losses,
        "paper_simulated_win_rate_all": round(all_simulated_wins / len(all_simulated_closed), 4) if all_simulated_closed else None,
        "paper_simulated_pnl_usd_all": all_simulated_pnl,
        "by_preflip_bucket_used_source": dict(by_preflip_bucket_used_source),
        "by_preflip_bucket_link_status": dict(by_preflip_bucket_link_status),
        "by_source_board": dict(by_source_board),
        "by_untrusted_price_reason": dict(
            Counter(str(row.get("price_untrusted_reason") or "unknown") for row in untrusted_price_rows)
        ),
        "by_untrusted_price_source": dict(
            Counter(str(row.get("entry_price_source") or "unknown") for row in untrusted_price_rows)
        ),
        "by_untrusted_price_source_board": dict(
            Counter(str(row.get("source_board") or "unknown") for row in untrusted_price_rows)
        ),
        "by_supported_untrusted_price_reason": dict(
            Counter(str(row.get("price_untrusted_reason") or "unknown") for row in supported_untrusted_price_rows)
        ),
        "by_strategy_bucket_missing_class": dict(by_strategy_bucket_missing_class),
        "by_strategy_all_rows": dict(by_strategy_all_rows),
        "by_money_lane_strategy": dict(by_money_lane_strategy),
        "by_actionable_blocker_class": dict(by_actionable_blocker_class),
        "by_money_lane_actionable_blocker_class": dict(by_money_lane_actionable_blocker_class),
        "by_money_lane_strategy_actionable_blocker_class": by_money_lane_strategy_actionable_blocker_class,
        "by_money_lane_actionable_reason_group": dict(by_money_lane_actionable_reason_group),
        "by_money_lane_strategy_actionable_reason_group": by_money_lane_strategy_actionable_reason_group,
        "by_money_lane_strategy_preflip_bucket_link_status": by_money_lane_strategy_preflip_bucket_link_status,
        "by_money_lane_strategy_candidate_bucket_source": by_money_lane_strategy_candidate_bucket_source,
        "by_money_lane_actionable_timing": dict(by_money_lane_actionable_timing),
        "by_money_lane_current_actionable_blocker_class": dict(by_money_lane_current_actionable_blocker_class),
        "by_money_lane_current_actionable_reason_group": dict(by_money_lane_current_actionable_reason_group),
        "by_money_lane_current_actionable_timing": dict(by_money_lane_current_actionable_timing),
        "paper_money_lane_current_bucket_alignment_details": money_lane_current_bucket_alignment_details,
        "paper_money_lane_current_timing_details": money_lane_current_timing_details,
        "by_money_lane_current_preflip_signal_reason": by_money_lane_current_preflip_signal_reason,
        "by_money_lane_current_telegram_blocker": by_money_lane_current_telegram_blocker,
        "paper_money_lane_current_before_peak_hours": money_lane_current_before_peak_hours,
        "by_money_lane_current_repair_focus_blocker_class": dict(by_money_lane_current_repair_focus_blocker_class),
        "by_money_lane_current_repair_focus_reason_group": dict(by_money_lane_current_repair_focus_reason_group),
        "by_money_lane_current_repair_focus_timing": dict(by_money_lane_current_repair_focus_timing),
        "by_money_lane_current_live_repair_focus_blocker_class": dict(by_money_lane_current_live_repair_focus_blocker_class),
        "by_money_lane_current_live_repair_focus_reason_group": dict(by_money_lane_current_live_repair_focus_reason_group),
        "by_money_lane_current_live_repair_focus_timing": dict(by_money_lane_current_live_repair_focus_timing),
        "by_money_lane_post_window_repair_focus_class": dict(by_money_lane_post_window_repair_focus_class),
        "by_money_lane_post_window_repair_focus_reason_group": dict(by_money_lane_post_window_repair_focus_reason_group),
        "by_money_lane_post_window_repair_focus_timing": dict(by_money_lane_post_window_repair_focus_timing),
        "by_money_lane_source_shadowed_quality_focus_class": dict(
            by_money_lane_source_shadowed_quality_focus_class
        ),
        "by_money_lane_source_shadowed_quality_focus_reason_group": dict(
            by_money_lane_source_shadowed_quality_focus_reason_group
        ),
        "by_money_lane_source_shadowed_quality_focus_timing": dict(
            by_money_lane_source_shadowed_quality_focus_timing
        ),
        "money_lane_strategies": sorted(money_lane),
        "by_permission": dict(Counter(str(row.get("paper_permission")) for row in rows_to_score)),
        "by_base_permission": dict(Counter(str(row.get("base_paper_permission")) for row in rows_to_score)),
        "by_outcome": dict(Counter(str(row.get("paper_outcome")) for row in rows_to_score)),
        "by_gate": dict(Counter(str(row.get("weather_brain_gate")) for row in rows_to_score)),
        "by_strategy": dict(Counter(str(row.get("strategy")) for row in supported)),
        "by_strategy_all_supported": dict(Counter(str(row.get("strategy")) for row in all_supported)),
        "by_strategy_trial_supported": dict(Counter(str(row.get("strategy")) for row in trial_supported)),
        "by_strategy_observation_candidate": dict(
            Counter(str(row.get("strategy")) for row in observation_candidates)
        ),
        "by_strategy_all_simulated": dict(Counter(str(row.get("strategy")) for row in all_simulated)),
        "by_soft_reason": dict(Counter(str(row.get("paper_soft_reason")) for row in soft_supported if row.get("paper_soft_reason"))),
        "by_trial_reason": dict(Counter(str(row.get("paper_trial_reason")) for row in trial_supported if row.get("paper_trial_reason"))),
        "by_observation_reason": dict(
            Counter(
                str(row.get("paper_observation_reason"))
                for row in observation_candidates
                if row.get("paper_observation_reason")
            )
        ),
        "by_timing_label": dict(Counter(str(row.get("paper_timing_label")) for row in rows_to_score)),
        "by_diagnostic_blocker_class": dict(Counter(str(row.get("diagnostic_blocker_class")) for row in rows_to_score)),
        "by_diagnostic_blocker_subclass": dict(Counter(str(row.get("diagnostic_blocker_subclass")) for row in rows_to_score)),
        "by_diagnostic_blocker_reason_group": dict(Counter(str(row.get("diagnostic_blocker_reason_group")) for row in rows_to_score)),
        "historical_repair_snapshot_cleared_rows": sum(
            1 for row in rows_to_score if row.get("historical_repair_snapshot_cleared") is True
        ),
        "policy_overrides": dict(Counter(str(row.get("operational_policy_reason")) for row in rows_to_score if row.get("operational_policy_reason"))),
        **lineage,
    }
