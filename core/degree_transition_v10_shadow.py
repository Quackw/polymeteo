"""Observation-only v10 comparison of four temperature-market alternatives.

This module does not place, block or notify.  It converts one atomic ladder
generation into a source-aligned comparison of current YES, current NO, the
next YES and the following YES using executable $1 fills and explicit costs.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from core.degree_transition_shadow_contract import taker_fee


SCHEMA_VERSION = "degree_transition_v10_shadow_observation_v1"
ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
DEFAULT_BLEND_WEIGHTS = {
    "market": 0.50,
    "models": 0.35,
    "weather": 0.15,
}
WEATHER_ANCHORS_YES = {
    "below_bucket": 0.25,
    "inside_bucket": 0.65,
    "passed_above": 0.02,
}
MAX_EXECUTABLE_QUOTE_AGE_SECONDS = 300.0


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) or str(value or "").strip().isdigit():
        try:
            epoch = float(value)
            if epoch > 10_000_000_000:
                epoch /= 1000.0
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def quote_freshness(
    row: dict[str, Any],
    *,
    reference_utc: Any = None,
    max_age_seconds: float = MAX_EXECUTABLE_QUOTE_AGE_SECONDS,
) -> dict[str, Any]:
    """Describe quote age without dropping a captured observation.

    The atomic capture timestamp is a valid fallback only when an exchange
    book timestamp is absent.  A future or old timestamp never becomes an
    executable entry merely because the enclosing snapshot was fresh.
    """

    source_value = (
        row.get("book_timestamp")
        or row.get("received_at_utc")
        or row.get("captured_at_utc")
    )
    source = _parse_time(source_value)
    reference = _parse_time(reference_utc) or _parse_time(row.get("captured_at_utc"))
    if source is None or reference is None:
        return {"status": "missing_quote_timestamp", "age_seconds": None}
    age = (reference - source).total_seconds()
    if age < 0:
        return {"status": "future_quote", "age_seconds": round(age, 3)}
    if age > max_age_seconds:
        return {"status": "stale_quote", "age_seconds": round(age, 3)}
    return {"status": "fresh", "age_seconds": round(age, 3)}


def _levels(value: Any, *, reverse: bool) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        price = _number(item.get("price"))
        size = _number(item.get("size"))
        if price is not None and size is not None and 0.0 < price <= 1.0 and size > 0.0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda item: item["price"], reverse=reverse)


def _sell_to_bids(levels: Any, shares: float) -> dict[str, Any]:
    remaining = max(float(shares), 0.0)
    proceeds = sold = 0.0
    for level in _levels(levels, reverse=True):
        quantity = min(remaining, level["size"])
        proceeds += quantity * level["price"]
        sold += quantity
        remaining -= quantity
        if remaining <= 1e-12:
            break
    return {
        "fully_filled": remaining <= 1e-12,
        "shares_requested": round(shares, 8),
        "shares_filled": round(sold, 8),
        "proceeds_usd": round(proceeds, 8),
        "average_bid": round(proceeds / sold, 8) if sold else None,
    }


def _buy_from_asks(levels: Any, budget_usd: float) -> dict[str, Any]:
    remaining = max(float(budget_usd), 0.0)
    spent = shares = 0.0
    for level in _levels(levels, reverse=False):
        level_cost = level["price"] * level["size"]
        cost = min(remaining, level_cost)
        quantity = cost / level["price"]
        spent += cost
        shares += quantity
        remaining -= cost
        if remaining <= 1e-12:
            break
    return {
        "fully_filled": remaining <= 1e-12,
        "budget_requested_usd": round(budget_usd, 8),
        "cost_usd": round(spent, 8),
        "shares": round(shares, 8),
        "average_ask": round(spent / shares, 8) if shares else None,
    }


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _contract(row: dict[str, Any]) -> dict[str, Any]:
    weather = row.get("weather_facts") or {}
    value = weather.get("market_source_contract_v10")
    return value if isinstance(value, dict) else {}


def _market_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Retain the immutable exchange identity beside every alternative."""

    return {
        key: row.get(key)
        for key in (
            "token_id",
            "condition_id",
            "market_slug",
            "event_slug",
            "event_url",
            "local_date",
            "icao",
        )
        if row.get(key) not in (None, "")
    }


def _book_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    """Freeze both top-of-book summaries and the executable depth ladders."""

    return {
        key: row.get(key)
        for key in (
            "token_id",
            "side",
            "best_bid",
            "best_ask",
            "bid_depth_usd",
            "ask_depth_usd",
            "bids_top",
            "asks_top",
            "spread",
            "book_hash",
            "book_timestamp",
            "captured_at_utc",
            "capture_generation_id",
            "fetch_status",
        )
    }


def _bucket_state(row: dict[str, Any]) -> str:
    return str(((_contract(row).get("physical_bucket_state") or {}).get("state")) or "source_missing")


def _market_prior_yes(row: dict[str, Any]) -> float | None:
    bid = _number(row.get("best_bid"))
    ask = _number(row.get("best_ask"))
    if bid is None or ask is None or not 0.0 <= bid <= ask <= 1.0:
        return None
    selected_mid = (bid + ask) / 2.0
    return selected_mid if str(row.get("side") or "YES").upper() == "YES" else 1.0 - selected_mid


def _model_probability_yes(row: dict[str, Any]) -> float | None:
    value = _number(
        (((row.get("model_features") or {}).get("exact_bucket_probability") or {}).get("probability"))
    )
    return value if value is not None and 0.0 <= value <= 1.0 else None


def soft_probability_observation(
    row: dict[str, Any],
    *,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Blend available signals softly and expose every assumption.

    The weather anchors are intentionally marked unfitted.  They are useful
    for a causal R3 replay, but cannot be promoted until calibration improves
    on the frozen control cohort and on forward official closes.
    """

    chosen_weights = {**DEFAULT_BLEND_WEIGHTS, **(weights or {})}
    state = _bucket_state(row)
    components = {
        "market": _market_prior_yes(row),
        "models": _model_probability_yes(row),
        "weather": WEATHER_ANCHORS_YES.get(state),
    }
    available = {
        key: value
        for key, value in components.items()
        if value is not None and chosen_weights.get(key, 0.0) > 0.0
    }
    total_weight = sum(chosen_weights[key] for key in available)
    blended = (
        sum(available[key] * chosen_weights[key] for key in available) / total_weight
        if total_weight > 0.0
        else None
    )
    return {
        "schema_version": "soft_probability_observation_v1",
        "decision_influence": False,
        "calibration_status": "unfitted_shadow_requires_replay",
        "probability_semantics": "yes_bucket_probability",
        "components": components,
        "configured_weights": chosen_weights,
        "effective_weights": {
            key: round(chosen_weights[key] / total_weight, 6)
            for key in available
        } if total_weight else {},
        "physical_bucket_state": state,
        "probability_yes": round(blended, 6) if blended is not None else None,
    }


def execution_observation(
    row: dict[str, Any],
    *,
    stake_usd: float = 1.0,
    fee_rate: float = 0.0,
    probability_weights: dict[str, float] | None = None,
    reference_utc: Any = None,
) -> dict[str, Any]:
    probability = soft_probability_observation(
        row, weights=probability_weights
    )
    probability_yes = _number(probability.get("probability_yes"))
    selected_probability = (
        probability_yes
        if str(row.get("side") or "YES").upper() == "YES"
        else 1.0 - probability_yes
        if probability_yes is not None
        else None
    )
    fill = row.get("fill_1usd") or {}
    fill_ok = bool(fill.get("fully_filled"))
    average_ask = _number(fill.get("avg_price"))
    if average_ask is None and stake_usd == 1.0:
        average_ask = _number(row.get("best_ask"))
    rejection = None
    quote_age = quote_freshness(row, reference_utc=reference_utc)
    if row.get("fetch_status") != "ok":
        rejection = "book_fetch_failed"
    elif quote_age["status"] != "fresh":
        rejection = quote_age["status"]
    elif not fill_ok:
        rejection = "stake_not_fully_executable"
    elif average_ask is None or not 0.0 < average_ask < 1.0:
        rejection = "invalid_executable_ask"
    elif selected_probability is None:
        rejection = "probability_observation_missing"
    if rejection is not None:
        shares = entry_fee = expected_pnl = None
    else:
        shares = stake_usd / average_ask
        entry_fee = taker_fee(shares, average_ask, fee_rate)
        expected_pnl = shares * selected_probability - stake_usd - entry_fee
    return {
        "decision_influence": False,
        "intent_type": (
            "settlement"
            if _contract(row).get("market_final_daily_max_c") is not None
            else "repricing"
            if rejection is None
            else "observation"
        ),
        "entry_execution_status": "executable" if rejection is None else "unavailable",
        "entry_rejection": rejection,
        "quote_freshness": quote_age,
        "stake_usd": stake_usd,
        "best_bid": row.get("best_bid"),
        "best_ask": row.get("best_ask"),
        "average_executable_ask": average_ask,
        "bid_depth_usd": row.get("bid_depth_usd"),
        "ask_depth_usd": row.get("ask_depth_usd"),
        "spread": row.get("spread"),
        "exit_bid_status": (
            "available" if _number(row.get("best_bid")) is not None else "missing_bid"
        ),
        "shares": round(shares, 8) if shares is not None else None,
        "entry_fee_usd": entry_fee,
        "selected_side_probability": (
            round(selected_probability, 6)
            if selected_probability is not None
            else None
        ),
        "expected_pnl_after_entry_costs_usd": (
            round(expected_pnl, 6) if expected_pnl is not None else None
        ),
        "soft_probability": probability,
    }


def real_bid_exit_observation(
    position: dict[str, Any],
    book_row: dict[str, Any],
    *,
    fraction: float = 1.0,
    fee_rate: float = 0.0,
    reference_utc: Any = None,
) -> dict[str, Any]:
    """Price a full or partial paper exit by walking actual bid levels."""

    entry_price = _number(position.get("entry_price"))
    stake = _number(position.get("stake_usd"))
    if entry_price is None or entry_price <= 0.0 or stake is None or stake <= 0.0:
        return {
            "decision_influence": False,
            "exit_status": "unavailable",
            "reason": "invalid_position_basis",
        }
    quote_age = quote_freshness(book_row, reference_utc=reference_utc)
    if quote_age["status"] != "fresh":
        return {
            "decision_influence": False,
            "exit_status": "unavailable",
            "reason": quote_age["status"],
            "quote_freshness": quote_age,
            "exit_bid_status": (
                "available" if _number(book_row.get("best_bid")) is not None else "missing_bid"
            ),
        }
    if _number(book_row.get("best_bid")) is None:
        return {
            "decision_influence": False,
            "exit_status": "unavailable",
            "reason": "missing_bid",
            "quote_freshness": quote_age,
            "exit_bid_status": "missing_bid",
        }
    fraction = max(0.0, min(float(fraction), 1.0))
    total_shares = stake / entry_price
    shares = total_shares * fraction
    fill = _sell_to_bids(book_row.get("bids_top"), shares)
    average_bid = _number(fill.get("average_bid"))
    exit_fee = (
        taker_fee(shares, average_bid, fee_rate)
        if fill["fully_filled"] and average_bid is not None
        else None
    )
    realized_basis = stake * fraction
    pnl = (
        float(fill["proceeds_usd"]) - realized_basis - float(exit_fee or 0.0)
        if fill["fully_filled"]
        else None
    )
    return {
        "decision_influence": False,
        "intent_type": "repricing",
        "exit_status": "executable" if fill["fully_filled"] else "insufficient_bid_depth",
        "quote_freshness": quote_age,
        "exit_bid_status": "available",
        "fraction": fraction,
        "entry_basis_usd": round(realized_basis, 8),
        "fill": fill,
        "exit_fee_usd": exit_fee,
        "realizable_pnl_usd": round(pnl, 6) if pnl is not None else None,
    }


def replacement_observation(
    position: dict[str, Any],
    active_book_row: dict[str, Any],
    challenger_row: dict[str, Any],
    *,
    fee_rate: float = 0.0,
    reference_utc: Any = None,
) -> dict[str, Any]:
    """Compare holding with a depth-proven switch at real bid/ask prices."""

    exit_result = real_bid_exit_observation(
        position, active_book_row, fraction=1.0, fee_rate=fee_rate,
        reference_utc=reference_utc,
    )
    active_probability = soft_probability_observation(active_book_row)
    challenger_probability = soft_probability_observation(challenger_row)
    entry_price = _number(position.get("entry_price"))
    stake = _number(position.get("stake_usd"))
    side = str(position.get("side") or active_book_row.get("side") or "YES").upper()
    active_yes = _number(active_probability.get("probability_yes"))
    active_selected = active_yes if side == "YES" else 1.0 - active_yes if active_yes is not None else None
    challenger_yes = _number(challenger_probability.get("probability_yes"))
    challenger_side = str(challenger_row.get("side") or "YES").upper()
    challenger_selected = (
        challenger_yes
        if challenger_side == "YES"
        else 1.0 - challenger_yes
        if challenger_yes is not None
        else None
    )
    unavailable = None
    if exit_result.get("exit_status") != "executable":
        unavailable = "active_exit_not_executable"
    elif entry_price is None or stake is None or active_selected is None:
        unavailable = "active_value_missing"
    elif challenger_selected is None:
        unavailable = "challenger_value_missing"
    proceeds = _number(((exit_result.get("fill") or {}).get("proceeds_usd")))
    exit_fee = _number(exit_result.get("exit_fee_usd")) or 0.0
    switch_budget = max(0.0, (proceeds or 0.0) - exit_fee)
    challenger_quote_age = quote_freshness(
        challenger_row, reference_utc=reference_utc
    )
    challenger_fill = _buy_from_asks(challenger_row.get("asks_top"), switch_budget)
    challenger_average = _number(challenger_fill.get("average_ask"))
    if unavailable is None and not challenger_fill["fully_filled"]:
        unavailable = "challenger_entry_not_executable"
    if unavailable is None and challenger_quote_age["status"] != "fresh":
        unavailable = f"challenger_{challenger_quote_age['status']}"
    entry_fee = (
        taker_fee(
            float(challenger_fill["shares"]),
            challenger_average,
            fee_rate,
        )
        if unavailable is None and challenger_average is not None
        else None
    )
    active_shares = stake / entry_price if entry_price and stake else None
    hold_expected_value = (
        active_shares * active_selected
        if active_shares is not None and active_selected is not None
        else None
    )
    switch_expected_value = (
        float(challenger_fill["shares"]) * challenger_selected
        - float(entry_fee or 0.0)
        if unavailable is None and challenger_selected is not None
        else None
    )
    improvement = (
        switch_expected_value - hold_expected_value
        if switch_expected_value is not None and hold_expected_value is not None
        else None
    )
    return {
        "decision_influence": False,
        "intent_type": "replacement",
        "replacement_status": "executable" if unavailable is None else "unavailable",
        "reason": unavailable,
        "active_token_id": position.get("token_id") or active_book_row.get("token_id"),
        "challenger_token_id": challenger_row.get("token_id"),
        "active_exit": exit_result,
        "challenger_quote_freshness": challenger_quote_age,
        "challenger_entry": challenger_fill,
        "exit_fee_usd": exit_fee,
        "challenger_entry_fee_usd": entry_fee,
        "switch_budget_after_exit_usd": round(switch_budget, 8),
        "hold_expected_value_usd": round(hold_expected_value, 6) if hold_expected_value is not None else None,
        "switch_expected_value_usd": round(switch_expected_value, 6) if switch_expected_value is not None else None,
        "expected_value_improvement_usd": round(improvement, 6) if improvement is not None else None,
        "shadow_preference": (
            "replace" if improvement is not None and improvement > 0.0 else "hold"
            if improvement is not None else "unavailable"
        ),
        "all_observations_retained": True,
    }


def _role_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    yes_rows = sorted(
        (row for row in rows if str(row.get("side") or "").upper() == "YES"),
        key=lambda row: float(row.get("bucket_c")),
    )
    current_yes = next((row for row in yes_rows if _bucket_state(row) == "inside_bucket"), None)
    current_bucket = _number(current_yes.get("bucket_c")) if current_yes else None
    current_no = next(
        (
            row for row in rows
            if str(row.get("side") or "").upper() == "NO"
            and _number(row.get("bucket_c")) == current_bucket
        ),
        None,
    )
    higher = [
        row for row in yes_rows
        if current_bucket is not None and float(row.get("bucket_c")) > current_bucket
    ][:2]
    return {
        "current_yes": current_yes,
        "current_no": current_no,
        "higher_step_1_yes": higher[0] if len(higher) > 0 else None,
        "higher_step_2_yes": higher[1] if len(higher) > 1 else None,
    }


def build_v10_case_observation(
    rows: Iterable[dict[str, Any]],
    *,
    stake_usd: float = 1.0,
    fee_rate: float = 0.0,
    probability_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    all_rows = list(rows)
    reference_utc = next(
        (row.get("captured_at_utc") for row in all_rows if row.get("captured_at_utc")),
        None,
    )
    generations = sorted({str(row.get("capture_generation_id") or "") for row in all_rows})
    roles = _role_rows(all_rows)
    alternatives: dict[str, Any] = {}
    for role in ROLES:
        row = roles[role]
        if row is None:
            alternatives[role] = {
                "comparison_role": role,
                "availability_status": "missing_observation",
                "decision_influence": False,
            }
            continue
        alternatives[role] = {
            "comparison_role": role,
            "availability_status": "captured",
            "token_id": row.get("token_id"),
            "bucket": row.get("bucket_c"),
            "side": row.get("side"),
            "market_identity": _market_identity(row),
            "book_snapshot": _book_snapshot(row),
            "source_contract": _contract(row),
            "execution": execution_observation(
                row,
                stake_usd=stake_usd,
                fee_rate=fee_rate,
                probability_weights=probability_weights,
                reference_utc=reference_utc,
            ),
            "decision_influence": False,
        }
    executable = [
        value for value in alternatives.values()
        if (value.get("execution") or {}).get("entry_execution_status") == "executable"
    ]
    selected = max(
        executable,
        key=lambda value: (
            float((value.get("execution") or {}).get("expected_pnl_after_entry_costs_usd")),
            str(value.get("comparison_role")),
        ),
        default=None,
    )
    market_favorite = max(
        executable,
        key=lambda value: float(
            (value.get("execution") or {}).get("average_executable_ask")
        ),
        default=None,
    )
    missing_roles = [
        role for role in ROLES
        if alternatives[role].get("availability_status") != "captured"
    ]
    first = all_rows[0] if all_rows else {}
    return {
        "schema_version": SCHEMA_VERSION,
        "decision_influence": False,
        "paper_only": True,
        "city": first.get("city") or first.get("icao"),
        "icao": first.get("icao"),
        "market_date": first.get("local_date"),
        "capture_generation_id": generations[0] if len(generations) == 1 else None,
        "atomic_generation_status": "complete" if len(generations) == 1 and generations[0] else "mixed_or_missing",
        "observations_preserved": len(all_rows),
        "required_roles": list(ROLES),
        "missing_roles": missing_roles,
        "alternatives": alternatives,
        "single_monetary_paper_selection": (
            {
                "comparison_role": selected.get("comparison_role"),
                "token_id": selected.get("token_id"),
                "expected_pnl_after_entry_costs_usd": (
                    selected.get("execution") or {}
                ).get("expected_pnl_after_entry_costs_usd"),
                "selection_status": "best_executable_shadow_observation",
            }
            if selected is not None
            else None
        ),
        "forward_hypotheses": {
            "soft_blend_fixed_usd": {
                "status": "in_sample_failed_not_promotable",
                "comparison_role": (
                    selected.get("comparison_role") if selected else None
                ),
                "stake_usd": stake_usd if selected else None,
                "decision_influence": False,
            },
            "market_favorite_one_share": {
                "status": "diagnostic_pass_forward_unproven",
                "comparison_role": (
                    market_favorite.get("comparison_role")
                    if market_favorite else None
                ),
                "token_id": (
                    market_favorite.get("token_id") if market_favorite else None
                ),
                "shares": 1.0 if market_favorite else None,
                "stake_usd": (
                    (market_favorite.get("execution") or {}).get(
                        "average_executable_ask"
                    )
                    if market_favorite else None
                ),
                "continuous_sizing": "one_share_cost_equals_real_ask",
                "hard_price_filter": False,
                "all_alternatives_retained": True,
                "decision_influence": False,
            },
        },
        "selection_changes_v9": False,
        "safety": {
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
