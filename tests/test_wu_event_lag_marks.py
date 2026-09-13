from datetime import datetime, timezone
from work.run_wu_event_lag_shadow import refresh_exit_mark, selected_dates

NOW = datetime(2026, 9, 11, 12, tzinfo=timezone.utc)

def position():
    return dict(status="open", opened_at_utc="2026-09-11T11:00:00+00:00",
                entry_fill={"shares": 5}, entry_total_cash_usd=2.0, stake_usd=1.0,
                latest_executable_pnl_usd=-1.2, last_book_at_utc="2026-09-11T11:30:00+00:00")

def test_missing_book_invalidates_current_mark_preserves_evidence():
    p = position()
    refresh_exit_mark(p, None, NOW)
    assert p["latest_executable_pnl_usd"] is None
    assert p["previous_executable_mark"]["pnl_usd"] == -1.2
    assert p["status"] == "open"

def test_insufficient_depth_never_reuses_old_mark():
    p = position()
    refresh_exit_mark(p, dict(captured_at_utc=NOW.isoformat(), bids_top=[]), NOW)
    assert p["mark_status"] == "NO_FULL_EXIT_DEPTH"
    assert p["latest_executable_pnl_usd"] is None

def test_stale_or_future_book_cannot_close_position():
    for stamp in ["2026-09-11T11:50:00+00:00", "2026-09-11T12:01:00+00:00"]:
        p = position()
        refresh_exit_mark(p, dict(captured_at_utc=stamp, bids_top=[]), NOW)
        assert p["mark_status"] == "BOOK_CLOCK_INVALID_OR_STALE"
        assert p["status"] == "open"

def test_full_depth_tp_is_preserved():
    p = position()
    refresh_exit_mark(p, dict(captured_at_utc=NOW.isoformat(),
                            bids_top=[{"price": 0.7, "size": 10}]), NOW)
    assert p["status"] == "closed_tp25_depth_proven"
    assert p["realized_pnl_usd"] > 1.0

def test_full_depth_loss_is_visible_without_forced_close():
    p = position()
    refresh_exit_mark(p, dict(captured_at_utc=NOW.isoformat(),
                            bids_top=[{"price": 0.1, "size": 10}]), NOW)
    assert p["status"] == "open"
    assert p["latest_executable_pnl_usd"] < -1.5


def test_minute_cycle_keeps_old_cases_but_only_refreshes_current_station_days():
    fast = {"last_cycle": [{"market_date": "2026-09-11"}]}
    prior = {
        "cases": {
            "old": {"date": "2026-07-22", "status": "open"},
            "closed": {"date": "2026-07-23", "status": "closed_tp25_depth_proven"},
        }
    }
    assert selected_dates(fast, prior, None, include_open_history=False) == {"2026-09-11"}
    assert "old" in prior["cases"]


def test_historical_refresh_remains_explicit_and_available():
    fast = {"last_cycle": [{"market_date": "2026-09-11"}]}
    prior = {"cases": {"old": {"date": "2026-07-22", "status": "open"}}}
    assert selected_dates(fast, prior, None, include_open_history=True) == {
        "2026-07-22",
        "2026-09-11",
    }
    assert selected_dates(fast, prior, ["2026-08-04"], include_open_history=False) == {
        "2026-08-04"
    }
