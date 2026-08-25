from __future__ import annotations

from copy import deepcopy
import pytest

from core.operational_edge_shadow_v1 import (
    apply_control_confirmation, build_report, create_fast_pair, new_state, seal_state,
)
from core.transition_canary_readiness_v2 import build_canary1_card
from tests.test_transition_canary_readiness_v2 import (
    executable_bundle, execution_contract, heating_decision, receipt,
    registry_with_value_policy, value_policy,
)


def contract() -> dict:
    return {
        "schema_version": "operational_edge_shadow_contract_v1",
        "contract_id": "TEST_OPERATIONAL_EDGE",
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "activated_at_utc": "2026-08-21T10:00:00Z",
        "mode": "FORWARD_ONLY_FAST_VS_STRICT_CONTROL",
        "independent_sample_policy": "FIRST_VALID_PAIR_PER_STATION_DAY",
        "model_policy": "FREEZE_FAST_CARD_MODEL_FOR_BOTH_BRANCHES",
        "control_book_policy": "FETCH_NEW_EXACT_TOKEN_BOOK_AT_STRICT_CONFIRMATION_NO_FALLBACK",
        "paper_only": True, "fee_rate": 0.05,
        "safety": {
            "main_owner_mutations": False, "main_position_mutations": False,
            "main_pnl_influence": False, "owner_blocked_shadow_influence": False,
            "live_trading_enabled": False, "real_orders_enabled": False,
            "production_risk_enabled": False, "telegram_sent": False,
        },
    }


def pair_fixture():
    bundle = executable_bundle(fee=0.04)
    bundle["request"].update({
        "source_first_seen_at_utc": "2026-08-21T10:10:15Z",
        "source_first_seen_status": "PROVEN",
    })
    role = bundle["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role["captured_at_utc"] = "2026-08-21T10:10:20Z"
    scored = receipt(bundle)
    card = build_canary1_card(
        bundle, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(bundle, scored)],
        execution_contract=execution_contract(), value_policy=value_policy(),
    )
    return bundle, card


def control_book(token="busan-yes34-token", captured="2026-08-21T10:15:05Z"):
    return {
        "token_id": token, "asset_id": token, "market": "busan",
        "book_hash": "control-book", "captured_at_utc": captured,
        "bids": [{"price": "0.23", "size": "10"}],
        "asks": [{"price": "0.24", "size": "10"}],
        "min_order_size": "5", "tick_size": "0.01",
    }


def strict(maximum=33.0, *, finalized=False):
    return {
        "icao": "RKPK", "target_local_date": "2026-08-21",
        "source_summary_max_native": maximum, "source_summary_unit": "C",
        "source_confirmed_intraday": maximum >= 33,
        "native_market_unit_preserved": True, "finalized": finalized,
        "fetched_at_utc": "2026-08-21T10:15:00Z", "confirm_status": "PROVEN",
    }


def test_fast_and_control_keep_distinct_causal_books_and_compute_lead() -> None:
    bundle, card = pair_fixture()
    state, receipt_row = create_fast_pair(
        card, bundle, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:30Z",
    )
    assert receipt_row["status"] == "PAIR_CREATED"
    pair = next(iter(state["pairs"].values()))
    assert pair["fast"]["entry_book"]["book_hash"] == "book-1"
    updated = apply_control_confirmation(
        pair, strict(), control_book(), contract(),
        recorded_at_utc="2026-08-21T10:15:05Z",
    )
    assert updated["control"]["entry_book"]["book_hash"] == "control-book"
    assert updated["control"]["entry_book"]["token_id"] == pair["exact_token_id"]
    assert updated["lead_time_seconds"] == 285
    assert updated["entry_price_advantage"] == pytest.approx(0.04)


def test_control_never_falls_back_and_transient_missing_book_retries() -> None:
    bundle, card = pair_fixture()
    state, _ = create_fast_pair(card, bundle, new_state(contract()), contract(), recorded_at_utc="2026-08-21T10:10:30Z")
    pair = next(iter(state["pairs"].values()))
    waiting = apply_control_confirmation(pair, strict(), None, contract(), recorded_at_utc="2026-08-21T10:15:05Z")
    assert waiting["control"]["status"] == "WAITING_CONTROL_BOOK"
    wrong = apply_control_confirmation(waiting, strict(), control_book(token="neighbor"), contract(), recorded_at_utc="2026-08-21T10:16:05Z")
    assert wrong["control"]["status"] == "NO_ENTRY"
    assert wrong["control"]["reason_code"] == "CONTROL_EXACT_BOOK_IDENTITY_INVALID"
    assert wrong["control"]["entry"] is None


def test_fast_unconfirmed_and_station_day_independence_are_visible() -> None:
    bundle, card = pair_fixture()
    state, _ = create_fast_pair(card, bundle, new_state(contract()), contract(), recorded_at_utc="2026-08-21T10:10:30Z")
    pair_id = next(iter(state["pairs"]))
    state["pairs"][pair_id] = apply_control_confirmation(
        state["pairs"][pair_id], strict(32.0, finalized=True), None, contract(),
        recorded_at_utc="2026-08-22T00:00:00Z",
    )
    state = seal_state(state)
    report = build_report(state, contract(), generated_at_utc="2026-08-22T00:01:00Z")
    assert report["station_days"] == 1
    assert report["fast_unconfirmed"] == 1
    assert report["status"] == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
    assert report["health"]["main_pnl_mutations"] == 0


def test_generation_or_token_mismatch_rejects_fast_pair_without_fallback() -> None:
    bundle, card = pair_fixture()
    broken = deepcopy(bundle)
    broken["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]["token_id"] = "neighbor"
    state, receipt_row = create_fast_pair(card, broken, new_state(contract()), contract(), recorded_at_utc="2026-08-21T10:10:30Z")
    assert receipt_row["status"] == "REJECTED"
    assert state["pairs"] == {}
