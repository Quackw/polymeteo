from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from tests.test_weather_exact_next_degree_cycle5 import T0, architecture, atomic, signal
from work import build_weather_confirmed_transition_cycle6_v1 as mod


ROOT = Path(__file__).resolve().parents[1]


def contract():
    return mod.load_contract(ROOT / "config/weather_confirmed_transition_cycle6_v1.json")


def snapshot(generation: str, at, *, ask: float = 0.14):
    value = atomic(generation, at)
    for quote in value["events"][0]["market_ladder"]:
        if quote["token_id"] == "token31":
            shares = 1.0 / ask
            quote.update({
                "best_ask": ask,
                "fill_1usd": {
                    "fully_filled": True,
                    "shares": shares,
                    "avg_price": ask,
                    "cost_usd": 1.0,
                },
                "book_hash": f"book-{generation}-{ask}",
            })
    return value


def row(generation: str, at, *, continuation: float = 0.85):
    value = signal(generation, at)
    value["one_more_or_hotter_probability_given_snapshot"] = continuation
    return value


def initialized():
    cfg, sha = contract()
    state = mod.initialize_state(
        architecture("g0", T0), snapshot("g0", T0), cfg, sha,
        reference=T0 + timedelta(seconds=2),
    )
    return cfg, sha, state


def test_cycle6_initializes_empty_forward_boundary():
    cfg, sha, state = initialized()

    assert state["schema_version"] == mod.STATE_SCHEMA
    assert state["cohort_id"] == mod.COHORT_ID
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CYCLE6_FORWARD_ONLY"
    mod.validate_state(state, sha)


def test_cycle6_requires_weather_and_market_confirmation():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, _ = mod.process_cycle(
        architecture("g1", at, [row("g1", at, continuation=0.85)]),
        snapshot("g1", at, ask=0.14), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )

    opportunity = state["opportunities"]["TEST|2026-08-15"]
    assert opportunity["cycle_id"] == "cycle6"
    assert opportunity["selection_contract"] == "confirmed_exact_next_transition_v1"
    assert opportunity["execution_policies"]["MARKET_TAKER"]["status"] == "FILLED"
    assert report["confirmation_gate"]["minimum_one_more_or_hotter_probability"] == 0.8
    assert report["development_evidence_warning"]


def test_weak_continuation_is_rejected_before_entry():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [row("g1", at, continuation=0.79)]),
        snapshot("g1", at, ask=0.14), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )

    assert state["opportunities"] == {}
    assert events == []
    diagnostics = state["last_generation_diagnostics"]
    assert diagnostics["cycle6_confirmation_rejection_counts"] == {
        "continuation_probability_below_confirmation_floor": 1,
    }
    assert report["economic_opportunities"] == 0


def test_cheap_unconfirmed_lottery_is_observation_not_market_entry():
    cfg, sha, state = initialized()
    at = T0 + timedelta(minutes=1)
    state, _, _ = mod.process_cycle(
        architecture("g1", at, [row("g1", at, continuation=0.90)]),
        snapshot("g1", at, ask=0.05), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )

    policy = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]
    assert policy["status"] == "NO_ENTRY"
    assert "market_average_price_outside_band" in policy["reasons"]


def test_cycle6_state_integrity_and_closeout_only_fail_closed():
    cfg, sha, state = initialized()
    broken = deepcopy(state)
    broken["entry_mode"] = "BROKEN"
    try:
        mod.validate_state(broken, sha)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered Cycle 6 state must fail closed")

    at = T0 + timedelta(minutes=1)
    state, _, _ = mod.process_cycle(
        architecture("g1", at, [row("g1", at)]), snapshot("g1", at), {},
        state, cfg, sha, reference=at + timedelta(seconds=2),
        new_entries_allowed=False,
    )
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CLOSEOUT_ONLY"
