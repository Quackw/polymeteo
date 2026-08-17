from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.test_weather_exact_next_degree_cycle5 import architecture as base_architecture
from tests.test_weather_exact_next_degree_cycle5 import atomic as base_atomic
from tests.test_weather_exact_next_degree_cycle5 import quote, signal as base_signal
from work import build_weather_confirmed_rotation_cycle6_v1 as mod


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 16, 10, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/weather_confirmed_rotation_cycle6_v1.json")


def architecture(generation: str, when: datetime, rows=()):
    value = base_architecture(generation, when, rows)
    for row in value["observations"]:
        row["one_more_or_hotter_probability_given_snapshot"] = 0.9
    return value


def snapshot(
    generation: str, when: datetime, *, leader_bid: float, target_bid: float,
    target_ask: float, target_size: float = 100.0,
):
    value = base_atomic(generation, when)
    event = value["events"][0]
    event["market_ladder"] = [
        quote("30", 29.5, 30.5, "token30", generation, when, ask=0.51, bid=leader_bid),
        quote("31", 30.5, 31.5, "token31", generation, when, ask=target_ask, bid=target_bid),
        quote("32", 31.5, 32.5, "token32", generation, when, ask=0.18, bid=0.06),
        quote("33", 32.5, 33.5, "token33", generation, when, ask=0.04, bid=0.02),
    ]
    event["market_ladder"][1]["asks_top"] = [{"price": target_ask, "size": target_size}]
    event["probability_surface"] = {
        "status": "available",
        "rows": [
            {"bucket_label": "30", "interval_c": {"low": 29.5, "high": 30.5}, "probability": 0.2},
            {"bucket_label": "31", "interval_c": {"low": 30.5, "high": 31.5}, "probability": 0.45},
            {"bucket_label": "32", "interval_c": {"low": 31.5, "high": 32.5}, "probability": 0.25},
            {"bucket_label": "33", "interval_c": {"low": 32.5, "high": 33.5}, "probability": 0.1},
        ],
    }
    return value


def signal(generation: str, when: datetime):
    row = base_signal(generation, when)
    row["one_more_or_hotter_probability_given_snapshot"] = 0.9
    return row


def initialized(*, target_ask: float = 0.1):
    cfg, sha = contract()
    state = mod.initialize_state(
        architecture("g0", T0),
        snapshot("g0", T0, leader_bid=0.5, target_bid=0.08, target_ask=target_ask),
        sha, reference=T0 + timedelta(seconds=2),
    )
    return cfg, sha, state


def test_rotation_initialization_is_empty_and_forward_only():
    cfg, sha, state = initialized()
    assert state["opportunities"] == {}
    assert state["bottom_shadow_observations"] == {}
    assert state["baseline_capture_generation_id"] == "g0"
    assert state["previous_event_books"]
    assert cfg["entry"]["stake_usd"] == 10.0
    mod.validate_state(state, sha)


def test_confirmed_two_generation_rotation_selects_and_fills_ten_dollar_vwap():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]),
        snapshot("g1", at, leader_bid=0.48, target_bid=0.11, target_ask=0.14),
        {}, state, cfg, sha, reference=at + timedelta(seconds=2),
    )
    opportunity = state["opportunities"]["TEST|2026-08-15"]
    policy = opportunity["execution_policies"]["MARKET_TAKER"]
    assert opportunity["target_degree_offset"] == 1
    assert opportunity["probability_semantics"] == "conditioned_final_daily_tmax_not_next_station_print"
    assert opportunity["rotation_proof"]["target_previous_ask"] == 0.1
    assert policy["status"] == "FILLED"
    assert policy["entry_cash_usd"] == 10.0
    assert policy["average_price"] == 0.14
    assert report["economic_opportunities"] == 1
    assert report["review"]["profit_proven"] is False
    assert events[0]["event"] == "confirmed_rotation_opportunity_frozen"


def test_selector_can_choose_plus_two_instead_of_deterministic_plus_one():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    snap = snapshot("g1", at, leader_bid=0.48, target_bid=0.09, target_ask=0.14)
    token32 = next(row for row in snap["events"][0]["market_ladder"] if row["token_id"] == "token32")
    token32.update({
        "best_bid": 0.19,
        "best_ask": 0.2,
        "asks_top": [{"price": 0.2, "size": 100.0}],
    })
    state, _, _ = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), snap, {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    opportunity = state["opportunities"]["TEST|2026-08-15"]
    assert opportunity["target_degree_offset"] == 2
    assert opportunity["target_token_id"] == "token32"
    assert opportunity["execution_policies"]["MARKET_TAKER"]["entry_cash_usd"] == 10.0


def test_no_rotation_when_target_does_not_cross_or_former_leader_does_not_weaken():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]),
        snapshot("g1", at, leader_bid=0.5, target_bid=0.09, target_ask=0.14),
        {}, state, cfg, sha, reference=at + timedelta(seconds=2),
    )
    assert state["opportunities"] == {}
    assert events == []
    assert report["last_generation_diagnostics"]["rejection_counts"] == {
        "previous_leader_bid_not_weaker": 1,
    }


def test_bottom_lane_is_observation_only_and_never_pnl():
    cfg, sha, state = initialized(target_ask=0.03)
    at = T0 + timedelta(minutes=1)
    snap = snapshot("g1", at, leader_bid=0.48, target_bid=0.031, target_ask=0.04, target_size=300.0)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), snap, {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    assert state["opportunities"] == {}
    observation = state["bottom_shadow_observations"]["TEST|2026-08-15"]
    assert observation["position_created"] is False
    assert observation["included_in_pnl"] is False
    assert observation["monetary_permission"] is False
    assert report["economic_opportunities"] == 0
    assert report["bottom_shadow_observations"] == 1
    assert events[0]["event"] == "bottom_rotation_observation_frozen"


def test_incomplete_ten_dollar_depth_is_rejected():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    snap = snapshot("g1", at, leader_bid=0.48, target_bid=0.11, target_ask=0.14, target_size=10.0)
    state, report, _ = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), snap, {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    assert state["opportunities"] == {}
    assert report["last_generation_diagnostics"]["rejection_counts"]["ten_dollar_vwap_not_fully_filled"] == 1


def test_tampered_state_and_closeout_only_fail_closed():
    cfg, sha, state = initialized()
    broken = deepcopy(state)
    broken["entry_mode"] = "LIVE"
    try:
        mod.validate_state(broken, sha)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered rotation state must fail closed")

    at = T0 + timedelta(minutes=1)
    state, _, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]),
        snapshot("g1", at, leader_bid=0.48, target_bid=0.11, target_ask=0.14),
        {}, state, cfg, sha, reference=at + timedelta(seconds=2), new_entries_allowed=False,
    )
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CLOSEOUT_ONLY"
    assert events == []
