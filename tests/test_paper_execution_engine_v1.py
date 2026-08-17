from __future__ import annotations

from copy import deepcopy
import math
import pytest

from core import paper_execution_engine_v1 as engine


def old_fee(shares, price, rate):
    return shares * rate * price * (1.0 - price)


def old_ask_fill(quote, cash):
    levels = []
    for row in quote.get("asks_top") or []:
        try: price, size = float(row.get("price")), float(row.get("size"))
        except (TypeError, ValueError): continue
        if math.isfinite(price) and math.isfinite(size) and 0 < price < 1 and size > 0: levels.append((price, size))
    remaining, shares, spent = cash, 0.0, 0.0
    for price, size in sorted(levels):
        take = min(remaining, price * size); shares += take / price; spent += take; remaining -= take
        if remaining <= 1e-9: break
    return {"fully_filled": remaining <= 1e-9 and shares > 0, "cash_usd": cash, "cost_usd": spent, "shares": shares if shares > 0 else None, "average_ask": spent / shares if shares > 0 else None}


def old_bid_fill(quote, shares, rate):
    levels = []
    for row in quote.get("bids_top") or []:
        try: price, size = float(row.get("price")), float(row.get("size"))
        except (TypeError, ValueError): continue
        if math.isfinite(price) and math.isfinite(size) and 0 < price <= 1 and size > 0: levels.append((price, size))
    remaining, proceeds = shares, 0.0
    for price, size in sorted(levels, reverse=True):
        sold = min(remaining, size); proceeds += sold * price; remaining -= sold
        if remaining <= 1e-9: break
    if remaining > 1e-9: return None
    average = proceeds / shares; charge = old_fee(shares, average, rate)
    return {"shares": shares, "average_bid": average, "gross_proceeds_usd": proceeds, "exit_fee_usd": charge, "net_proceeds_usd": proceeds-charge, "book_hash": quote.get("book_hash"), "quote_captured_at_utc": quote.get("captured_at_utc")}


QUOTES = [
    {"asks_top": [{"price": .04, "size": 100}, {"price": .05, "size": 200}], "bids_top": [{"price": .03, "size": 500}], "book_hash": "a", "captured_at_utc": "2026-08-17T10:00:00Z"},
    {"asks_top": [{"price": .2, "size": 2}, {"price": .25, "size": 4}], "bids_top": [{"price": .9, "size": 2}, {"price": .8, "size": 3}], "book_hash": "b"},
    {"asks_top": [{"price": "bad", "size": 2}, {"price": .1, "size": 1}], "bids_top": [{"price": 1, "size": 1}, {"price": 0, "size": 99}]},
]


def test_fee_is_exactly_backward_compatible():
    for shares in (1, 7.142857, 250):
        for price in (.01, .14, .5, .99):
            assert engine.fee(shares, price, .05) == old_fee(shares, price, .05)


def test_ask_cash_vwap_is_backward_compatible():
    for quote in QUOTES:
        for cash in (1.0, 10.0, 100.0):
            assert engine.ask_fill_cash(quote, cash) == old_ask_fill(quote, cash)


def test_bid_share_vwap_is_backward_compatible():
    for quote in QUOTES:
        for shares in (1.0, 4.0, 100.0):
            assert engine.bid_fill_shares(quote, shares, .05) == old_bid_fill(quote, shares, .05)


def test_split_depth_consumption_preserves_input_and_all_or_none_semantics():
    levels = [[.9, 2.0], [.8, 3.0]]; original = deepcopy(levels)
    fill, remaining = engine.consume_bid_levels(levels, 4.0, .05)
    assert levels == original
    assert fill["average_bid"] == pytest.approx(.85)
    assert remaining == [[.8, 1.0]]
    assert engine.consume_bid_levels(levels, 6.0, .05) == (None, levels)


def test_exit_mark_is_arithmetic_without_policy_gate():
    mark = engine.exit_mark(QUOTES[1], 4.0, 1.0, .05)
    assert mark["fill"] == engine.bid_fill_shares(QUOTES[1], 4.0, .05)
    assert mark["pnl_after_all_costs_usd"] == mark["fill"]["net_proceeds_usd"] - 1.0
    assert mark["return_after_all_costs"] == mark["pnl_after_all_costs_usd"]


def test_adaptive_minimum_keeps_one_dollar_when_it_already_meets_minimum():
    fill = engine.adaptive_minimum_ask_fill(
        QUOTES[0], base_cash_usd=1.0, order_min_size=5.0,
        fee_rate=.05, maximum_total_cost_usd=5.25,
    )
    assert fill["mode"] == "BASE_CASH"
    assert fill["shares"] > 5
    assert fill["cost_usd"] == pytest.approx(1.0)
    assert fill["within_total_cost_cap"] is True


def test_adaptive_minimum_buys_exact_five_shares_instead_of_rejecting_one_dollar():
    quote = {"asks_top": [{"price": .28, "size": 100}]}
    fill = engine.adaptive_minimum_ask_fill(
        quote, base_cash_usd=1.0, order_min_size=5.0,
        fee_rate=.05, maximum_total_cost_usd=5.25,
    )
    assert fill["mode"] == "EXACT_EXCHANGE_MINIMUM"
    assert fill["shares"] == 5
    assert fill["cost_usd"] == pytest.approx(1.4)
    assert fill["entry_total_cost_usd"] == pytest.approx(1.4 + engine.fee(5, .28, .05))
    assert fill["within_total_cost_cap"] is True


def test_adaptive_minimum_fails_closed_on_depth_or_cap():
    shallow = engine.adaptive_minimum_ask_fill(
        {"asks_top": [{"price": .28, "size": 4}]}, base_cash_usd=1.0,
        order_min_size=5.0, fee_rate=.05, maximum_total_cost_usd=5.25,
    )
    assert shallow["fully_filled"] is False
    assert shallow["within_total_cost_cap"] is False
    capped = engine.adaptive_minimum_ask_fill(
        {"asks_top": [{"price": .52, "size": 100}]}, base_cash_usd=1.0,
        order_min_size=5.0, fee_rate=.05, maximum_total_cost_usd=2.0,
    )
    assert capped["fully_filled"] is True
    assert capped["within_total_cost_cap"] is False
