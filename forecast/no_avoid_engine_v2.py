"""Shadow-only NO/avoid v2 classifier.

This module turns calibrated bucket probabilities and market prices into
research labels. It intentionally does not change live recommendations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from trading.kelly_sizer import safe_probability


@dataclass(frozen=True)
class NoAvoidV2Decision:
    action: str
    side: str
    bucket_c: int | None
    model_probability: float | None
    market_probability: float | None
    edge_pp: float | None
    confidence: str
    reason: str
    flags: tuple[str, ...]


WEAK_TRUST_FLAGS = {
    "source_conflict",
    "market_wu_conflict",
    "raw_wu_conflict",
    "bias_gate_block",
    "weak_calibration",
    "herbie_dangerous",
}

HOT_YES_SUPPORTIVE_STATES = {
    "stalling",
    "near_peak",
    "past_peak",
    "capped",
    "capped_cloudy",
    "afternoon_build",
}

NEXT_BUCKET_SUPPORTIVE_STATES = {
    "day_growing",
    "growing",
    "pre_peak",
    "morning_build",
    "afternoon_build",
    "near_peak",
    "sharp_warmup",
}

NEXT_BUCKET_CAUTION_STATES = {
    "stalling",
    "past_peak",
    "capped",
    "capped_cloudy",
}

LOWER_BUCKET_DEAD_FLAGS = {
    "contract_below_observed_max",
    "lte_breached_by_observed_max",
}

STRONG_MARKET_LEADER_FLAG = "against_strong_market_leader"


def _safe_bucket(value: Any) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _flags(row: Mapping[str, Any]) -> tuple[str, ...]:
    raw = row.get("warning_flags") or row.get("risk_flags") or row.get("flags") or []
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.replace(";", ",").split(",") if part.strip())
    if isinstance(raw, Sequence):
        return tuple(str(part).strip() for part in raw if str(part).strip())
    return tuple()


def _safe_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _model_probability(row: Mapping[str, Any]) -> float | None:
    for key in ("model_probability", "weather_probability", "probability", "bucket_probability"):
        parsed = safe_probability(row.get(key))
        if parsed is not None:
            return parsed
    return None


def _market_probability(row: Mapping[str, Any]) -> float | None:
    for key in ("market_probability", "market_price", "yes_price", "price"):
        parsed = safe_probability(row.get(key))
        if parsed is not None:
            return parsed
    return None


def _state(row: Mapping[str, Any]) -> str:
    return str(row.get("day_state") or row.get("regime") or "").strip().lower()


def _bucket_already_touched(row: Mapping[str, Any], bucket: int | None) -> bool:
    if bucket is None:
        return False
    observed_max = _safe_float(row.get("observed_max_c") or row.get("truth_max_c") or row.get("max_c"))
    if observed_max is None:
        return False
    return int(round(observed_max)) == bucket and observed_max >= bucket - 0.05


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


def _observed_max(row: Mapping[str, Any]) -> float | None:
    return _safe_float(row.get("observed_max_c") or row.get("truth_max_c") or row.get("max_c"))


def _hot_yes_effective_probability(
    row: Mapping[str, Any],
    *,
    bucket: int | None,
    model_probability: float | None,
    flags: tuple[str, ...],
) -> float | None:
    """Return a conservative touched-bucket YES probability.

    This is intentionally narrow: it only handles the exact bucket that the
    observed/live max already touched. Lower buckets are dead, upper buckets
    remain normal model/ladder decisions.
    """

    if bucket is None or set(flags) & LOWER_BUCKET_DEAD_FLAGS:
        return None
    if not _bucket_already_touched(row, bucket):
        return None

    probability = max(model_probability or 0.0, 0.62)
    day_state = _state(row)
    if day_state in HOT_YES_SUPPORTIVE_STATES or "day_state_stalling" in flags:
        probability += 0.10

    forecast_tmax = _safe_float(row.get("forecast_tmax_c") or row.get("scenario_center_c"))
    mean_true_tmax = _safe_float(row.get("mean_true_tmax_c") or row.get("weather_center_c"))
    if forecast_tmax is not None and forecast_tmax <= bucket + 0.6:
        probability += 0.06
    if mean_true_tmax is not None and mean_true_tmax <= bucket + 0.6:
        probability += 0.06

    return round(min(probability, 0.88), 6)


def _next_bucket_breakout_probability(
    row: Mapping[str, Any],
    *,
    bucket: int | None,
    model_probability: float | None,
    flags: tuple[str, ...],
) -> float | None:
    """Conservative probability for the next bucket before it is touched.

    This catches cases where the observed max is just below the half-degree
    boundary for the next bucket and forecasts/regime still support one more
    push. It is intentionally weaker than the already-touched YES ladder.
    """

    if bucket is None or set(flags) & LOWER_BUCKET_DEAD_FLAGS:
        return None
    observed_max = _observed_max(row)
    if observed_max is None:
        return None
    current_bucket = _round_half_up(observed_max)
    if bucket != current_bucket + 1:
        return None

    threshold = bucket - 0.5
    distance_to_boundary = threshold - observed_max
    if distance_to_boundary < 0.0 or distance_to_boundary > 0.6:
        return None

    day_state = _state(row)
    if day_state in NEXT_BUCKET_CAUTION_STATES and distance_to_boundary > 0.15:
        return None

    forecast_tmax = _safe_float(row.get("forecast_tmax_c") or row.get("scenario_center_c"))
    mean_true_tmax = _safe_float(row.get("mean_true_tmax_c") or row.get("weather_center_c"))
    best_supported_tmax = max(
        [value for value in (forecast_tmax, mean_true_tmax) if value is not None],
        default=None,
    )
    if best_supported_tmax is not None and best_supported_tmax < threshold:
        return None

    probability = max(model_probability or 0.0, 0.36)
    if distance_to_boundary <= 0.15:
        probability += 0.20
    elif distance_to_boundary <= 0.35:
        probability += 0.12
    else:
        probability += 0.06

    if day_state in NEXT_BUCKET_SUPPORTIVE_STATES:
        probability += 0.12
    if best_supported_tmax is not None and best_supported_tmax >= bucket:
        probability += 0.08
    elif best_supported_tmax is not None and best_supported_tmax >= threshold:
        probability += 0.04
    if set(flags) & WEAK_TRUST_FLAGS:
        probability -= 0.10

    return round(min(max(probability, 0.0), 0.74), 6)


def _strong_market_leader_override_allowed(
    row: Mapping[str, Any],
    *,
    bucket: int | None,
    market_probability: float | None,
    effective_probability: float | None,
    flags: tuple[str, ...],
    breakout_kind: str,
) -> bool:
    if STRONG_MARKET_LEADER_FLAG not in set(flags):
        return True
    if bucket is None or market_probability is None or effective_probability is None:
        return False

    observed_max = _observed_max(row)
    forecast_tmax = _safe_float(row.get("forecast_tmax_c") or row.get("scenario_center_c"))
    mean_true_tmax = _safe_float(row.get("mean_true_tmax_c") or row.get("weather_center_c"))
    day_state = _state(row)

    if breakout_kind == "hot":
        if not _bucket_already_touched(row, bucket):
            return False
        if day_state not in HOT_YES_SUPPORTIVE_STATES and "day_state_stalling" not in set(flags):
            return False
        if effective_probability < 0.74 or market_probability > 0.35:
            return False
        if forecast_tmax is not None and forecast_tmax > bucket + 0.4:
            return False
        if mean_true_tmax is not None and mean_true_tmax > bucket + 0.4:
            return False
        return True

    if breakout_kind == "next":
        if observed_max is None:
            return False
        threshold = bucket - 0.5
        distance_to_boundary = threshold - observed_max
        if distance_to_boundary < 0.0 or distance_to_boundary > 0.12:
            return False
        if day_state not in NEXT_BUCKET_SUPPORTIVE_STATES:
            return False
        if effective_probability < 0.60 or market_probability > 0.20:
            return False
        if forecast_tmax is not None and forecast_tmax < bucket:
            return False
        if mean_true_tmax is not None and mean_true_tmax < threshold:
            return False
        return True

    return False


def classify_no_avoid_v2(
    row: Mapping[str, Any],
    *,
    min_edge_pp: float = 8.0,
    no_candidate_min_price: float = 0.03,
    no_candidate_max_price: float = 0.85,
    hot_yes_min_market_probability: float = 0.005,
    hot_yes_max_market_probability: float = 0.65,
) -> NoAvoidV2Decision:
    model_probability = _model_probability(row)
    market_probability = _market_probability(row)
    bucket = _safe_bucket(row.get("bucket_c") or row.get("bucket") or row.get("temperature_c"))
    flags = _flags(row)
    if model_probability is None or market_probability is None:
        return NoAvoidV2Decision(
            "watch_only",
            "NONE",
            bucket,
            model_probability,
            market_probability,
            None,
            "low",
            "missing_probability_or_market_price",
            flags,
        )

    yes_edge_pp = (model_probability - market_probability) * 100.0
    no_edge_pp = (market_probability - model_probability) * 100.0
    no_price = 1.0 - market_probability
    weak_trust = bool(set(flags) & WEAK_TRUST_FLAGS)
    finality = str(row.get("truth_finality") or row.get("finality") or "").lower()
    provisional = "provisional" in finality or "future" in finality
    lower_bucket_already_dead = bool(set(flags) & LOWER_BUCKET_DEAD_FLAGS)
    hot_yes_probability = _hot_yes_effective_probability(
        row,
        bucket=bucket,
        model_probability=model_probability,
        flags=flags,
    )
    if hot_yes_probability is not None:
        hot_edge_pp = (hot_yes_probability - market_probability) * 100.0
        if (
            hot_edge_pp >= min_edge_pp
            and hot_yes_min_market_probability <= market_probability <= hot_yes_max_market_probability
            and _strong_market_leader_override_allowed(
                row,
                bucket=bucket,
                market_probability=market_probability,
                effective_probability=hot_yes_probability,
                flags=flags,
                breakout_kind="hot",
            )
        ):
            return NoAvoidV2Decision(
                "YES_ladder_hot",
                "YES",
                bucket,
                round(hot_yes_probability, 6),
                round(market_probability, 6),
                round(hot_edge_pp, 3),
                "high" if _state(row) in HOT_YES_SUPPORTIVE_STATES else "medium",
                "observed_hot_bucket_touched_before_market_caught_up",
                flags,
            )
        if market_probability < hot_yes_min_market_probability:
            return NoAvoidV2Decision(
                "watch_only",
                "NONE",
                bucket,
                round(hot_yes_probability, 6),
                round(market_probability, 6),
                round(hot_edge_pp, 3),
                "low",
                "bucket_already_touched_but_yes_price_not_tradable",
                flags,
            )
        if no_edge_pp >= min_edge_pp:
            return NoAvoidV2Decision(
                "watch_only",
                "NONE",
                bucket,
                round(hot_yes_probability, 6),
                round(market_probability, 6),
                round(max(hot_edge_pp, no_edge_pp), 3),
                "medium",
                "bucket_already_touched_blocks_tail_no",
                flags,
            )

    next_bucket_probability = _next_bucket_breakout_probability(
        row,
        bucket=bucket,
        model_probability=model_probability,
        flags=flags,
    )
    if next_bucket_probability is not None:
        next_edge_pp = (next_bucket_probability - market_probability) * 100.0
        if (
            next_edge_pp >= min_edge_pp
            and hot_yes_min_market_probability <= market_probability <= hot_yes_max_market_probability
            and _strong_market_leader_override_allowed(
                row,
                bucket=bucket,
                market_probability=market_probability,
                effective_probability=next_bucket_probability,
                flags=flags,
                breakout_kind="next",
            )
        ):
            return NoAvoidV2Decision(
                "YES_next_bucket_breakout",
                "YES",
                bucket,
                round(next_bucket_probability, 6),
                round(market_probability, 6),
                round(next_edge_pp, 3),
                "medium" if not set(flags) & WEAK_TRUST_FLAGS else "low",
                "next_bucket_boundary_pressure_before_market_caught_up",
                flags,
            )

    if lower_bucket_already_dead and yes_edge_pp >= min_edge_pp:
        return NoAvoidV2Decision(
            "watch_only",
            "NONE",
            bucket,
            round(model_probability, 6),
            round(market_probability, 6),
            round(yes_edge_pp, 3),
            "low",
            "bucket_breached_by_observed_max_blocks_yes",
            flags,
        )

    if no_edge_pp >= min_edge_pp:
        if weak_trust or provisional:
            return NoAvoidV2Decision(
                "avoid_yes_v2",
                "NO",
                bucket,
                round(model_probability, 6),
                round(market_probability, 6),
                round(no_edge_pp, 3),
                "medium",
                "yes_overpriced_but_trust_filter_blocks_no_trade",
                flags,
            )
        if no_candidate_min_price <= no_price <= no_candidate_max_price:
            return NoAvoidV2Decision(
                "NO_candidate_tail",
                "NO",
                bucket,
                round(model_probability, 6),
                round(market_probability, 6),
                round(no_edge_pp, 3),
                "high" if no_edge_pp >= min_edge_pp * 1.75 else "medium",
                "tail_or_bucket_overpriced_vs_weather_probability",
                flags,
            )
        return NoAvoidV2Decision(
            "avoid_yes_v2",
            "NO",
            bucket,
            round(model_probability, 6),
            round(market_probability, 6),
            round(no_edge_pp, 3),
            "medium",
            "yes_overpriced_but_no_payout_not_practical",
            flags,
        )

    if yes_edge_pp >= min_edge_pp:
        if STRONG_MARKET_LEADER_FLAG in set(flags):
            return NoAvoidV2Decision(
                "watch_only",
                "NONE",
                bucket,
                round(model_probability, 6),
                round(market_probability, 6),
                round(yes_edge_pp, 3),
                "low",
                "strong_market_leader_requires_more_weather_override",
                flags,
            )
        return NoAvoidV2Decision(
            "YES_value_watch",
            "YES",
            bucket,
            round(model_probability, 6),
            round(market_probability, 6),
            round(yes_edge_pp, 3),
            "medium" if not weak_trust else "low",
            "model_probability_above_market_shadow_only",
            flags,
        )

    return NoAvoidV2Decision(
        "watch_only",
        "NONE",
        bucket,
        round(model_probability, 6),
        round(market_probability, 6),
        round(max(yes_edge_pp, no_edge_pp), 3),
        "low",
        "no_clear_shadow_edge",
        flags,
    )
