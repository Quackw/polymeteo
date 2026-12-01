from analysis.telegram_paper_reconciliation import build_reconciliation, reconcile_row


def _cache(token: str, payout: float) -> dict:
    return {
        "highest-temperature-in-test-on-august-1-2026": {
            "event": {
                "markets": [
                    {
                        "clobTokenIds": [token],
                        "outcomePrices": [str(payout)],
                        "closed": True,
                        "umaResolutionStatus": "resolved",
                        "closedTime": "2026-08-02T01:00:00Z",
                    }
                ]
            }
        }
    }


def _row(**overrides):
    row = {
        "alert_key": "one",
        "event_url": "https://polymarket.com/event/highest-temperature-in-test-on-august-1-2026",
        "token_id": "yes",
        "signal_fill_shares": 10.0,
        "signal_fill_cost_usd": 1.0,
        "signal_fill_avg_price": 0.1,
        "signal_fill_fully_filled": True,
        "status": "open_no_bid",
    }
    row.update(overrides)
    return row


def test_resolved_loser_is_not_left_open_without_bid() -> None:
    result = reconcile_row(_row(), _cache("yes", 0.0))
    assert result["result"] == "settlement_loss"
    assert result["pnl_usd"] < -1.0
    assert result["evidence"] == "entry_fill+polymarket_resolution"


def test_tp_requires_preserved_depth_proof_status() -> None:
    result = reconcile_row(
        _row(
            status="closed_take_profit_depth_proven",
            pnl_per_1usd=4.0,
            exit_fill_avg_price=0.5,
            exit_book_captured_at_utc="2026-08-01T12:00:00Z",
        ),
        {},
    )
    assert result["result"] == "realized_tp_win"
    assert result["closed_time"] == "2026-08-01T12:00:00Z"
    assert result["pnl_usd"] < 4.0  # fees are included


def test_unresolved_entry_has_no_invented_mark_or_zero_pnl() -> None:
    result = reconcile_row(_row(), {})
    assert result["result"] == "open_unpriced"
    assert result["pnl_usd"] is None


def test_summary_preserves_every_signal() -> None:
    payload = build_reconciliation(
        {"rows": [_row(alert_key="win"), _row(alert_key="loss", token_id="no")]},
        {
            **_cache("yes", 1.0),
            # Same event can contain both outcome tokens.
            "highest-temperature-in-test-on-august-1-2026": {
                "event": {
                    "markets": [
                        {
                            "clobTokenIds": ["yes", "no"],
                            "outcomePrices": ["1", "0"],
                            "closed": True,
                            "umaResolutionStatus": "resolved",
                        }
                    ]
                }
            },
        },
    )
    assert payload["summary"]["signals"] == 2
    assert payload["summary"]["realized_wins"] == 1
    assert payload["summary"]["realized_losses"] == 1
    assert payload["summary"]["all_observations_retained"] is True
