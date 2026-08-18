from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.test_pre_rotation_market_lag_receiver_v1 import T0, initialized, next_snapshot
from tests.test_weather_confirmed_rotation_cycle6_v1 import architecture, signal
from work import build_pre_rotation_market_lag_receiver_v1 as v1
from work import build_pre_rotation_market_lag_receiver_v2 as mod

ROOT = Path(__file__).resolve().parents[1]


def v2_initialized():
    contract, sha = mod.load_contract(ROOT / "config/pre_rotation_market_lag_receiver_v2.json")
    _, _, old_state = initialized()
    initial = next_snapshot(T0, target_ask=.04, target_bid=.02, old_leader_bid=.50)
    initial["capture_generation_id"] = "g0"
    initial["events"][0]["capture_generation_id"] = "g0"
    for quote in initial["events"][0]["market_ladder"]:
        quote["capture_generation_id"] = "g0"
    state = mod.initialize_state(architecture("g0", T0), initial, sha, reference=T0 + timedelta(seconds=2))
    return contract, sha, state


def run(contract, sha, state, *, old_leader_bid=.48, target_bid=.03, target_ask=.04):
    at = T0 + timedelta(minutes=1)
    snap = next_snapshot(at, target_ask=target_ask, target_bid=target_bid, old_leader_bid=old_leader_bid)
    return mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), snap, {}, state,
        contract, sha, reference=at + timedelta(seconds=2),
    )


def test_v2_accepts_two_sided_early_rotation_only():
    contract, sha, state = v2_initialized()
    state, report, events = run(contract, sha, state)
    opportunity = state["opportunities"]["TEST|2026-08-15"]
    assert events[0]["event"] == "pre_rotation_lag_v2_entry_frozen"
    assert opportunity["cohort_id"] == mod.COHORT_ID
    assert opportunity["lag_proof"]["old_leader_bid_drop"] == pytest.approx(.02)
    assert opportunity["lag_proof"]["target_bid_improvement"] == pytest.approx(.01)
    assert report["economic_opportunities"] == 1


def test_v2_rejects_strengthening_old_leader_that_v1_allowed():
    contract, sha, state = v2_initialized()
    _, report, events = run(contract, sha, state, old_leader_bid=.51)
    assert events == []
    assert report["last_generation_diagnostics"]["rejection_counts"]["old_leader_not_weakening_enough"] == 1


def test_v2_rejects_target_without_bid_uptake():
    contract, sha, state = v2_initialized()
    _, report, events = run(contract, sha, state, target_bid=.02)
    assert events == []
    assert report["last_generation_diagnostics"]["rejection_counts"]["target_bid_not_improving_enough"] == 1


def test_v2_rejects_late_target_reprice():
    contract, sha, state = v2_initialized()
    _, report, events = run(contract, sha, state, target_ask=.06)
    assert events == []
    assert report["last_generation_diagnostics"]["rejection_counts"]["target_reprice_already_too_late"] == 1


def test_v1_contract_and_v2_state_remain_independent():
    v1_contract, _ = v1.load_contract(ROOT / "config/pre_rotation_market_lag_receiver_v1.json")
    v2_contract, _ = mod.load_contract(ROOT / "config/pre_rotation_market_lag_receiver_v2.json")
    assert "requires_old_market_leader_to_weaken" not in v1_contract["entry"]
    assert v2_contract["entry"]["requires_old_market_leader_to_weaken"] is True
    assert v2_contract["safety"]["orders_sent"] is False
