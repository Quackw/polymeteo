#!/usr/bin/env python3
"""Context predicate helpers for weather-brain gap repair classification."""

from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_gap_repair_primitives import listify, safe_float


def taf_conflict_mitigated_by_rule(brain: Mapping[str, Any], weather_trust: str, heating_path: str) -> bool:
    if weather_trust == "insufficient_weather_variables":
        return False
    if heating_path not in {"accelerating", "building"}:
        return False
    applied = set(listify(brain.get("applicable_rule_ids"))) | set(listify(brain.get("rulebook_reasoning_rules")))
    if "taf_vs_observed_heating_path" not in applied:
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list):
        return False
    for runner in runners:
        if not isinstance(runner, Mapping):
            continue
        if runner.get("source") == "observed_heating_path" and runner.get("rule_id") == "taf_vs_observed_heating_path":
            return True
    return False


def role_explained_surface(brain: Mapping[str, Any], gap_to_runner: float | None) -> bool:
    surface = str(brain.get("surface_concentration") or "")
    if surface not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.11:
        return False
    primary_role = brain.get("primary_bucket_role")
    if not isinstance(primary_role, Mapping):
        return False
    primary_support = set(listify(primary_role.get("support")))
    if not primary_support.intersection({"temperature_trace", "model_tmax"}):
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list) or not runners:
        return False
    explained_roles = {
        "next_threshold",
        "neighbor_noise",
        "tail_noise",
        "forecast_target",
        "current_trace",
    }
    for runner in runners[:3]:
        if not isinstance(runner, Mapping):
            return False
        roles = set(listify(runner.get("roles")))
        if not roles or not roles.intersection(explained_roles):
            return False
    return True


def weather_suppression_explained(brain: Mapping[str, Any], gap_to_runner: float | None) -> bool:
    surface = str(brain.get("surface_concentration") or "")
    if surface not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    primary_role = brain.get("primary_bucket_role")
    if not isinstance(primary_role, Mapping):
        return False
    primary_roles = set(listify(primary_role.get("roles")))
    primary_support = set(listify(primary_role.get("support")))
    if not primary_roles.intersection({"current_trace", "observed_day_max"}):
        return False
    if "temperature_trace" not in primary_support:
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list) or not runners:
        return False
    for runner in runners[:2]:
        if not isinstance(runner, Mapping):
            continue
        support = set(listify(runner.get("support")))
        roles = set(listify(runner.get("roles")))
        if "weather_suppression_caution" in support or roles.intersection({"neighbor_noise", "tail_noise"}):
            return True
    return False


def fast_heating_cloud_cap_explained(
    *,
    brain: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    gap_to_runner: float | None,
) -> bool:
    """Treat a single cloud cap as caution, not P1, when fast heating dominates."""

    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    if str(brain.get("surface_concentration") or "") not in {"surface_watchable", "surface_concentrated"}:
        return False
    if str(heat.get("heating_path") or brain.get("heating_path") or "") not in {"building", "accelerating"}:
        return False
    profile = brain.get("city_profile")
    profile = profile if isinstance(profile, Mapping) else {}
    if str(profile.get("head_bias") or "") != "do_not_overweight_single_cloud_cap_against_fast_heating":
        return False
    if str(weather.get("cloud_signal") or "") != "cloud_suppression":
        return False
    if str(weather.get("wind_signal") or "") != "calm_heating_support":
        return False
    if str(weather.get("precip_signal") or "") not in {"", "no_precip_signal"}:
        return False
    if str(weather.get("moisture_signal") or "") == "humid_heating_suppression":
        return False
    return True


def preheat_trace_collection_wait(
    *,
    brain: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    heating_path: str,
    weather_trust: str,
) -> bool:
    if heating_path != "preheat":
        return False
    if str(brain.get("brain_verdict") or "") != "brain_uncertain":
        return False
    if weather_trust not in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"}:
        return False
    if str(weather.get("weather_impact") or "") not in {"weather_suppresses_heating", "weather_neutral_or_mixed"}:
        return False
    blockers = set(listify(heat.get("blockers")))
    if "missing_temperature_trace" not in blockers:
        return False
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    if hours_to_peak is None or hours_to_peak < 4.0:
        return False
    if safe_float(heat.get("current_temp_c")) is None:
        return False
    return True


def weak_neutral_weather_caution(
    *,
    weather: Mapping[str, Any],
    heating_path: str,
    weather_trust: str,
    surface_concentration: str,
    gap_to_runner: float | None,
) -> bool:
    if weather_trust != "fragile_heating_path_weather_risk":
        return False
    if heating_path not in {"building", "accelerating"}:
        return False
    if surface_concentration not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    if str(weather.get("weather_impact") or "") != "weather_neutral_or_mixed":
        return False
    impact_score = safe_float(weather.get("weather_impact_score"))
    if impact_score is None or impact_score <= -0.5:
        return False
    if str(weather.get("cloud_signal") or "") not in {"", "clear_heating_support", "cloud_neutral"}:
        return False
    if str(weather.get("precip_signal") or "") not in {"", "no_precip_signal"}:
        return False
    return True


def watch_only_forward_evidence(
    *,
    brain: Mapping[str, Any],
    weather_trust: str,
    heating_path: str,
    audit_verdict: str,
    source_trust: str,
) -> bool:
    if str(brain.get("brain_verdict") or "") != "brain_weather_watch":
        return False
    if weather_trust not in {"weather_context_watch", "forward_evidence"}:
        return False
    if heating_path not in {"building", "accelerating", "preheat"}:
        return False
    if audit_verdict not in {"", "pending_truth"}:
        return False
    if source_trust == "source_repair_required":
        return False
    if str(brain.get("timing_watch_is_signal") or "").lower() == "true":
        return False
    if str(brain.get("timing_watch_state") or "") not in {"", "none"}:
        return False
    return True


def watchable_surface_validation_only(
    *,
    brain: Mapping[str, Any],
    weather_trust: str,
    heating_path: str,
    audit_verdict: str,
    source_trust: str,
    surface_concentration: str,
    gap_to_runner: float | None,
) -> bool:
    if str(brain.get("brain_verdict") or "") != "brain_weather_watch":
        return False
    if str(brain.get("bucket_risk") or "") != "broad_bucket_risk":
        return False
    if surface_concentration != "surface_watchable":
        return False
    if gap_to_runner is None or gap_to_runner < 0.18:
        return False
    if audit_verdict not in {"", "pending_truth"}:
        return False
    if source_trust == "source_repair_required":
        return False
    if heating_path not in {"building", "accelerating"}:
        return False
    if weather_trust not in {"supports_early_heating_path", "weather_context_watch", "forward_evidence"}:
        return False
    return True


def add_gap(gaps: list[str], repairs: list[str], priorities: list[str], *, gap: str, repair: str, priority: str) -> None:
    gaps.append(gap)
    repairs.append(repair)
    priorities.append(priority)
