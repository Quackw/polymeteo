from __future__ import annotations

import pytest

from analysis.paper_portfolio_lifecycle import PaperPortfolioLifecycle


def leg(token="yes22", ask=.25, depth=10, side="YES", fee=0):
    return {
        "token_id": token, "side": side, "ask": ask,
        "ask_depth_usd": depth,
        "fee_usd": fee,
        "levels_complete": True,
        "book_hash": f"book-{token}",
    }


def test_open_one_city_guard_and_official_close():
    book = PaperPortfolioLifecycle()
    opened = book.open(
        signal_id="s1", city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T10:00:00Z", legs=[leg()],
    )
    assert opened["event"] == "position_opened"
    assert book.cash_usd == 99
    blocked = book.open(
        signal_id="s2", city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T10:01:00Z", legs=[leg("yes23")],
    )
    assert blocked["reasons"] == ["active_exposure_exists"]
    early = book.close_official(
        city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T10:02:00Z", settlements={"yes22": 1},
        official_result_confirmed=False, local_day_finished=False,
    )
    assert early["reasons"] == ["settlement_not_official"]
    assert book.cash_usd == 99
    closed = book.close_official(
        city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T18:00:00Z", settlements={"yes22": 1},
        official_result_confirmed=True, local_day_finished=True,
    )
    assert closed["event"] == "position_closed_official"
    assert closed["realized_pnl_usd"] == 3
    assert book.cash_usd == 103


def test_pair_is_atomic_on_buy_and_official_settlement():
    book = PaperPortfolioLifecycle()
    rejected = book.open(
        signal_id="pair-bad", city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T10:00:00Z",
        legs=[leg("no21", .2, .1, "NO"), leg("yes22", .3, 10)],
    )
    assert rejected["reasons"] == ["atomic_buy_depth_insufficient"]
    assert book.cash_usd == 100
    book.open(
        signal_id="pair", city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T10:01:00Z",
        legs=[leg("no21", .2, 10, "NO"), leg("yes22", .3, 10)],
    )
    incomplete = book.close_official(
        city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T18:00:00Z", settlements={"no21": 1},
        official_result_confirmed=True, local_day_finished=True,
    )
    assert incomplete["reasons"] == ["atomic_settlement_incomplete"]
    assert book.cash_usd == 99
    closed = book.close_official(
        city="Moscow", local_date="2026-07-24",
        at_utc="2026-07-24T18:01:00Z",
        settlements={"no21": 1, "yes22": 0},
        official_result_confirmed=True, local_day_finished=True,
    )
    assert closed["payout_usd"] == 2
    assert book.cash_usd == 101


def test_replacement_proves_both_sides_then_sells_before_buying():
    book = PaperPortfolioLifecycle()
    book.open(
        signal_id="old", city="Helsinki", local_date="2026-07-24",
        at_utc="2026-07-24T10:00:00Z", legs=[leg("yes18", .2, 10)],
    )
    rejected = book.replace(
        signal_id="new", city="Helsinki", local_date="2026-07-24",
        at_utc="2026-07-24T10:05:00Z",
        exit_bids={"yes18": {
            "bid": .1, "bid_depth_usd": .1, "levels_complete": True,
            "book_hash": "thin-exit",
        }},
        new_legs=[leg("yes19", .25, 10)],
    )
    assert rejected["reasons"] == ["atomic_sell_depth_insufficient"]
    assert book.positions[("Helsinki", "2026-07-24")].signal_id == "old"
    replaced = book.replace(
        signal_id="new", city="Helsinki", local_date="2026-07-24",
        at_utc="2026-07-24T10:06:00Z",
        exit_bids={"yes18": {
            "bid": .1, "bid_depth_usd": 10, "levels_complete": True,
            "book_hash": "full-exit",
        }},
        new_legs=[leg("yes19", .25, 10)],
    )
    assert replaced["event"] == "replacement_bought"
    assert [event["event"] for event in book.events[-2:]] == [
        "replacement_sold", "replacement_bought",
    ]
    assert book.positions[("Helsinki", "2026-07-24")].signal_id == "new"
    assert book.cash_usd == pytest.approx(98.5)


def test_chronology_allocation_zero_and_safety():
    book = PaperPortfolioLifecycle()
    zero = book.open(
        signal_id="watch", city="Denver", local_date="2026-07-24",
        at_utc="2026-07-24T15:00:00-06:00", legs=[leg()],
        allocation_usd=0,
    )
    assert zero["allocation_usd"] == 0
    assert book.cash_usd == 100
    with pytest.raises(ValueError, match="chronologically"):
        book.open(
            signal_id="past", city="Denver", local_date="2026-07-24",
            at_utc="2026-07-24T14:00:00-06:00", legs=[leg()],
        )
    snapshot = book.snapshot()
    assert snapshot["safety"]["orders_sent"] is False
    assert snapshot["safety"]["telegram_sent"] is False


def test_entry_fees_reduce_cash_and_realized_pnl():
    book = PaperPortfolioLifecycle(initial_cash_usd=2)
    book.open(
        signal_id="fee", city="Taipei", local_date="2026-07-24",
        at_utc="2026-07-24T10:00:00Z",
        legs=[leg("yes37", ask=.5, fee=.02)],
    )
    assert book.cash_usd == pytest.approx(.98)
    closed = book.close_official(
        city="Taipei", local_date="2026-07-24",
        at_utc="2026-07-24T18:00:00Z", settlements={"yes37": 1},
        official_result_confirmed=True, local_day_finished=True,
    )
    assert closed["realized_pnl_usd"] == pytest.approx(.98)
