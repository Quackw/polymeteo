from datetime import datetime, timedelta, timezone
from pathlib import Path

from work import build_single_owner_replacement_v1 as mod


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 19, 6, tzinfo=timezone.utc)


def authority(maximum):
    return {
        "audit_verdict": "GREEN", "source_role": "SETTLEMENT",
        "source_conflict": False, "potential_stale_source_conflict": False,
        "authorized_max_c": maximum,
        "authorized_max_observed_at_utc": T0.isoformat(),
        "authorized_max_received_at_utc": (T0 + timedelta(seconds=10)).isoformat(),
    }


def card(token, bucket, at, *, slug):
    return {
        "lifecycle_id": f"life-{token}", "strategy_id": "causal_transaction_orchestrator_v1",
        "station": "WSSS", "local_date": "2026-08-19", "event_slug": slug,
        "token_id": token, "target_bucket_label": str(bucket),
        "target_bucket_interval_c": {"low": bucket - .5, "high": bucket + .5},
        "selection": {"capture_generation_id": f"g-{token}", "source_authority_receipt": authority(bucket)},
        "execution_policies": {"ADAPTIVE_MINIMUM_AFTER_WEATHER_SELECTION": {
            "status": "FILLED", "entry": {
                "at_utc": at.isoformat(), "average_price": .2, "shares": 5,
                "total_cost_usd": 1.05, "book_hash": f"book-{token}",
                "quote_captured_at_utc": at.isoformat(),
            }
        }},
    }


def quote(token, bid, at, *, generation, book_hash):
    return {"token_id": token, "side": "YES", "captured_at_utc": at.isoformat(),
            "capture_generation_id": generation, "book_hash": book_hash,
            "best_bid": bid, "best_ask": .2, "bids_top": [{"price": bid, "size": 20}],
            "asks_top": [{"price": .2, "size": 20}]}


def source(*cards):
    return {"schema_version": "opportunity_lifecycle_report_v1", "cards": list(cards),
            "safety": dict(mod.owner.SAFETY)}


def test_different_event_slugs_still_share_one_station_day_owner():
    contract, sha = mod.load_contract(ROOT / "config/single_owner_replacement_v1.json")
    state = mod.owner.initialize_state(sha, source(), reference=T0, contract=contract)
    first = card("t32", 32, T0 + timedelta(minutes=1), slug="event-a")
    q1 = quote("t32", .19, T0 + timedelta(minutes=1), generation="g-t32", book_hash="book-t32")
    state, _ = mod.owner.process_cycle(
        source(first), {"events": [{"market_ladder": [q1]}]}, {}, state, contract, sha,
        reference=T0 + timedelta(minutes=2),
    )
    second = card("t33", 33, T0 + timedelta(minutes=3), slug="event-b")
    q_old = quote("t32", .18, T0 + timedelta(minutes=3), generation="g-old", book_hash="old")
    q2 = quote("t33", .19, T0 + timedelta(minutes=3), generation="g-t33", book_hash="book-t33")
    state, events = mod.owner.process_cycle(
        source(first, second), {"events": [{"market_ladder": [q_old, q2]}]}, {}, state, contract, sha,
        reference=T0 + timedelta(minutes=4),
    )

    assert list(state["events"]) == ["WSSS|2026-08-19"]
    position = state["events"]["WSSS|2026-08-19"]
    assert position["token_id"] == "t33"
    assert len(position["upgrade_history"]) == 1
    assert [row["event"] for row in state["capital_ledger"]][-2:] == [
        "CAPITAL_CLOSED_FOR_UPGRADE", "CAPITAL_OPENED_AFTER_UPGRADE",
    ]
    assert events[-1]["event"] == "position_causally_upgraded"


def test_closeout_mode_cannot_admit_new_station_day():
    contract, sha = mod.load_contract(ROOT / "config/single_owner_replacement_v1.json")
    state = mod.owner.initialize_state(sha, source(), reference=T0, contract=contract)
    row = card("t32", 32, T0 + timedelta(minutes=1), slug="event")
    q = quote("t32", .19, T0 + timedelta(minutes=1), generation="g-t32", book_hash="book-t32")
    state, events = mod.owner.process_cycle(
        source(row), {"events": [{"market_ladder": [q]}]}, {}, state, contract, sha,
        reference=T0 + timedelta(minutes=2), new_entries_allowed=False,
    )
    assert state["events"] == {}
    assert events == []
