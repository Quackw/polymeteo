from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_pre_reached_next_degree_flip_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("pre_reached_flip", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

T0 = datetime(2026, 8, 14, 13, 0, tzinfo=timezone.utc)


def contract() -> tuple[dict, str]:
    value = json.loads((ROOT / "config/pre_reached_next_degree_flip_shadow_v1.json").read_text())
    return value, module.digest(value)


def quote(
    bucket: str, low: float, high: float, token: str, captured: datetime,
    *, ask: float = 0.1, bid: float = 0.08, ask_size: float = 20.0, bid_size: float = 20.0,
) -> dict:
    return {
        "side": "YES", "bucket_label": bucket, "bucket_market_unit": float(bucket),
        "bucket_interval_c": {"low": low, "high": high}, "token_id": token,
        "capture_generation_id": "g1", "captured_at_utc": captured.isoformat(),
        "fetch_status": "ok", "best_ask": ask, "best_bid": bid, "min_tick": 0.01,
        "order_min_size": 5.0, "book_hash": f"book-{token}-{captured.timestamp()}",
        "asks_top": [{"price": ask, "size": ask_size}],
        "bids_top": [{"price": bid, "size": bid_size}],
        "fill_1usd": {
            "fully_filled": ask * ask_size >= 1.0,
            "shares": 1.0 / ask if ask * ask_size >= 1.0 else ask_size,
            "cost_usd": 1.0 if ask * ask_size >= 1.0 else ask * ask_size,
            "avg_price": ask,
        },
    }


def atomic(*, generation: str = "g1", captured: datetime = T0, target_quote: dict | None = None) -> dict:
    current = quote("30", 29.5, 30.5, "token30", captured, ask=0.8, bid=0.79)
    target = target_quote or quote("31", 30.5, 31.5, "token31", captured)
    current["capture_generation_id"] = generation
    target["capture_generation_id"] = generation
    return {
        "schema_version": module.ATOMIC_SCHEMA,
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
        "events": [{
            "icao": "TEST", "local_date": "2026-08-14", "event_slug": "test-event",
            "market_ladder": [current, target], "retained_position_quotes": [],
        }],
        "safety": {
            "paper_only": True, "decision_influence": False, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }


def authority(maximum: float) -> dict:
    return {
        "audit_verdict": "GREEN", "authorized_max_c": maximum,
        "source_conflict": False, "potential_stale_source_conflict": False,
    }


def signal(
    *, generation: str = "g1", observed: datetime = T0 + timedelta(seconds=1),
    verdict: str = "HEATING_CONTINUES", probability: float = 0.4,
) -> dict:
    return {
        "family": "CONDITIONAL_OVERSHOOT", "station": "TEST", "local_date": "2026-08-14",
        "event_slug": "test-event", "capture_generation_id": generation,
        "observation_id": f"signal-{generation}", "observed_at_utc": observed.isoformat(),
        "phase": "EXPECTED_PEAK_WINDOW", "fifth_layer_verdict": verdict,
        "status": "PROVEN", "reasons": [], "settlement_authorized_max_c": 30.0,
        "source_authority_receipt": authority(30.0),
        "candidate": {
            "bucket_label": "31", "bucket_market_unit": 31.0,
            "bucket_interval_c": {"low": 30.5, "high": 31.5},
            "weather_probability": probability,
        },
        "execution_receipt": {"token_id": "token31"},
    }


def architecture(
    *rows: dict, generation: str = "g1", generated: datetime = T0 + timedelta(seconds=1),
) -> dict:
    return {
        "schema_version": module.ARCHITECTURE_SCHEMA,
        "generated_at_utc": generated.isoformat(), "capture_generation_id": generation,
        "observations": list(rows),
        "safety": {**module.SAFETY},
    }


def initialized() -> tuple[dict, dict, str]:
    cfg, cfg_hash = contract()
    state = module.initialize_state(
        architecture(generation="g0", generated=T0), atomic(generation="g0", captured=T0 - timedelta(seconds=1)),
        cfg_hash, reference=T0 + timedelta(seconds=1),
    )
    return state, cfg, cfg_hash


def next_generation(
    generation: str, at: datetime, *, rows: list[dict] | None = None, target_quote: dict | None = None,
) -> tuple[dict, dict]:
    return (
        architecture(*(rows or []), generation=generation, generated=at + timedelta(seconds=1)),
        atomic(generation=generation, captured=at, target_quote=target_quote),
    )


def test_initialize_seals_boundary_and_excludes_existing_signal() -> None:
    cfg, cfg_hash = contract()
    state = module.initialize_state(
        architecture(signal(), generated=T0 + timedelta(seconds=1)), atomic(), cfg_hash,
        reference=T0 + timedelta(seconds=2),
    )
    assert state["opportunities"] == {}
    assert state["baseline_capture_generation_id"] == "g1"
    assert module.validate_state(state, cfg_hash)["activation_boundary_utc"] == (T0 + timedelta(seconds=2)).isoformat()


def test_partial_upstream_refresh_waits_for_generation_alignment_without_failure() -> None:
    state, cfg, cfg_hash = initialized()
    arch = architecture(generation="g0", generated=T0 + timedelta(minutes=1))
    snap = atomic(generation="g1", captured=T0 + timedelta(minutes=1))
    state, report, events = module.process_cycle(
        arch, snap, {}, state, cfg, cfg_hash, reference=T0 + timedelta(minutes=1, seconds=2),
    )
    assert events == []
    assert state["opportunities"] == {}
    assert state["last_processed_capture_generation_id"] == "g0"
    assert report["last_generation_diagnostics"] == {
        "status": "WAITING_FOR_ALIGNED_GENERATION",
        "architecture_capture_generation_id": "g0",
        "atomic_capture_generation_id": "g1",
    }


def test_exact_next_heating_signal_creates_alternative_market_and_limit_policies() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at, generation="g1")])
    state, report, events = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    opportunity = state["opportunities"]["TEST|2026-08-14"]
    assert opportunity["target_bucket_label"] == "31"
    assert opportunity["execution_policies"]["MARKET_TAKER"]["status"] == "FILLED"
    assert opportunity["execution_policies"]["LIMIT_IMPROVE_ONE_TICK"]["status"] == "RESTING"
    assert report["aggregation_contract"]["market_and_limit_are_alternatives"] is True
    assert report["aggregation_contract"]["cycle4_terminal_reached_and_preflip_never_summed"] is True
    assert events[0]["event"] == "pre_reached_flip_opportunity_frozen"
    assert report["safety"] == module.SAFETY


def test_adaptive_execution_lifts_only_the_fixed_one_dollar_minimum_block() -> None:
    cfg, _ = contract()
    cfg = deepcopy(cfg)
    cfg["entry"].update({
        "stake_mode": "BASE_CASH_OR_EXACT_MINIMUM",
        "maximum_total_cost_usd": 5.25,
        "maximum_entry_price": .5,
        "market_policy": "MARKET_TAKER_BASE_1USD_OR_EXACT_MINIMUM",
        "limit_policy": "LIMIT_BASE_1USD_OR_EXACT_MINIMUM",
    })
    at = T0 + timedelta(minutes=1)
    expensive = quote("31", 30.5, 31.5, "token31", at, ask=.28, bid=.27, ask_size=100)
    fixed = module.market_entry(expensive, .4, contract()[0], observed_at=at.isoformat())
    adaptive = module.market_entry(expensive, .4, cfg, observed_at=at.isoformat())

    assert fixed["status"] == "NO_ENTRY"
    assert "market_order_minimum_not_met" in fixed["reasons"]
    assert adaptive["status"] == "FILLED"
    assert adaptive["shares"] == 5
    assert adaptive["entry_cash_usd"] == pytest.approx(1.4)
    assert adaptive["fill_mode"] == "EXACT_EXCHANGE_MINIMUM"


def test_adaptive_execution_does_not_lift_price_edge_depth_or_cost_cap() -> None:
    cfg, _ = contract()
    cfg = deepcopy(cfg)
    cfg["entry"].update({
        "stake_mode": "BASE_CASH_OR_EXACT_MINIMUM",
        "maximum_total_cost_usd": 1.2,
        "maximum_entry_price": .5,
    })
    at = T0 + timedelta(minutes=1)
    expensive = quote("31", 30.5, 31.5, "token31", at, ask=.28, bid=.27, ask_size=100)
    policy = module.market_entry(expensive, .4, cfg, observed_at=at.isoformat())
    assert policy["status"] == "NO_ENTRY"
    assert policy["reasons"] == ["market_adaptive_total_cost_above_cap"]


@pytest.mark.parametrize(
    "mutator,reason",
    [
        (lambda row: row.update(fifth_layer_verdict="COOLING_STARTED"), "heating_not_proven"),
        (lambda row: row["candidate"].update(weather_probability=0.1), "next_degree_probability_below_floor"),
        (lambda row: row["source_authority_receipt"].update(audit_verdict="BROKEN"), "settlement_authority_not_clean"),
    ],
)
def test_signal_guards_fail_closed(mutator, reason: str) -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    row = signal(observed=at)
    mutator(row)
    arch, snap = next_generation("g1", at, rows=[row])
    state, report, _ = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    assert state["opportunities"] == {}
    assert report["last_generation_diagnostics"]["rejection_counts"][reason] == 1


def test_limit_requires_later_strict_trade_through_and_full_depth() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at)])
    state, _, _ = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    touch = quote("31", 30.5, 31.5, "token31", at + timedelta(minutes=2), ask=0.09, bid=0.08)
    arch2, snap2 = next_generation("g2", at + timedelta(minutes=2), target_quote=touch)
    state, _, _ = module.process_cycle(arch2, snap2, {}, state, cfg, cfg_hash, reference=at + timedelta(minutes=2, seconds=2))
    assert state["opportunities"]["TEST|2026-08-14"]["execution_policies"]["LIMIT_IMPROVE_ONE_TICK"]["status"] == "RESTING"
    through = quote("31", 30.5, 31.5, "token31", at + timedelta(minutes=3), ask=0.08, bid=0.07)
    arch3, snap3 = next_generation("g3", at + timedelta(minutes=3), target_quote=through)
    state, _, events = module.process_cycle(arch3, snap3, {}, state, cfg, cfg_hash, reference=at + timedelta(minutes=3, seconds=2))
    limit = state["opportunities"]["TEST|2026-08-14"]["execution_policies"]["LIMIT_IMPROVE_ONE_TICK"]
    assert limit["status"] == "FILLED"
    assert limit["fill_proof"] == "later_best_ask_strictly_below_limit_with_full_visible_depth"
    assert any(row["event"] == "limit_entry_filled" for row in events)


def test_tp_lanes_wait_for_weather_reach_then_close_independently() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at)])
    state, _, _ = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    pumped = quote("31", 30.5, 31.5, "token31", at + timedelta(minutes=2), ask=0.16, bid=0.15)
    arch2, snap2 = next_generation("g2", at + timedelta(minutes=2), target_quote=pumped)
    state, _, _ = module.process_cycle(arch2, snap2, {}, state, cfg, cfg_hash, reference=at + timedelta(minutes=2, seconds=2))
    market = state["opportunities"]["TEST|2026-08-14"]["execution_policies"]["MARKET_TAKER"]
    assert market["exit_lanes"]["TP25"]["status"] == "WAITING_TARGET_REACHED"
    reached_row = signal(generation="g3", observed=at + timedelta(minutes=3))
    reached_row["family"] = "REACHED_BUCKET_RECEIVER"
    reached_row["source_authority_receipt"] = authority(31.0)
    reached_row["candidate"]["bucket_interval_c"] = {"low": 30.5, "high": 31.5}
    arch3, snap3 = next_generation("g3", at + timedelta(minutes=3), rows=[reached_row], target_quote=pumped | {"captured_at_utc": (at + timedelta(minutes=3)).isoformat(), "capture_generation_id": "g3"})
    state, _, events = module.process_cycle(arch3, snap3, {}, state, cfg, cfg_hash, reference=at + timedelta(minutes=3, seconds=2))
    lanes = state["opportunities"]["TEST|2026-08-14"]["execution_policies"]["MARKET_TAKER"]["exit_lanes"]
    assert lanes["TP25"]["status"] == "CLOSED_TP_DEPTH_PROVEN"
    assert lanes["TP50"]["status"] == "ACTIVE"
    assert lanes["TP90"]["status"] == "ACTIVE"
    assert any(row["event"] == "target_degree_reached" for row in events)


def test_official_hold_is_separate_from_tp_and_reports_winner_concentration() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at)])
    state, _, _ = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    closeouts = {"passports": {"TEST|2026-08-14": {
        "status": "PROVEN", "source_finalized": True, "station_aligned": True,
        "date_aligned": True, "station": "TEST", "market_date": "2026-08-14",
        "official_daily_max_c": 31.0, "collected_at_utc": (at + timedelta(minutes=5)).isoformat(),
        "passport_sha256": "official",
    }}}
    arch2, snap2 = next_generation("g2", at + timedelta(minutes=5))
    state, report, _ = module.process_cycle(arch2, snap2, closeouts, state, cfg, cfg_hash, reference=at + timedelta(minutes=5, seconds=2))
    hold = state["opportunities"]["TEST|2026-08-14"]["execution_policies"]["MARKET_TAKER"]["exit_lanes"]["HOLD_OFFICIAL"]
    assert hold["status"] == "CLOSED_OFFICIAL"
    assert report["execution_lines"]["MARKET_TAKER"]["HOLD_OFFICIAL"]["closed"] == 1
    assert report["execution_lines"]["MARKET_TAKER"]["HOLD_OFFICIAL"]["largest_positive_case_usd"] > 0
    assert report["execution_lines"]["MARKET_TAKER"]["TP25"]["closed"] == 0


def test_one_station_day_and_integrity_fail_closed() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at)])
    state, _, _ = module.process_cycle(arch, snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2))
    duplicate = signal(generation="g2", observed=at + timedelta(minutes=2))
    arch2, snap2 = next_generation("g2", at + timedelta(minutes=2), rows=[duplicate])
    state, report, _ = module.process_cycle(arch2, snap2, {}, state, cfg, cfg_hash, reference=at + timedelta(minutes=2, seconds=2))
    assert len(state["opportunities"]) == 1
    assert report["last_generation_diagnostics"]["rejection_counts"]["station_day_opportunity_already_exists"] == 1
    broken = deepcopy(state)
    broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        module.validate_state(broken, cfg_hash)
    with pytest.raises(ValueError, match="contract changed"):
        module.validate_state(state, "0" * 64)


def test_closeout_only_mode_blocks_new_opportunity_without_stopping_existing_lifecycle() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    arch, snap = next_generation("g1", at, rows=[signal(observed=at)])
    state, report, events = module.process_cycle(
        arch, snap, {}, state, cfg, cfg_hash,
        reference=at + timedelta(seconds=2), new_entries_allowed=False,
    )
    assert state["opportunities"] == {}
    assert events == []
    assert state["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_CUTOFF"
    assert report["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_CUTOFF"
    assert report["last_generation_diagnostics"]["new_opportunities"] == 0
