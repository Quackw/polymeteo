from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.test_weather_confirmed_rotation_cycle6_v1 import architecture, signal, snapshot
from work import build_pre_rotation_market_lag_receiver_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 17, 10, 0, tzinfo=timezone.utc)


def initialized(target_ask: float = .04):
    contract, sha = mod.load_contract(ROOT / "config/pre_rotation_market_lag_receiver_v1.json")
    initial = snapshot("g0", T0, leader_bid=.50, target_bid=.02, target_ask=target_ask, target_size=1000)
    # Authorized max is 30C, so the reached target is token30 and token31 is
    # deliberately the old market leader before the lag closes.
    rows = initial["events"][0]["market_ladder"]
    rows[0].update({"best_ask": target_ask, "best_bid": .02, "asks_top": [{"price": target_ask, "size": 1000}]})
    rows[1].update({"best_bid": .50, "best_ask": .52})
    state = mod.initialize_state(architecture("g0", T0), initial, sha, reference=T0 + timedelta(seconds=2))
    return contract, sha, state


def next_snapshot(when: datetime, target_ask=.04, target_bid=.03, old_leader_bid=.48):
    value = snapshot("g1", when, leader_bid=.02, target_bid=.50, target_ask=.52, target_size=1000)
    rows = value["events"][0]["market_ladder"]
    rows[0].update({"best_ask": target_ask, "best_bid": target_bid, "asks_top": [{"price": target_ask, "size": 1000}], "order_min_size": 5})
    rows[1].update({"best_bid": old_leader_bid, "best_ask": .52})
    return value


def test_initialization_is_forward_only_and_empty():
    contract, sha, state = initialized()
    assert state["opportunities"] == {}
    assert state["baseline_capture_generation_id"] == "g0"
    assert contract["entry"]["target_degree_offset_from_authorized_max"] == 0
    mod.validate_state(state, sha)


def test_reached_bucket_is_frozen_before_old_leader_rotates():
    contract, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), next_snapshot(at), {},
        state, contract, sha, reference=at + timedelta(seconds=2),
    )
    opportunity = state["opportunities"]["TEST|2026-08-15"]
    assert opportunity["target_token_id"] == "token30"
    assert opportunity["selection_semantics"].startswith("settlement_authorized_reached_bucket")
    assert opportunity["execution"]["entry_cash_usd"] == 10.0
    assert opportunity["lag_proof"]["old_leader_token_id"] == "token31"
    assert report["economic_opportunities"] == 1
    assert report["review"]["profit_proven"] is False
    assert events[0]["event"] == "pre_rotation_lag_entry_frozen"


def test_no_entry_after_target_has_already_rotated():
    contract, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    snap = next_snapshot(at, target_bid=.11)
    _, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), snap, {}, state, contract, sha,
        reference=at + timedelta(seconds=2),
    )
    assert events == []
    assert report["last_generation_diagnostics"]["rejection_counts"]["target_already_traded_through_previous_ask"] == 1


def test_contract_separates_pnl_and_forbids_live():
    contract, _ = mod.load_contract(ROOT / "config/pre_rotation_market_lag_receiver_v1.json")
    assert contract["safety"]["orders_sent"] is False
    assert contract["safety"]["monetary_permission"] is False
    assert "weather_confirmed_rotation_cycle6_v1" in contract["reporting"]["not_additive_with"]
