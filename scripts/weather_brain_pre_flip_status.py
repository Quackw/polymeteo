"""Small status helpers for weather brain pre-flip alert board.

Pure classification helpers only. They do not read files, write outputs,
publish Telegram messages, or touch live/risk/order state.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

from scripts.weather_brain_pre_flip_io import bucket_int, listify, safe_float


ACTIVE_HEATING_PATHS = {"building", "accelerating"}
SUPPORTIVE_WEATHER = {"supports_early_heating_path", "weather_context_watch"}
SUPPRESSIVE_WEATHER = {"weather_warns_against_bucket_chase"}
LOW_CORE_BRIDGE_PREFIXES = (
    "aligned_upper_no_low_core_bridge:",
    "directional_upper_no_low_core_bridge:",
)
SOFT_UPPER_NO_PREFIX = "upper_no_soft_gate:"
BUCKET_HOLD_WAITING_STATUS = "bucket_hold_waiting_near_peak"
ENTRY_WINDOW_PHASES = {"morning_build", "late_morning", "afternoon_build", "pre_peak"}
ENTRY_WINDOW_PATHS = {"building", "accelerating"}


def runner_candidates(brain: Mapping[str, Any], primary: int | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for item in brain.get("runner_up_buckets") or []:
        if not isinstance(item, Mapping):
            continue
        bucket = bucket_int(item.get("bucket"))
        if bucket is None:
            continue
        roles = set(listify(item.get("roles")))
        support = set(listify(item.get("support")))
        probability = safe_float(item.get("probability"))
        direction = 0 if primary is None else bucket - primary
        is_next = direction > 0 and (
            "next_threshold" in roles
            or "heating_path_threshold" in support
            or (direction == 1 and probability is not None and probability >= 0.16)
        )
        if not is_next:
            continue
        candidates.append(
            {
                "bucket": bucket,
                "probability": probability,
                "roles": sorted(roles),
                "support": sorted(support),
                "direction": direction,
            }
        )
    candidates.sort(key=lambda row: (row.get("direction") or 99, -(row.get("probability") or 0.0), row.get("bucket") or 0))
    return candidates


def has_low_core_bridge(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(LOW_CORE_BRIDGE_PREFIXES)
        for reason in reasons
    )


def has_soft_upper_no_gate(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(SOFT_UPPER_NO_PREFIX)
        for reason in reasons
    )


def status_for(score: int, blockers: Sequence[str], candidate: Mapping[str, Any] | None) -> str:
    hard_blockers = [
        item
        for item in blockers
        if item.startswith("active_brain_repair")
        or item
        in {
            "no_next_threshold_runner",
            "precip_brake",
            "humid_weather_brake",
            "city_profile_upper_chase_brake",
        }
        or item.startswith("heating_path_not_active")
        or item.startswith("weather_not_supportive:late_weather_context_only")
        or item == "brain_context:brain_late_context"
        or item == "brain_context:brain_pre_peak_runner_watch"
    ]
    if hard_blockers or candidate is None:
        return "observe_only"
    if score >= 78:
        return "pre_flip_strong"
    if score >= 62:
        return "pre_flip_watch"
    if score >= 45:
        return "weather_watch"
    return "observe_only"


def cancel_conditions(blockers: Sequence[str], brake: str) -> list[str]:
    out = ["temperature stalls for 30m", "runner bucket stops being next_threshold"]
    if brake != "no_hard_weather_brake":
        out.append(f"weather brake persists: {brake}")
    if any("distance_to_next" in item for item in blockers):
        out.append("distance to next bucket stays wide")
    if any("warm_rate" in item for item in blockers):
        out.append("warm rate stays below required threshold")
    return out[:5]


def weather_brake(profile: Mapping[str, Any], weather: Mapping[str, Any]) -> str:
    moisture = str(profile.get("moisture_profile") or "")
    water = str(profile.get("water_proximity") or "")
    head_bias = str(profile.get("head_bias") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    precip = str(weather.get("precip_signal") or "")
    moisture_signal = str(weather.get("moisture_signal") or "")
    cloud = str(weather.get("cloud_signal") or "")
    if precip == "precip_heating_block":
        return "precip_brake"
    if weather_trust in SUPPRESSIVE_WEATHER and moisture_signal == "humid_heating_suppression":
        return "humid_weather_brake"
    if head_bias == "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout":
        return "city_profile_upper_chase_brake"
    if water in {"coastal_or_marine", "lake_or_big_water_influence"} and cloud == "cloud_suppression":
        return "water_cloud_brake"
    if moisture == "humid" and cloud == "cloud_suppression":
        return "humid_cloud_brake"
    return "no_hard_weather_brake"


def score_row(
    *,
    brain: Mapping[str, Any],
    gap: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    profile: Mapping[str, Any],
    evidence: Counter[str],
) -> tuple[int, list[str], list[str], str, Mapping[str, Any] | None]:
    score = 0
    support: list[str] = []
    blockers: list[str] = []
    primary = bucket_int(brain.get("primary_bucket"))
    runners = runner_candidates(brain, primary)
    candidate = runners[0] if runners else None
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    distance = safe_float(heat.get("distance_to_next_bucket"))
    required_rate = safe_float(heat.get("required_rate_to_next_bucket"))
    warm30 = safe_float(heat.get("warm_rate_30m_c_h"))
    warm60 = safe_float(heat.get("warm_rate_60m_c_h"))
    gap_priority = str(gap.get("priority") or "P2")
    brain_verdict = str(brain.get("brain_verdict") or "")
    brake = weather_brake(profile, weather)

    if candidate:
        score += 20
        support.append(f"next_runner:{candidate.get('bucket')}")
    else:
        blockers.append("no_next_threshold_runner")
    if heating_path in ACTIVE_HEATING_PATHS:
        score += 20
        support.append(f"heating_path:{heating_path}")
    else:
        blockers.append(f"heating_path_not_active:{heating_path or 'unknown'}")
    if distance is not None and distance <= 0.8:
        score += 18
        support.append(f"distance_to_next:{distance:.2f}")
    elif distance is not None and distance <= 1.2:
        score += 10
        support.append(f"distance_watch:{distance:.2f}")
    else:
        blockers.append("distance_to_next_too_wide")
    if warm60 is not None and required_rate is not None and warm60 >= required_rate:
        score += 16
        support.append(f"warm60_covers_required:{warm60:.2f}>={required_rate:.2f}")
    elif warm30 is not None and required_rate is not None and warm30 >= required_rate:
        score += 10
        support.append(f"warm30_covers_required:{warm30:.2f}>={required_rate:.2f}")
    else:
        blockers.append("warm_rate_below_required_or_missing")
    if weather_trust in SUPPORTIVE_WEATHER:
        score += 12
        support.append(f"weather:{weather_trust}")
    elif weather_trust == "fragile_heating_path_weather_risk":
        score += 4
        support.append("weather_fragile_watch")
    else:
        blockers.append(f"weather_not_supportive:{weather_trust or 'unknown'}")
    if brake == "no_hard_weather_brake":
        score += 8
        support.append("no_hard_weather_brake")
    else:
        score -= 12
        blockers.append(brake)
    if gap_priority in {"P0", "P1"}:
        score -= 20
        blockers.append(f"active_brain_repair:{gap_priority}")
    if brain_verdict in {"brain_primary_bucket_focus", "brain_primary_with_neighbor_watch", "brain_weather_watch"}:
        score += 8
        support.append(f"brain_claim:{brain_verdict}")
    elif brain_verdict == "brain_pre_peak_runner_watch":
        support.append("brain_pre_peak_runner_watch_only")
        blockers.append("brain_context:brain_pre_peak_runner_watch")
    elif brain_verdict == "brain_uncertain":
        support.append("brain_uncertain_keeps_watch")
    else:
        blockers.append(f"brain_context:{brain_verdict or 'unknown'}")
    historical = sum(evidence.values())
    if historical:
        score += min(8, historical * 2)
        support.append(f"similarity_memory:{historical}")
    return max(0, min(100, int(round(score)))), support, blockers, brake, candidate


def near_peak_confirmation(
    *,
    brain: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    blockers: Sequence[str],
) -> dict[str, Any]:
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    warm30 = safe_float(heat.get("warm_rate_30m_c_h"))
    warm60 = safe_float(heat.get("warm_rate_60m_c_h"))
    runner_gap = safe_float(brain.get("surface_runner_gap")) or 0.0
    core_confidence = str(brain.get("core_confidence") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    blocker_set = {str(item) for item in blockers}

    temp_near_max = (
        (hours_to_peak is not None and hours_to_peak <= 0.75)
        or (
            hours_to_peak is None
            and (
                heating_path in {"peak_locked", "stalling"}
                or phase in {"near_peak", "past_peak", "closeout"}
            )
        )
    )
    warming_slows = (
        heating_path in {"peak_locked", "stalling"}
        or (warm60 is not None and abs(warm60) <= 0.45)
        or (warm30 is not None and abs(warm30) <= 0.60)
    )
    neighbor_not_rising = runner_gap >= 0.15 and not any(item.startswith("runner_too_close:") for item in blocker_set)
    core_stable = core_confidence not in {"core_blocked_late", "core_blocked_source", "core_confidence_low"}
    no_clear_weather_upside = (
        heating_path not in {"building", "accelerating"}
        and weather_trust not in {"supports_early_heating_path"}
        and not any(item.startswith("bucket_hold_too_early_before_peak:") for item in blocker_set)
    )
    components = {
        "temp_near_max": temp_near_max,
        "warming_slows": warming_slows,
        "neighbor_not_rising": neighbor_not_rising,
        "core_stable": core_stable,
        "no_clear_weather_upside": no_clear_weather_upside,
    }
    missing = [name for name, ok in components.items() if not ok]
    return {
        "near_peak_confirmation_state": "confirmed_bucket_hold" if not missing else "waiting_near_peak_confirmation",
        "near_peak_confirmation_passed": not missing,
        "near_peak_confirmation_missing": missing,
        "near_peak_confirmation_components": components,
    }


def bucket_hold_candidate(
    *,
    brain: Mapping[str, Any],
    gap: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    evidence: Counter[str],
) -> tuple[int, list[str], list[str], dict[str, Any]]:
    score = 0
    support: list[str] = []
    blockers: list[str] = []
    primary = bucket_int(brain.get("primary_bucket"))
    best_prob = safe_float(brain.get("best_probability")) or 0.0
    runner_gap = safe_float(brain.get("surface_runner_gap")) or 0.0
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    temperature_phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    brain_verdict = str(brain.get("brain_verdict") or "")
    core_confidence = str(brain.get("core_confidence") or "")
    gap_priority = str(gap.get("priority") or "P2")
    role = brain.get("primary_bucket_role") if isinstance(brain.get("primary_bucket_role"), Mapping) else {}
    role_names = {str(item) for item in (role.get("roles") or [])}

    if primary is None:
        blockers.append("missing_primary_bucket")
    else:
        score += 12
        support.append(f"primary_bucket:{primary}")
    if brain_verdict == "brain_bucket_hold_market_catchup":
        score += 24
        support.append("brain_bucket_hold_market_catchup")
    else:
        blockers.append(f"brain_context:{brain_verdict or 'unknown'}")
    if heating_path in {"peak_locked", "stalling"}:
        score += 16
        support.append(f"bucket_hold_phase:{heating_path}")
    else:
        blockers.append(f"not_bucket_hold_phase:{heating_path or 'unknown'}")
    if core_confidence in {"core_blocked_late", "core_blocked_source", "core_confidence_low"}:
        blockers.append(f"core_not_bucket_hold_ready:{core_confidence}")
    if temperature_phase in {"morning_build", "pre_peak"} and hours_to_peak is not None and hours_to_peak > 0.75:
        blockers.append(f"bucket_hold_too_early_before_peak:{hours_to_peak:.2f}h")
    if "observed_day_max" in role_names or "current_trace" in role_names:
        score += 14
        support.append("temperature_trace_supports_primary")
    else:
        blockers.append("primary_not_trace_supported")
    if best_prob >= 0.55:
        score += 18
        support.append(f"primary_probability:{best_prob:.3f}")
    elif best_prob >= 0.45:
        score += 12
        support.append(f"primary_probability_watch:{best_prob:.3f}")
    else:
        blockers.append(f"primary_probability_low:{best_prob:.3f}")
    if runner_gap >= 0.25:
        score += 14
        support.append(f"runner_gap:{runner_gap:.3f}")
    elif runner_gap >= 0.15:
        score += 8
        support.append(f"runner_gap_watch:{runner_gap:.3f}")
    else:
        blockers.append(f"runner_too_close:{runner_gap:.3f}")
    if weather_trust in {"late_weather_context_only", "weather_context_watch", "supports_early_heating_path"}:
        score += 6
        support.append(f"weather_context:{weather_trust}")
    elif weather_trust in SUPPRESSIVE_WEATHER:
        score -= 8
        blockers.append(f"weather_suppresses_hold:{weather_trust}")
    if gap_priority in {"P0", "P1"}:
        score -= 24
        blockers.append(f"active_brain_repair:{gap_priority}")
    historical = sum(evidence.values())
    if historical:
        score += min(6, historical)
        support.append(f"similarity_memory:{historical}")
    confirmation = near_peak_confirmation(brain=brain, heat=heat, weather=weather, blockers=blockers)
    if not confirmation["near_peak_confirmation_passed"]:
        blockers.append(
            "bucket_hold_waiting_near_peak:"
            + ",".join(str(item) for item in confirmation["near_peak_confirmation_missing"])
        )
    return max(0, min(100, int(round(score)))), support, blockers, confirmation


def bucket_hold_status(score: int, blockers: Sequence[str]) -> str:
    blocker_items = [str(item) for item in blockers]
    non_timing_hard_blockers = [
        item
        for item in blocker_items
        if item in {"missing_primary_bucket", "primary_not_trace_supported"}
        or item.startswith("brain_context:")
        or item.startswith("core_not_bucket_hold_ready:")
        or item.startswith("primary_probability_low:")
        or item.startswith("active_brain_repair:")
    ]
    if non_timing_hard_blockers:
        return "observe_only"
    if any(item.startswith("bucket_hold_waiting_near_peak:") for item in blocker_items):
        return BUCKET_HOLD_WAITING_STATUS
    if score >= 76:
        return "bucket_hold_strong"
    if score >= 62:
        return "bucket_hold_watch"
    return "observe_only"


def entry_timing_state(
    *,
    status: str,
    heat: Mapping[str, Any],
    brain: Mapping[str, Any],
) -> str:
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))

    if status == BUCKET_HOLD_WAITING_STATUS:
        return "waiting_near_peak_confirmation"

    if status not in {"pre_flip_watch", "pre_flip_strong"} and not status.startswith("bucket_hold"):
        if heating_path in {"peak_locked", "stalling"}:
            if phase in {"late_night", "overnight", "morning_build", "pre_peak"}:
                return "too_early_preheat"
            return "late_hold"
        return "watch_only"

    if status.startswith("bucket_hold"):
        if phase in {"late_night", "overnight"}:
            return "too_early_preheat"
        if phase in {"past_peak", "closeout"}:
            return "late_hold"
        if heating_path not in ENTRY_WINDOW_PATHS:
            return "late_hold"
        if hours_to_peak is not None:
            if hours_to_peak > 1.5:
                return "too_early_preheat"
            if hours_to_peak < 0.5:
                return "late_hold"
        if phase in ENTRY_WINDOW_PHASES:
            return "entry_window"
        return "watch_only"

    if heating_path not in ENTRY_WINDOW_PATHS:
        return "timing_not_active"

    if phase in {"late_night", "overnight"}:
        return "too_early_preheat"
    if phase in {"past_peak", "closeout"}:
        return "too_late_context"

    if hours_to_peak is not None:
        if hours_to_peak > 6.0:
            return "too_early_preheat"
        if hours_to_peak < 1.5:
            return "too_late_entry"
        if hours_to_peak <= 4.5 and phase in ENTRY_WINDOW_PHASES:
            return "entry_window"

    if phase in ENTRY_WINDOW_PHASES:
        return "entry_window"
    return "watch_only"
