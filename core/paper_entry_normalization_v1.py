"""Minimal executable paper-entry sizing normalization.

Every paper fill must satisfy *both* the internal one-dollar gross notional
floor and the venue's order minimum.  Real entry paths must use
``size_paper_entry_from_ask_levels`` so the proof is based on the causal ask
ladder/VWAP rather than a best-ask multiplication.
"""
from __future__ import annotations

import math
from typing import Any

from core.degree_transition_shadow_contract import taker_fee


SCHEMA_VERSION = "paper_entry_normalization_v1"
MIN_NOTIONAL_USD = 1.0
# Kept as a compatibility export for old reports.  It is not an eligibility
# rule and must never substitute for the one-dollar notional floor.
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
    """Price-only compatibility calculation for non-execution callers.

    This helper cannot prove depth.  It only computes the fractional share
    target that would satisfy both constraints at a single price.  Paper-entry
    code must subsequently prove that target against a causal ask ladder.
    ``safe_min_shares`` is accepted for API compatibility and intentionally
    has no sizing authority.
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
    internal_valid = original_notional + 1e-12 >= min_notional_usd
    normalized = not (venue_valid and internal_valid)
    if normalized:
        final_shares = max(
            original_shares,
            venue_minimum,
            min_notional_usd / parsed_price,
        )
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
    assert final_notional + 1e-12 >= min_notional_usd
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
        "min_notional_satisfied": True,
        "safety": dict(SAFETY),
    }


def size_paper_entry_from_ask_levels(
    *,
    ask_levels: Any,
    venue_min_shares: Any,
    fee_rate: float = 0.05,
    maximum_total_cost_usd: float | None = DEFAULT_ADAPTIVE_TOTAL_COST_CAP_USD,
    min_notional_usd: float = MIN_NOTIONAL_USD,
) -> dict[str, Any]:
    """Prove the smallest executable fill satisfying both entry constraints.

    Fractional shares are retained.  The final level may therefore be used
    partially, exactly as required to cross the one-dollar gross-cost floor.
    No later book, best-ask fallback, or synthetic depth is permitted here.
    """

    venue_minimum = _finite_positive(venue_min_shares)
    cap = (
        _finite_positive(maximum_total_cost_usd)
        if maximum_total_cost_usd is not None else None
    )
    if venue_minimum is None or min_notional_usd <= 0.0:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "ENTRY_SIZING_INPUTS_INVALID",
            "safety": dict(SAFETY),
        }

    parsed_levels: list[tuple[float, float]] = []
    for raw in ask_levels if isinstance(ask_levels, list) else []:
        if not isinstance(raw, dict):
            continue
        price = _finite_positive(raw.get("price"))
        size = _finite_positive(raw.get("size"))
        if price is not None and price <= 1.0 and size is not None:
            parsed_levels.append((price, size))
    parsed_levels.sort(key=lambda row: row[0])
    if not parsed_levels:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "CAUSAL_ASK_LADDER_MISSING_OR_INVALID",
            "safety": dict(SAFETY),
        }

    # First prove that the immutable ladder can fund the one-dollar floor and
    # determine the exact fractional share count at that boundary.
    remaining_budget = float(min_notional_usd)
    shares_for_notional = 0.0
    for price, available in parsed_levels:
        spend = min(remaining_budget, price * available)
        shares_for_notional += spend / price
        remaining_budget -= spend
        if remaining_budget <= 1e-9:
            break
    if remaining_budget > 1e-9:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "INSUFFICIENT_DEPTH_FOR_MIN_1USD",
            "available_gross_cost_usd": round(
                sum(price * size for price, size in parsed_levels), 10,
            ),
            "venue_min_shares": venue_minimum,
            "min_notional_usd": min_notional_usd,
            "safety": dict(SAFETY),
        }

    required_shares = max(shares_for_notional, venue_minimum)
    remaining_shares = required_shares
    gross = 0.0
    used: list[dict[str, float]] = []
    for price, available in parsed_levels:
        take = min(remaining_shares, available)
        if take <= 0.0:
            continue
        gross += take * price
        remaining_shares -= take
        used.append({"price": price, "shares": take, "cost_usd": take * price})
        if remaining_shares <= 1e-9:
            break
    if remaining_shares > 1e-9:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "INSUFFICIENT_DEPTH_FOR_ORDER_MIN_SIZE",
            "required_shares": required_shares,
            "available_shares": sum(size for _, size in parsed_levels),
            "venue_min_shares": venue_minimum,
            "min_notional_usd": min_notional_usd,
            "safety": dict(SAFETY),
        }

    average = gross / required_shares
    entry_fee = taker_fee(required_shares, average, fee_rate)
    total = gross + entry_fee
    if cap is not None and total > cap + 1e-9:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "REJECTED",
            "reason": "ENTRY_HARD_TOTAL_COST_CAP_EXCEEDED",
            "shares": required_shares,
            "gross_book_cost_usd": round(gross, 10),
            "average_ask": round(average, 10),
            "entry_fee_usd": round(entry_fee, 10),
            "entry_total_cost_usd": round(total, 10),
            "maximum_total_cost_usd": cap,
            "levels_used": used,
            "safety": dict(SAFETY),
        }

    assert required_shares + 1e-9 >= venue_minimum
    assert gross + 1e-9 >= min_notional_usd
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "FILLED",
        "reason": None,
        "shares": required_shares,
        "gross_book_cost_usd": round(gross, 10),
        "average_ask": round(average, 10),
        "entry_fee_usd": round(entry_fee, 10),
        "entry_total_cost_usd": round(total, 10),
        "venue_min_shares": venue_minimum,
        "min_notional_usd": min_notional_usd,
        "levels_used": used,
        "ask_level_count_used": len(used),
        "book_depth_proven": True,
        "minimum_contract": "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
        "safety": dict(SAFETY),
    }
