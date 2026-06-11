#!/usr/bin/env python3
"""Timing/window/price-cap helpers for thermal-core live corridor.

These helpers only classify row-local timing and corridor price context. They
do not write files, place orders, or change live/risk flags.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from scripts.thermal_core_live_corridor_io import read_json
from scripts.thermal_core_live_corridor_primitives import lower, parse_local_hour, safe_float


MIN_PRICE = 0.01
BASE_MAX_NO_LIVE_PRICE = 0.22
A_PLUS_MAX_NO_LIVE_PRICE = 0.30
MAX_NO_LIVE_PRICE = BASE_MAX_NO_LIVE_PRICE
MAX_CONFIRMED_LAG_REPRICING_YES_PRICE = 0.35
MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE = 0.35
MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE = 0.35
MAX_CONFIRMED_LAG_SHADOW_YES_PRICE = 0.40
MAX_YES_LADDER_HOT_SHADOW_YES_PRICE = 0.55
MAX_FAST_WARM_TOUCH_PRICE = 0.12
MIN_POST_PEAK_NO_SCORE = 45.0
MIN_POST_PEAK_A_PLUS_NO_SCORE = 80.0
MIN_POST_PEAK_NO_LOCAL_HOUR = 12.0
MIN_US_F_POST_PEAK_NO_LOCAL_HOUR = 13.0
MIN_POST_PEAK_STALL_H = 0.5
MIN_CONFIRMED_LAG_SCORE = 20.0
MIN_CONFIRMED_LAG_UPPER_NEIGHBOR_YES = 0.20
MIN_CONFIRMED_LAG_LOWER_NEIGHBOR_YES = 0.60
MAX_CONFIRMED_LAG_REMAINING_GAIN_C = 0.7
MAX_CONFIRMED_LAG_WARM60_C_H = 1.2
MIN_FAST_WARM_RATE_C_H = 3.0
MAX_LIVE_MODEL_SPREAD_C = 2.5
WARN_MODEL_SPREAD_C = 1.8


def post_peak_no_live_price_cap(
    row: Mapping[str, Any],
    *,
    score: float,
    model_context: Mapping[str, Any],
    blockers_before_price: Sequence[str],
) -> tuple[float, str]:
    """Return the live price cap for post-peak NO.

    The wider cap is intentionally narrow: it only applies after the normal
    source, time, token, post-peak/stall, and model gates are already clean.
    """

    blockers = [str(item) for item in blockers_before_price]
    hard_prefixes = (
        "actual_temp_stale_for_live",
        "active_window_",
        "city_passport_degraded",
        "model_spread_",
        "post_peak_",
        "quote_",
        "review_verdict_",
    )
    hard_exact = {
        "missing_side_price",
        "missing_side_token_id",
        "thermal_source_conflict",
        "quote_unavailable",
        "missing_fresh_side_price",
    }
    if score < MIN_POST_PEAK_A_PLUS_NO_SCORE:
        return BASE_MAX_NO_LIVE_PRICE, "base_score"
    if any(item in hard_exact or item.startswith(hard_prefixes) for item in blockers):
        return BASE_MAX_NO_LIVE_PRICE, "base_gate_not_clean"
    if lower(row.get("thermal_core_city_passport_status")) == "degraded_actual_bucket_required":
        return BASE_MAX_NO_LIVE_PRICE, "base_city_degraded"
    if lower(row.get("thermal_core_freshness_status")) == "stale_for_live":
        return BASE_MAX_NO_LIVE_PRICE, "base_stale_actual"
    spread = safe_float(model_context.get("model_spread_c"), safe_float(row.get("model_spread_c")))
    if spread is None or spread >= MAX_LIVE_MODEL_SPREAD_C:
        return BASE_MAX_NO_LIVE_PRICE, "base_model_spread"
    return A_PLUS_MAX_NO_LIVE_PRICE, "a_plus_clean_post_peak"


def active_window_index(path: Path) -> dict[str, Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        return {}
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        source_icao = str(row.get("source_icao") or "").strip().upper()
        if icao:
            output[icao] = row
        if source_icao:
            output[source_icao] = row
    return output


def active_window_blockers(row: Mapping[str, Any], window: Optional[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    label = str(row.get("thermal_core_label") or "")
    local_hour = parse_local_hour(row.get("thermal_core_last_local"))
    if not window:
        warnings.append("active_window_missing")
        return blockers, warnings
    if local_hour is None:
        blockers.append("active_window_local_time_missing")
        return blockers, warnings

    def bound(name: str) -> Optional[float]:
        return safe_float(window.get(name))

    if label == "post_peak_upper_NO":
        start = bound("post_peak_review_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "post_peak_review"
    elif label == "pre_peak_stall_upper_NO":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_start_hour")
        window_name = "pre_peak_stall_active_to_post"
    elif label == "confirmed_bucket_lag":
        start = bound("peak_plateau_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "confirmed_lag_peak_to_post"
    elif label == "printed_bucket_market_lag":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "printed_bucket_market_lag_active_to_post"
    elif label == "fast_warm_breakout":
        start = bound("active_warm_start_hour")
        end = bound("active_warm_end_hour")
        window_name = "active_warm"
    elif label == "yes_ladder_hot":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "yes_ladder_hot_active_to_post"
    else:
        return blockers, warnings

    if start is None or end is None:
        warnings.append(f"active_window_bounds_missing:{window_name}")
        return blockers, warnings
    if local_hour < start:
        blockers.append(f"active_window_too_early:{label}:{local_hour:.2f}<{start:.2f}")
    elif local_hour > end:
        blockers.append(f"active_window_too_late:{label}:{local_hour:.2f}>{end:.2f}")
    return blockers, warnings


def post_peak_temporal_blockers(row: Mapping[str, Any]) -> list[str]:
    blockers: list[str] = []
    icao = str(row.get("icao") or "").strip().upper()
    unit = str(row.get("market_unit") or row.get("bucket_unit") or "").strip().upper()
    last_hour = parse_local_hour(row.get("thermal_core_last_local"))
    peak_hour = safe_float(row.get("thermal_core_peak_hour"))
    stall_h = safe_float(row.get("thermal_core_post_peak_stall_h"))
    thermal_class = lower(row.get("thermal_core_class"))
    min_hour = MIN_US_F_POST_PEAK_NO_LOCAL_HOUR if unit == "F" or icao.startswith("K") else MIN_POST_PEAK_NO_LOCAL_HOUR
    if last_hour is None:
        blockers.append("post_peak_local_time_missing")
    elif last_hour < min_hour:
        blockers.append(f"post_peak_too_early_local:{last_hour:.2f}<{min_hour:.2f}")
    if "post_peak_stall" not in thermal_class:
        blockers.append("post_peak_stall_not_confirmed")
    if peak_hour is None:
        blockers.append("post_peak_peak_time_missing")
    if stall_h is None or stall_h < MIN_POST_PEAK_STALL_H:
        blockers.append(f"post_peak_stall_too_short:{0.0 if stall_h is None else stall_h:.2f}h<{MIN_POST_PEAK_STALL_H:.2f}h")
    return blockers


def opportunity_timing(price: Optional[float], *, side: str, label: str) -> tuple[str, str]:
    side = str(side or "").upper()
    label = str(label or "")
    if price is None:
        return "quote_missing", "side price is missing"
    if price < MIN_PRICE:
        return "missed_repricing_too_late", "market already repriced below tradable floor"
    if label == "post_peak_upper_NO" and side == "NO" and price > BASE_MAX_NO_LIVE_PRICE:
        return "too_expensive_now", "NO is still above live cap"
    if label == "pre_peak_stall_upper_NO" and side == "NO" and price > MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE:
        return "too_expensive_now", "pre-peak stall NO is above shadow cap"
    if label == "confirmed_bucket_lag" and side == "YES" and price > MAX_CONFIRMED_LAG_SHADOW_YES_PRICE:
        return "too_expensive_now", "confirmed-lag YES is above shadow cap"
    if label == "printed_bucket_market_lag" and side == "YES" and price > MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE:
        return "too_expensive_now", "printed-bucket market-lag YES is above shadow cap"
    if label == "fast_warm_breakout" and side == "YES" and price > MAX_FAST_WARM_TOUCH_PRICE:
        return "too_expensive_now", "fast-warm YES is above touch-exit cap"
    if label == "yes_ladder_hot" and side == "YES" and price > MAX_YES_LADDER_HOT_SHADOW_YES_PRICE:
        return "too_expensive_now", "YES ladder-hot is above shadow cap"
    return "tradable_now", "price is inside this corridor"


def market_repriced_blocker(row: Mapping[str, Any], price: Optional[float], cap: float, label: str) -> Optional[str]:
    candidate_price = safe_float(row.get("candidate_side_price"))
    if candidate_price is None or price is None:
        return None
    if candidate_price <= cap < price:
        return f"market_repriced_before_corridor:{label}:{candidate_price:.3f}->{price:.3f}"
    return None
