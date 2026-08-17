from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from tests.test_weather_confirmed_transition_cycle6_v1 import T0, architecture, contract as cycle6_contract, row, snapshot
from work import build_weather_confirmed_transition_cycle6_immediate_tp_v1 as mod
from work import build_weather_confirmed_transition_cycle6_v1 as cycle6


ROOT = Path(__file__).resolve().parents[1]


def contract():
    return mod.load_contract(ROOT / "config/weather_confirmed_transition_cycle6_immediate_tp_v1.json")


def source_initialized():
    cfg, sha = cycle6_contract()
    return cfg, sha, cycle6.initialize_state(
        architecture("g0", T0), snapshot("g0", T0), cfg, sha,
        reference=T0 + timedelta(seconds=2),
    )


def add_source_entry(state, cfg, sha, at, *, generation="g1"):
    return cycle6.process_cycle(
        architecture(generation, at, [row(generation, at)]),
        snapshot(generation, at), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )[0]


def bid_snapshot(generation, at, *, bid, bid_size=20.0):
    value = snapshot(generation, at)
    for quote in value["events"][0]["market_ladder"]:
        if quote["token_id"] == "token31":
            quote["best_bid"] = bid
            quote["bids_top"] = [{"price": bid, "size": bid_size}]
            quote["book_hash"] = f"book-{generation}-{bid}"
    return value


def test_initialization_excludes_existing_cycle6_positions_without_backfill():
    source_cfg, source_sha, source = source_initialized()
    old_at = T0 + timedelta(minutes=1)
    source = add_source_entry(source, source_cfg, source_sha, old_at)
    cfg, sha = contract()
    state = mod.initialize_state(source, sha, reference=old_at + timedelta(minutes=1))

    assert state["tracked_opportunities"] == {}
    assert state["baseline_source_opportunity_ids"] == ["TEST|2026-08-15"]

    state, report, events = mod.process_cycle(
        source, bid_snapshot("g2", old_at + timedelta(minutes=2), bid=0.30),
        state, cfg, sha, reference=old_at + timedelta(minutes=2, seconds=2),
    )
    assert state["tracked_opportunities"] == {}
    assert report["economic_opportunities"] == 0
    assert events == []


def test_future_cycle6_entry_gets_immediate_tp_without_target_reached_gate():
    source_cfg, source_sha, source = source_initialized()
    cfg, sha = contract()
    boundary_at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(source, sha, reference=boundary_at)

    entry_at = boundary_at + timedelta(minutes=1)
    source = add_source_entry(source, source_cfg, source_sha, entry_at, generation="g1")
    state, report, events = mod.process_cycle(
        source, bid_snapshot("g1", entry_at, bid=0.08), state, cfg, sha,
        reference=entry_at + timedelta(seconds=3),
    )
    tracked = state["tracked_opportunities"]["TEST|2026-08-15|MARKET_TAKER"]
    assert tracked["lanes"]["TP25"]["status"] == "ACTIVE"
    assert any(event["event"] == "cycle6_immediate_tp_entry_mirrored" for event in events)
    assert report["economic_opportunities"] == 1

    reprice_at = entry_at + timedelta(minutes=2)
    state, report, events = mod.process_cycle(
        source, bid_snapshot("g2", reprice_at, bid=0.22), state, cfg, sha,
        reference=reprice_at + timedelta(seconds=2),
    )
    tracked = state["tracked_opportunities"]["TEST|2026-08-15|MARKET_TAKER"]
    assert tracked["lanes"]["TP25"]["status"] == "CLOSED_IMMEDIATE_TP_DEPTH_PROVEN"
    assert tracked["lanes"]["TP50"]["status"] == "ACTIVE"
    assert tracked["lanes"]["TP90"]["status"] == "ACTIVE"
    assert any(event["event"] == "cycle6_immediate_tp_closed" for event in events)
    assert report["execution_policies"]["MARKET_TAKER"]["lanes"]["TP25"]["realized_paper_tp_pnl_usd"] > 0
    assert report["aggregation_contract"]["official_settlement_is_not_owned_or_added"] is True


def test_immediate_tp_requires_later_full_bid_depth():
    source_cfg, source_sha, source = source_initialized()
    cfg, sha = contract()
    boundary_at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(source, sha, reference=boundary_at)
    entry_at = boundary_at + timedelta(minutes=1)
    source = add_source_entry(source, source_cfg, source_sha, entry_at)

    state, _, _ = mod.process_cycle(
        source, bid_snapshot("g1", entry_at, bid=0.50), state, cfg, sha,
        reference=entry_at + timedelta(seconds=3),
    )
    later = entry_at + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        source, bid_snapshot("g2", later, bid=0.50, bid_size=1.0), state, cfg, sha,
        reference=later + timedelta(seconds=2),
    )
    tracked = state["tracked_opportunities"]["TEST|2026-08-15|MARKET_TAKER"]
    assert tracked["latest_executable_mark"] is None
    assert tracked["lanes"]["TP25"]["status"] == "ACTIVE"
    assert not any(event["event"] == "cycle6_immediate_tp_closed" for event in events)
    assert report["execution_policies"]["MARKET_TAKER"]["lanes"]["TP25"]["closed"] == 0


def test_state_integrity_fails_closed():
    _source_cfg, _source_sha, source = source_initialized()
    _cfg, sha = contract()
    state = mod.initialize_state(source, sha, reference=T0 + timedelta(minutes=1))
    broken = deepcopy(state)
    broken["entry_mode"] = "BROKEN"
    try:
        mod.validate_state(broken, sha)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered immediate TP state must fail closed")
