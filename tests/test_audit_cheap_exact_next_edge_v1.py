from work.audit_cheap_exact_next_edge_v1 import exact_final_outcome, price_band, summarize


def _row(*, section="closed_positions", price=.16, exact=False, physical=True, pnl=-1.0):
    return {
        "state_section": section,
        "exact_final_win": exact,
        "physical_next_reached": physical,
        "entry_average_ask": price,
        "weather_probability": .25,
        "realized_pnl_usd": pnl,
        "entry_total_cost_usd": 1.0,
        "settled_at_utc": "2026-08-22T00:00:00+00:00",
    }


def test_price_bands_keep_warsaw_in_ten_to_twenty_cents():
    assert price_band(.10) == "≤10¢"
    assert price_band(.16) == "10–20¢"
    assert price_band(.20) == "10–20¢"


def test_summary_does_not_treat_physical_crossing_as_exact_settlement_win():
    result = summarize([
        _row(physical=True, exact=False),
        _row(physical=True, exact=True, price=.20, pnl=3.0),
    ])
    assert result["physical_next_reached"] == 2
    assert result["exact_final_wins"] == 1
    assert result["wins_losses"] == [1, 1]


def test_open_position_is_inventory_but_not_hindsight_label():
    result = summarize([
        _row(section="active_positions", physical=False, exact=False, pnl=0.0),
    ])
    assert result == {
        "all_station_days": 1,
        "closed_station_days": 0,
        "active_station_days": 1,
        "quarantined_station_days": 0,
    }


def test_missing_payout_is_not_coerced_into_open_loss():
    assert exact_final_outcome({}, "active_positions") is None
    assert exact_final_outcome({}, "quarantined_positions") is None
    assert exact_final_outcome({"token_payout": 0}, "closed_positions") is False
    assert exact_final_outcome({"token_payout": 1}, "closed_positions") is True
