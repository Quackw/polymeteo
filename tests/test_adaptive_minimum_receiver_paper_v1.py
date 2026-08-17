from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_adaptive_minimum_receiver_paper_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 17, 10, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/adaptive_minimum_receiver_paper_v1.json")


def quote(generation: str, at: datetime, *, ask: float = .28, size: float = 100) -> dict:
    return {
        "side": "YES", "bucket_label": "34", "bucket_market_unit": 34,
        "bucket_interval_c": {"low": 33.5, "high": 34.5}, "token_id": "token34",
        "capture_generation_id": generation, "captured_at_utc": at.isoformat(),
        "best_ask": ask, "best_bid": .25, "order_min_size": 5.0,
        "asks_top": [{"price": ask, "size": size}],
        "bids_top": [{"price": .25, "size": 100}],
        "book_hash": f"book-{generation}",
    }


def atomic(generation: str, at: datetime, q: dict | None = None) -> dict:
    return {
        "capture_generation_id": generation,
        "events": [{"icao": "TEST", "local_date": "2026-08-17", "event_slug": "event", "capture_generation_id": generation, "market_ladder": [q or quote(generation, at)]}],
    }


def observation(generation: str, at: datetime) -> dict:
    return {
        "family": "ADAPTIVE_MINIMUM_RECEIVER", "status": "PROVEN", "reasons": [],
        "station": "TEST", "local_date": "2026-08-17", "event_slug": "event",
        "capture_generation_id": generation, "observation_id": f"obs-{generation}",
        "observed_at_utc": at.isoformat(),
        "candidate": {"bucket_label": "34", "bucket_market_unit": 34, "bucket_interval_c": {"low": 33.5, "high": 34.5}, "weather_probability": .40},
        "execution_receipt": {"receipt_status": "PROVEN", "token_id": "token34", "book_hash": f"book-{generation}"},
        "source_authority_receipt": {"audit_verdict": "GREEN", "authorized_max_c": 34.0, "source_conflict": False, "potential_stale_source_conflict": False},
    }


def architecture(generation: str, rows: list[dict]) -> dict:
    return {"capture_generation_id": generation, "observations": rows}


def test_forward_boundary_and_exact_minimum_entry():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    at = T0 + timedelta(minutes=1)
    state, report, events = mod.process_cycle(
        architecture("g1", [observation("g1", at)]), atomic("g1", at), {},
        state, cfg, sha, reference=at + timedelta(seconds=2),
    )
    opportunity = state["opportunities"]["TEST|2026-08-17"]
    policy = opportunity["execution_policies"]["ADAPTIVE_MINIMUM_MARKET"]
    assert policy["status"] == "FILLED"
    assert policy["shares"] == 5
    assert policy["entry_cash_usd"] == pytest.approx(1.4)
    assert policy["fill_mode"] == "EXACT_EXCHANGE_MINIMUM"
    assert report["execution_line"]["entry_capital_usd"] > 1.4
    assert events[0]["event"] == "adaptive_minimum_receiver_entry_frozen"


def test_old_rows_depth_cap_and_authority_remain_blocked():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    old = observation("g1", T0 - timedelta(seconds=1))
    candidate, reason = mod.candidate_from_observation(old, atomic("g1", T0)["events"][0], cfg, T0)
    assert candidate is None and reason == "pre_boundary_or_invalid_clock"

    at = T0 + timedelta(minutes=1)
    row = observation("g1", at)
    shallow = quote("g1", at, size=4)
    candidate, reason = mod.candidate_from_observation(row, atomic("g1", at, shallow)["events"][0], cfg, T0)
    assert candidate is None and reason == "adaptive_minimum_not_fully_filled"

    bad = deepcopy(row)
    bad["source_authority_receipt"]["source_conflict"] = True
    candidate, reason = mod.candidate_from_observation(bad, atomic("g1", at)["events"][0], cfg, T0)
    assert candidate is None and reason == "settlement_authority_not_clean"


def test_state_integrity_and_contract_cap_fail_closed():
    cfg, sha = contract()
    state = mod.initialize_state(sha, architecture("g0", []), reference=T0)
    broken = deepcopy(state); broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)
    bad = deepcopy(cfg); bad["entry"]["maximum_total_cost_usd"] = 6
    path = ROOT / "tests/.adaptive-minimum-bad-contract.json"
    try:
        mod.engine.atomic_json(path, bad)
        with pytest.raises(ValueError, match="capital bounds"):
            mod.load_contract(path)
    finally:
        path.unlink(missing_ok=True)
