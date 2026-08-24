"""Minimal executable paper-entry sizing normalization.

The venue minimum remains an external, per-book constraint.  The internal
``$1 OR 6 shares`` rule is an additional paper safety contract; it never
overrides a larger venue minimum and never selects a market or side.
"""
from __future__ import annotations

import math
from typing import Any

from core.degree_transition_shadow_contract import taker_fee


SCHEMA_VERSION = "paper_entry_normalization_v1"
MIN_NOTIONAL_USD = 1.0
SAFE_MIN_SHARES = 6
DEFAULT_VENUE_MIN_SHARES = 5.0
DEFAULT_ADAPTIVE_TOTAL_COST_CAP_USD = 5.0
SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "bucket_selection_changed": False,
    "shadow_model_influence": False,
}


def _finite_positive(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) and parsed > 0.0 else None


def _ceil_ratio(numerator: float, denominator: float) -> int:
    return int(math.ceil(numerator / denominator - 1e-12))


def normalize_paper_entry(
    *,
    price: Any,
    shares: Any,
    venue_min_shares: Any,
    fee_rate: float = 0.05,
    maximum_total_cost_usd: float | None = DEFAULT_ADAPTIVE_TOTAL_COST_CAP_USD,
    min_notional_usd: float = MIN_NOTIONAL_USD,
    safe_min_shares: int = SAFE_MIN_SHARES,
) -> dict[str, Any]:
    """Return the smallest venue-valid size satisfying the paper contract.

    An already valid request is retained exactly, including fractional shares.
    Only an invalid request is rounded upward to an integer size.  A cap
    failure is explicit and is never reported as a minimum-share failure.
    """

    parsed_price = _finite_positive(price)
    original_shares = _finite_positive(shares)
    venue_minimum = _finite_positive(venue_min_shares)
    cap = (
        _finite_positive(maximum_total_cost_usd)
        if maximum_total_cost_usd is not None else None
    )
    if (
        parsed_price is None
        or parsed_price >= 1.0
        or original_shares is None
        or venue_minimum is None
        or min_notional_usd <= 0.0
        or safe_min_shares <= 0
    ):
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "entry_normalization_inputs_invalid",
            "normalized": False,
            "safety": dict(SAFETY),
        }

    original_notional = original_shares * parsed_price
    venue_valid = original_shares + 1e-12 >= venue_minimum
    internal_valid = bool(
        original_notional + 1e-12 >= min_notional_usd
        or original_shares + 1e-12 >= safe_min_shares
    )
    normalized = not (venue_valid and internal_valid)
    if normalized:
        base = max(int(math.ceil(original_shares - 1e-12)), int(math.ceil(venue_minimum - 1e-12)))
        by_notional = max(base, _ceil_ratio(min_notional_usd, parsed_price))
        by_share_buffer = max(base, int(safe_min_shares))
        final_shares = float(min(by_notional, by_share_buffer))
    else:
        final_shares = original_shares

    final_notional = final_shares * parsed_price
    entry_fee = taker_fee(final_shares, parsed_price, fee_rate)
    final_total_cost = final_notional + entry_fee
    if cap is not None and final_total_cost > cap + 1e-12:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "entry_normalization_hard_total_cost_cap_exceeded",
            "normalized": normalized,
            "price": parsed_price,
            "original_shares": original_shares,
            "original_notional_usd": round(original_notional, 10),
            "final_shares": final_shares,
            "final_notional_usd": round(final_notional, 10),
            "entry_fee_usd": round(entry_fee, 10),
            "final_total_cost_usd": round(final_total_cost, 10),
            "maximum_total_cost_usd": cap,
            "venue_min_shares": venue_minimum,
            "min_notional_usd": min_notional_usd,
            "safe_min_shares": safe_min_shares,
            "safety": dict(SAFETY),
        }

    assert final_shares + 1e-12 >= venue_minimum
    assert (
        final_notional + 1e-12 >= min_notional_usd
        or final_shares + 1e-12 >= safe_min_shares
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "NORMALIZED" if normalized else "UNCHANGED",
        "reason": None,
        "normalized": normalized,
        "price": parsed_price,
        "original_shares": original_shares,
        "original_notional_usd": round(original_notional, 10),
        "final_shares": final_shares,
        "final_notional_usd": round(final_notional, 10),
        "entry_fee_usd": round(entry_fee, 10),
        "final_total_cost_usd": round(final_total_cost, 10),
        "maximum_total_cost_usd": cap,
        "venue_min_shares": venue_minimum,
        "min_notional_usd": min_notional_usd,
        "safe_min_shares": safe_min_shares,
        "venue_minimum_satisfied": True,
        "internal_or_contract_satisfied": True,
        "safety": dict(SAFETY),
    }
