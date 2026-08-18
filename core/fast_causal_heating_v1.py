"""Causal clock and bucket-reachability primitives for fast heating research.

The module is deliberately free of market execution.  It proves whether a
weather assessment and a concrete bucket belong to the same station-observation
epoch.  A freshly recomputed wrapper around stale weather is never considered
fresh evidence.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Mapping


SCHEMA_VERSION = "fast_causal_heating_assessment_v1"
FRESHNESS_CLASSES = ("LIVE", "RECENT", "DELAYED", "STALE", "UNKNOWN")


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def freshness_class(age_minutes: float | None) -> str:
    if age_minutes is None or age_minutes < 0:
        return "UNKNOWN"
    if age_minutes <= 5:
        return "LIVE"
    if age_minutes <= 10:
        return "RECENT"
    if age_minutes <= 20:
        return "DELAYED"
    return "STALE"


def clock_minute(value: Any) -> int | None:
    try:
        hour, minute = str(value or "").split(":", 1)
        result = int(hour) * 60 + int(minute[:2])
    except (TypeError, ValueError):
        return None
    return result if 0 <= result < 1440 else None


def climatological_phase(local_time: Any, profile: Mapping[str, Any]) -> str | None:
    try:
        local = datetime.fromisoformat(str(local_time or ""))
    except ValueError:
        return None
    observed = local.hour * 60 + local.minute
    p10 = clock_minute(profile.get("p10_local"))
    p50 = clock_minute(profile.get("median_peak_local"))
    p90 = clock_minute(profile.get("p90_local"))
    if None in {p10, p50, p90}:
        return None
    assert p10 is not None and p50 is not None and p90 is not None
    if observed < p10:
        return "BEFORE_P10"
    if observed < p50:
        return "P10_TO_P50"
    if observed <= p90:
        return "P50_TO_P90"
    return "AFTER_P90"


def attach_calibrated_remaining_gain(
    assessment: Mapping[str, Any],
    *,
    phase: str | None,
    calibration: Mapping[str, Any],
) -> dict[str, Any]:
    result = dict(assessment)
    bands = calibration.get("phase_calibration")
    bands = bands if isinstance(bands, Mapping) else {}
    band = bands.get(phase) if phase and isinstance(bands.get(phase), Mapping) else {}
    reasons: list[str] = []
    if assessment.get("verdict") != "HEATING_CONTINUES":
        reasons.append("heating_continues_not_proven")
    if not phase:
        reasons.append("climatological_peak_phase_missing")
    if band.get("status") != "PROVEN":
        reasons.append("phase_remaining_gain_not_proven")
    source_observed = assessment.get("station_observed_at_utc")
    result["climatological_phase"] = phase
    result["remaining_gain"] = {
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": reasons,
        "source_observed_at_utc": source_observed,
        "computed_at_utc": assessment.get("computed_at_utc"),
        "calibration_sha256": calibration.get("calibration_sha256"),
        "training_cutoff_utc": calibration.get("training_cutoff_utc"),
        "phase_band": phase,
        "sample_count": band.get("sample_count"),
        "independent_station_days": band.get("independent_station_days"),
        "low_c": number(band.get("low_c")) if not reasons else None,
        "median_c": number(band.get("median_c")) if not reasons else None,
        "high_c": number(band.get("high_c")) if not reasons else None,
    }
    return result


def causal_clock_proof(
    *,
    station_observed_at_utc: Any,
    station_received_at_utc: Any,
    heating_source_observed_at_utc: Any,
    heating_computed_at_utc: Any,
    decision_at_utc: Any | None = None,
    quote_captured_at_utc: Any | None = None,
    max_station_age_minutes: float = 10.0,
    max_epoch_skew_seconds: float = 1.0,
) -> dict[str, Any]:
    """Prove one causal epoch from station measurement through decision."""

    observed = parse_time(station_observed_at_utc)
    received = parse_time(station_received_at_utc)
    heating_observed = parse_time(heating_source_observed_at_utc)
    computed = parse_time(heating_computed_at_utc)
    decision = parse_time(decision_at_utc) if decision_at_utc else computed
    quote = parse_time(quote_captured_at_utc) if quote_captured_at_utc else None
    reasons: list[str] = []
    if None in {observed, received, heating_observed, computed, decision}:
        reasons.append("causal_clock_missing")
        source_age = internal_lag = epoch_skew = None
    else:
        assert observed and received and heating_observed and computed and decision
        source_age = (received - observed).total_seconds() / 60.0
        internal_lag = (decision - received).total_seconds() / 60.0
        epoch_skew = abs((heating_observed - observed).total_seconds())
        if not (observed <= received <= computed <= decision):
            reasons.append("causal_clock_non_monotonic")
        if source_age > max_station_age_minutes:
            reasons.append("station_observation_too_old")
        if source_age < 0:
            reasons.append("station_observation_from_future")
        if internal_lag < 0:
            reasons.append("decision_before_station_receipt")
        if epoch_skew > max_epoch_skew_seconds:
            reasons.append("heating_station_epoch_mismatch")
        if quote is not None and quote < decision:
            reasons.append("quote_before_decision")
    age_class = freshness_class(source_age)
    return {
        "schema_version": "fast_causal_clock_proof_v1",
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "station_observed_at_utc": str(station_observed_at_utc or "") or None,
        "station_received_at_utc": str(station_received_at_utc or "") or None,
        "heating_source_observed_at_utc": str(heating_source_observed_at_utc or "") or None,
        "heating_computed_at_utc": str(heating_computed_at_utc or "") or None,
        "decision_at_utc": str(decision_at_utc or heating_computed_at_utc or "") or None,
        "quote_captured_at_utc": str(quote_captured_at_utc or "") or None,
        "external_source_lag_minutes": round(source_age, 3) if source_age is not None else None,
        "internal_decision_lag_minutes": round(internal_lag, 3) if internal_lag is not None else None,
        "station_epoch_skew_seconds": round(epoch_skew, 3) if epoch_skew is not None else None,
        "freshness_class": age_class,
        "max_station_age_minutes": max_station_age_minutes,
        "max_epoch_skew_seconds": max_epoch_skew_seconds,
    }


def observed_heating_assessment(
    current: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    *,
    computed_at_utc: str,
    max_station_age_minutes: float = 10.0,
) -> dict[str, Any]:
    """Build a fast, observation-only heating state without forecast reuse."""

    previous = previous or {}
    observed = parse_time(current.get("observed_at_utc"))
    prior_observed = parse_time(previous.get("observed_at_utc"))
    current_c = number(current.get("current_temp_c"))
    maximum_c = number(current.get("observed_max_c"))
    previous_c = number(previous.get("current_temp_c"))
    elapsed = (
        (observed - prior_observed).total_seconds() / 60.0
        if observed is not None and prior_observed is not None and observed > prior_observed
        else None
    )
    delta = current_c - previous_c if current_c is not None and previous_c is not None else None
    rate = delta * 60.0 / elapsed if delta is not None and elapsed and elapsed > 0 else None
    clock = causal_clock_proof(
        station_observed_at_utc=current.get("observed_at_utc"),
        station_received_at_utc=current.get("captured_at_utc"),
        heating_source_observed_at_utc=current.get("observed_at_utc"),
        heating_computed_at_utc=computed_at_utc,
        max_station_age_minutes=max_station_age_minutes,
    )
    at_max = bool(
        current_c is not None and maximum_c is not None and current_c >= maximum_c - 0.05
    )
    if clock["status"] != "PROVEN":
        verdict = "NO_EVIDENCE"
        reasons = list(clock["reasons"])
    elif rate is None:
        verdict = "OBSERVATION_PENDING"
        reasons = ["second_station_observation_required"]
    elif rate >= 0.8 and at_max:
        verdict = "HEATING_CONTINUES"
        reasons = []
    elif rate <= -0.6:
        verdict = "COOLING_STARTED"
        reasons = []
    else:
        verdict = "HEATING_LIMITED"
        reasons = []
    return {
        "schema_version": SCHEMA_VERSION,
        "station": str(current.get("station") or "").upper(),
        "local_date": current.get("local_date"),
        "computed_at_utc": computed_at_utc,
        "station_observed_at_utc": current.get("observed_at_utc"),
        "station_received_at_utc": current.get("captured_at_utc"),
        "current_temp_c": current_c,
        "observed_max_c": maximum_c,
        "previous_observed_at_utc": previous.get("observed_at_utc"),
        "previous_temp_c": previous_c,
        "elapsed_minutes": round(elapsed, 3) if elapsed is not None else None,
        "temperature_delta_c": round(delta, 3) if delta is not None else None,
        "heating_rate_c_per_hour": round(rate, 3) if rate is not None else None,
        "at_running_max": at_max,
        "verdict": verdict,
        "reasons": reasons,
        "causal_clock": clock,
        "remaining_gain": {
            "status": "NO_EVIDENCE",
            "reason": "fresh_peak_horizon_not_yet_attached",
            "source_observed_at_utc": current.get("observed_at_utc"),
            "low_c": None,
            "median_c": None,
            "high_c": None,
        },
        "decision_influence": False,
        "paper_only": True,
        "shadow_only": True,
    }


def bucket_reachability(
    *,
    observed_max_c: Any,
    bucket_interval_c: Mapping[str, Any],
    remaining_gain: Mapping[str, Any] | None,
    adjacent_to_reached: bool,
) -> dict[str, Any]:
    """Classify a concrete bucket without using its price."""

    maximum = number(observed_max_c)
    low = number(bucket_interval_c.get("low"))
    high = number(bucket_interval_c.get("high"))
    gain = remaining_gain or {}
    gain_status = str(gain.get("status") or "NO_EVIDENCE")
    gain_low = number(gain.get("low_c"))
    gain_median = number(gain.get("median_c"))
    gain_high = number(gain.get("high_c"))
    reasons: list[str] = []
    if maximum is None or low is None or high is None or low >= high:
        status = "NO_EVIDENCE"
        distance = None
        reasons.append("bucket_or_station_identity_missing")
    else:
        distance = max(0.0, low - maximum)
        if low <= maximum < high:
            status = "REACHED"
        elif gain_status != "PROVEN" or gain_low is None or gain_median is None or gain_high is None:
            status = "NO_EVIDENCE"
            reasons.append("timestamped_remaining_gain_missing")
        elif adjacent_to_reached and distance <= gain_low:
            status = "NEXT_REACHABLE"
        elif adjacent_to_reached and distance <= gain_median:
            status = "NEXT_REACHABLE_MEDIAN_ONLY"
        elif distance <= gain_high:
            status = "UPPER_SPECULATIVE"
        else:
            status = "UNREACHABLE"
    return {
        "schema_version": "fast_bucket_reachability_v1",
        "status": status,
        "reasons": reasons,
        "observed_max_c": maximum,
        "bucket_interval_c": {"low": low, "high": high},
        "distance_to_bucket_c": round(distance, 3) if distance is not None else None,
        "remaining_gain": dict(gain),
        "adjacent_to_reached": bool(adjacent_to_reached),
        "price_used_for_selection": False,
        "decision_influence": False,
    }


def exact_boundary_crossing_assessment(
    *,
    observed_max_c: Any,
    current_bucket_interval_c: Mapping[str, Any],
    next_bucket_interval_c: Mapping[str, Any],
    remaining_gain: Mapping[str, Any] | None,
    heating_verdict: Any,
    causal_clock: Mapping[str, Any] | None,
    same_observation_epoch: bool,
) -> dict[str, Any]:
    """Resolve exact-next crossing without consulting market price.

    The three frozen gain quantiles are deliberately treated as evidence
    bands, not as a fitted probability distribution.  This keeps the first
    forward cohort conservative and prevents interpolation assumptions from
    becoming hidden model changes.
    """

    maximum = number(observed_max_c)
    current_low = number(current_bucket_interval_c.get("low"))
    current_high = number(current_bucket_interval_c.get("high"))
    next_low = number(next_bucket_interval_c.get("low"))
    next_high = number(next_bucket_interval_c.get("high"))
    gain = remaining_gain or {}
    gain_low = number(gain.get("low_c"))
    gain_median = number(gain.get("median_c"))
    gain_high = number(gain.get("high_c"))
    reasons: list[str] = []
    distance: float | None = None

    if None in {maximum, current_low, current_high, next_low, next_high}:
        reasons.append("bucket_or_station_identity_missing")
    else:
        assert maximum is not None and current_low is not None and current_high is not None
        assert next_low is not None and next_high is not None
        if not (current_low <= maximum < current_high):
            reasons.append("current_bucket_does_not_contain_station_max")
        if current_low >= current_high or next_low >= next_high:
            reasons.append("bucket_interval_invalid")
        if abs(current_high - next_low) > 1e-6:
            reasons.append("next_bucket_not_exactly_adjacent")
        distance = next_low - maximum
        if distance <= 0:
            reasons.append("next_boundary_already_reached")

    if (causal_clock or {}).get("status") != "PROVEN":
        reasons.append("causal_clock_not_proven")
    if not same_observation_epoch:
        reasons.append("remaining_gain_epoch_mismatch")
    if gain.get("status") != "PROVEN" or None in {gain_low, gain_median, gain_high}:
        reasons.append("timestamped_remaining_gain_missing")
    elif not (0 <= gain_low <= gain_median <= gain_high):
        reasons.append("remaining_gain_quantiles_invalid")

    verdict = str(heating_verdict or "")
    if verdict == "COOLING_STARTED" and not reasons:
        status = "CURRENT_BUCKET_HOLD_PROVEN"
        probability_band = {"low": 0.0, "central": 0.1, "high": 0.5}
    elif verdict != "HEATING_CONTINUES":
        reasons.append("heating_continues_not_proven")
        status = "UNCERTAIN_NO_TRADE"
        probability_band = {"low": None, "central": None, "high": None}
    elif reasons or distance is None:
        status = "UNCERTAIN_NO_TRADE"
        probability_band = {"low": None, "central": None, "high": None}
    else:
        assert gain_low is not None and gain_median is not None and gain_high is not None
        if distance <= gain_low:
            status = "NEXT_BOUNDARY_CROSS_PROVEN"
            probability_band = {"low": 0.8, "central": 0.9, "high": 1.0}
        elif distance <= gain_median:
            status = "REHEAT_WATCH"
            probability_band = {"low": 0.5, "central": 0.65, "high": 0.8}
        elif distance <= gain_high:
            status = "REHEAT_WATCH"
            probability_band = {"low": 0.1, "central": 0.3, "high": 0.5}
        else:
            status = "CURRENT_BUCKET_HOLD_PROVEN"
            probability_band = {"low": 0.0, "central": 0.05, "high": 0.1}

    return {
        "schema_version": "exact_bucket_boundary_crossing_assessment_v1",
        "status": status,
        "reasons": sorted(set(reasons)),
        "observed_max_c": maximum,
        "current_bucket_interval_c": {"low": current_low, "high": current_high},
        "next_bucket_interval_c": {"low": next_low, "high": next_high},
        "exact_boundary_distance_c": round(distance, 3) if distance is not None else None,
        "remaining_gain": dict(gain),
        "crossing_probability_band": probability_band,
        "heating_verdict": verdict or None,
        "same_observation_epoch": bool(same_observation_epoch),
        "price_used_for_selection": False,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
    }


def double_boundary_crossing_assessment(
    *,
    observed_max_c: Any,
    current_bucket_interval_c: Mapping[str, Any],
    next_bucket_interval_c: Mapping[str, Any],
    plus_two_bucket_interval_c: Mapping[str, Any],
    remaining_gain: Mapping[str, Any] | None,
    heating_verdict: Any,
    causal_clock: Mapping[str, Any] | None,
    same_observation_epoch: bool,
) -> dict[str, Any]:
    """Prove a price-independent crossing into exactly the +2 bucket.

    This is deliberately stricter than merely seeing a cheap upper tail.  The
    conservative remaining-heat bound must clear both contiguous boundaries
    in the same causal station epoch while heating is still proven.
    """

    maximum = number(observed_max_c)
    current_low = number(current_bucket_interval_c.get("low"))
    current_high = number(current_bucket_interval_c.get("high"))
    next_low = number(next_bucket_interval_c.get("low"))
    next_high = number(next_bucket_interval_c.get("high"))
    plus_two_low = number(plus_two_bucket_interval_c.get("low"))
    plus_two_high = number(plus_two_bucket_interval_c.get("high"))
    gain = remaining_gain or {}
    gain_low = number(gain.get("low_c"))
    gain_median = number(gain.get("median_c"))
    gain_high = number(gain.get("high_c"))
    reasons: list[str] = []
    distance: float | None = None

    values = {maximum, current_low, current_high, next_low, next_high, plus_two_low, plus_two_high}
    if None in values:
        reasons.append("bucket_or_station_identity_missing")
    else:
        assert maximum is not None and current_low is not None and current_high is not None
        assert next_low is not None and next_high is not None
        assert plus_two_low is not None and plus_two_high is not None
        if not (current_low <= maximum < current_high):
            reasons.append("current_bucket_does_not_contain_station_max")
        if current_low >= current_high or next_low >= next_high or plus_two_low >= plus_two_high:
            reasons.append("bucket_interval_invalid")
        if abs(current_high - next_low) > 1e-6 or abs(next_high - plus_two_low) > 1e-6:
            reasons.append("double_boundary_ladder_not_contiguous")
        distance = plus_two_low - maximum
        if distance <= 0:
            reasons.append("plus_two_boundary_already_reached")

    if (causal_clock or {}).get("status") != "PROVEN":
        reasons.append("causal_clock_not_proven")
    if not same_observation_epoch:
        reasons.append("remaining_gain_epoch_mismatch")
    if gain.get("status") != "PROVEN" or None in {gain_low, gain_median, gain_high}:
        reasons.append("timestamped_remaining_gain_missing")
    elif not (0 <= gain_low <= gain_median <= gain_high):
        reasons.append("remaining_gain_quantiles_invalid")
    if str(heating_verdict or "") != "HEATING_CONTINUES":
        reasons.append("heating_continues_not_proven")

    if reasons or distance is None:
        status = "UNCERTAIN_NO_TRADE"
        band = {"low": None, "central": None, "high": None}
    else:
        assert gain_low is not None and gain_median is not None and gain_high is not None
        if distance <= gain_low:
            status = "DOUBLE_BOUNDARY_CROSS_PROVEN"
            band = {"low": 0.8, "central": 0.9, "high": 1.0}
        elif distance <= gain_high:
            status = "DOUBLE_BOUNDARY_WATCH"
            band = {"low": 0.1, "central": 0.4 if distance <= gain_median else 0.2, "high": 0.8}
        else:
            status = "DOUBLE_BOUNDARY_NOT_PROVEN"
            band = {"low": 0.0, "central": 0.05, "high": 0.1}

    return {
        "schema_version": "double_bucket_boundary_crossing_assessment_v1",
        "status": status,
        "reasons": sorted(set(reasons)),
        "observed_max_c": maximum,
        "current_bucket_interval_c": {"low": current_low, "high": current_high},
        "next_bucket_interval_c": {"low": next_low, "high": next_high},
        "plus_two_bucket_interval_c": {"low": plus_two_low, "high": plus_two_high},
        "double_boundary_distance_c": round(distance, 3) if distance is not None else None,
        "remaining_gain": dict(gain),
        "crossing_probability_band": band,
        "heating_verdict": str(heating_verdict or "") or None,
        "same_observation_epoch": bool(same_observation_epoch),
        "price_used_for_selection": False,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
    }
