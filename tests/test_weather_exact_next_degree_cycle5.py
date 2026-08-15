from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from work import build_weather_exact_next_degree_cycle5 as mod


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/weather_exact_next_degree_cycle5.json")


def quote(label: str, low: float, high: float, token: str, generation: str, when: datetime, *, ask: float = 0.1, bid: float = 0.08):
    return {
        "side": "YES", "bucket_label": label, "bucket_market_unit": float(label),
        "bucket_interval_c": {"low": low, "high": high}, "token_id": token,
        "capture_generation_id": generation, "captured_at_utc": when.isoformat(),
        "best_ask": ask, "best_bid": bid, "min_tick": 0.01, "order_min_size": 5.0,
        "book_hash": f"book-{token}-{generation}",
        "asks_top": [{"price": ask, "size": 20.0}],
        "bids_top": [{"price": bid, "size": 20.0}],
        "fill_1usd": {"fully_filled": True, "shares": 1.0 / ask, "cost_usd": 1.0, "avg_price": ask},
    }


def atomic(generation: str, when: datetime, *, proof_status: str = "PROVEN"):
    return {
        "schema_version": mod.engine.ATOMIC_SCHEMA,
        "snapshot_status": "complete", "capture_generation_id": generation,
        "captured_at_utc": when.isoformat(),
        "events": [{
            "capture_generation_id": generation, "icao": "TEST", "local_date": "2026-08-15",
            "event_slug": "test-event",
            "market_ladder": [
                quote("30", 29.5, 30.5, "token30", generation, when, ask=0.8, bid=0.79),
                quote("31", 30.5, 31.5, "token31", generation, when),
            ],
            "retained_position_quotes": [],
            "weather": {"wu_intraday_settlement_station_observation": {
                "status": proof_status, "rejection_reasons": [] if proof_status == "PROVEN" else ["stale"],
                "capture_generation_id": generation, "settlement_source_identity_status": "PROVEN",
                "all_observations_retained": True, "station": "TEST", "local_date": "2026-08-15",
                "native_unit": "C", "station_day_max_native": 30.0,
                "station_day_high_water_evidence": {"station": "TEST", "local_date": "2026-08-15", "native_unit": "C"},
            }},
        }],
        "safety": {
            "paper_only": True, "decision_influence": False, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }


def signal(generation: str, when: datetime):
    return {
        "family": "CONDITIONAL_OVERSHOOT", "station": "TEST", "local_date": "2026-08-15",
        "event_slug": "test-event", "capture_generation_id": generation,
        "observation_id": f"signal-{generation}", "observed_at_utc": when.isoformat(),
        "phase": "EXPECTED_PEAK_WINDOW", "fifth_layer_verdict": "HEATING_CONTINUES",
        "status": "PROVEN", "reasons": [],
        "source_authority_receipt": {
            "audit_verdict": "GREEN", "authorized_max_c": 30.0,
            "source_conflict": False, "potential_stale_source_conflict": False,
        },
        "candidate": {
            "bucket_label": "31", "bucket_market_unit": 31.0,
            "bucket_interval_c": {"low": 30.5, "high": 31.5}, "weather_probability": 0.4,
        },
        "execution_receipt": {"token_id": "token31"},
    }


def architecture(generation: str, when: datetime, rows=()):
    return {
        "schema_version": mod.engine.ARCHITECTURE_SCHEMA,
        "capture_generation_id": generation, "generated_at_utc": (when + timedelta(seconds=1)).isoformat(),
        "observations": list(rows), "safety": dict(mod.SAFETY),
    }


def test_cycle5_contract_is_new_non_additive_cohort():
    cfg, _ = contract()
    assert cfg["cohort_id"] == mod.COHORT_ID
    assert cfg["entry"]["requires_exact_next_listed_bucket"] is True
    assert cfg["entry"]["requires_proven_same_generation_settlement_high_water"] is True
    assert "weather_reprice_strategy_lab_cycle4" in cfg["reporting"]["not_additive_with"]
    assert cfg["safety"] == mod.SAFETY


def test_initialize_baselines_without_importing_v1_opportunities():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), atomic("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    assert state["schema_version"] == mod.STATE_SCHEMA
    assert state["cohort_id"] == mod.COHORT_ID
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CYCLE5_FORWARD_ONLY"


def test_cycle5_opens_only_exact_next_with_proven_same_generation_high_water():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), atomic("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), atomic("g1", at), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    assert list(state["opportunities"]) == ["TEST|2026-08-15"]
    opportunity = state["opportunities"]["TEST|2026-08-15"]
    assert opportunity["target_bucket_label"] == "31"
    assert opportunity["cycle_id"] == "cycle5"
    assert opportunity["execution_policies"]["MARKET_TAKER"]["status"] == "FILLED"
    assert report["cycle_id"] == "cycle5"
    assert report["aggregation_contract"]["cross_strategy_totals_forbidden"] is True
    assert events[0]["cycle_id"] == "cycle5"


def test_unproven_or_mismatched_settlement_high_water_rejects_locally():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), atomic("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    at = T0 + timedelta(minutes=1)
    state, report, _ = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), atomic("g1", at, proof_status="NO_EVIDENCE"),
        {}, state, cfg, sha, reference=at + timedelta(seconds=2),
    )
    assert state["opportunities"] == {}
    assert report["last_generation_diagnostics"]["cycle5_gate_rejection_counts"] == {
        "settlement_high_water_not_proven": 1,
    }

    row = signal("g2", at + timedelta(minutes=1))
    snap = atomic("g2", at + timedelta(minutes=1))
    snap["events"][0]["weather"]["wu_intraday_settlement_station_observation"]["capture_generation_id"] = "g1"
    state, report, _ = mod.process_cycle(
        architecture("g2", at + timedelta(minutes=1), [row]), snap, {}, state, cfg, sha,
        reference=at + timedelta(minutes=1, seconds=2),
    )
    assert state["opportunities"] == {}
    assert report["last_generation_diagnostics"]["cycle5_gate_rejection_counts"] == {
        "settlement_high_water_generation_mismatch": 1,
    }


def test_cycle5_state_integrity_fails_closed():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), atomic("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    broken = deepcopy(state)
    broken["entry_mode"] = "LEGACY"
    try:
        mod._validate_state(broken, sha)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered Cycle 5 state must fail closed")


def test_cycle5_v1_closeout_only_does_not_open_new_opportunities():
    cfg, sha = contract()
    state = mod.initialize_state(architecture("g0", T0), atomic("g0", T0), cfg, sha, reference=T0 + timedelta(seconds=2))
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", at, [signal("g1", at)]), atomic("g1", at), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2), new_entries_allowed=False,
    )
    assert state["opportunities"] == {}
    assert state["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_V1_CUTOFF"
    assert report["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_V1_CUTOFF"
    assert report["last_generation_diagnostics"]["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_V1_CUTOFF"
    assert events == []
