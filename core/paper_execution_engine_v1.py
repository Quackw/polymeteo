"""Pure frozen paper-execution arithmetic shared by weather strategies.

This module owns no strategy thresholds, clocks, target-reached gates, state,
orders, risk, or side effects. It only evaluates visible order-book depth and
the fee approximation already used by the frozen paper cohorts.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

SCHEMA_VERSION = "paper_execution_engine_v1"


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def fee(shares: float, price: float, rate: float) -> float:
    return shares * rate * price * (1.0 - price)


def normalized_levels(values: Iterable[Mapping[str, Any]], *, side: str) -> list[tuple[float, float]]:
    if side not in {"ask", "bid"}:
        raise ValueError("paper execution side must be ask or bid")
    result = []
    for row in values:
        if not isinstance(row, Mapping):
            continue
        price, size = number(row.get("price")), number(row.get("size"))
        upper_ok = price is not None and (price < 1 if side == "ask" else price <= 1)
        if upper_ok and size is not None and 0 < price and size > 0:
            result.append((price, size))
    return sorted(result, reverse=side == "bid")


def ask_fill_cash(quote: Mapping[str, Any], cash_usd: float) -> dict[str, Any]:
    remaining, shares, spent = cash_usd, 0.0, 0.0
    for price, size in normalized_levels(quote.get("asks_top") or [], side="ask"):
        take = min(remaining, price * size)
        shares += take / price
        spent += take
        remaining -= take
        if remaining <= 1e-9:
            break
    return {
        "fully_filled": remaining <= 1e-9 and shares > 0,
        "cash_usd": cash_usd,
        "cost_usd": spent,
        "shares": shares if shares > 0 else None,
        "average_ask": spent / shares if shares > 0 else None,
    }


def ask_fill_shares(quote: Mapping[str, Any], requested_shares: float) -> dict[str, Any]:
    """Buy an exact share quantity from visible asks, all-or-none."""
    remaining, spent = requested_shares, 0.0
    for price, size in normalized_levels(quote.get("asks_top") or [], side="ask"):
        bought = min(remaining, size)
        spent += bought * price
        remaining -= bought
        if remaining <= 1e-9:
            break
    filled = remaining <= 1e-9 and requested_shares > 0
    return {
        "fully_filled": filled,
        "requested_shares": requested_shares,
        "cost_usd": spent if filled else None,
        "shares": requested_shares if filled else None,
        "average_ask": spent / requested_shares if filled else None,
    }


def adaptive_minimum_ask_fill(
    quote: Mapping[str, Any], *, base_cash_usd: float, order_min_size: float,
    fee_rate: float, maximum_total_cost_usd: float,
) -> dict[str, Any]:
    """Use base cash when valid, otherwise buy exactly the exchange minimum.

    This is paper arithmetic only.  The caller still owns every weather,
    identity, timing, edge and permission gate.
    """
    base = ask_fill_cash(quote, base_cash_usd)
    base_shares = number(base.get("shares"))
    if base.get("fully_filled") is True and base_shares is not None and base_shares + 1e-9 >= order_min_size:
        fill = dict(base)
        mode = "BASE_CASH"
    else:
        fill = ask_fill_shares(quote, order_min_size)
        mode = "EXACT_EXCHANGE_MINIMUM"
    shares = number(fill.get("shares"))
    average = number(fill.get("average_ask"))
    cost = number(fill.get("cost_usd"))
    entry_fee = fee(shares, average, fee_rate) if shares is not None and average is not None else None
    total = cost + entry_fee if cost is not None and entry_fee is not None else None
    return {
        **fill,
        "mode": mode,
        "base_cash_usd": base_cash_usd,
        "order_min_size": order_min_size,
        "entry_fee_usd": entry_fee,
        "entry_total_cost_usd": total,
        "within_total_cost_cap": total is not None and total <= maximum_total_cost_usd + 1e-9,
        "maximum_total_cost_usd": maximum_total_cost_usd,
    }


def bid_fill_shares(quote: Mapping[str, Any], shares: float, fee_rate: float) -> dict[str, Any] | None:
    remaining, proceeds = shares, 0.0
    for price, size in normalized_levels(quote.get("bids_top") or [], side="bid"):
        sold = min(remaining, size)
        proceeds += sold * price
        remaining -= sold
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None
    average = proceeds / shares
    exit_fee = fee(shares, average, fee_rate)
    return {
        "shares": shares,
        "average_bid": average,
        "gross_proceeds_usd": proceeds,
        "exit_fee_usd": exit_fee,
        "net_proceeds_usd": proceeds - exit_fee,
        "book_hash": quote.get("book_hash"),
        "quote_captured_at_utc": quote.get("captured_at_utc"),
    }


def exit_mark(quote: Mapping[str, Any], shares: float, entry_total_cost_usd: float, fee_rate: float) -> dict[str, Any] | None:
    fill = bid_fill_shares(quote, shares, fee_rate)
    if fill is None:
        return None
    pnl = float(fill["net_proceeds_usd"]) - entry_total_cost_usd
    return {"fill": fill, "pnl_after_all_costs_usd": pnl, "return_after_all_costs": pnl / entry_total_cost_usd}


def consume_bid_levels(levels: list[list[float]], shares: float, fee_rate: float) -> tuple[dict[str, Any] | None, list[list[float]]]:
    trial = [list(level) for level in levels]
    remaining, gross = shares, 0.0
    for level in trial:
        sold = min(remaining, level[1])
        gross += sold * level[0]
        level[1] -= sold
        remaining -= sold
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None, levels
    average = gross / shares
    exit_fee = fee(shares, average, fee_rate)
    return ({
        "shares": shares, "average_bid": average, "gross_proceeds_usd": gross,
        "exit_fee_usd": exit_fee, "net_proceeds_usd": gross - exit_fee,
    }, [level for level in trial if level[1] > 1e-9])
