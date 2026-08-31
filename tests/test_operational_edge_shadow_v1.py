from __future__ import annotations

from copy import deepcopy
import pytest

from core.operational_edge_shadow_v1 import (
    apply_control_confirmation, build_report, create_fast_pair,
    create_fast_pair_from_divergence, new_state, seal_state,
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
        "fast_input_policy": "PROOF_ELIGIBLE_SOURCE_DIVERGENCE_FAST_OPEN_EXACT_BOOK",
        "model_card_delivery_grace_seconds": 300,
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


def divergence_event(card: dict) -> dict:
    token = card["stages"]["exact_next"]["evidence"]["token_id"]
    book = {
        "bucket": 34.0, "token_id": token, "asset_id": token,
        "book_hash": "divergence-fast-book",
        "captured_at_utc": "2026-08-21T10:10:30+00:00",
        "bids": [{"price": "0.20", "size": "10"}],
        "asks": [{"price": "0.21", "size": "10"}],
        "min_order_size": 5.0, "tick_size": 0.01,
    }
    return {
        "schema_version": "source_divergence_shadow_event_v1",
        "event_id": "divergence-rkpk-33",
        "proof_eligible": True,
        "evidence_scope": "POST_BOUNDARY_FULL_IDENTITY",
        "status": "SOURCE_DIVERGENCE_OPEN",
        "station": "RKPK", "local_date": "2026-08-21", "unit": "C",
        "fast_value": 33.0,
        "fast_first_seen_at_utc": "2026-08-21T10:10:15+00:00",
        "opened_at_utc": "2026-08-21T10:10:30+00:00",
        "source_identity": {"fast": {
            "provider": "WU", "station": "RKPK",
            "variable": "daily_max_temperature", "unit": "C",
            "local_date": "2026-08-21",
        }},
        "comparison_semantics": {
            "station": "RKPK", "local_date": "2026-08-21",
            "fast_native_value": 33.0,
        },
        "snapshots": [{
            "checkpoint": "FAST_OPEN",
            "captured_at_utc": "2026-08-21T10:10:30+00:00",
            "books": [book],
        }],
    }


def source_lead_card(card: dict, *, recorded="2026-08-21T10:10:25+00:00") -> dict:
    exact = card["stages"]["exact_next"]["evidence"]
    full = next(
        row for row in card["stages"]["value"]["evidence"]["observations"]
        if row["model_role"] == "FULL_CONTROL"
    )
    return {
        "schema_version": "source_lead_causal_model_card_v1",
        "card_id": "source-lead-card-rkpk-33",
        "station": "RKPK", "local_date": "2026-08-21",
        "official_reached": 33.0, "target": 34.0,
        "exact_token_id": exact["token_id"],
        "capture_generation_id": exact["capture_generation_id"],
        "model_recorded_at_utc": recorded,
        "model_decision_at_utc": recorded,
        "atomic_snapshot_at_utc": "2026-08-21T10:10:20+00:00",
        "probability_outputs": [deepcopy(full)],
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


def test_divergence_bridge_uses_exact_fast_open_book_and_causal_model() -> None:
    _bundle, card = pair_fixture()
    card["observer_recorded_at_utc"] = "2026-08-21T10:10:25+00:00"
    card["stages"]["value"]["evidence"]["captured_at_utc"] = "2026-08-21T10:10:25+00:00"
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(card), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31+00:00",
    )
    assert receipt_row["status"] == "PAIR_CREATED"
    pair = next(iter(state["pairs"].values()))
    assert pair["source_divergence_event_id"] == "divergence-rkpk-33"
    assert pair["fast"]["entry_book"]["book_hash"] == "divergence-fast-book"
    assert pair["exact_token_id"] == card["stages"]["exact_next"]["evidence"]["token_id"]
    assert pair["model"]["causal_at_fast_open"] is True


def test_divergence_bridge_rejects_later_model_and_never_falls_back() -> None:
    _bundle, card = pair_fixture()
    card["observer_recorded_at_utc"] = "2026-08-21T10:10:31+00:00"
    card["stages"]["value"]["evidence"]["captured_at_utc"] = "2026-08-21T10:10:31+00:00"
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(card), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:32+00:00",
    )
    assert receipt_row["reason_code"] == "FAST_CAUSAL_MODEL_CARD_IDENTITY_INVALID"
    assert state["pairs"] == {}


def test_divergence_bridge_records_missing_fast_time_model_without_pair() -> None:
    _bundle, card = pair_fixture()
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(card), None, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:16:00+00:00",
    )
    assert receipt_row["status"] == "OBSERVATION_ONLY"
    assert receipt_row["reason_code"] == "FAST_CAUSAL_MODEL_CARD_MISSING_AT_OPEN"
    assert state["pairs"] == {}


def test_divergence_bridge_accepts_exact_source_lead_card_schema() -> None:
    _bundle, canary = pair_fixture()
    causal = source_lead_card(canary)
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(canary), causal, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31+00:00",
    )
    assert receipt_row["status"] == "PAIR_CREATED"
    pair = next(iter(state["pairs"].values()))
    assert pair["card_id"] == causal["card_id"]
    assert pair["exact_token_id"] == causal["exact_token_id"]
    assert pair["model"]["causal_at_fast_open"] is True


def test_divergence_bridge_rejects_late_or_neighbor_source_lead_card() -> None:
    _bundle, canary = pair_fixture()
    late = source_lead_card(canary, recorded="2026-08-21T10:10:31+00:00")
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(canary), late, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:32+00:00",
    )
    assert receipt_row["reason_code"] == "FAST_CAUSAL_MODEL_CARD_IDENTITY_INVALID"
    assert state["pairs"] == {}

    neighbor = source_lead_card(canary)
    neighbor["exact_token_id"] = "neighbor-token"
    state, receipt_row = create_fast_pair_from_divergence(
        divergence_event(canary), neighbor, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:32+00:00",
    )
    assert receipt_row["reason_code"] == "FAST_CAUSAL_MODEL_CARD_IDENTITY_INVALID"
    assert state["pairs"] == {}
