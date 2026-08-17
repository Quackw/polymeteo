from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from tests.test_weather_exact_next_degree_cycle5 import T0, architecture, atomic, signal
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as mod


ROOT = Path(__file__).resolve().parents[1]


def contract():
    return mod.load_contract(ROOT / "config/weather_exact_next_degree_cycle5_evidence_v2.json")


def snapshot(generation: str, at, *, high: float = 30.0, bid: float = 0.08, bid_size: float = 20.0):
    value = atomic(generation, at)
    event = value["events"][0]
    proof = event["weather"]["wu_intraday_settlement_station_observation"]
    proof["station_day_max_native"] = high
    for quote in event["market_ladder"]:
        if quote["token_id"] == "token31":
            quote["best_bid"] = bid
            quote["bids_top"] = [{"price": bid, "size": bid_size}]
            quote["book_hash"] = f"book-token31-{generation}"
    return value


def row(generation: str, at, *, high: float = 30.0):
    value = signal(generation, at)
    value["source_authority_receipt"]["authorized_max_c"] = high
    return value


def test_v2_initializes_new_boundary_without_v1_import():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), snapshot("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    assert state["schema_version"] == mod.STATE_SCHEMA
    assert state["cohort_id"] == mod.COHORT_ID
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CYCLE5_EVIDENCE_V2_FORWARD_ONLY"


def test_causal_reprice_counts_only_later_executable_depth_and_split_is_separate():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), snapshot("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    entry_at = T0 + timedelta(minutes=1)
    state, report, _ = mod.process_cycle(
        architecture("g1", entry_at, [row("g1", entry_at)]), snapshot("g1", entry_at), {}, state, cfg, sha,
        reference=entry_at + timedelta(seconds=2),
    )
    policy = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]
    assert policy["pre_reprice_proof"]["status"] == "WAITING_LATER_CAUSAL_REPRICE"
    assert report["causal_pre_reprice_proof"]["proven_independent_opportunities"] == 0

    reprice_at = entry_at + timedelta(minutes=2)
    state, report, events = mod.process_cycle(
        architecture("g2", reprice_at, [row("g2", reprice_at)]),
        snapshot("g2", reprice_at, bid=0.2), {}, state, cfg, sha,
        reference=reprice_at + timedelta(seconds=2),
    )
    policy = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]
    assert policy["pre_reprice_proof"]["status"] == "PROVEN"
    assert policy["split_position"]["status"] == "WAITING_TARGET_REACHED"
    assert report["causal_pre_reprice_proof"]["proven_independent_opportunities"] == 1
    assert any(event["event"] == "causal_pre_reprice_window_proven" for event in events)


def test_split_tp_consumes_combined_depth_and_official_residual_closes_separately():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), snapshot("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    entry_at = T0 + timedelta(minutes=1)
    state, _, _ = mod.process_cycle(
        architecture("g1", entry_at, [row("g1", entry_at)]), snapshot("g1", entry_at), {}, state, cfg, sha,
        reference=entry_at + timedelta(seconds=2),
    )
    reached_at = entry_at + timedelta(minutes=2)
    state, report, _ = mod.process_cycle(
        architecture("g2", reached_at, [row("g2", reached_at, high=31.0)]),
        snapshot("g2", reached_at, high=31.0, bid=0.2), {}, state, cfg, sha,
        reference=reached_at + timedelta(seconds=2),
    )
    policy = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]
    tranches = policy["split_position"]["tranches"]
    assert [row["status"] for row in tranches] == ["CLOSED_TP_DEPTH_PROVEN", "CLOSED_TP_DEPTH_PROVEN", "ACTIVE"]
    assert report["split_position_lines"]["MARKET_TAKER"]["closed_tranches"] == 2
    assert report["aggregation_contract"]["official_settlement_realized_paper_tp_and_open_mark_are_separate"] is True

    closeouts = {"passports": {"TEST|2026-08-15": {
        "status": "PROVEN", "source_finalized": True, "station_aligned": True, "date_aligned": True,
        "station": "TEST", "market_date": "2026-08-15", "collected_at_utc": (reached_at + timedelta(minutes=2)).isoformat(),
        "official_daily_max_c": 31.0, "passport_sha256": "passport",
    }}}
    final_at = reached_at + timedelta(minutes=2)
    state, report, events = mod.process_cycle(
        architecture("g3", final_at, [row("g3", final_at, high=31.0)]),
        snapshot("g3", final_at, high=31.0, bid=0.25), closeouts, state, cfg, sha,
        reference=final_at + timedelta(seconds=2),
    )
    split = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]["split_position"]
    assert [row["status"] for row in split["tranches"]] == ["CLOSED_TP_DEPTH_PROVEN"] * 3
    assert split["official_residual"]["status"] == "CLOSED_OFFICIAL"
    assert any(event["event"] == "split_official_residual_closed" for event in events)
    line = report["split_position_lines"]["MARKET_TAKER"]
    assert line["realized_paper_tp_pnl_usd"] > 0
    assert line["official_residual_pnl_usd"] > 0
    assert line["open_mark_count"] == 0


def test_v2_state_integrity_fails_closed():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), snapshot("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    broken = deepcopy(state)
    broken["entry_mode"] = "BROKEN"
    try:
        mod.validate_state(broken, sha)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered Cycle 5 evidence v2 state must fail closed")


def test_closeout_only_keeps_existing_opportunities_but_adds_no_new_entry():
    cfg, sha = contract()
    state = mod.initialize_state(
        architecture("g0", T0), snapshot("g0", T0), cfg, sha,
        reference=T0 + timedelta(seconds=2),
    )
    next_at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", next_at, [row("g1", next_at)]),
        snapshot("g1", next_at), {}, state, cfg, sha,
        reference=next_at + timedelta(seconds=2),
        new_entries_allowed=False,
    )

    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CLOSEOUT_ONLY_CYCLE6_CUTOFF"
    assert report["entry_mode"] == "CLOSEOUT_ONLY_CYCLE6_CUTOFF"
    assert not any(event.get("event") == "pre_reached_flip_opportunity_frozen" for event in events)


def test_split_tranches_and_open_mark_share_one_depth_budget():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), snapshot("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    entry_at = T0 + timedelta(minutes=1)
    state, _, _ = mod.process_cycle(
        architecture("g1", entry_at, [row("g1", entry_at)]), snapshot("g1", entry_at), {}, state, cfg, sha,
        reference=entry_at + timedelta(seconds=2),
    )
    reached_at = entry_at + timedelta(minutes=2)
    state, report, _ = mod.process_cycle(
        architecture("g2", reached_at, [row("g2", reached_at, high=31.0)]),
        snapshot("g2", reached_at, high=31.0, bid=0.25, bid_size=6.0), {}, state, cfg, sha,
        reference=reached_at + timedelta(seconds=2),
    )
    split = state["opportunities"]["TEST|2026-08-15"]["execution_policies"]["MARKET_TAKER"]["split_position"]
    assert [item["status"] for item in split["tranches"]] == ["CLOSED_TP_DEPTH_PROVEN", "CLOSED_TP_DEPTH_PROVEN", "ACTIVE"]
    assert split["open_mark"] is None
    assert report["split_position_lines"]["MARKET_TAKER"]["open_mark_count"] == 0
