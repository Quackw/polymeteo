#!/usr/bin/env python3
"""Pure rulebook mapping helpers for the weather-brain lesson engine."""

from __future__ import annotations

from typing import Any, Mapping


def rule_for_lesson_type(lesson_type: str, diagnosis_layer: str) -> dict[str, Any]:
    if diagnosis_layer == "time_heating_bucket_alignment":
        return {
            "rule_id": "time_heating_bucket_alignment",
            "priority": "P0",
            "rule_type": "core_law",
            "rule": "Choose bucket only after aligning temperature, heating path, and time of day.",
            "trigger": "truth miss, neighbor miss, or unstable bucket choice while heating phase/peak timing is unclear",
            "required_inputs": [
                "current_temp_c",
                "warm_rate_60m_c_h",
                "hours_to_peak",
                "temperature_phase",
                "heating_path",
                "day_max_c",
            ],
            "core_action": "keep primary and runner-up as joint hypothesis until heating/time separates them",
            "what_would_change_my_mind": "fresh heating trace proves peak is locked or required rate is physically reachable",
        }
    if diagnosis_layer == "timing_detection":
        return {
            "rule_id": "timing_learning_late_or_after_fact",
            "priority": "P1",
            "rule_type": "timing_learning",
            "rule": "Late-context and after-fact rows must create a repair that names the missed earlier weather signal.",
            "trigger": "signal timing audit marks after_fact or late_context while truth/repair flow has a claimed row",
            "required_inputs": [
                "timing_class",
                "late_detection_reason",
                "expected_early_signal",
                "heating_path",
                "temperature_phase",
                "hours_to_peak",
                "runner_up_buckets",
            ],
            "core_action": "add the expected early signal to the next decision explanation before peak lock or market after-fact context",
            "what_would_change_my_mind": "timing audit shows live_window/early_value_watch or the row was correctly blocked before any model claim",
        }
    if diagnosis_layer == "source_trust":
        return {
            "rule_id": "source_trust_before_bucket_learning",
            "priority": "P1",
            "rule_type": "quality_gate",
            "rule": "Do not train a bucket lesson from a city while current source/runtime trust blocks the brain.",
            "trigger": "gap board confirms source_blocks_brain or a non-pending truth row was blocked by source repair",
            "required_inputs": ["source_trust", "source_clearance_verdict", "runtime_source_grade", "fastest_obs_age_min"],
            "core_action": "repair or clear source first; then allow bucket lesson",
            "what_would_change_my_mind": "source clearance review returns clear_to_watch or clear_to_watch_with_evidence_note",
        }
    if diagnosis_layer == "taf_vs_observed_heating_path":
        return {
            "rule_id": "taf_vs_observed_heating_path",
            "priority": "P1",
            "rule_type": "source_weather_reasoning",
            "rule": "A TAF conflict should not veto the bucket brain when fresh observed heating and corroborating observations support the current heating path.",
            "trigger": "gap board reports taf_conflict_blocks_brain during accelerating/pre-peak heating",
            "required_inputs": [
                "current_temp_c",
                "warm_rate_60m_c_h",
                "hours_to_peak",
                "heating_path",
                "taf_conflict",
                "fastest_obs_age_min",
                "corroborating_observation_source",
                "runner_up_buckets",
            ],
            "core_action": "treat TAF as caution; keep primary/runner-up weather hypothesis alive until observed heating slows, peak locks, or truth settles",
            "what_would_change_my_mind": "observed heating stalls, corroborating observations disappear, or TAF aligns with a physically lower bucket before peak",
        }
    if diagnosis_layer == "primary_vs_runner_up_selection" or lesson_type == "promote_runner_up_hypothesis":
        return {
            "rule_id": "primary_runner_up_joint_hypothesis",
            "priority": "P1",
            "rule_type": "bucket_selection",
            "rule": "When truth repeatedly lands in runner-up, the brain must keep primary and runner-up together until weather separates them.",
            "trigger": "truth audit verdict runner_up_hit",
            "required_inputs": ["primary_bucket", "runner_up_buckets", "confidence", "bucket_risk", "heating_path"],
            "core_action": "lower confidence and explain both buckets as competing hypotheses",
            "what_would_change_my_mind": "runner-up probability separates or heating path makes one bucket physically implausible",
        }
    if diagnosis_layer == "weather_variable_reasoning":
        return {
            "rule_id": "weather_variables_explain_bucket",
            "priority": "P1",
            "rule_type": "weather_reasoning",
            "rule": "A primary bucket must explain cloud, wind, moisture, precipitation, and observed heating impact.",
            "trigger": "weather variables warn against bucket chase or are incomplete during active brain claim",
            "required_inputs": ["cloud_signal", "wind_signal", "moisture_signal", "precip_signal", "warm_rate_60m_c_h"],
            "core_action": "keep uncertain or reduce confidence until variables support the bucket",
            "what_would_change_my_mind": "variables become complete and support the observed heating path",
        }
    if diagnosis_layer == "bucket_vision_or_surface":
        return {
            "rule_id": "complete_bucket_vision_before_claim",
            "priority": "P1",
            "rule_type": "vision_gate",
            "rule": "Do not claim a primary bucket unless probability surface and neighbor bucket coverage are present.",
            "trigger": "bucket_vision_incomplete or probability_surface_weak",
            "required_inputs": ["primary_bucket", "runner_up_buckets", "surface_status", "quote_status", "evidence_status", "market_gap_buckets"],
            "core_action": "route market-gap buckets into evidence and keep bucket_vision_repair until the local ladder is complete",
            "what_would_change_my_mind": "surface/evidence routing covers primary, local neighbors, and any market-gap buckets for the city/date",
        }
    return {
        "rule_id": "collect_more_truth",
        "priority": "P2",
        "rule_type": "observation",
        "rule": "Wait for settled truth before changing core rules.",
        "trigger": "pending_truth or context-only row",
        "required_inputs": ["truth_bucket", "audit_verdict"],
        "core_action": "keep collecting observations",
        "what_would_change_my_mind": "truth audit produces exact_hit, runner_up_hit, neighbor_miss, or wrong_bucket",
    }


def rule_for_city_lesson(row: Mapping[str, Any]) -> dict[str, Any] | None:
    lane = str(row.get("lesson_lane") or "")
    icao = str(row.get("icao") or "").strip().upper()
    if not lane or not icao:
        return None

    focus = row.get("focus_bucket")
    rule_id = f"city_{icao.lower()}_{lane}"
    common = {
        "rule_id": rule_id,
        "priority": row.get("priority") or "P2",
        "rule_type": "city_weather_brain_rule",
        "affected_icaos": [icao],
        "lesson_count": 1,
        "example_lesson_ids": [row.get("lesson_id")],
        "model_quality_only": True,
        "market_inputs_used": False,
        "market_evidence_used_for_lesson": bool(row.get("market_evidence_used_for_lesson")),
        "market_inputs_used_for_core_decision": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "source_lesson_lane": lane,
        "focus_bucket": focus,
        "historical_gap_buckets": row.get("historical_gap_buckets") or [],
    }

    if lane == "time_heating_early_detection":
        common.update(
            {
                "rule": f"For {icao}, keep bucket {focus} in the brain before peak lock when temperature, heating path, and remaining local time can still migrate there.",
                "trigger": "city lesson queue marks repeated early-detection miss for this bucket",
                "required_inputs": ["current_temp_c", "warm_rate_60m_c_h", "hours_to_peak", "heating_path", "local_time_phase", "primary_bucket", "runner_up_buckets"],
                "core_action": f"promote {focus} into primary/runner-up hypothesis before after-fact confirmation when heating path supports it",
                "what_would_change_my_mind": "fresh local heating trace proves peak_locked or required rate to the bucket is physically implausible",
            }
        )
    elif lane == "runner_up_heating_rule":
        runners = row.get("runner_up_buckets") or []
        common.update(
            {
                "rule": f"For {icao}, keep focus bucket {focus} and runner-up buckets {runners} as a joint heating hypothesis until time-of-day separates them.",
                "trigger": "city lesson queue marks primary-vs-runner-up heating ambiguity",
                "required_inputs": ["primary_bucket", "runner_up_buckets", "dry_air_signal", "warm_rate_60m_c_h", "hours_to_peak", "heating_path"],
                "core_action": "lower false certainty and explain why the upper/lower neighbor remains physically alive",
                "what_would_change_my_mind": "dry-air/heating support weakens or peak lock makes the runner-up physically unreachable",
            }
        )
    elif lane == "tropical_humidity_heating_rule":
        common.update(
            {
                "rule": f"For {icao}, humidity cannot demote bucket {focus} by itself; balance it against baseline temperature, cloud breaks, wind, and remaining heating time.",
                "trigger": "city lesson queue marks repeated tropical humidity bucket gap",
                "required_inputs": ["moisture_signal", "cloud_signal", "wind_signal", "current_temp_c", "warm_rate_60m_c_h", "hours_to_peak"],
                "core_action": "explain humidity as one variable inside the heating path, not as a standalone bucket veto",
                "what_would_change_my_mind": "cloud/rain/wind evidence clearly suppresses heating before the local peak window",
            }
        )
    elif lane == "us_timing_history_pattern":
        common.update(
            {
                "rule": f"For {icao}, seed the brain with local US heating-window memory and recent bucket gaps before the global cycle sees the day as late context.",
                "trigger": "city lesson queue marks repeating US local-timing bucket gaps",
                "required_inputs": ["local_time_phase", "station_timezone", "historical_gap_buckets", "current_temp_c", "heating_path"],
                "core_action": "run earlier local-window bucket checks and keep historical neighbor buckets visible",
                "what_would_change_my_mind": "fresh local day has no matching historical neighbor bucket and heating path is already peak_locked",
            }
        )
    elif lane == "historical_market_gap_pattern":
        common.update(
            {
                "rule": f"For {icao}, keep historical neighbor buckets {row.get('historical_gap_buckets') or []} visible in the daily brain until local heating disproves them.",
                "trigger": "city lesson queue marks repeating historical neighbor bucket gaps",
                "required_inputs": ["historical_gap_buckets", "current_temp_c", "warm_rate_60m_c_h", "hours_to_peak", "heating_path"],
                "core_action": "use city memory to prevent bucket vision from narrowing too early",
                "what_would_change_my_mind": "surface and heating path separate the historical neighbors before peak",
            }
        )
    else:
        return None

    return common
