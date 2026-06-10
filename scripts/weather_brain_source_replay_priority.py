"""Source replay queue and priority helpers for weather-brain drilldown.

Pure helper extracted from the runner-facing source reliability board. It maps
diagnostic classes to operator-facing replay queues and priority items only; it
does not change paper permissions, Telegram readiness, live gates, or source
policy.
"""

from __future__ import annotations

from typing import Any, Mapping


def source_replay_queue(*, root_cause_name: str, resolution_class: str, detail: Mapping[str, Any], hard_source: bool) -> str:
    if hard_source and resolution_class == "source_preference_review_ready":
        return "hard_source_operator_review"
    if hard_source:
        return "hard_source_repair"
    nowcast_class = str(detail.get("nowcast_repair_class") or "")
    if resolution_class == "observed_source_split_replay_required":
        return "observed_source_split_replay"
    if resolution_class == "source_preference_review_ready":
        return "source_preference_review"
    if nowcast_class == "direct_nowcast_vs_observed_replay" or resolution_class == "nowcast_replay_required":
        return "direct_nowcast_replay"
    if nowcast_class == "repair_observed_support_before_nowcast_judgment" or resolution_class == "observed_support_refresh_required":
        return "observed_support_refresh"
    if root_cause_name == "taf_missing" or resolution_class == "source_context_missing":
        return "taf_context_or_bypass"
    if root_cause_name == "taf_context_bypass_recorded" or resolution_class == "source_context_bypass_recorded":
        return "source_truth_sample"
    if root_cause_name == "taf_conflict" or resolution_class == "source_context_conflict":
        return "taf_vs_observed_reconcile"
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict" or resolution_class == "nocturnal_daymax_replay_required":
        return "nocturnal_daymax_replay"
    if root_cause_name == "post_peak_forecast_above_daymax_conflict" or resolution_class == "post_peak_closeout_replay_required":
        return "post_peak_closeout_replay"
    if root_cause_name in {"late_context_conflict", "intraday_pending_bucket"} or resolution_class == "timing_wait":
        return "timing_wait"
    if resolution_class == "source_truth_sample_required":
        return "source_truth_sample"
    if resolution_class == "policy_or_shadow_wait":
        return "policy_or_shadow_wait"
    return "bootstrap_watch"


def source_replay_priority(*, queue: str, hard_source: bool) -> str:
    if hard_source:
        return "P1"
    if queue in {
        "direct_nowcast_replay",
        "observed_source_split_replay",
        "observed_support_refresh",
        "taf_vs_observed_reconcile",
        "taf_context_or_bypass",
        "nocturnal_daymax_replay",
        "post_peak_closeout_replay",
    }:
        return "P2"
    return "watch"


def source_repair_operator_priority(row: Mapping[str, Any]) -> str:
    if row.get("source_alert_scope") == "active_lane_source_blocker":
        return "P0"
    if row.get("source_hard_repair_required"):
        return "P1"
    if row.get("source_replay_priority") == "P2":
        return "P2"
    if row.get("repair_queue") in {"timing_wait", "source_preference_review", "source_truth_sample"}:
        return "watch"
    return "watch"


def source_repair_priority_item(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "priority": source_repair_operator_priority(row),
        "icao": row.get("icao"),
        "root_cause": row.get("root_cause"),
        "repair_queue": row.get("repair_queue"),
        "current_flow_block_type": row.get("current_flow_block_type"),
        "source_alert_scope": row.get("source_alert_scope"),
        "active_lane_exposure": row.get("active_lane_exposure"),
        "city_timing_status": row.get("city_timing_status"),
        "city_timing_recommended_action": row.get("city_timing_recommended_action"),
        "replay_priority": row.get("replay_priority"),
        "data_gap_type": row.get("data_gap_type"),
        "next_action": row.get("next_action"),
        "safe_policy_effect": row.get("safe_policy_effect"),
        "minimum_evidence_target": row.get("minimum_evidence_target"),
        "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
        "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
        "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
        "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
        "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
        "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
        "durable_decision": row.get("observed_source_durable_decision"),
        "durable_preferred_source": row.get("observed_source_durable_preferred_source"),
        "durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
        "tg_policy": "keep_suppressed_until_full_strict_gate_clean",
    }
