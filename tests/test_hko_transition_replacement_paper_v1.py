from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_hko_transition_replacement_paper_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 10, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/hko_transition_replacement_paper_v1.json")


def quote(generation: str, at: datetime, target: int, *, ask: float = .28, size: float = 100) -> dict:
    return {
        "side": "YES", "bucket_label": str(target), "bucket_market_unit": target,
        "bucket_interval_c": {"low": float(target), "high": float(target + 1)},
        "token_id": f"token{target}", "capture_generation_id": generation,
        "captured_at_utc": at.isoformat(), "best_ask": ask, "best_bid": .25,
        "order_min_size": 5.0, "asks_top": [{"price": ask, "size": size}],
        "bids_top": [{"price": .25, "size": 100}], "book_hash": f"book-{generation}-{target}",
    }


def atomic(generation: str, at: datetime, target: int, q: dict | None = None) -> dict:
    return {
        "capture_generation_id": generation,
        "events": [{
            "icao": "HKO", "local_date": "2026-08-18", "event_slug": "hko-event",
            "capture_generation_id": generation, "market_ladder": [q or quote(generation, at, target)],
        }],
    }


def observation(generation: str, at: datetime, *, authorized: float, target: int) -> dict:
    return {
        "family": "CONDITIONAL_OVERSHOOT", "status": "NO_EVIDENCE",
        "reasons": ["fixed_one_dollar_not_fully_filled", "fixed_one_dollar_order_minimum_not_met"],
        "station": "HKO", "local_date": "2026-08-18", "event_slug": "hko-event",
        "capture_generation_id": generation, "observation_id": f"obs-{generation}",
        "observed_at_utc": at.isoformat(), "phase": "EXPECTED_PEAK_WINDOW",
        "fifth_layer_verdict": "HEATING_CONTINUES",
        "candidate": {
            "bucket_label": str(target), "bucket_market_unit": target,
            "bucket_interval_c": {"low": float(target), "high": float(target + 1)},
            "weather_probability": .80,
        },
        "execution_receipt": {
            "receipt_status": "NO_EVIDENCE", "token_id": f"token{target}",
            "book_hash": f"book-{generation}-{target}",
        },
        "source_authority_receipt": {
            "audit_verdict": "GREEN", "basis": "hko_official_live",
            "authorized_max_c": authorized, "source_conflict": False,
            "potential_stale_source_conflict": False,
        },
    }


def architecture(generation: str, rows: list[dict]) -> dict:
    return {"capture_generation_id": generation, "observations": rows}


def test_hko_exact_next_recovers_fixed_one_dollar_minimum_control():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    at = T0 + timedelta(minutes=1)
    row = observation("g1", at, authorized=31.5, target=32)
    candidate, reason = mod.candidate_from_observation(row, atomic("g1", at, 32)["events"][0], cfg, T0)
    assert reason == "eligible"
    assert candidate is not None
    assert candidate["entry_fill"]["shares"] == 5
    assert candidate["entry_fill"]["mode"] == "EXACT_EXCHANGE_MINIMUM"
    state, report, events = mod.process_cycle(
        architecture("g1", [row]), atomic("g1", at, 32), {}, state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    assert report["economic_station_day_risks"] == 1
    assert report["paper_legs"] == 1
    assert events[0]["event"] == "hko_transition_replacement_entry_frozen"
    assert events[0]["replacement_of_leg_id"] is None


def test_invalidated_hko_leg_allows_higher_exact_next_without_deleting_old_position():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    first_at = T0 + timedelta(minutes=1)
    first = observation("g1", first_at, authorized=28.5, target=29)
    state, _, _ = mod.process_cycle(
        architecture("g1", [first]), atomic("g1", first_at, 29), {}, state, cfg, sha,
        reference=first_at + timedelta(seconds=2),
    )
    second_at = T0 + timedelta(minutes=11)
    second = observation("g2", second_at, authorized=30.1, target=31)
    state, report, events = mod.process_cycle(
        architecture("g2", [second]), atomic("g2", second_at, 31), {}, state, cfg, sha,
        reference=second_at + timedelta(seconds=2),
    )
    assert len(state["opportunities"]) == 2
    old = state["opportunities"]["HKO|2026-08-18|token29"]
    new = state["opportunities"]["HKO|2026-08-18|token31"]
    assert old["status"] == "OPEN"
    assert old["target_invalidated_at_utc"] is not None
    assert old["selection_status"] == "SUPERSEDED_INVALIDATED"
    assert new["replacement_of_leg_id"] == old["leg_id"]
    assert report["economic_station_day_risks"] == 1
    assert report["paper_legs"] == 2
    assert report["replacement_legs"] == 1
    assert any(event["event"] == "target_degree_invalidated_by_higher_authorized_max" for event in events)
    assert any(event["event"] == "hko_transition_replacement_entry_frozen" for event in events)


def test_replacement_fails_closed_for_wrong_station_basis_tail_or_clean_active_leg():
    cfg, sha = contract()
    at = T0 + timedelta(minutes=1)
    base = observation("g1", at, authorized=31.5, target=32)
    bad_station = deepcopy(base); bad_station["station"] = "VHHH"
    candidate, reason = mod.candidate_from_observation(bad_station, atomic("g1", at, 32)["events"][0], cfg, T0)
    assert candidate is None and reason == "not_hko_station"
    bad_basis = deepcopy(base); bad_basis["source_authority_receipt"]["basis"] = "vhhh_metar"
    candidate, reason = mod.candidate_from_observation(bad_basis, atomic("g1", at, 32)["events"][0], cfg, T0)
    assert candidate is None and reason == "hko_official_basis_missing"
    tail = deepcopy(base); tail["candidate"]["bucket_market_unit"] = 33
    candidate, reason = mod.candidate_from_observation(tail, atomic("g1", at, 32)["events"][0], cfg, T0)
    assert candidate is None and reason == "target_is_not_exact_next_hko_bucket"
    active = mod.make_opportunity({
        **mod.candidate_from_observation(base, atomic("g1", at, 32)["events"][0], cfg, T0)[0]
    }, None)
    predecessor, reason = mod.replacement_predecessor([active], {"target_token_id": "token33", "target_bucket_market_unit": 33})
    assert predecessor is None and reason == "previous_leg_not_invalidated"


def test_state_integrity_and_forward_boundary_fail_closed():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    broken = deepcopy(state); broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)
    old = observation("g1", T0 - timedelta(seconds=1), authorized=31.5, target=32)
    candidate, reason = mod.candidate_from_observation(old, atomic("g1", T0, 32)["events"][0], cfg, T0)
    assert candidate is None and reason == "pre_boundary_or_invalid_clock"
