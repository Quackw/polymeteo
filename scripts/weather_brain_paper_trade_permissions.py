from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_paper_trade_io import bucket_int, safe_float
from scripts.weather_brain_paper_trade_policy import (
    current_decision_clears_source_repair,
    has_active_p0_p1,
    has_source_block,
    is_pre_peak_upper_no,
)
from scripts.weather_brain_paper_trade_price_context import (
    has_fresh_bucket_and_price,
    market_for_strategy_bucket,
    preflip_bucket_link,
    preflip_bucket_matches_strategy,
    preflip_market,
    raw_entry_price,
)


STRICT_SUPPORTED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
RUNNER_REVIEW_GATES = {"weather_brain_runner_supported"}
SUPPORTED_GATES = STRICT_SUPPORTED_GATES | RUNNER_REVIEW_GATES
WATCH_ONLY_GATES = {"primary_visible_but_brain_uncertain", "runner_visible_but_brain_uncertain"}
CITY_LEVEL_QUARANTINE_ICAOS = {"EDDM", "HKO", "ZUUU"}
SHADOW_ONLY_STRATEGIES = {"printed_bucket_market_lag_v2"}
YES_NOISE_QUARANTINE_STRATEGIES = {
    "fast_warm_breakout",
    "printed_bucket_market_lag",
    "printed_bucket_market_lag_v2",
    "yes_ladder_hot",
}
PAPER_BUCKET_HOLD_ALERTS = {"bucket_hold_strong"}
EARLY_PAPER_TIMING_STATES = {"entry_window", "too_early_preheat"}
PRICE_PROBE_TIMING_STATES = EARLY_PAPER_TIMING_STATES | {"watch_only"}
SUPPORTED_WEATHER_FOR_EARLY_NO = {"supports_early_heating_path", "weather_context_watch"}
CHEAP_EARLY_NO_YES_MAX = 0.05
PRINTED_BUCKET_PRICE_PROBE_YES_MAX = 0.35
PRINTED_BUCKET_PRICE_PROBE_GATES = {
    "strategy_contradicts_weather_brain",
    "primary_visible_but_brain_uncertain",
    "runner_visible_but_brain_uncertain",
    "weather_brain_bucket_hold_supported",
    "weather_brain_runner_supported",
}
PRINTED_BUCKET_BAD_YES_REASONS = {
    "weather_not_supportive:weather_warns_against_bucket_chase",
    "humid_weather_brake",
    "city_profile_upper_chase_brake",
}
PRINTED_BUCKET_PRICE_PROBE_BLOCKED_BRAINS = {"brain_uncertain", "brain_late_context", "brain_blocked_source"}
PRINTED_BUCKET_PRICE_PROBE_BLOCKED_WEATHER = {"late_weather_context_only"}
PRINTED_BUCKET_PRICE_PROBE_MAX_PRIMARY_DISTANCE = 2
STRICT_SUPPORTED_PERMISSION = "paper_sim_weather_supported"
SOFT_SUPPORTED_PERMISSION = "paper_sim_weather_supported_soft"
TRIAL_SUPPORTED_PERMISSION = "paper_trial_weather_supported"
OBSERVATION_PERMISSION = "paper_observation_candidate"
TRADABLE_PAPER_PERMISSIONS = {STRICT_SUPPORTED_PERMISSION, SOFT_SUPPORTED_PERMISSION}
SIMULATED_PAPER_PERMISSIONS = TRADABLE_PAPER_PERMISSIONS | {TRIAL_SUPPORTED_PERMISSION, OBSERVATION_PERMISSION}
TRIAL_STRATEGIES = {
    "confirmed_bucket_lag",
    "fast_warm_breakout",
    "printed_bucket_market_lag_v2",
    "yes_ladder_hot",
}
OBSERVATION_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
YES_OBSERVATION_STRATEGIES = {
}
OBSERVATION_GATES = WATCH_ONLY_GATES | {
    "strategy_contradicts_weather_brain",
    "weather_brain_bucket_hold_supported",
}
OBSERVATION_BLOCKED_BRAINS = {"brain_late_context", "brain_blocked_source"}
OBSERVATION_BLOCKED_WEATHER = {"late_weather_context_only"}
OBSERVATION_MAX_NO_PRICE = 0.70
YES_OBSERVATION_MAX_PRICE = 0.35
YES_OBSERVATION_WEATHER_SUPPORT = SUPPORTED_WEATHER_FOR_EARLY_NO | {"dry_air_heating_support"}
YES_OBSERVATION_HEATING_PATHS = {"building", "accelerating"}
YES_OBSERVATION_BLOCKED_WEATHER = OBSERVATION_BLOCKED_WEATHER | {
    "fragile_heating_path_weather_risk",
    "insufficient_weather_variables",
    "weather_warns_against_bucket_chase",
}


def preflip_signal_status(
    row: Mapping[str, Any],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[str, Mapping[str, Any]]:
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    bucket = bucket_int(row.get("strategy_bucket"))
    preflip = preflip_by_key.get((icao, local_date, bucket)) if bucket is not None and local_date else None
    city_preflip = preflip_by_city_date.get((icao, local_date)) if local_date else None
    if not isinstance(preflip, Mapping) and isinstance(city_preflip, Mapping):
        preflip = city_preflip
    if not isinstance(preflip, Mapping):
        return "not_linked", {}
    state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    status = str(state.get("status") or "")
    if status == "active" and (
        preflip.get("telegram_alert_candidate") is True
        or preflip.get("review_alert_candidate") is True
    ):
        return "active", preflip
    if status in {"cancelled", "weakened"}:
        return status, preflip
    return "not_active", preflip


def bucket_hold_paper_supported(
    row: Mapping[str, Any],
    *,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> bool:
    gate = str(row.get("weather_brain_gate") or "")
    alert_status = str(preflip.get("alert_status") or "")
    timing_state = str(preflip.get("entry_timing_state") or "")
    return (
        gate == "weather_brain_bucket_hold_supported"
        and preflip_status == "active"
        and alert_status in PAPER_BUCKET_HOLD_ALERTS
        and timing_state == "entry_window"
    )


def paper_timing_label(preflip: Mapping[str, Any]) -> str:
    return str(preflip.get("entry_timing_state") or "unknown")


def has_core_market_blocker(preflip: Mapping[str, Any]) -> bool:
    blockers = [str(item) for item in preflip.get("strategy_core_blockers") or []]
    market = preflip_market(preflip)
    return (
        "core_market_not_confirming_strategy" in blockers
        or str(market.get("candidate_market_verdict") or "") == "core_market_edge_unconfirmed"
    )


def signal_reasons(preflip: Mapping[str, Any]) -> list[str]:
    state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    return [str(item) for item in state.get("reasons") or []]


def is_waiting_near_peak(preflip: Mapping[str, Any]) -> bool:
    return (
        str(preflip.get("alert_status") or "") == "bucket_hold_waiting_near_peak"
        or str(preflip.get("entry_timing_state") or "") == "waiting_near_peak_confirmation"
        or any(item.startswith("bucket_hold_waiting_near_peak:") for item in signal_reasons(preflip))
    )


def is_after_fact_market_moved(preflip: Mapping[str, Any]) -> bool:
    market = preflip_market(preflip)
    yes = safe_float(market.get("candidate_market_yes_price"))
    recent_lift = safe_float(market.get("candidate_recent_lift_move"))
    market_verdict = str(market.get("candidate_market_verdict") or "")
    market_status = str(market.get("market_compare_status") or "")
    reasons = signal_reasons(preflip)
    return (
        "market_already_moved" in reasons
        or "market_price_already_high" in reasons
        or market_verdict == "after_fact_price"
        or market_status == "market_already_prices_candidate_high"
        or (yes is not None and yes >= 0.80)
        or (recent_lift is not None and recent_lift >= 0.35)
    )


def is_side_after_fact_market_moved(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    if is_after_fact_market_moved(preflip):
        return True
    if not preflip_bucket_matches_strategy(row, preflip):
        return False
    market = market_for_strategy_bucket(row, preflip)
    no = safe_float(market.get("candidate_market_no_price"))
    side = str(row.get("side") or "").upper()
    return is_pre_peak_upper_no(row) and side == "NO" and no is not None and no >= 0.99


def cheap_early_no_bridge(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    market = preflip_market(preflip)
    yes = safe_float(market.get("candidate_market_yes_price"))
    core_probability = safe_float(market.get("candidate_core_probability"))
    timing = paper_timing_label(preflip)
    weather_trust = str(preflip.get("weather_trust_verdict") or "")
    heating_path = str(preflip.get("heating_path") or "")
    return (
        is_pre_peak_upper_no(row)
        and timing in EARLY_PAPER_TIMING_STATES
        and yes is not None
        and yes <= CHEAP_EARLY_NO_YES_MAX
        and core_probability is not None
        and core_probability > 0
        and (weather_trust in SUPPORTED_WEATHER_FOR_EARLY_NO or heating_path in {"building", "accelerating"})
    )


def closeout_evidence_only(row: Mapping[str, Any]) -> bool:
    decision = str(row.get("strategy_decision") or "").strip()
    reason = str(row.get("strategy_reason") or "").strip().lower()
    return decision == "lesson_only" or "keep closeout evidence only" in reason


def is_yes_noise_quarantined(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("side") or "").upper() == "YES"
        and str(row.get("strategy") or "") in YES_NOISE_QUARANTINE_STRATEGIES
        and bucket_int(row.get("strategy_bucket")) is not None
    )


def strategy_primary_bucket_distance(row: Mapping[str, Any]) -> int | None:
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary_bucket = bucket_int(row.get("brain_primary_bucket"))
    if strategy_bucket is None or primary_bucket is None:
        return None
    return abs(strategy_bucket - primary_bucket)


def safe_soft_paper_candidate(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    link = preflip_bucket_link(row, preflip)
    link_status = str(link.get("preflip_bucket_link_status") or "")
    return (
        is_pre_peak_upper_no(row)
        and not closeout_evidence_only(row)
        and has_fresh_bucket_and_price(row, preflip)
        and link_status in {"candidate_aligned", "bucket_hold_primary_aligned", "primary_fallback_aligned"}
        and not has_source_block(row)
        and not has_active_p0_p1(row)
    )


def exploratory_soft_support(
    row: Mapping[str, Any],
    *,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> bool:
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("brain_verdict") or "")
    timing = paper_timing_label(preflip)
    if not safe_soft_paper_candidate(row, preflip):
        return False
    if gate in WATCH_ONLY_GATES:
        return brain != "brain_uncertain" and timing in EARLY_PAPER_TIMING_STATES
    if preflip_status in {"cancelled", "weakened", "not_active"} and has_core_market_blocker(preflip):
        return timing in EARLY_PAPER_TIMING_STATES
    if cheap_early_no_bridge(row, preflip):
        return True
    return gate == "runner_visible_but_brain_uncertain" and preflip_status == "not_linked"


def soft_paper_reason(row: Mapping[str, Any], preflip_status: str, preflip: Mapping[str, Any]) -> str:
    gate = str(row.get("weather_brain_gate") or "")
    if gate in WATCH_ONLY_GATES:
        return f"watch_only_uncertain_gate:{gate}"
    if has_core_market_blocker(preflip):
        return "core_market_not_confirming_strategy_paper_soft"
    if cheap_early_no_bridge(row, preflip):
        return "cheap_early_no_paper_soft_bridge"
    return f"exploratory_soft_support:{preflip_status}"


def trial_paper_reason(row: Mapping[str, Any], *, preflip_status: str, preflip: Mapping[str, Any]) -> str:
    strategy = str(row.get("strategy") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("brain_verdict") or "")
    timing = paper_timing_label(preflip)
    price = raw_entry_price(row, preflip)
    if brain == "brain_uncertain":
        return ""
    if is_yes_noise_quarantined(row):
        return ""
    if gate in RUNNER_REVIEW_GATES:
        return f"paper_trial_runner_supported_review:{strategy or 'unknown_strategy'}"
    if strategy not in TRIAL_STRATEGIES:
        return ""
    if not has_fresh_bucket_and_price(row, preflip):
        return ""
    if has_source_block(row) or has_active_p0_p1(row):
        return ""
    if is_waiting_near_peak(preflip) or is_side_after_fact_market_moved(row, preflip):
        return ""
    if strategy == "fast_warm_breakout" and gate in {"weather_brain_runner_supported", "runner_visible_but_brain_uncertain"} and brain not in {"brain_late_context", "brain_blocked_source"}:
        return f"paper_trial_fast_warm_breakout:{gate}"
    if strategy == "yes_ladder_hot" and gate in WATCH_ONLY_GATES:
        return f"paper_trial_yes_ladder_hot_watch:{gate}"
    if (
        strategy == "printed_bucket_market_lag_v2"
        and gate in PRINTED_BUCKET_PRICE_PROBE_GATES
        and preflip_status == "active"
        and not closeout_evidence_only(row)
        and brain not in PRINTED_BUCKET_PRICE_PROBE_BLOCKED_BRAINS
        and str(preflip.get("weather_trust_verdict") or "") not in PRINTED_BUCKET_PRICE_PROBE_BLOCKED_WEATHER
        and timing in PRICE_PROBE_TIMING_STATES
        and timing != "too_early_preheat"
        and price is not None
        and price <= PRINTED_BUCKET_PRICE_PROBE_YES_MAX
        and not (set(signal_reasons(preflip)) & PRINTED_BUCKET_BAD_YES_REASONS)
        and (
            strategy_primary_bucket_distance(row) is None
            or strategy_primary_bucket_distance(row) <= PRINTED_BUCKET_PRICE_PROBE_MAX_PRIMARY_DISTANCE
        )
    ):
        return f"paper_trial_printed_bucket_current_price_probe:{gate}"
    return ""


def observation_paper_reason(
    row: Mapping[str, Any],
    *,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> str:
    strategy = str(row.get("strategy") or "")
    gate = str(row.get("weather_brain_gate") or "")
    timing = paper_timing_label(preflip)
    reasons = set(preflip_reasons(preflip))
    price = raw_entry_price(row, preflip)
    side = str(row.get("side") or "").upper()
    if strategy not in OBSERVATION_STRATEGIES and strategy not in YES_OBSERVATION_STRATEGIES:
        return ""
    if str(row.get("brain_verdict") or "") in OBSERVATION_BLOCKED_BRAINS:
        return ""
    weather_trust = str(preflip.get("weather_trust_verdict") or "")
    if weather_trust in OBSERVATION_BLOCKED_WEATHER:
        return ""
    if closeout_evidence_only(row):
        return ""
    if timing not in EARLY_PAPER_TIMING_STATES:
        return ""
    if not has_fresh_bucket_and_price(row, preflip):
        return ""
    if side == "NO" and price is not None and price > OBSERVATION_MAX_NO_PRICE:
        return ""
    if has_source_block(row) or has_active_p0_p1(row):
        return ""
    if is_waiting_near_peak(preflip) or is_side_after_fact_market_moved(row, preflip):
        return ""
    if gate not in OBSERVATION_GATES:
        return ""
    if preflip_status not in {"active", "cancelled", "weakened", "not_active"}:
        return ""
    if side == "YES":
        heating_path = str(preflip.get("heating_path") or "")
        if strategy not in YES_OBSERVATION_STRATEGIES:
            return ""
        if weather_trust in YES_OBSERVATION_BLOCKED_WEATHER:
            return ""
        if price is None or price > YES_OBSERVATION_MAX_PRICE:
            return ""
        if not (weather_trust in YES_OBSERVATION_WEATHER_SUPPORT or heating_path in YES_OBSERVATION_HEATING_PATHS):
            return ""
        if set(signal_reasons(preflip)) & PRINTED_BUCKET_BAD_YES_REASONS:
            return ""
        if timing == "too_early_preheat":
            return "paper_observation_yes_preheat_timing"
        if "no_strategy_bucket_alignment" in reasons:
            return "paper_observation_yes_bucket_alignment"
        if has_core_market_blocker(preflip):
            return "paper_observation_yes_core_market_unconfirmed"
        if "brain_context:brain_uncertain" in reasons or str(row.get("brain_verdict") or "") == "brain_uncertain":
            return "paper_observation_yes_brain_uncertain"
        return f"paper_observation_yes_near_support:{gate or 'unknown_gate'}"
    if side != "NO":
        return ""
    if "no_strategy_bucket_alignment" in reasons:
        return "paper_observation_bucket_alignment"
    if has_core_market_blocker(preflip):
        return "paper_observation_core_market_unconfirmed"
    if "brain_context:brain_uncertain" in reasons or str(row.get("brain_verdict") or "") == "brain_uncertain":
        return "paper_observation_brain_uncertain"
    if timing == "too_early_preheat":
        return "paper_observation_preheat_timing"
    return f"paper_observation_near_support:{gate or 'unknown_gate'}"


def diagnostic_blocker_class(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    if permission == OBSERVATION_PERMISSION:
        return "observation"
    if permission in SIMULATED_PAPER_PERMISSIONS:
        return "passed"
    timing = paper_timing_label(preflip)
    stale_source_repair_cleared = current_decision_clears_source_repair(row, current_decision)
    if permission == "paper_blocked_waiting_near_peak":
        return "timing"
    if permission == "paper_blocked_after_fact_market_moved":
        return "timing"
    if permission == "paper_blocked_yes_noise_quarantine":
        return "yes_noise"
    if preflip_status in {"cancelled", "weakened", "not_active"} and timing not in {"entry_window", "unknown"}:
        return "timing"
    if has_source_block(row) and not stale_source_repair_cleared:
        return "source"
    if has_active_p0_p1(row) and not stale_source_repair_cleared:
        return "brain"
    if permission == "paper_shadow_only_strategy_policy":
        return "policy"
    if permission == "paper_watch_only_brain_uncertain":
        return "brain"
    if "no_strategy_bucket_alignment" in preflip_reasons(preflip):
        return "bucket_alignment"
    if has_core_market_blocker(preflip):
        return "core_market"
    if str(row.get("weather_brain_gate") or "") == "strategy_without_bucket":
        return "bucket_alignment"
    if permission == "paper_blocked_by_weather_brain":
        return "brain"
    if raw_entry_price(row, preflip) is None:
        return "price"
    if permission == "paper_blocked_by_signal_state":
        return "signal_state"
    return "other"


def diagnostic_blocker_subclass(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    blocker = diagnostic_blocker_class(
        row,
        permission=permission,
        preflip_status=preflip_status,
        preflip=preflip,
        current_decision=current_decision,
    )
    if blocker == "passed":
        return "passed"
    if blocker == "observation":
        if is_yes_noise_quarantined(row):
            return "paper_observation_yes_noise_quarantine"
        reason = observation_paper_reason(row, preflip_status=preflip_status, preflip=preflip)
        if reason:
            return reason
        if "no_strategy_bucket_alignment" in preflip_reasons(preflip):
            return "paper_observation_bucket_alignment"
        return "paper_observation"
    gate = str(row.get("weather_brain_gate") or "")
    timing = paper_timing_label(preflip)
    if blocker == "timing":
        if permission == "paper_blocked_waiting_near_peak" or timing == "waiting_near_peak_confirmation":
            return "timing_waiting_near_peak_confirmation"
        if permission == "paper_blocked_after_fact_market_moved":
            return "timing_after_fact_market_moved"
        if timing == "too_early_preheat":
            return f"timing_too_early_preheat:{preflip_status or 'unknown_signal'}"
        if timing == "late_hold":
            return f"timing_late_hold:{preflip_status or 'unknown_signal'}"
        return f"timing_{timing or 'unknown'}:{preflip_status or 'unknown_signal'}"
    if blocker == "brain":
        if has_active_p0_p1(row):
            return "brain_active_p0_p1"
        if permission == "paper_watch_only_brain_uncertain":
            return f"watch_only_brain_uncertain:{gate or 'unknown'}"
        if gate == "strategy_contradicts_weather_brain":
            return "brain_strategy_contradicts_weather_brain"
        if gate == "strategy_without_bucket":
            return "brain_strategy_without_bucket"
        if gate in WATCH_ONLY_GATES:
            return f"brain_uncertain_watch_gate:{gate}"
        return f"brain_gate:{gate or 'unknown'}"
    if blocker == "signal_state":
        return f"signal_state:{preflip_status or 'unknown'}"
    if blocker == "bucket_alignment":
        if gate == "strategy_without_bucket":
            return "strategy_without_bucket"
        return f"bucket_alignment:{preflip_status or 'unknown'}"
    if blocker == "core_market":
        return "core_market_not_confirming_strategy"
    if blocker == "price":
        return "price_missing_or_defaulted"
    if blocker == "source":
        return "source_block_or_repair_required"
    if blocker == "policy":
        return "policy_shadow_only_strategy"
    if permission == "paper_watch_only_brain_uncertain":
        return f"watch_only_brain_uncertain:{gate or 'unknown'}"
    return f"{blocker}:{permission or 'unknown_permission'}"


def preflip_reasons(preflip: Mapping[str, Any]) -> list[str]:
    signal_state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    reasons = signal_state.get("reasons") if isinstance(signal_state, Mapping) else []
    if isinstance(reasons, list):
        return [str(reason) for reason in reasons if str(reason)]
    return []


def diagnostic_blocker_reason_group(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    subclass = diagnostic_blocker_subclass(
        row,
        permission=permission,
        preflip_status=preflip_status,
        preflip=preflip,
        current_decision=current_decision,
    )
    reasons = set(preflip_reasons(preflip))
    if subclass == "passed":
        return "passed"
    if subclass.startswith("paper_observation"):
        return subclass
    if subclass == "timing_after_fact_market_moved" or "market_already_moved" in reasons:
        return "after_fact_market_already_moved"
    if subclass == "timing_waiting_near_peak_confirmation":
        return "waiting_near_peak_confirmation"
    if {"no_strategy_bucket_alignment", "core_market_not_confirming_strategy"} <= reasons:
        return "no_strategy_bucket_alignment_and_core_market_not_confirming"
    if (
        "late_context" in reasons
        or any(reason.startswith("brain_context:brain_late_context") for reason in reasons)
        or "core_not_bucket_hold_ready:core_blocked_late" in reasons
    ):
        return "late_context_core_blocked"
    if "core_market_not_confirming_strategy" in reasons:
        return "core_market_not_confirming_strategy"
    if "no_strategy_bucket_alignment" in reasons:
        return "no_strategy_bucket_alignment"
    if subclass == "brain_strategy_contradicts_weather_brain":
        return "strategy_bucket_not_primary_or_runner"
    if subclass.startswith("watch_only_brain_uncertain"):
        return "watch_only_brain_uncertain"
    if subclass.startswith("brain_gate:weather_brain_bucket_hold_supported"):
        return "bucket_hold_supported_not_strict_paper"
    if subclass == "price_missing_or_defaulted":
        return "missing_or_defaulted_entry_price"
    if subclass == "source_block_or_repair_required":
        return "source_block_or_repair_required"
    return subclass


def sim_permission(
    row: Mapping[str, Any],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[str, str, Mapping[str, Any]]:
    gate = str(row.get("weather_brain_gate") or "")
    preflip_status, preflip = preflip_signal_status(row, preflip_by_key, preflip_by_city_date)
    city_preflip = preflip if preflip else preflip_by_city_date.get((str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip()), {})
    if is_waiting_near_peak(city_preflip):
        return "paper_blocked_waiting_near_peak", preflip_status, city_preflip
    if is_side_after_fact_market_moved(row, city_preflip):
        return "paper_blocked_after_fact_market_moved", preflip_status, city_preflip
    if is_yes_noise_quarantined(row):
        # Preserve the signal and its eventual outcome without admitting it to
        # a monetary paper lane.  Quarantine is an observation label, not a
        # blind spot.
        return OBSERVATION_PERMISSION, preflip_status, city_preflip
    if exploratory_soft_support(row, preflip_status=preflip_status, preflip=city_preflip):
        return SOFT_SUPPORTED_PERMISSION, preflip_status, city_preflip
    trial_reason = trial_paper_reason(row, preflip_status=preflip_status, preflip=city_preflip)
    if (
        preflip_status in {"cancelled", "weakened", "not_active"}
        and trial_reason.startswith("paper_trial_printed_bucket_current_price_probe:")
    ):
        return TRIAL_SUPPORTED_PERMISSION, preflip_status, city_preflip
    if bucket_hold_paper_supported(row, preflip_status=preflip_status, preflip=preflip):
        return STRICT_SUPPORTED_PERMISSION, preflip_status, preflip
    if observation_paper_reason(row, preflip_status=preflip_status, preflip=city_preflip):
        return OBSERVATION_PERMISSION, preflip_status, city_preflip
    if (
        preflip_status in {"cancelled", "weakened", "not_active"}
        and str(row.get("weather_brain_gate") or "") == "weather_brain_primary_aligned"
        and "no_strategy_bucket_alignment" in preflip_reasons(city_preflip)
    ):
        # The missing aligned bucket/price makes this non-executable, but the
        # weather idea still belongs in the census and must receive an outcome.
        return OBSERVATION_PERMISSION, preflip_status, city_preflip
    if preflip_status in {"cancelled", "weakened", "not_active"}:
        return "paper_blocked_by_signal_state", preflip_status, city_preflip
    if gate in STRICT_SUPPORTED_GATES:
        return STRICT_SUPPORTED_PERMISSION, preflip_status, preflip
    if gate in RUNNER_REVIEW_GATES:
        return TRIAL_SUPPORTED_PERMISSION, preflip_status, preflip
    if trial_reason:
        return TRIAL_SUPPORTED_PERMISSION, preflip_status, city_preflip
    if gate in WATCH_ONLY_GATES:
        return "paper_watch_only_brain_uncertain", preflip_status, city_preflip
    return "paper_blocked_by_weather_brain", preflip_status, city_preflip


def operational_policy_override(
    row: Mapping[str, Any],
    *,
    paper_permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> tuple[str, str]:
    if paper_permission not in TRADABLE_PAPER_PERMISSIONS:
        return paper_permission, ""
    if not str(row.get("local_date") or "").strip():
        return "paper_blocked_missing_local_date", "missing_local_date"
    icao = str(row.get("icao") or "").strip().upper()
    strategy = str(row.get("strategy") or "").strip()
    if icao in CITY_LEVEL_QUARANTINE_ICAOS:
        return "paper_review_only_city_quarantine", f"city_quarantine:{icao}"
    if bucket_hold_paper_supported(row, preflip_status=preflip_status, preflip=preflip):
        return paper_permission, ""
    if strategy in SHADOW_ONLY_STRATEGIES:
        gate = str(row.get("weather_brain_gate") or "")
        return TRIAL_SUPPORTED_PERMISSION, f"paper_trial_printed_bucket_market_lag_v2:{gate}"
    return paper_permission, ""
