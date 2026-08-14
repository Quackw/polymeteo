from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import work.build_weather_execution_entry_lab_v1 as module


BASE = datetime(2026, 8, 13, 10, 0, tzinfo=timezone.utc)


def contract() -> dict:
    return json.loads((module.ROOT / "config/weather_execution_entry_lab_v1.json").read_text())


def selection(*, entry_at: datetime | None = None) -> dict:
    timestamp = entry_at or BASE + timedelta(seconds=10)
    return {
        "entry_group_id": "group-1",
        "exposure_key": "ZSSS|2026-08-13|token-yes",
        "station": "ZSSS",
        "local_date": "2026-08-13",
        "event_slug": "shanghai-2026-08-13",
        "token_id": "token-yes",
        "side": "YES",
        "bucket_label": "29",
        "entry_at_utc": timestamp.isoformat(),
        "entry_capture_generation_id": "entry-generation",
        "selector_lane": "CORE",
        "shares": 20.0,
        "entry_total_cost_usd": 1.05,
        "raw_weather_probability": 0.5,
        "calibration": {"conservative_probability": 0.3, "posterior_probability": 0.4},
        "policy_status": {
            "HOLD_OFFICIAL": {
                "status": "ACTIVE",
                "official_settlement": None,
            }
        },
        "safety": dict(module.SAFETY),
    }


def selector(*rows: dict) -> dict:
    return {
        "schema_version": module.SELECTOR_SCHEMA,
        "generated_at_utc": (BASE + timedelta(seconds=20)).isoformat(),
        "selections": list(rows),
        "safety": dict(module.SAFETY),
    }


def levels(*rows: tuple[float, float]) -> list[dict]:
    return [{"price": price, "size": size} for price, size in rows]


def atomic(
    *, captured: datetime | None = None,
    bid: float | None = 0.10,
    ask: float | None = 0.20,
    bids: list[dict] | None = None,
    asks: list[dict] | None = None,
    minimum: float = 5.0,
    probability: float = 0.5,
) -> dict:
    when = captured or BASE + timedelta(seconds=30)
    quote = {
        "token_id": "token-yes",
        "side": "YES",
        "bucket_label": "29",
        "capture_generation_id": "generation-1",
        "captured_at_utc": when.isoformat(),
        "book_hash": "book-1",
        "best_bid": bid,
        "best_ask": ask,
        "min_tick": 0.01,
        "order_min_size": minimum,
        "bids_top": bids if bids is not None else levels((0.10, 20), (0.09, 100)),
        "asks_top": asks if asks is not None else levels((0.20, 100)),
    }
    return {
        "schema_version": module.ATOMIC_SCHEMA,
        "snapshot_status": "complete",
        "capture_generation_id": "generation-1",
        "captured_at_utc": when.isoformat(),
        "events": [{
            "icao": "ZSSS",
            "local_date": "2026-08-13",
            "event_slug": "shanghai-2026-08-13",
            "capture_generation_id": "generation-1",
            "captured_at_utc": when.isoformat(),
            "source_status": "complete",
            "probability_surface": {
                "status": "available",
                "rows": [{"bucket_label": "29", "probability": probability}],
            },
            "market_ladder": [quote],
            "retained_position_quotes": [],
        }],
    }


def initialized() -> dict:
    return module.initialize_state(selector(), contract(), reference=BASE)


def run_first(*, book: dict | None = None) -> tuple[dict, dict]:
    return module.process_cycle(
        selector(selection()), book or atomic(), initialized(), contract(),
        reference=BASE + timedelta(seconds=40),
    )


def only_group(state: dict) -> dict:
    return next(iter(state["policy_groups"].values()))


def test_initialize_seeds_existing_selector_without_backfill() -> None:
    old = selection(entry_at=BASE - timedelta(minutes=1))
    state = module.initialize_state(selector(old), contract(), reference=BASE)

    assert state["processed_selector_ids"] == [module.selector_id(old)]
    assert state["policy_groups"] == {}
    assert state["activation_boundary_utc"] == BASE.isoformat()


def test_same_candidate_creates_taker_maker_and_three_leg_ladder() -> None:
    state, report = run_first()
    group = only_group(state)

    assert group["policies"]["TAKER_NOW"]["status"] == "FILLED"
    assert group["policies"]["MAKER_JOIN_BID"]["status"] == "RESTING"
    assert group["policies"]["LIMIT_LADDER"]["status"] == "RESTING"
    assert len(group["policies"]["LIMIT_LADDER"]["legs"]) == 3
    assert report["summary"]["execution_groups"] == 1
    assert report["safety"] == module.SAFETY


def test_taker_requires_full_depth_and_exchange_minimum() -> None:
    shallow = atomic(asks=levels((0.20, 10)))
    state, _ = run_first(book=shallow)
    assert only_group(state)["policies"]["TAKER_NOW"] == {
        "status": "REJECTED",
        "reason": "taker_depth_or_minimum_not_proven",
        "legs": [],
    }

    too_large_min = atomic(minimum=100.0)
    state, _ = run_first(book=too_large_min)
    assert only_group(state)["policies"]["TAKER_NOW"]["status"] == "REJECTED"


def test_maker_touch_does_not_fill_without_clearing_frozen_queue() -> None:
    state, _ = run_first()
    touched = atomic(
        captured=BASE + timedelta(seconds=80),
        bid=0.09,
        ask=0.10,
        bids=levels((0.09, 100)),
        asks=levels((0.10, 5)),
    )
    state, _ = module.process_cycle(
        selector(selection()), touched, state, contract(),
        reference=BASE + timedelta(seconds=90),
    )

    maker = only_group(state)["policies"]["MAKER_JOIN_BID"]
    assert maker["status"] == "RESTING"
    assert maker["legs"][0]["status"] == "RESTING"


def test_maker_fills_only_on_strict_trade_through() -> None:
    state, _ = run_first()
    crossed = atomic(
        captured=BASE + timedelta(seconds=80),
        bid=0.08,
        ask=0.09,
        bids=levels((0.08, 100)),
        asks=levels((0.09, 500)),
    )
    state, _ = module.process_cycle(
        selector(selection()), crossed, state, contract(),
        reference=BASE + timedelta(seconds=90),
    )

    maker = only_group(state)["policies"]["MAKER_JOIN_BID"]
    assert maker["status"] == "FILLED"
    assert maker["legs"][0]["fill_proof"] == "later_book_traded_through_limit"
    assert maker["legs"][0]["fill"]["fee_usd"] > 0


def test_unfilled_limit_expires_after_ttl() -> None:
    state, _ = run_first()
    unchanged = atomic(captured=BASE + timedelta(seconds=230))
    state, _ = module.process_cycle(
        selector(selection()), unchanged, state, contract(),
        reference=BASE + timedelta(seconds=231),
    )

    assert only_group(state)["policies"]["MAKER_JOIN_BID"]["status"] == "EXPIRED_UNFILLED"


def test_resting_limits_cancel_when_model_probability_moves_materially() -> None:
    state, _ = run_first()
    changed = atomic(captured=BASE + timedelta(seconds=80), probability=0.2)
    state, _ = module.process_cycle(
        selector(selection()), changed, state, contract(),
        reference=BASE + timedelta(seconds=90),
    )

    maker = only_group(state)["policies"]["MAKER_JOIN_BID"]
    assert maker["status"] == "CANCELLED_MODEL_PROBABILITY_DRIFT"
    assert maker["cancellation_probability"]["absolute_drift"] == 0.3


def test_resting_limits_cancel_when_fresh_evidence_disappears() -> None:
    state, _ = run_first()
    stale = atomic(captured=BASE - timedelta(minutes=10))
    state, _ = module.process_cycle(
        selector(selection()), stale, state, contract(),
        reference=BASE + timedelta(seconds=90),
    )

    maker = only_group(state)["policies"]["MAKER_JOIN_BID"]
    assert maker["status"] == "CANCELLED_EVIDENCE_UNAVAILABLE"
    assert "atomic_snapshot_stale_or_future" in maker["cancellation_reasons"]


def test_no_buyer_is_conservative_full_loss_not_no_evidence() -> None:
    state, _ = run_first()
    no_bid = atomic(
        captured=BASE + timedelta(seconds=80), bid=None,
        bids=[], asks=levels((0.20, 100)),
    )
    state, report = module.process_cycle(
        selector(selection()), no_bid, state, contract(),
        reference=BASE + timedelta(seconds=90),
    )

    taker = only_group(state)["policies"]["TAKER_NOW"]
    assert taker["mark"]["status"] == "NO_BUYER_CONSERVATIVE_ZERO"
    assert taker["mark"]["pnl_usd"] == -taker["entry_cash_after_fee_usd"]
    assert report["policy_metrics"]["TAKER_NOW"]["conservative_mark_pnl_usd"] < -10


def test_stale_or_pre_selection_book_rejects_candidate() -> None:
    old_book = atomic(captured=BASE + timedelta(seconds=5))
    state, report = run_first(book=old_book)

    assert state["policy_groups"] == {}
    assert report["recent_evaluations"][0]["status"] == "REJECTED"
    assert "quote_not_causal_after_selection" in report["recent_evaluations"][0]["reasons"]


def test_official_settlement_reprices_each_filled_policy() -> None:
    state, _ = run_first()
    current = selection()
    current["policy_status"]["HOLD_OFFICIAL"]["official_settlement"] = {
        "status": "PROVEN",
        "closed_at_utc": (BASE + timedelta(hours=6)).isoformat(),
        "payout_usd_per_share": 1.0,
    }
    state, report = module.process_cycle(
        selector(current), atomic(captured=BASE + timedelta(seconds=80)),
        state, contract(), reference=BASE + timedelta(seconds=90),
    )

    assert only_group(state)["policies"]["TAKER_NOW"]["official_close"]["pnl_usd"] > 0
    assert report["policy_metrics"]["TAKER_NOW"]["official_closes"] == 1


def test_contract_and_state_fail_closed_on_safety_or_hash_change() -> None:
    changed = deepcopy(contract())
    changed["stake_usd"] = 11
    state = initialized()
    try:
        module.validate_state(state, changed)
    except ValueError as exc:
        assert "contract changed" in str(exc)
    else:
        raise AssertionError("changed contract accepted")

    unsafe = deepcopy(state)
    unsafe["safety"]["orders_sent"] = True
    try:
        module.validate_state(unsafe, contract())
    except ValueError as exc:
        assert "safety" in str(exc)
    else:
        raise AssertionError("unsafe state accepted")
