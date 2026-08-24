"""Visible, versioned paper portfolio for research-only Airport strategies.

The strict Airport Transition portfolio remains the only canonical monetary
shadow lane.  This module consumes its retained observations and creates a
separate USD paper ledger only when the market/source evidence is complete but
the strategy-specific calibration or exit policy is still missing.

It has no delivery, order, live, or risk authority.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Mapping

from core.airport_degree_transition_shadow_v1 import sell_to_bids
from core.degree_transition_shadow_contract import taker_fee
from core.paper_entry_normalization_v1 import (
    DEFAULT_ADAPTIVE_TOTAL_COST_CAP_USD,
    DEFAULT_VENUE_MIN_SHARES,
    normalize_paper_entry,
)


SCHEMA_VERSION = "operator_paper_portfolio_v1"
STATE_SCHEMA_VERSION = "operator_paper_portfolio_state_v2"
LEGACY_STATE_SCHEMA_VERSION = "operator_paper_portfolio_state_v1"
EXPERIMENTAL_CONTRACT_VERSION = "operator_experimental_paper_contract_v3"
REVERSIBLE_TAKER = "REVERSIBLE_TAKER"
HOLD_TO_SETTLEMENT = "HOLD_TO_SETTLEMENT"
MAKER_LIMIT_SHADOW = "MAKER_LIMIT_SHADOW"
DEFAULT_INITIAL_CASH_USD = 100.0
DEFAULT_FEE_RATE = 0.05
DEFAULT_ORDER_MIN_SIZE = DEFAULT_VENUE_MIN_SHARES
MAX_QUOTE_AGE_SECONDS = 300.0
EXPERIMENTAL_PRE_HIT_NEXT_YES = "EXPERIMENTAL_PRE_HIT_NEXT_YES"
PRE_HIT_NEXT_BUCKET_NO = "PRE_HIT_NEXT_BUCKET_NO"
REHEAT_REVERSAL_YES = "REHEAT_REVERSAL_YES"
EARLY_FORECAST_VALUE = "EARLY_FORECAST_VALUE"
EARLY_FORECAST_VALUE_ECONOMIC_DISABLED = frozenset({
    EARLY_FORECAST_VALUE,
    EXPERIMENTAL_PRE_HIT_NEXT_YES,
    PRE_HIT_NEXT_BUCKET_NO,
})
EARLY_FORECAST_VALUE_DISABLED_REASON = (
    "early_forecast_value_economic_entry_disabled"
)
REHEAT_REVERSAL_ECONOMIC_DISABLED = frozenset({REHEAT_REVERSAL_YES})
REHEAT_REVERSAL_DISABLED_REASON = (
    "reheat_reversal_economic_entry_disabled_pending_forward_proof"
)
ECONOMICALLY_DISABLED_EARLY_STRATEGIES = frozenset({
    *EARLY_FORECAST_VALUE_ECONOMIC_DISABLED,
    *REHEAT_REVERSAL_ECONOMIC_DISABLED,
})
ECONOMIC_DISABLED_REASON_BY_STRATEGY = {
    **{
        strategy: EARLY_FORECAST_VALUE_DISABLED_REASON
        for strategy in EARLY_FORECAST_VALUE_ECONOMIC_DISABLED
    },
    REHEAT_REVERSAL_YES: REHEAT_REVERSAL_DISABLED_REASON,
}

# These reasons mean the physical/source/execution evidence exists, while the
# strategy itself still needs forward proof.  Anything else stays rejected.
ALLOWED_RESEARCH_GAPS = frozenset({
    "exact_bucket_can_still_overshoot",
    "forecast_only_requires_causal_forward_calibration",
    # The strict lane remains reversible.  The separate experimental
    # HOLD_TO_SETTLEMENT mode may retain a fresh ask-only entry while making
    # the absent exit explicit and never claiming an executable quick exit.
    "real_exit_not_executable",
    "reheat_outside_transition_window",
    "rotation_outside_transition_window",
    "too_early_for_transition_money",
    "transition_exit_policy_not_causally_proven",
    "pre_hit_next_yes_trajectory_requires_forward_calibration",
    "pre_hit_next_bucket_no_requires_forward_calibration",
})

SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _hash(value: Any) -> str:
    material = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _fresh_quote(
    quote: Mapping[str, Any],
    *,
    generation: str,
    decision_at: datetime | None,
) -> tuple[bool, float | None, list[str]]:
    reasons: list[str] = []
    quote_generation = str(quote.get("capture_generation_id") or "")
    if not generation or quote_generation != generation:
        reasons.append("quote_generation_mismatch")
    captured_at = _time(quote.get("captured_at_utc"))
    age: float | None = None
    if captured_at is None or decision_at is None:
        reasons.append("quote_time_missing")
    else:
        age = (decision_at - captured_at).total_seconds()
        if age < -1.0:
            reasons.append("quote_after_decision")
        elif age > MAX_QUOTE_AGE_SECONDS:
            reasons.append("quote_stale_at_decision")
    return not reasons, age, reasons


def _maker_limit_shadow_intent(
    *,
    probability: float | None,
    min_tick: float | None,
    best_ask: float | None,
    order_min_size: float | None,
    stake_usd: float = 1.0,
    fee_rate: float = DEFAULT_FEE_RATE,
) -> dict[str, Any]:
    """Return a non-fill-assuming maker research intent.

    The limit is derived from the same probability, fee curve and market tick;
    it is never treated as an order or paper position.  A later, causal book
    must independently prove that the resting price was actually executable.
    """

    if (
        probability is None
        or not 0.0 < probability < 1.0
        or min_tick is None
        or not 0.0 < min_tick < 1.0
    ):
        return {
            "status": "NO_EVIDENCE",
            "reason": "probability_or_market_tick_missing",
            "fill_status": "NO_EVIDENCE",
            "decision_influence": False,
        }
    upper = probability - min_tick
    if best_ask is not None and 0.0 < best_ask < 1.0:
        upper = min(upper, best_ask - min_tick)
    ticks = int(math.floor((upper + 1e-12) / min_tick))
    for tick_index in range(ticks, 0, -1):
        price = round(tick_index * min_tick, 10)
        if not 0.0 < price < 1.0:
            continue
        shares = stake_usd / price
        if order_min_size is not None and shares + 1e-12 < order_min_size:
            continue
        entry_fee = taker_fee(shares, price, fee_rate)
        expected_pnl = probability * shares - stake_usd - entry_fee
        maximum_pnl = shares - stake_usd - entry_fee
        mandatory_buffer = entry_fee + min_tick * shares
        if expected_pnl > mandatory_buffer and maximum_pnl > mandatory_buffer:
            return {
                "status": "WATCHING",
                "execution_mode": MAKER_LIMIT_SHADOW,
                "limit_price": price,
                "stake_usd": stake_usd,
                "shares_if_filled": round(shares, 10),
                "entry_fee_if_filled_usd": round(entry_fee, 8),
                "expected_pnl_if_filled_usd": round(expected_pnl, 8),
                "maximum_pnl_if_filled_usd": round(maximum_pnl, 8),
                "mandatory_cost_buffer_usd": round(mandatory_buffer, 8),
                "fill_status": "NO_EVIDENCE",
                "paper_position_created": False,
                "order_sent": False,
                "decision_influence": False,
            }
    return {
        "status": "NO_EVIDENCE",
        "reason": "no_tick_price_has_positive_edge_after_cost_buffer",
        "fill_status": "NO_EVIDENCE",
        "paper_position_created": False,
        "order_sent": False,
        "decision_influence": False,
    }


def experimental_candidate_gate(
    event: Mapping[str, Any],
    strategy: str,
    observation: Mapping[str, Any],
) -> dict[str, Any]:
    """Classify one retained candidate without changing strict decisions."""

    candidate = (
        observation.get("candidate")
        if isinstance(observation.get("candidate"), Mapping) else {}
    )
    contract = (
        candidate.get("monetary_shadow_contract")
        if isinstance(candidate.get("monetary_shadow_contract"), Mapping)
        else {}
    )
    economics = (
        candidate.get("economics")
        if isinstance(candidate.get("economics"), Mapping) else {}
    )
    quote = (
        candidate.get("quote")
        if isinstance(candidate.get("quote"), Mapping) else {}
    )
    fill = (
        economics.get("fill")
        if isinstance(economics.get("fill"), Mapping) else {}
    )
    immediate_exit = (
        economics.get("immediate_exit")
        if isinstance(economics.get("immediate_exit"), Mapping) else {}
    )
    source_integrity = (
        event.get("source_integrity")
        if isinstance(event.get("source_integrity"), Mapping) else {}
    )
    timing = (
        event.get("timing_evidence")
        if isinstance(event.get("timing_evidence"), Mapping) else {}
    )
    surface = (
        event.get("joint_probability_surface")
        if isinstance(event.get("joint_probability_surface"), Mapping) else {}
    )
    reasons: list[str] = []

    if observation.get("status") != "OBSERVED":
        reasons.append("strategy_signal_not_observed")
    if not candidate:
        reasons.append("candidate_missing")
    if event.get("source_status") != "complete":
        reasons.append("event_source_incomplete")
    if source_integrity.get("monetary_status") != "PROVEN":
        reasons.append("source_integrity_not_proven")
    if source_integrity.get("all_observations_retained") is not True:
        reasons.append("source_observations_not_retained")
    if timing.get("status") != "causal_available":
        reasons.append("timing_not_causal")
    if surface.get("status") != "available":
        reasons.append("probability_surface_unavailable")
    if event.get("all_observations_retained") is not True:
        reasons.append("event_observations_not_retained")
    row_consistency = event.get("intraday_source_row_consistency")
    if (
        isinstance(row_consistency, Mapping)
        and row_consistency
        and row_consistency.get("status") != "PROVEN"
    ):
        reasons.append("intraday_source_row_consistency_not_proven")

    contract_reasons = {
        str(reason) for reason in (contract.get("reasons") or []) if reason
    }
    if contract.get("status") != "OBSERVATION_ONLY":
        reasons.append("not_research_only_contract")
    if not contract_reasons:
        reasons.append("research_gap_missing")
    disallowed = sorted(contract_reasons - ALLOWED_RESEARCH_GAPS)
    reasons.extend(f"disallowed_contract_reason:{reason}" for reason in disallowed)

    # The experimental portfolio may study incomplete calibration, but it
    # must not reopen the old unsafe shortcut of buying NO for the current or
    # already physically reached bucket.  The old research ledgers exposed
    # this failure in Seoul/Busan; the visible repaired portfolio now fails
    # closed even if an upstream mutable flag is malformed.
    candidate_side = str(candidate.get("side") or "").upper()
    candidate_role = str(candidate.get("role") or "")
    candidate_bucket = str(candidate.get("bucket_label") or "")
    current_bucket = str(event.get("current_bucket_label") or "")
    physical_bucket = (
        contract.get("same_station_physical_bucket")
        if isinstance(contract.get("same_station_physical_bucket"), Mapping)
        else {}
    )
    settlement_confirmation = (
        contract.get("settlement_source_candidate_confirmation")
        if isinstance(
            contract.get("settlement_source_candidate_confirmation"), Mapping
        ) else {}
    )
    if candidate_side == "NO" and (
        candidate_role == "current_no"
        or bool(current_bucket and candidate_bucket == current_bucket)
    ):
        reasons.append("current_no_timing_conditioning_not_calibrated")
    if candidate_side == "NO" and (
        physical_bucket.get("candidate_bucket_physically_reached") is True
        or settlement_confirmation.get("candidate_bucket_confirmed") is True
    ):
        reasons.append("experimental_no_candidate_already_reached")

    # Transition Trading V2 freezes every unvalidated early economic shortcut.
    # Keep the complete candidate, causal weather and executable book visible,
    # but never let the literal legacy forecast, its derived early lanes, or
    # reheating-reversal lanes create a new paper position before their own
    # forward activation boundary.
    # Existing positions are intentionally handled later by the normal
    # settlement/mark path and are not rewritten or removed here.
    disabled_reason = ECONOMIC_DISABLED_REASON_BY_STRATEGY.get(strategy)
    if disabled_reason:
        reasons.append(disabled_reason)

    pre_execution_contract_clear = not reasons

    generation = str(event.get("capture_generation_id") or "")
    decision_at = _time(event.get("decision_at_utc"))
    quote_fresh, quote_age, quote_reasons = _fresh_quote(
        quote, generation=generation, decision_at=decision_at,
    )
    if not quote_fresh:
        reasons.extend(quote_reasons)
    if quote.get("fetch_status") != "ok":
        reasons.append("book_fetch_not_ok")
    if quote.get("status") not in {"two_sided", "ask_only"}:
        reasons.append("entry_ask_book_not_proven")
    if economics.get("entry_status") != "executable":
        reasons.append("entry_not_executable")
    if fill.get("fully_filled") is not True:
        reasons.append("entry_depth_not_fully_executable")

    expected_pnl = _number(economics.get("expected_settlement_pnl_usd"))
    principal = _number(economics.get("allocated_stake_usd"))
    shares = _number(economics.get("shares"))
    entry_fee = _number(economics.get("entry_fee_usd"))
    exit_fee = _number(economics.get("exit_fee_usd"))
    spread = _number(economics.get("spread"))
    immediate_pnl = _number(economics.get("immediate_exit_pnl_usd"))
    average_ask = _number(fill.get("average_ask"))
    fill_cost = _number(fill.get("cost_usd"))
    best_bid = _number(immediate_exit.get("average_bid"))
    min_tick = _number(quote.get("min_tick"))
    quoted_order_min_size = _number(quote.get("order_min_size"))
    order_min_size = (
        quoted_order_min_size
        if quoted_order_min_size is not None and quoted_order_min_size > 0.0
        else DEFAULT_ORDER_MIN_SIZE
    )
    hard_total_cost_cap = _number(economics.get("maximum_total_cost_usd"))
    hard_total_cost_cap = (
        hard_total_cost_cap
        if hard_total_cost_cap is not None and hard_total_cost_cap > 0.0
        else DEFAULT_ADAPTIVE_TOTAL_COST_CAP_USD
    )
    normalization: dict[str, Any] = {
        "status": "NOT_APPLICABLE",
        "normalized": False,
        "reason": "entry_economics_incomplete",
    }
    normalized_exit_fully_filled = immediate_exit.get("fully_filled") is True
    if shares is not None and shares > 0.0 and average_ask is not None:
        normalization = normalize_paper_entry(
            price=average_ask,
            shares=shares,
            venue_min_shares=order_min_size,
            fee_rate=DEFAULT_FEE_RATE,
            maximum_total_cost_usd=hard_total_cost_cap,
        )
        if normalization.get("status") == "REJECTED":
            reasons.append(str(normalization.get("reason")))
        elif normalization.get("normalized") is True:
            normalized_shares = _number(normalization.get("final_shares"))
            normalized_notional = _number(normalization.get("final_notional_usd"))
            normalized_fee = _number(normalization.get("entry_fee_usd"))
            ask_depth = _number(quote.get("ask_depth_usd"))
            if ask_depth is None:
                reasons.append("entry_normalization_ask_depth_missing")
            elif (
                normalized_notional is None
                or ask_depth + 1e-12 < normalized_notional
            ):
                reasons.append("entry_normalization_ask_depth_insufficient")
            elif (
                normalized_shares is None
                or normalized_notional is None
                or normalized_fee is None
            ):
                reasons.append("entry_normalization_receipt_incomplete")
            else:
                shares = normalized_shares
                principal = normalized_notional
                fill_cost = normalized_notional
                entry_fee = normalized_fee
                probability = _number(candidate.get("weather_probability"))
                expected_pnl = (
                    probability * shares - principal - entry_fee
                    if probability is not None else None
                )
                bid_depth = _number(quote.get("bid_depth_usd"))
                normalized_exit_fully_filled = bool(
                    best_bid is not None
                    and bid_depth is not None
                    and bid_depth + 1e-12 >= shares * best_bid
                )
                if normalized_exit_fully_filled and best_bid is not None:
                    exit_fee = taker_fee(shares, best_bid, DEFAULT_FEE_RATE)
                    immediate_pnl = (
                        shares * best_bid - exit_fee - principal - entry_fee
                    )
                else:
                    exit_fee = None
                    immediate_pnl = None
    if expected_pnl is None or expected_pnl <= 0.0:
        reasons.append("hold_expected_pnl_not_positive")
    if principal is None or principal <= 0.0:
        reasons.append("entry_principal_missing")
    if shares is None or shares <= 0.0:
        reasons.append("entry_shares_missing")
    if entry_fee is None or entry_fee < 0.0:
        reasons.append("entry_fee_missing")
    if average_ask is None or not 0.0 < average_ask < 1.0:
        reasons.append("average_ask_missing")
    if min_tick is None or not 0.0 < min_tick < 1.0:
        reasons.append("market_min_tick_missing")
    if str(quote.get("token_id") or "") != str(candidate.get("token_id") or ""):
        reasons.append("candidate_quote_token_mismatch")
    if fill_cost is None or principal is None or abs(fill_cost - principal) > 1e-6:
        reasons.append("entry_fill_cost_mismatch")
    if (
        principal is not None
        and shares is not None
        and average_ask is not None
        and abs(shares * average_ask - principal) > 1e-5
    ):
        reasons.append("entry_share_cost_mismatch")

    spread_cost = (
        spread * shares
        if spread is not None and spread >= 0.0 and shares is not None else None
    )
    round_trip_friction = (
        max(0.0, -immediate_pnl) if immediate_pnl is not None else None
    )
    fee_cost = (
        entry_fee + exit_fee
        if entry_fee is not None and exit_fee is not None else None
    )
    tick_buffer = (
        min_tick * shares
        if min_tick is not None and min_tick > 0.0 and shares is not None else None
    )
    profit_ceiling_after_entry_costs = (
        shares - principal - entry_fee
        if shares is not None and principal is not None and entry_fee is not None
        else None
    )

    # expected_settlement_pnl_usd already includes principal and entry fee.
    # The former v1 formula then added exit fee + spread + immediate round-trip
    # loss, even though the latter already contained those components.  v2
    # uses one conservative unwind estimate (the larger of direct components
    # and the observed round-trip loss net of the already-counted entry fee),
    # then adds one explicit market-resolution buffer.
    direct_incremental_exit_cost = (
        exit_fee + spread_cost
        if exit_fee is not None and spread_cost is not None else None
    )
    implied_incremental_exit_cost = (
        max(0.0, round_trip_friction - entry_fee)
        if round_trip_friction is not None and entry_fee is not None else None
    )
    reversible_switching_cost = (
        max(direct_incremental_exit_cost, implied_incremental_exit_cost)
        if direct_incremental_exit_cost is not None
        and implied_incremental_exit_cost is not None
        else None
    )
    reversible_margin = (
        max(fee_cost, spread_cost, tick_buffer)
        if fee_cost is not None and spread_cost is not None and tick_buffer is not None
        else None
    )
    reversible_required_costs = (
        reversible_switching_cost + reversible_margin
        if reversible_switching_cost is not None and reversible_margin is not None
        else None
    )
    reversible_edge = (
        expected_pnl - reversible_required_costs
        if expected_pnl is not None and reversible_required_costs is not None
        else None
    )
    reversible_evidence = bool(
        quote.get("status") == "two_sided"
        and economics.get("exit_status") == "executable"
        and normalized_exit_fully_filled
        and best_bid is not None
        and 0.0 < best_bid <= 1.0
    )
    reversible_proven = bool(
        reversible_evidence
        and reversible_edge is not None
        and reversible_edge > 0.0
        and profit_ceiling_after_entry_costs is not None
        and reversible_required_costs is not None
        and profit_ceiling_after_entry_costs > reversible_required_costs
    )

    # HOLD_TO_SETTLEMENT intentionally permits a fresh ask-only book: the
    # entry is executable, but no quick exit is claimed.  It still needs the
    # market tick so a near-certain 99.9c card cannot pass when its maximum
    # payout fails to cover entry costs plus one adverse tick buffer.
    # expected_settlement_pnl_usd and profit_ceiling_after_entry_costs already
    # contain the entry fee.  HOLD has no unwind, so its only incremental
    # execution reserve is one adverse market tick.  Subtracting entry_fee a
    # second time made otherwise positive ask-only observations disappear.
    hold_required_costs = tick_buffer
    hold_edge = (
        expected_pnl - hold_required_costs
        if expected_pnl is not None and hold_required_costs is not None else None
    )
    hold_proven = bool(
        quote.get("status") in {"two_sided", "ask_only"}
        and hold_edge is not None
        and hold_edge > 0.0
        and profit_ceiling_after_entry_costs is not None
        and hold_required_costs is not None
        and profit_ceiling_after_entry_costs > hold_required_costs
    )
    eligible_execution_modes = [
        mode
        for mode, proven in (
            (REVERSIBLE_TAKER, reversible_proven),
            (HOLD_TO_SETTLEMENT, hold_proven),
        )
        if proven
    ]
    selected_execution_mode = (
        REVERSIBLE_TAKER if reversible_proven else
        HOLD_TO_SETTLEMENT if hold_proven else None
    )
    if not eligible_execution_modes:
        reasons.append("no_execution_mode_passed")
        if not reversible_evidence:
            reasons.append("reversible_exit_not_executable")
        if reversible_edge is None or reversible_edge <= 0.0:
            reasons.append("reversible_edge_after_costs_not_positive")
        if hold_edge is None or hold_edge <= 0.0:
            reasons.append("hold_edge_after_costs_not_positive")
        if (
            profit_ceiling_after_entry_costs is None
            or hold_required_costs is None
            or profit_ceiling_after_entry_costs <= hold_required_costs
        ):
            reasons.append("maximum_profit_does_not_cover_hold_cost_buffer")
    maker_quote_identity_proven = bool(
        quote_fresh
        and quote.get("fetch_status") == "ok"
        and quote.get("status") in {"two_sided", "ask_only"}
        and str(quote.get("token_id") or "")
        == str(candidate.get("token_id") or "")
    )
    maker_limit_shadow = (
        _maker_limit_shadow_intent(
            probability=_number(candidate.get("weather_probability")),
            min_tick=min_tick,
            best_ask=_number(quote.get("best_ask")),
            order_min_size=order_min_size,
            stake_usd=principal if principal is not None and principal > 0.0 else 1.0,
        )
        if (
            pre_execution_contract_clear
            and maker_quote_identity_proven
            and not eligible_execution_modes
        )
        else {
            "status": "NOT_APPLICABLE",
            "fill_status": "NO_EVIDENCE",
            "paper_position_created": False,
            "order_sent": False,
            "decision_influence": False,
        }
    )

    identity = {
        "station": event.get("icao"),
        "market_date": event.get("local_date"),
        "event_slug": event.get("event_slug"),
        "strategy": strategy,
        "token_id": candidate.get("token_id"),
        "side": candidate.get("side"),
        "bucket_label": candidate.get("bucket_label"),
        "capture_generation_id": generation,
    }
    candidate_id = _hash(identity)
    weather = (
        event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    )
    return {
        "candidate_id": candidate_id,
        **identity,
        "status": "EXPERIMENTAL" if not reasons else "REJECTED",
        "reasons": sorted(set(reasons)),
        "research_gaps": sorted(contract_reasons & ALLOWED_RESEARCH_GAPS),
        "observer_status": observation.get("status"),
        "contract_status": contract.get("status") or "NO_EVIDENCE",
        "decision_at_utc": event.get("decision_at_utc"),
        "captured_at_utc": quote.get("captured_at_utc"),
        "quote_age_seconds": round(quote_age, 6) if quote_age is not None else None,
        "weather_probability": _number(candidate.get("weather_probability")),
        "expected_hold_pnl_after_entry_costs_usd": expected_pnl,
        "execution_mode": selected_execution_mode,
        "eligible_execution_modes": eligible_execution_modes,
        "maker_limit_shadow": maker_limit_shadow,
        "conservative_reversible_edge_usd": (
            round(reversible_edge, 8)
            if reversible_edge is not None else None
        ),
        "required_residual_costs_usd": (
            round(reversible_required_costs, 8)
            if reversible_required_costs is not None else None
        ),
        "hold_edge_after_cost_buffer_usd": (
            round(hold_edge, 8) if hold_edge is not None else None
        ),
        "hold_required_cost_buffer_usd": (
            round(hold_required_costs, 8)
            if hold_required_costs is not None else None
        ),
        "maximum_profit_after_entry_costs_usd": (
            round(profit_ceiling_after_entry_costs, 8)
            if profit_ceiling_after_entry_costs is not None else None
        ),
        "cost_accounting": {
            "version": "single_count_execution_costs_v2",
            "entry_fee_already_in_expected_pnl": True,
            "direct_incremental_exit_cost_usd": direct_incremental_exit_cost,
            "implied_incremental_exit_cost_usd": implied_incremental_exit_cost,
            "switching_cost_usd": reversible_switching_cost,
            "mandatory_margin_usd": reversible_margin,
            "market_tick_buffer_usd": tick_buffer,
            "hold_buffer_excludes_entry_fee_already_counted": True,
        },
        "entry": {
            "principal_usd": principal,
            "entry_fee_usd": entry_fee,
            "shares": shares,
            "normalization": normalization,
            "hard_total_cost_cap_usd": hard_total_cost_cap,
            "average_ask": average_ask,
            "best_bid": best_bid,
            "ask_depth_usd": quote.get("ask_depth_usd"),
            "bid_depth_usd": quote.get("bid_depth_usd"),
            "spread": spread,
            "min_tick": min_tick,
            "order_min_size": order_min_size,
            "order_min_size_source": (
                "quote" if quoted_order_min_size is not None
                else "default_exchange_contract"
            ),
            "normalization": normalization,
            "hard_total_cost_cap_usd": hard_total_cost_cap,
            "quote_status": quote.get("status"),
            "book_hash": quote.get("book_hash"),
        },
        "source": {
            "status": source_integrity.get("monetary_status"),
            "code": source_integrity.get("monetary_code"),
            "source_age_minutes": source_integrity.get("source_age_minutes"),
        },
        "timing": {
            "status": timing.get("status"),
            "phase": timing.get("phase"),
            "verdict": timing.get("fifth_layer_verdict"),
        },
        # Read-only receipt: it makes a fast/strict reached divergence visible
        # beside the exact target token and same-generation book without giving
        # the operational source any decision authority.
        "weather_context": {
            "current_temp_c": weather.get("current_temp_c"),
            "operational_running_daily_max_c": weather.get(
                "operational_running_daily_max_c"
            ),
            "strict_running_daily_max_c": weather.get("running_daily_max_c"),
            "fast_source_decision_influence": False,
        },
        "contract_version": EXPERIMENTAL_CONTRACT_VERSION,
        "all_observations_retained": True,
        "safety": dict(SAFETY),
    }


def _derived_pre_hit_observation(
    event: Mapping[str, Any],
    *,
    source_strategy: str,
    derived_strategy: str,
) -> dict[str, Any] | None:
    """Build one explicitly experimental pre-hit observation.

    The strict Airport observer and its monetary contract are left untouched.
    This adapter only makes a retained, fully priced candidate visible in the
    separate operator paper portfolio when the missing claim is precisely the
    forward calibration of an early transition. Source, probability, book,
    depth and cost gates are independently rechecked downstream.
    """

    # HKO has a dedicated official-station contract.  It must never inherit
    # the generic WU/aviation pre-hit experiment (VHHH is context only).
    if str(event.get("icao") or event.get("station") or "").upper() == "HKO":
        return None

    observations = event.get("strategy_observations")
    if not isinstance(observations, Mapping):
        return None
    source = observations.get(source_strategy)
    if not isinstance(source, Mapping) or source.get("status") == "OBSERVED":
        return None
    candidate = source.get("candidate")
    if not isinstance(candidate, Mapping):
        return None
    contract = candidate.get("monetary_shadow_contract")
    if not isinstance(contract, Mapping) or contract.get("status") != "OBSERVATION_ONLY":
        return None
    timing = event.get("timing_evidence")
    timing = timing if isinstance(timing, Mapping) else {}
    weather = event.get("weather")
    weather = weather if isinstance(weather, Mapping) else {}
    if timing.get("status") != "causal_available":
        return None
    current = _number(weather.get("current_temp_c"))
    running = _number(weather.get("running_daily_max_c"))
    if current is None or running is None or current < running - 0.5:
        return None

    role = str(candidate.get("role") or "")
    side = str(candidate.get("side") or "").upper()
    phase = str(timing.get("phase") or "")
    verdict = str(timing.get("fifth_layer_verdict") or "")
    original_reasons = {
        str(reason) for reason in (contract.get("reasons") or []) if reason
    }
    common_derivable = {
        "real_exit_not_executable",
        "transition_exit_policy_not_causally_proven",
    }
    if derived_strategy == EXPERIMENTAL_PRE_HIT_NEXT_YES:
        if role != "higher_step_1_yes" or side != "YES":
            return None
        if phase not in {"EXPECTED_PEAK_WINDOW", "AFTER_EXPECTED_WINDOW"}:
            return None
        if verdict == "COOLING_STARTED":
            return None
        derivable = common_derivable | {
            "heating_not_confirmed",
            "too_early_for_transition_money",
        }
        research_reason = (
            "pre_hit_next_yes_trajectory_requires_forward_calibration"
        )
    elif derived_strategy == PRE_HIT_NEXT_BUCKET_NO:
        if role != "higher_step_1_no" or side != "NO":
            return None
        if phase not in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}:
            return None
        if verdict == "COOLING_STARTED":
            return None
        derivable = common_derivable | {"post_peak_cooling_not_confirmed"}
        research_reason = (
            "pre_hit_next_bucket_no_requires_forward_calibration"
        )
    else:
        return None
    if original_reasons - derivable:
        return None

    derived = deepcopy(dict(source))
    derived_candidate = deepcopy(dict(candidate))
    derived_contract = deepcopy(dict(contract))
    retained_reasons = sorted(original_reasons & common_derivable)
    derived_contract["status"] = "OBSERVATION_ONLY"
    derived_contract["reasons"] = sorted({*retained_reasons, research_reason})
    derived_contract["derived_experimental_lane"] = {
        "source_strategy": source_strategy,
        "source_observer_status": source.get("status"),
        "source_observer_reasons": list(source.get("reasons") or []),
        "source_contract_reasons": sorted(original_reasons),
        "at_or_near_station_day_high": True,
        "strict_contract_changed": False,
        "decision_influence": False,
    }
    derived_candidate["strategy"] = derived_strategy
    derived_candidate["monetary_shadow_contract"] = derived_contract
    derived["strategy"] = derived_strategy
    derived["status"] = "OBSERVED"
    derived["candidate_role"] = role
    derived["candidate"] = derived_candidate
    derived["derived_experimental_lane"] = True
    derived["decision_influence"] = False
    return derived


def _operator_observations(
    event: Mapping[str, Any],
) -> list[tuple[str, Mapping[str, Any]]]:
    observations = event.get("strategy_observations")
    if not isinstance(observations, Mapping):
        return []
    rows: list[tuple[str, Mapping[str, Any]]] = [
        (str(strategy), observation)
        for strategy, observation in observations.items()
        if isinstance(observation, Mapping)
    ]
    for source_strategy, derived_strategy in (
        ("PRE_HIT_NEXT_YES", EXPERIMENTAL_PRE_HIT_NEXT_YES),
        ("POST_PEAK_UPPER_NO", PRE_HIT_NEXT_BUCKET_NO),
    ):
        derived = _derived_pre_hit_observation(
            event,
            source_strategy=source_strategy,
            derived_strategy=derived_strategy,
        )
        if derived is not None:
            rows.append((derived_strategy, derived))
    return rows


def evaluate_board_candidates(
    airport_board: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for event in airport_board.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        for strategy, observation in _operator_observations(event):
            row = experimental_candidate_gate(event, strategy, observation)
            (accepted if row["status"] == "EXPERIMENTAL" else rejected).append(row)
    return accepted, rejected


def _strict_active_positions(airport_board: Mapping[str, Any]) -> dict[str, Any]:
    portfolio = airport_board.get("combined_portfolio")
    portfolio = portfolio if isinstance(portfolio, Mapping) else {}
    active = portfolio.get("active_positions")
    return dict(active) if isinstance(active, Mapping) else {}


def _strict_exposure_keys(airport_board: Mapping[str, Any]) -> set[str]:
    portfolio = airport_board.get("combined_portfolio")
    portfolio = portfolio if isinstance(portfolio, Mapping) else {}
    keys: set[str] = set()
    for field in ("active_positions", "closed_positions"):
        positions = portfolio.get(field)
        if not isinstance(positions, Mapping):
            continue
        for raw_key, raw_position in positions.items():
            key = str(raw_key)
            if "|" in key:
                keys.add(key)
            if isinstance(raw_position, Mapping):
                station = str(
                    raw_position.get("station")
                    or raw_position.get("settlement_station")
                    or ""
                )
                market_date = str(raw_position.get("market_date") or "")
                if station and market_date:
                    keys.add(f"{station}|{market_date}")
    return keys


def _select_experimental_candidates(
    candidates: list[dict[str, Any]],
    *,
    strict_exposure_keys: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_token: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    suppressed: list[dict[str, Any]] = []
    for row in candidates:
        exposure_key = f"{row.get('station')}|{row.get('market_date')}"
        if exposure_key in strict_exposure_keys:
            suppressed.append({
                **row,
                "status": "REJECTED",
                "reasons": ["strict_position_already_exists_for_station_date"],
            })
            continue
        key = (
            str(row.get("station") or ""),
            str(row.get("market_date") or ""),
            str(row.get("token_id") or ""),
        )
        by_token[key].append(row)

    token_rows: list[dict[str, Any]] = []
    for rows in by_token.values():
        chosen = max(
            rows,
            key=lambda row: (
                _number(row.get("weather_probability")) or -math.inf,
                _number(row.get("expected_hold_pnl_after_entry_costs_usd"))
                or -math.inf,
                str(row.get("strategy") or ""),
            ),
        )
        hypotheses = sorted({str(row.get("strategy") or "") for row in rows})
        token_rows.append({**chosen, "strategy_hypotheses": hypotheses})
        suppressed.extend(
            {**row, "status": "REJECTED", "reasons": ["duplicate_token_hypothesis_grouped"]}
            for row in rows if row is not chosen
        )

    by_exposure: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in token_rows:
        by_exposure[f"{row.get('station')}|{row.get('market_date')}"] .append(row)
    selected: list[dict[str, Any]] = []
    for exposure_key, rows in by_exposure.items():
        chosen = max(
            rows,
            key=lambda row: (
                _number(row.get("weather_probability")) or -math.inf,
                _number(row.get("expected_hold_pnl_after_entry_costs_usd"))
                or -math.inf,
                -(_number((row.get("entry") or {}).get("average_ask")) or 1.0),
            ),
        )
        selected.append({**chosen, "exposure_key": exposure_key})
        suppressed.extend(
            {**row, "status": "REJECTED", "reasons": ["one_experimental_position_per_station_date"]}
            for row in rows if row is not chosen
        )
    return selected, suppressed


def _quote_index(atomic_snapshot: Mapping[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    result: dict[tuple[str, str, str], dict[str, Any]] = {}
    snapshot_generation = str(atomic_snapshot.get("capture_generation_id") or "")
    for event in atomic_snapshot.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        station = str(event.get("icao") or "")
        market_date = str(event.get("local_date") or "")
        rows = [
            *(event.get("market_ladder") or []),
            *(event.get("retained_position_quotes") or []),
        ]
        for quote in rows:
            if not isinstance(quote, Mapping):
                continue
            token = str(quote.get("token_id") or "")
            quote_generation = str(quote.get("capture_generation_id") or "")
            if not token or not snapshot_generation or quote_generation != snapshot_generation:
                continue
            key = (station, market_date, token)
            previous = result.get(key)
            if previous is None or (
                _time(quote.get("captured_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)
            ) >= (
                _time(previous.get("captured_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)
            ):
                result[key] = dict(quote)
    return result


def _mark_position(
    position: Mapping[str, Any],
    quote: Mapping[str, Any] | None,
    *,
    fee_rate: float,
    expected_generation: str,
    as_of: datetime | None,
) -> dict[str, Any]:
    shares = _number(position.get("shares"))
    principal = _number(position.get("principal_usd"))
    entry_fee = _number(position.get("entry_fee_usd"))
    if not isinstance(quote, Mapping) or shares is None or principal is None or entry_fee is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "matching_token_quote_missing",
            "decision_influence": False,
        }
    quote_generation = str(quote.get("capture_generation_id") or "")
    if not expected_generation or quote_generation != expected_generation:
        return {
            "status": "NO_EVIDENCE",
            "reason": "matching_token_quote_generation_mismatch",
            "decision_influence": False,
        }
    captured_at = _time(quote.get("captured_at_utc"))
    if captured_at is None or as_of is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "matching_token_quote_time_missing",
            "decision_influence": False,
        }
    quote_age = (as_of - captured_at).total_seconds()
    if quote_age < -1.0 or quote_age > MAX_QUOTE_AGE_SECONDS:
        return {
            "status": "NO_EVIDENCE",
            "reason": (
                "matching_token_quote_after_mark_time"
                if quote_age < -1.0 else "matching_token_quote_stale"
            ),
            "captured_at_utc": quote.get("captured_at_utc"),
            "quote_age_seconds": round(quote_age, 6),
            "decision_influence": False,
        }
    exit_fill = sell_to_bids(quote, shares)
    average_bid = _number(exit_fill.get("average_bid"))
    if exit_fill.get("fully_filled") is not True or average_bid is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": (
                "missing_bid" if exit_fill.get("missing_bid") else
                "insufficient_bid_depth"
            ),
            "captured_at_utc": quote.get("captured_at_utc"),
            "best_bid": quote.get("best_bid"),
            "decision_influence": False,
        }
    exit_fee = taker_fee(shares, average_bid, fee_rate)
    net = float(exit_fill.get("proceeds_usd") or 0.0) - exit_fee
    total_cost = principal + entry_fee

    partial_fill = sell_to_bids(quote, shares * 0.25)
    partial_bid = _number(partial_fill.get("average_bid"))
    partial = {"status": "NO_EVIDENCE"}
    if partial_fill.get("fully_filled") is True and partial_bid is not None:
        partial_fee = taker_fee(shares * 0.25, partial_bid, fee_rate)
        partial_net = float(partial_fill.get("proceeds_usd") or 0.0) - partial_fee
        partial = {
            "status": "PROVEN",
            "shares_sold": round(shares * 0.25, 10),
            "shares_retained": round(shares * 0.75, 10),
            "net_proceeds_usd": round(partial_net, 8),
            "realized_pnl_on_sold_fraction_usd": round(
                partial_net - total_cost * 0.25, 8,
            ),
        }

    recovery = {"status": "NO_EVIDENCE"}
    if net + 1e-12 >= total_cost and net > 0.0:
        recovery_shares = min(shares, shares * total_cost / net)
        recovery_fill = sell_to_bids(quote, recovery_shares)
        recovery_bid = _number(recovery_fill.get("average_bid"))
        if recovery_fill.get("fully_filled") is True and recovery_bid is not None:
            recovery_fee = taker_fee(recovery_shares, recovery_bid, fee_rate)
            recovery_net = (
                float(recovery_fill.get("proceeds_usd") or 0.0) - recovery_fee
            )
            recovery = {
                "status": "PROVEN",
                "shares_sold": round(recovery_shares, 10),
                "shares_retained": round(shares - recovery_shares, 10),
                "net_proceeds_usd": round(recovery_net, 8),
            }
    return {
        "status": "PROVEN",
        "captured_at_utc": quote.get("captured_at_utc"),
        "quote_age_seconds": round(quote_age, 6),
        "capture_generation_id": quote.get("capture_generation_id"),
        "best_bid": quote.get("best_bid"),
        "bid_depth_usd": quote.get("bid_depth_usd"),
        "spread": quote.get("spread"),
        "quick_exit": {
            "status": "PROVEN",
            "average_bid": average_bid,
            "net_proceeds_usd": round(net, 8),
            "unrealized_pnl_usd": round(net - total_cost, 8),
        },
        "partial_25_percent": partial,
        "stake_recovery": recovery,
        "hold_to_official": {"status": "OPEN"},
        "decision_influence": False,
    }


def _initial_state(previous_state: Mapping[str, Any] | None) -> dict[str, Any]:
    previous = dict(previous_state or {})
    legacy = previous.get("schema_version") == LEGACY_STATE_SCHEMA_VERSION
    if previous.get("schema_version") not in {
        STATE_SCHEMA_VERSION,
        LEGACY_STATE_SCHEMA_VERSION,
    }:
        previous = {}
        legacy = False
    initial_cash = _number(previous.get("initial_cash_usd"))
    initial_cash = (
        initial_cash if initial_cash is not None else DEFAULT_INITIAL_CASH_USD
    )
    raw_active = dict(previous.get("active_positions") or {})
    raw_closed = dict(previous.get("closed_positions") or {})
    quarantined = dict(previous.get("quarantined_positions") or {})
    migration: dict[str, Any] = dict(previous.get("state_migration") or {})
    if legacy:
        def proven_mode(row: Any) -> bool:
            return bool(
                isinstance(row, Mapping)
                and row.get("execution_mode") in {
                    REVERSIBLE_TAKER,
                    HOLD_TO_SETTLEMENT,
                }
                and row.get("contract_version") == EXPERIMENTAL_CONTRACT_VERSION
            )

        active = {
            key: value for key, value in raw_active.items() if proven_mode(value)
        }
        closed = {
            key: value for key, value in raw_closed.items() if proven_mode(value)
        }
        invalid = {
            **{
                f"active:{key}": {
                    **dict(value),
                    "quarantine_reason": "legacy_execution_mode_not_proven",
                    "quarantined_from": "active_positions",
                }
                for key, value in raw_active.items()
                if isinstance(value, Mapping) and key not in active
            },
            **{
                f"closed:{key}": {
                    **dict(value),
                    "quarantine_reason": "legacy_execution_mode_not_proven",
                    "quarantined_from": "closed_positions",
                }
                for key, value in raw_closed.items()
                if isinstance(value, Mapping) and key not in closed
            },
        }
        quarantined.update(invalid)
        realized = _number(previous.get("realized_pnl_usd"))
        realized = realized if realized is not None else 0.0
        invalid_active_cost = sum(
            _number(row.get("entry_total_cost_usd")) or 0.0
            for key, row in raw_active.items()
            if isinstance(row, Mapping) and key not in active
        )
        previous_cash = _number(previous.get("cash_usd"))
        previous_cash = previous_cash if previous_cash is not None else initial_cash
        # Refund only legacy rows that never had an explicit executable mode.
        # Preserve any already-realized historical result and a genuine zero
        # cash balance rather than rebuilding accounting from incomplete old
        # closed-row detail.
        cash = round(previous_cash + invalid_active_cost, 10)
        terminal_keys = sorted(
            {str(value) for value in previous.get("terminal_exposure_keys") or []}
        )
        migration = {
            "status": "PROVEN",
            "from_schema": LEGACY_STATE_SCHEMA_VERSION,
            "to_schema": STATE_SCHEMA_VERSION,
            "quarantined_positions": len(invalid),
            "decision_influence": False,
        }
    else:
        active = raw_active
        closed = raw_closed
        cash = _number(previous.get("cash_usd"))
        cash = cash if cash is not None else initial_cash
        realized = _number(previous.get("realized_pnl_usd"))
        realized = realized if realized is not None else 0.0
        terminal_keys = sorted(
            {str(value) for value in previous.get("terminal_exposure_keys") or []}
        )
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "initial_cash_usd": initial_cash,
        "cash_usd": cash,
        "active_positions": active,
        "closed_positions": closed,
        "quarantined_positions": quarantined,
        "terminal_exposure_keys": terminal_keys,
        "realized_pnl_usd": realized,
        "state_migration": migration,
        "last_capture_generation_id": previous.get("last_capture_generation_id"),
        "last_updated_at_utc": previous.get("last_updated_at_utc"),
    }


def build_operator_paper_portfolio(
    airport_board: Mapping[str, Any],
    atomic_snapshot: Mapping[str, Any],
    *,
    previous_state: Mapping[str, Any] | None = None,
    token_settlements: Mapping[str, Mapping[str, Any]] | None = None,
    generated_at_utc: str | None = None,
    fee_rate: float = DEFAULT_FEE_RATE,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Build one idempotent strict+experimental operator snapshot."""

    generated_at = generated_at_utc or datetime.now(timezone.utc).replace(
        microsecond=0,
    ).isoformat()
    generated_at_dt = _time(generated_at)
    state = _initial_state(previous_state)
    actions: list[dict[str, Any]] = []
    settlements = token_settlements or {}
    airport_generation = str(airport_board.get("capture_generation_id") or "")
    atomic_generation = str(atomic_snapshot.get("capture_generation_id") or "")
    input_generation_aligned = bool(
        airport_generation and airport_generation == atomic_generation
    )

    # Official token settlement is the only path that mutates experimental
    # realized PnL.  Market marks remain observations.
    for position_id, raw_position in list(state["active_positions"].items()):
        position = dict(raw_position)
        token = str(position.get("token_id") or "")
        settlement = settlements.get(token)
        if not isinstance(settlement, Mapping):
            continue
        payout = _number(settlement.get("payout"))
        if payout not in {0.0, 1.0}:
            continue
        shares = _number(position.get("shares")) or 0.0
        principal = _number(position.get("principal_usd")) or 0.0
        entry_fee = _number(position.get("entry_fee_usd")) or 0.0
        proceeds = shares * payout
        pnl = proceeds - principal - entry_fee
        state["cash_usd"] = float(state["cash_usd"]) + proceeds
        closed = {
            **position,
            "status": "SETTLED_WIN" if pnl > 0.0 else "SETTLED_LOSS",
            "settled_at_utc": settlement.get("settled_at_utc"),
            "token_payout": payout,
            "official_proceeds_usd": round(proceeds, 8),
            "realized_pnl_usd": round(pnl, 8),
            "settlement_evidence": "resolved_token_payout",
        }
        state["closed_positions"][position_id] = closed
        del state["active_positions"][position_id]
        exposure_key = str(position.get("exposure_key") or "")
        state["terminal_exposure_keys"] = sorted(
            set(state["terminal_exposure_keys"]) | {exposure_key}
        )
        state["realized_pnl_usd"] = round(
            float(state["realized_pnl_usd"]) + pnl, 8,
        )
        actions.append({
            "action": "EXPERIMENTAL_POSITION_SETTLED",
            "position_id": position_id,
            "exposure_key": exposure_key,
            "realized_pnl_usd": round(pnl, 8),
            "at_utc": settlement.get("settled_at_utc"),
            "safety": dict(SAFETY),
        })

    accepted, rejected = evaluate_board_candidates(airport_board)
    selected, selection_suppressed = _select_experimental_candidates(
        accepted,
        strict_exposure_keys=_strict_exposure_keys(airport_board),
    )
    rejected.extend(selection_suppressed)
    if not input_generation_aligned:
        rejected.extend({
            **candidate,
            "status": "REJECTED",
            "reasons": ["operator_input_generation_mismatch"],
        } for candidate in selected)
        selected = []
    active_exposure_keys = {
        str(position.get("exposure_key") or "")
        for position in state["active_positions"].values()
        if isinstance(position, Mapping)
    }
    terminal_keys = set(state["terminal_exposure_keys"])
    for candidate in selected:
        exposure_key = str(candidate.get("exposure_key") or "")
        if exposure_key in active_exposure_keys:
            rejected.append({
                **candidate,
                "status": "REJECTED",
                "reasons": ["experimental_position_already_active"],
            })
            continue
        if exposure_key in terminal_keys:
            rejected.append({
                **candidate,
                "status": "REJECTED",
                "reasons": ["experimental_exposure_already_settled"],
            })
            continue
        entry = candidate.get("entry") if isinstance(candidate.get("entry"), Mapping) else {}
        principal = _number(entry.get("principal_usd"))
        entry_fee = _number(entry.get("entry_fee_usd"))
        shares = _number(entry.get("shares"))
        if principal is None or entry_fee is None or shares is None:
            rejected.append({
                **candidate,
                "status": "REJECTED",
                "reasons": ["entry_receipt_incomplete"],
            })
            continue
        total_cost = principal + entry_fee
        if float(state["cash_usd"]) + 1e-12 < total_cost:
            rejected.append({
                **candidate,
                "status": "REJECTED",
                "reasons": ["experimental_cash_insufficient"],
            })
            continue
        position_id = _hash({
            "candidate_id": candidate.get("candidate_id"),
            "contract_version": EXPERIMENTAL_CONTRACT_VERSION,
        })
        position = {
            "position_id": position_id,
            "status": "OPEN",
            "exposure_key": exposure_key,
            "station": candidate.get("station"),
            "market_date": candidate.get("market_date"),
            "event_slug": candidate.get("event_slug"),
            "strategy": candidate.get("strategy"),
            "strategy_hypotheses": candidate.get("strategy_hypotheses") or [candidate.get("strategy")],
            "token_id": candidate.get("token_id"),
            "side": candidate.get("side"),
            "bucket_label": candidate.get("bucket_label"),
            "opened_at_utc": candidate.get("decision_at_utc"),
            "entry_capture_generation_id": candidate.get("capture_generation_id"),
            "principal_usd": principal,
            "entry_fee_usd": entry_fee,
            "entry_normalization_status": (
                (entry.get("normalization") or {}).get("status")
                if isinstance(entry.get("normalization"), Mapping) else None
            ),
            "entry_total_cost_usd": round(total_cost, 8),
            "entry_average_ask": entry.get("average_ask"),
            "entry_best_bid": entry.get("best_bid"),
            "entry_spread": entry.get("spread"),
            "shares": shares,
            "entry_normalization": entry.get("normalization"),
            "weather_probability": candidate.get("weather_probability"),
            "execution_mode": candidate.get("execution_mode"),
            "eligible_execution_modes": candidate.get("eligible_execution_modes") or [],
            "expected_hold_pnl_after_entry_costs_usd": candidate.get(
                "expected_hold_pnl_after_entry_costs_usd"
            ),
            "conservative_reversible_edge_usd": candidate.get(
                "conservative_reversible_edge_usd"
            ),
            "research_gaps": candidate.get("research_gaps") or [],
            "entry_receipt_sha256": _hash(candidate),
            "contract_version": EXPERIMENTAL_CONTRACT_VERSION,
            "decision_influence": False,
            "safety": dict(SAFETY),
        }
        state["cash_usd"] = float(state["cash_usd"]) - total_cost
        state["active_positions"][position_id] = position
        active_exposure_keys.add(exposure_key)
        actions.append({
            "action": "EXPERIMENTAL_POSITION_OPENED",
            "position_id": position_id,
            "exposure_key": exposure_key,
            "strategy": position["strategy"],
            "token_id": position["token_id"],
            "principal_usd": principal,
            "entry_fee_usd": entry_fee,
            "entry_normalization_status": position.get("entry_normalization_status"),
            "execution_mode": position.get("execution_mode"),
            "at_utc": position["opened_at_utc"],
            "safety": dict(SAFETY),
        })

    quote_index = _quote_index(atomic_snapshot)
    marked_active: dict[str, dict[str, Any]] = {}
    for position_id, raw_position in state["active_positions"].items():
        position = dict(raw_position)
        key = (
            str(position.get("station") or ""),
            str(position.get("market_date") or ""),
            str(position.get("token_id") or ""),
        )
        position["latest_mark"] = _mark_position(
            position,
            quote_index.get(key),
            fee_rate=fee_rate,
            expected_generation=atomic_generation,
            as_of=generated_at_dt,
        )
        marked_active[position_id] = position
    state["active_positions"] = marked_active
    state["cash_usd"] = round(float(state["cash_usd"]), 10)
    state["last_capture_generation_id"] = airport_board.get("capture_generation_id")
    state["last_updated_at_utc"] = generated_at

    rejection_counts = Counter(
        reason
        for row in rejected
        for reason in (row.get("reasons") or [])
    )
    strategy_status: dict[str, dict[str, Any]] = {}
    all_strategies = sorted({
        str(row.get("strategy") or "") for row in [*accepted, *rejected]
        if row.get("strategy")
    })
    for strategy in all_strategies:
        strategy_status[strategy] = {
            "experimental_candidate_count": sum(
                row.get("strategy") == strategy for row in selected
            ),
            "rejected_evaluation_count": sum(
                row.get("strategy") == strategy for row in rejected
            ),
            "active_position_count": sum(
                strategy in (position.get("strategy_hypotheses") or [])
                for position in state["active_positions"].values()
            ),
            "officially_settled_count": sum(
                strategy in (position.get("strategy_hypotheses") or [])
                for position in state["closed_positions"].values()
            ),
        }

    strict_positions = _strict_active_positions(airport_board)
    strict_compact: dict[str, dict[str, Any]] = {}
    for key, value in strict_positions.items():
        if not isinstance(value, Mapping):
            continue
        exit_evidence = value.get("latest_fresh_executable_exit_evidence")
        exit_evidence = exit_evidence if isinstance(exit_evidence, Mapping) else {}
        incumbent_exit = exit_evidence.get("incumbent_exit")
        incumbent_exit = incumbent_exit if isinstance(incumbent_exit, Mapping) else {}
        quick_exit = incumbent_exit.get("quick_exit")
        quick_exit = quick_exit if isinstance(quick_exit, Mapping) else {}
        strict_compact[str(key)] = {
            "station": value.get("station") or str(key).split("|", 1)[0],
            "market_date": value.get("market_date") or (
                str(key).split("|", 1)[1] if "|" in str(key) else None
            ),
            "strategy": value.get("strategy"),
            "side": value.get("side"),
            "bucket_label": value.get("bucket_label"),
            "entry_average_ask": value.get("entry_average_ask"),
            "entry_fee_usd": value.get("entry_fee_usd"),
            "opened_at_utc": value.get("opened_at_utc"),
            "current_mark": {
                "status": (
                    "PROVEN"
                    if exit_evidence.get("status") == "PROVEN"
                    and incumbent_exit.get("scenario_status") == "PROVEN"
                    and quick_exit.get("status") == "executable"
                    else "NO_EVIDENCE"
                ),
                "captured_at_utc": incumbent_exit.get("captured_at_utc"),
                "best_bid": incumbent_exit.get("best_bid"),
                "bid_depth_usd": incumbent_exit.get("bid_depth_usd"),
                "quote_freshness": incumbent_exit.get("quote_freshness"),
                "quick_exit_pnl_usd": quick_exit.get("realized_pnl_usd"),
            },
        }
    proven_marks = [
        position["latest_mark"]["quick_exit"]["unrealized_pnl_usd"]
        for position in state["active_positions"].values()
        if (position.get("latest_mark") or {}).get("status") == "PROVEN"
    ]
    maker_shadow_intents = [
        row
        for row in rejected
        if (row.get("maker_limit_shadow") or {}).get("status") == "WATCHING"
    ]
    board = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "capture_generation_id": airport_board.get("capture_generation_id"),
        "input_contract": {
            "status": "PROVEN" if input_generation_aligned else "NO_EVIDENCE",
            "airport_capture_generation_id": airport_generation or None,
            "atomic_capture_generation_id": atomic_generation or None,
        },
        "levels": {
            "VERIFIED_PAPER": {
                "meaning": "all strict strategy, source, timing, execution and money gates passed",
                "active_positions": strict_compact,
                "position_count": len(strict_compact),
            },
            "EXPERIMENTAL_PAPER": {
                "meaning": "source and execution proven; strategy calibration or exit policy still missing",
                "active_positions": state["active_positions"],
                "closed_positions": state["closed_positions"],
                "current_candidates": selected,
                "position_count": len(state["active_positions"]),
            },
            "MAKER_LIMIT_SHADOW": {
                "meaning": "research intent only; no fill or paper position until a later causal book proves execution",
                "current_intents": maker_shadow_intents,
                "intent_count": len(maker_shadow_intents),
                "orders_sent": False,
            },
            "REJECTED": {
                "meaning": "no position; evidence, execution, economics or overlap gate failed",
                "evaluation_count": len(rejected),
                "reason_counts": dict(rejection_counts.most_common()),
                "examples": rejected[:50],
            },
            "QUARANTINED_LEGACY": {
                "meaning": "retained for audit only; no proven execution mode and no active exposure",
                "positions": state["quarantined_positions"],
                "position_count": len(state["quarantined_positions"]),
                "decision_influence": False,
            },
        },
        "strategy_status": strategy_status,
        "summary": {
            "strict_active_positions": len(strict_compact),
            "experimental_active_positions": len(state["active_positions"]),
            "experimental_closed_positions": len(state["closed_positions"]),
            "experimental_current_candidates": len(selected),
            "experimental_reversible_positions": sum(
                position.get("execution_mode") == REVERSIBLE_TAKER
                for position in state["active_positions"].values()
            ),
            "experimental_hold_to_settlement_positions": sum(
                position.get("execution_mode") == HOLD_TO_SETTLEMENT
                for position in state["active_positions"].values()
            ),
            "maker_limit_shadow_intents": len(maker_shadow_intents),
            "rejected_candidate_evaluations": len(rejected),
            "experimental_cash_usd": state["cash_usd"],
            "experimental_realized_pnl_usd": state["realized_pnl_usd"],
            "experimental_marked_positions": len(proven_marks),
            "experimental_unrealized_quick_exit_pnl_usd": round(
                sum(proven_marks), 8,
            ),
            "new_actions": len(actions),
            "quarantined_legacy_positions": len(
                state["quarantined_positions"]
            ),
        },
        "accounting": {
            "strict_and_experimental_pnl_are_non_additive": True,
            "one_experimental_position_per_station_date": True,
            "duplicate_token_hypotheses_grouped": True,
            "early_forecast_value_economic_entry_disabled": True,
            "reheat_reversal_economic_entry_disabled": True,
            "existing_early_positions_closeout_only": True,
            "economically_disabled_early_strategies": sorted(
                ECONOMICALLY_DISABLED_EARLY_STRATEGIES
            ),
            "official_pnl_requires_resolved_token_payout": True,
            "execution_modes_are_explicit": [
                REVERSIBLE_TAKER,
                HOLD_TO_SETTLEMENT,
                MAKER_LIMIT_SHADOW,
            ],
            "maker_shadow_never_assumes_fill": True,
            "single_count_execution_costs": True,
        },
        "safety": dict(SAFETY),
    }
    return board, state, actions
