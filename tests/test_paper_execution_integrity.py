from datetime import datetime, timedelta, timezone

import json
from pathlib import Path

from work.run_compact_portfolio_execution_shadow import (
    SETTLEMENT_CACHE_NAME,
    calculated_replacement_order,
    city_has_active_exposure,
    close_officially_settled_orders,
    execution_metrics,
    ensure_exit_lanes,
    needs_exit_lane_observation,
    official_closeout_report,
    official_settlements,
    record_exit_lanes,
    release_prior_market_date,
)
from work.run_next_degree_limit_entry_shadow import (
    place_orders,
    read_appended,
    scan_appended,
    update_order,
)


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


def test_prior_market_date_waiting_for_settlement_does_not_block_new_date() -> None:
    orders = [{
        "city": "Test city",
        "market_date": "2026-07-27",
        "status": "filled",
        "filled_at_utc": "2026-07-27T12:00:00+00:00",
    }]
    release_prior_market_date(
        orders,
        {"city": "Test city", "date": "2026-07-28"},
        datetime(2026, 7, 28, 8, tzinfo=timezone.utc),
    )
    assert orders[0]["status"] == "awaiting_official_settlement"
    assert not city_has_active_exposure(orders, "Test city")


def test_parallel_exit_lanes_do_not_close_shared_position() -> None:
    order = {
        "status": "filled",
        "filled_at_utc": "2026-07-28T10:00:00+00:00",
        "requested_shares": 10.0,
        "entry_cash_usd": 1.04,
        "stake_usd": 1.0,
    }
    row = {
        "captured_at_utc": "2026-07-28T10:05:00+00:00",
        "bids_top": [{"price": 0.21, "size": 20.0}],
    }
    record_exit_lanes(order, row)
    assert order["status"] == "filled"
    assert order["exit_lanes"]["profit_25"]["status"] == "CLOSED_DEPTH_PROVEN"
    assert order["exit_lanes"]["profit_50"]["status"] == "CLOSED_DEPTH_PROVEN"
    assert order["exit_lanes"]["profit_90"]["status"] == "CLOSED_DEPTH_PROVEN"
    assert order["exit_lanes"]["hold"]["status"] == "OFFICIAL_PENDING"
    assert not needs_exit_lane_observation(order)


def test_exit_lane_report_keeps_largest_winner_visible() -> None:
    orders = [
        {
            "exit_lanes": {
                "profit_25": {"realized_pnl_usd": 0.3},
                "profit_50": {"realized_pnl_usd": 1.0},
                "profit_90": {"realized_pnl_usd": 1.0},
                "hold": {},
            }
        },
        {
            "exit_lanes": {
                "profit_25": {"realized_pnl_usd": 2.0},
                "profit_50": {},
                "profit_90": {},
                "hold": {},
            }
        },
    ]
    lanes = execution_metrics(orders)["exit_lane_results"]
    assert lanes["profit_25"] == {
        "cases": 2,
        "pnl_after_costs_usd": 2.3,
        "pnl_without_largest_winner_usd": 0.3,
    }
    assert lanes["profit_50"]["pnl_after_costs_usd"] == 1.0
    assert lanes["profit_90"]["pnl_after_costs_usd"] == 1.0


def test_legacy_results_are_migrated_without_inventing_missing_exit_prices() -> None:
    legacy_tp25 = {
        "status": "closed_tp25",
        "filled_at_utc": "2026-07-27T10:00:00+00:00",
        "closed_at_utc": "2026-07-27T10:05:00+00:00",
        "realized_pnl_usd": 0.26,
    }
    lanes = ensure_exit_lanes(legacy_tp25)
    assert lanes["profit_25"]["realized_pnl_usd"] == 0.26
    assert "quick" not in lanes
    assert "observation_note" not in lanes["profit_50"]
    assert "observation_note" not in lanes["profit_90"]

    legacy_official = {
        "status": "closed_official",
        "filled_at_utc": "2026-07-27T10:00:00+00:00",
        "closed_at_utc": "2026-07-27T23:00:00+00:00",
        "official_settlement_confirmed": True,
        "official_settlement_value": 1.0,
        "realized_pnl_usd": 3.2,
    }
    official_lanes = ensure_exit_lanes(legacy_official)
    assert official_lanes["hold"]["status"] == "CLOSED_OFFICIAL"
    assert official_lanes["hold"]["realized_pnl_usd"] == 3.2


def test_official_settlement_closes_loss_with_entry_cost() -> None:
    orders = [{
        "status": "filled",
        "token_id": "loser",
        "requested_shares": 12.0,
        "entry_cash_usd": 1.047,
        "filled_at_utc": "2026-07-25T12:00:00+00:00",
    }]
    close_officially_settled_orders(orders, {"loser": (0.0, "2026-07-25T15:00:00+00:00")})
    assert orders[0]["status"] == "closed_official"
    assert orders[0]["realized_pnl_usd"] == -1.047
    assert orders[0]["exit_lanes"]["hold"]["realized_pnl_usd"] == -1.047


def test_calculated_replacement_uses_real_exit_and_entry_depth(tmp_path: Path) -> None:
    old = {
        "status": "filled",
        "candidate_key": "old",
        "city": "Test city",
        "station": "TEST",
        "market_date": "2026-07-28",
        "token_id": "old-token",
        "selector_score": 70,
        "filled_at_utc": "2026-07-28T10:00:00+00:00",
        "requested_shares": 5.0,
        "entry_cash_usd": 1.04,
        "stake_usd": 1.0,
    }
    generated = datetime(2026, 7, 28, 10, 5, tzinfo=timezone.utc)
    old_book = {
        "captured_at_utc": "2026-07-28T10:04:30+00:00",
        "bids_top": [{"price": 0.18, "size": 20.0}],
    }
    new_book = book(generated - timedelta(seconds=20))
    new_book["token_id"] = "new-token"
    replacement = calculated_replacement_order(
        old,
        {
            **candidate(),
            "candidate_key": "new",
            "trace_id": "new",
            "date": "2026-07-28",
            "token_id": "new-token",
            "selector_score": 90,
            "selector_decision": "selected_after_physical_wu_rearm",
        },
        old_book,
        new_book,
        generated,
        tmp_path,
        [],
    )
    assert replacement is not None
    assert old["status"] == "closed_replaced"
    assert replacement["status"] == "filled"
    assert replacement["replacement_economics_proven"] is True
    assert replacement["replacement_of_candidate_key"] == "old"


def test_replacement_cannot_round_trip_same_token_or_unknown_old_score(tmp_path: Path) -> None:
    generated = datetime(2026, 7, 28, 10, 5, tzinfo=timezone.utc)
    old = {
        "status": "filled",
        "candidate_key": "old",
        "city": "Test city",
        "market_date": "2026-07-28",
        "token_id": "same-token",
        "filled_at_utc": "2026-07-28T10:00:00+00:00",
        "requested_shares": 5.0,
        "entry_cash_usd": 1.04,
        "stake_usd": 1.0,
    }
    old_book = {
        "captured_at_utc": "2026-07-28T10:04:30+00:00",
        "bids_top": [{"price": 0.18, "size": 20.0}],
    }
    new_book = book(generated - timedelta(seconds=20))
    same_token = {
        **candidate(),
        "candidate_key": "new",
        "date": "2026-07-28",
        "token_id": "same-token",
        "selector_score": 90,
    }
    assert calculated_replacement_order(
        old, same_token, old_book, new_book, generated, tmp_path, []
    ) is None
    different_token = {**same_token, "token_id": "different-token"}
    assert calculated_replacement_order(
        old, different_token, old_book, new_book, generated, tmp_path, []
    ) is None
    assert old["status"] == "filled"


def test_legacy_positions_cannot_invent_profit50_or_profit90_exits() -> None:
    order = {
        "status": "filled",
        "filled_at_utc": "2026-07-28T10:00:00+00:00",
        "requested_shares": 5.0,
        "entry_cash_usd": 1.0,
        "exit_lanes": {
            "profit_25": {"status": "OPEN", "target_return": 0.25},
            "profit_50": {"status": "CLOSED_DEPTH_PROVEN", "realized_pnl_usd": 9.0},
            "profit_90": {"status": "OPEN", "target_return": 0.90},
            "hold": {"status": "OFFICIAL_PENDING"},
        },
    }
    from work.run_compact_portfolio_execution_shadow import (
        quarantine_unreconstructable_legacy_lanes,
    )

    quarantine_unreconstructable_legacy_lanes(
        order, "2026-07-28T20:03:31+00:00"
    )

    assert order["exit_lanes"]["profit_50"]["status"] == "LEGACY_NOT_RECONSTRUCTABLE"
    assert order["exit_lanes"]["profit_50"].get("realized_pnl_usd") is None
    assert order["exit_lanes"]["profit_90"]["status"] == "LEGACY_NOT_RECONSTRUCTABLE"
    assert order["exit_lanes"]["profit_25"]["status"] == "OPEN"


def test_pending_official_count_comes_from_hold_lane() -> None:
    orders = [{
        "status": "closed_replaced",
        "filled_at_utc": "2026-07-28T10:00:00+00:00",
        "exit_lanes": {
            "profit_25": {"status": "OPEN"},
            "profit_50": {"status": "OPEN"},
            "profit_90": {"status": "OPEN"},
            "hold": {"status": "OFFICIAL_PENDING"},
        },
    }]

    assert execution_metrics(orders)["awaiting_official_settlement"] == 1


def test_compact_executor_reads_canonical_pair_settlement_cache(tmp_path: Path) -> None:
    (tmp_path / SETTLEMENT_CACHE_NAME).write_text(
        json.dumps(
            {
                "weather-in-ankara": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-25T23:00:00+00:00",
                    "token_settlements": {"ankara-winner": 1.0, "ankara-loser": 0.0},
                }
            }
        ),
        encoding="utf-8",
    )

    assert official_settlements(tmp_path) == {
        "ankara-winner": (1.0, "2026-07-25T23:00:00+00:00"),
        "ankara-loser": (0.0, "2026-07-25T23:00:00+00:00"),
    }


def test_compact_executor_retains_legacy_resolution_cache_support(tmp_path: Path) -> None:
    (tmp_path / "polymarket_event_resolution_cache.json").write_text(
        json.dumps(
            {
                "legacy-event": {
                    "event": {
                        "markets": [
                            {
                                "closed": True,
                                "umaResolutionStatus": "resolved",
                                "closedTime": "2026-07-24T23:00:00Z",
                                "clobTokenIds": json.dumps(["legacy-token"]),
                                "outcomePrices": json.dumps(["1"]),
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    assert official_settlements(tmp_path) == {
        "legacy-token": (1.0, "2026-07-24T23:00:00Z"),
    }


def test_unresolved_canonical_row_cannot_hide_proven_legacy_outcome(tmp_path: Path) -> None:
    (tmp_path / "polymarket_event_resolution_cache.json").write_text(
        json.dumps(
            {
                "same-event": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-24T23:00:00Z",
                    "token_settlements": {"proven-token": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / SETTLEMENT_CACHE_NAME).write_text(
        json.dumps(
            {
                "same-event": {
                    "resolution_status": "open_or_unconfirmed",
                    "checked_at_utc": "2026-07-25T00:00:00Z",
                    "token_settlements": {},
                }
            }
        ),
        encoding="utf-8",
    )

    assert official_settlements(tmp_path) == {
        "proven-token": (1.0, "2026-07-24T23:00:00Z"),
    }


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


def test_streaming_book_scanner_commits_only_complete_lines(tmp_path: Path) -> None:
    path = tmp_path / "books.jsonl"
    first = json.dumps({"token_id": "keep", "unused": "x" * 200_000})
    second = json.dumps({"token_id": "skip", "unused": "y" * 200_000})
    partial = json.dumps({"token_id": "later", "unused": "z" * 200_000})
    path.write_bytes((first + "\n" + second + "\n" + partial).encode("utf-8"))

    retained: list[str] = []
    offset = scan_appended(
        path, 0,
        lambda row: retained.append(str(row.get("token_id"))),
        bootstrap_bytes=1_000_000,
    )
    assert retained == ["keep", "skip"]
    assert offset == len((first + "\n" + second + "\n").encode("utf-8"))

    with path.open("ab") as handle:
        handle.write(b"\n")
    retained.clear()
    final_offset = scan_appended(
        path, offset,
        lambda row: retained.append(str(row.get("token_id"))),
        bootstrap_bytes=1_000_000,
    )
    assert retained == ["later"]
    assert final_offset == path.stat().st_size

    rows, list_offset = read_appended(
        path, offset, bootstrap_bytes=1_000_000,
    )
    assert [row["token_id"] for row in rows] == ["later"]
    assert list_offset == path.stat().st_size
