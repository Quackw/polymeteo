from datetime import datetime, timedelta, timezone

from work.run_compact_portfolio_execution_shadow import city_has_active_exposure, close_officially_settled_orders, official_closeout_report
from work.run_next_degree_limit_entry_shadow import place_orders, update_order


def book(captured_at: datetime) -> dict:
    return {"captured_at_utc": captured_at.isoformat(), "best_bid": 0.20, "best_ask": 0.25, "asks_top": [{"price": 0.25, "size": 10.0}], "bids_top": [{"price": 0.20, "size": 10.0}], "min_tick": 0.001, "order_min_size": 5.0, "book_hash": "book"}


def candidate() -> dict:
    return {"candidate_key": "case", "city": "Test city", "station": "TEST", "date": "2026-07-25", "target_bucket": "25", "token_id": "token"}


def test_future_book_cannot_create_order() -> None:
    decision = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)
    assert place_orders(candidate(), book(decision + timedelta(seconds=1)), decision) == []


def test_recent_past_book_can_create_paper_orders() -> None:
    decision = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)
    orders = place_orders(candidate(), book(decision - timedelta(seconds=30)), decision)
    assert orders
    assert all(order["book_age_seconds"] == 30.0 for order in orders)


def test_fallback_records_full_depth_proof() -> None:
    placed = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)
    order = {"status": "fallback_waiting_fresh_book", "policy": "hybrid_limit_then_market", "placed_at_utc": placed.isoformat(), "expires_at_utc": (placed + timedelta(seconds=120)).isoformat(), "limit_price": 0.201, "requested_shares": 5.0, "stake_usd": 1.0, "best_ask_at_placement": 0.25, "max_observed_fillable_shares": 0.0}
    update_order(order, book(placed + timedelta(seconds=121)))
    assert order["status"] == "filled"
    assert order["max_observed_fillable_shares"] > 0


def test_one_city_rule_blocks_second_active_position() -> None:
    assert city_has_active_exposure([{"city": "Test city", "status": "filled"}], "Test city")


def test_official_settlement_closes_loss_with_entry_cost() -> None:
    orders = [{"status": "filled", "token_id": "loser", "requested_shares": 12.0, "entry_cash_usd": 1.047}]
    close_officially_settled_orders(orders, {"loser": (0.0, "2026-07-25T15:00:00+00:00")})
    assert orders[0]["status"] == "closed_official"
    assert orders[0]["realized_pnl_usd"] == -1.047


def test_official_closeout_report_excludes_non_official_and_keeps_missing_evidence() -> None:
    closed = {
        "status": "closed_official", "official_settlement_confirmed": True, "order_key": "loss",
        "city": "Test city", "market_date": "2026-07-25", "entry_cash_usd": 1.0,
        "requested_shares": 4.0, "official_settlement_value": 0.0, "realized_pnl_usd": -1.0,
        "decision_weather_passport": {"weather_evidence_status": "partial"},
    }
    report = official_closeout_report([closed, {"status": "closed_tp25", "realized_pnl_usd": 1.0}], datetime(2026, 7, 25, tzinfo=timezone.utc))
    assert report["summary"] == {"officially_closed": 1, "wins": 0, "losses": 1, "net_pnl_usd": -1.0, "with_adjacent_ladder": 0}
    assert report["closeouts"][0]["adjacent_ladder_status"] == "not_recorded"
