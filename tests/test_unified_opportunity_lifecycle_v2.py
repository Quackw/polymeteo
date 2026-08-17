from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_unified_opportunity_lifecycle_v2 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 17, 10, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/unified_opportunity_lifecycle_v2.json")


def authority(maximum=30, *, observed=None, received=None, role="SETTLEMENT"):
    return {"audit_verdict": "GREEN", "source_role": role, "source_conflict": False,
            "potential_stale_source_conflict": False, "authorized_max_c": maximum,
            "authorized_max_observed_at_utc": (observed or T0).isoformat(),
            "authorized_max_received_at_utc": (received or T0 + timedelta(seconds=10)).isoformat()}


def card(token="t30", bucket=30, price=.20, at=None, strategy="s1", auth=None):
    at = at or T0 + timedelta(minutes=1)
    return {"lifecycle_id": f"life-{strategy}-{token}-{at.timestamp()}", "strategy_id": strategy,
            "station": "TEST", "local_date": "2026-08-17", "event_slug": "event", "token_id": token,
            "target_bucket_label": str(bucket), "target_bucket_interval_c": {"low": bucket-.5, "high": bucket+.5},
            "selection": {"selected_at_utc": at.isoformat(), "capture_generation_id": f"g-{at.timestamp()}",
                          "source_authority_receipt": auth or authority(bucket)},
            "execution_policies": {"MARKET": {"status": "FILLED", "entry": {
                "at_utc": at.isoformat(), "average_price": price, "shares": 10,
                "total_cost_usd": price * 10, "book_hash": f"book-{token}-{at.timestamp()}",
                "quote_captured_at_utc": at.isoformat()}}}}


def source(*cards):
    return {"schema_version": "opportunity_lifecycle_report_v1", "cards": list(cards), "safety": dict(mod.SAFETY)}


def quote(token, bid, at, size=100, *, generation=None, book_hash=None):
    return {"side": "YES", "token_id": token, "captured_at_utc": at.isoformat(), "best_bid": bid,
            "best_ask": bid+.01, "bids_top": [{"price": bid, "size": size}],
            "asks_top": [{"price": bid+.01, "size": size}],
            "capture_generation_id": generation or f"g-{at.timestamp()}",
            "book_hash": book_hash or f"q-{token}-{at.timestamp()}"}


def entry_quote(row):
    entry = row["execution_policies"]["MARKET"]["entry"]
    return quote(row["token_id"], max(.001, entry["average_price"]-.01),
                 datetime.fromisoformat(entry["quote_captured_at_utc"]),
                 generation=row["selection"]["capture_generation_id"], book_hash=entry["book_hash"])


def atomic(*quotes):
    return {"events": [{"market_ladder": list(quotes)}]}


def initialized(board=None):
    cfg, sha = contract()
    return cfg, sha, mod.initialize_state(sha, board or source(), reference=T0)


def test_initialization_baselines_existing_receipts_without_backfill():
    old = card(at=T0 - timedelta(minutes=1))
    cfg, sha = contract()
    state = mod.initialize_state(sha, source(old), reference=T0)
    state, events = mod.process_cycle(source(old), atomic(), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    assert not state["events"]
    assert not events


def test_one_event_owner_and_immutable_receipt():
    cfg, sha, state = initialized()
    row = card()
    state, events = mod.process_cycle(source(row), atomic(entry_quote(row)), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    assert len(state["events"]) == 1
    assert next(iter(state["receipts"].values()))["decision"] == "ACCEPTED_NEW_POSITION"
    original = deepcopy(state["receipts"])
    state, _ = mod.process_cycle(source(row), atomic(entry_quote(row)), {}, state, cfg, sha, reference=T0+timedelta(minutes=3))
    assert state["receipts"] == original


def test_operational_source_cannot_open_position():
    cfg, sha, state = initialized()
    row = card(auth=authority(role="OPERATIONAL"))
    state, _ = mod.process_cycle(source(row), atomic(entry_quote(row)), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    assert not state["events"]
    assert state["last_diagnostics"]["rejection_counts"] == {"settlement_authority_or_source_role_not_clean": 1}


def test_bottom_entry_requires_arrival_lag_proof():
    cfg, sha, state = initialized()
    bad_auth = authority(); bad_auth.pop("authorized_max_received_at_utc")
    row = card(price=.08, auth=bad_auth)
    state, _ = mod.process_cycle(source(row), atomic(entry_quote(row)), {}, state, cfg, sha,
                                 reference=T0+timedelta(minutes=2))
    assert not state["events"]
    assert state["last_diagnostics"]["rejection_counts"] == {"arrival_lag_proof_missing": 1}


def test_causal_upgrade_closes_old_before_opening_replacement():
    cfg, sha, state = initialized()
    first = card(token="t30", bucket=30, at=T0+timedelta(minutes=1))
    state, _ = mod.process_cycle(source(first), atomic(entry_quote(first)), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    second = card(token="t31", bucket=31, at=T0+timedelta(minutes=3), strategy="s2", auth=authority(31))
    q = quote("t30", .18, T0+timedelta(minutes=3, seconds=1))
    state, events = mod.process_cycle(source(first, second), atomic(q, entry_quote(second)), {}, state, cfg, sha,
                                      reference=T0+timedelta(minutes=4))
    position = next(iter(state["events"].values()))
    assert position["token_id"] == "t31"
    assert len(position["upgrade_history"]) == 1
    assert [row["event"] for row in state["capital_ledger"]][-2:] == [
        "CAPITAL_CLOSED_FOR_UPGRADE", "CAPITAL_OPENED_AFTER_UPGRADE"]
    assert events[-1]["event"] == "position_causally_upgraded"


def test_upgrade_fails_closed_without_full_old_exit_depth():
    cfg, sha, state = initialized()
    first = card(token="t30", bucket=30, at=T0+timedelta(minutes=1))
    state, _ = mod.process_cycle(source(first), atomic(entry_quote(first)), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    second = card(token="t31", bucket=31, at=T0+timedelta(minutes=3), strategy="s2", auth=authority(31))
    state, _ = mod.process_cycle(source(first, second), atomic(quote("t30", .18, T0+timedelta(minutes=4), size=1), entry_quote(second)),
                                 {}, state, cfg, sha, reference=T0+timedelta(minutes=4))
    assert next(iter(state["events"].values()))["token_id"] == "t30"
    assert state["last_diagnostics"]["rejection_counts"] == {"upgrade_old_position_full_exit_not_proven": 1}


def test_tp_tranches_decrement_shared_position_once_each():
    cfg, sha, state = initialized()
    row = card(price=.20)
    state, _ = mod.process_cycle(source(row), atomic(entry_quote(row)), {}, state, cfg, sha, reference=T0+timedelta(minutes=2))
    q = quote("t30", .50, T0+timedelta(minutes=3))
    state, events = mod.process_cycle(source(row), atomic(q), {}, state, cfg, sha, reference=T0+timedelta(minutes=3))
    position = next(iter(state["events"].values()))
    assert position["remaining_shares"] == pytest.approx(2.5)
    assert [event["lane"] for event in events] == ["TP25", "TP50", "TP90"]
    state, events = mod.process_cycle(source(row), atomic(q), {}, state, cfg, sha, reference=T0+timedelta(minutes=4))
    assert next(iter(state["events"].values()))["remaining_shares"] == pytest.approx(2.5)
    assert not events


def test_report_keeps_official_tp_and_mark_separate():
    cfg, sha, state = initialized()
    report = mod.build_report(state, reference=T0)
    assert report["official_settlement"]["pnl_usd"] == 0
    assert report["realized_paper_tp"]["not_added_to_official"] is True
    assert report["open_mark"]["pnl_usd"] is None
    assert report["profit_proven"] is False
