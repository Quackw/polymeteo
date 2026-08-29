from __future__ import annotations

from copy import deepcopy
from typing import Mapping

from core.source_lead_shadow_v1 import (
    apply_official_closeout, build_report, create_signal, new_state,
    observe_market, validate_state,
)
from tests.test_operational_edge_shadow_v1 import pair_fixture
from work.run_source_lead_shadow_v1 import (
    authoritative_preceded_fast_card,
    causal_book_clock,
    fetch_signal_books,
)
import work.run_source_lead_shadow_v1 as source_lead_runner


def contract() -> dict:
    return {
        "schema_version": "source_lead_shadow_contract_v1",
        "contract_id": "TEST_SOURCE_LEAD", "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "activated_at_utc": "2026-08-21T10:00:00Z",
        "mode": "OFFICIAL_X_TO_LEADING_EXACT_X_PLUS_1",
        "allowed_leading_providers": ["WU", "METAR", "NOAA_RAW"],
        "significant_reprice_absolute": 0.10,
        "model_card_delivery_grace_seconds": 300,
        "paper_only": True, "fee_rate": 0.05,
        "safety": {key: False for key in (
            "transition_v2_influence", "official_reached_mutations", "main_owner_mutations",
            "main_position_mutations", "main_pnl_influence", "live_trading_enabled",
            "real_orders_enabled", "production_risk_enabled", "telegram_sent",
        )},
    }


def event(card: dict, *, include_target: bool = True, fast_value: float = 34.0) -> dict:
    token = card["stages"]["exact_next"]["evidence"]["token_id"]
    books = []
    if include_target:
        books.append({
            "bucket": 34.0, "token_id": token, "asset_id": token,
            "book_hash": "target34", "captured_at_utc": "2026-08-21T10:10:30+00:00",
            "best_bid": 0.20, "best_ask": 0.21,
            "bids": [{"price": "0.20", "size": "20"}],
            "asks": [{"price": "0.21", "size": "20"}],
            "min_order_size": 5, "tick_size": 0.01,
        })
    books.append({
        "bucket": 35.0, "token_id": "yes35", "asset_id": "yes35",
        "book_hash": "neighbor35", "captured_at_utc": "2026-08-21T10:10:30+00:00",
        "best_bid": 0.05, "best_ask": 0.06,
        "bids": [{"price": "0.05", "size": "20"}],
        "asks": [{"price": "0.06", "size": "20"}],
        "min_order_size": 5, "tick_size": 0.01,
    })
    return {
        "schema_version": "source_divergence_shadow_event_v1",
        "event_id": f"rkpk-leading-{fast_value}", "proof_eligible": True,
        "evidence_scope": "POST_BOUNDARY_FULL_IDENTITY", "status": "SOURCE_DIVERGENCE_OPEN",
        "station": "RKPK", "city": "Busan", "local_date": "2026-08-21", "unit": "C",
        "fast_provider": "WU", "authoritative_provider": "NOAA_WRH",
        "authoritative_value_at_open": 33.0, "fast_value": fast_value,
        "fast_first_seen_at_utc": "2026-08-21T10:10:15+00:00",
        "opened_at_utc": "2026-08-21T10:10:30+00:00",
        "source_identity": {"fast": {"provider": "WU", "station": "RKPK",
            "local_date": "2026-08-21", "variable": "daily_max_temperature", "unit": "C"}},
        "market_identity": {"contract_hash": "source-contract"},
        "snapshots": [{"checkpoint": "FAST_OPEN", "books": books}],
    }


def causal_card() -> dict:
    _bundle, card = pair_fixture()
    card["observer_recorded_at_utc"] = "2026-08-21T10:10:25+00:00"
    card["stages"]["value"]["evidence"]["captured_at_utc"] = "2026-08-21T10:10:25+00:00"
    return card


def isolated_causal_card(card: dict) -> dict:
    value = card["stages"]["value"]["evidence"]
    exact = card["stages"]["exact_next"]["evidence"]
    return {
        "schema_version": "source_lead_causal_model_card_v1",
        "card_id": "isolated-card-1", "station": "RKPK",
        "local_date": "2026-08-21", "official_reached": 33.0,
        "target": 34.0, "exact_token_id": exact["token_id"],
        "model_decision_at_utc": "2026-08-21T10:10:20+00:00",
        "model_recorded_at_utc": "2026-08-21T10:10:25+00:00",
        "capture_generation_id": exact["capture_generation_id"],
        "atomic_capture_id": "atomic-1",
        "transition_evaluation_id": "evaluation-1",
        "probability_outputs": value["observations"],
    }


def test_leading_signal_buys_official_plus_one_not_fast_plus_one() -> None:
    card = causal_card()
    state, receipt = create_signal(
        event(card), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31Z",
    )
    assert receipt["status"] == "SIGNAL_CREATED"
    signal = next(iter(state["signals"].values()))
    assert signal["official_reached"] == 33
    assert signal["leading_observation"] == 34
    assert signal["target"] == 34
    assert signal["exact_token_id"] == card["stages"]["exact_next"]["evidence"]["token_id"]
    assert signal["entry_book"]["book_hash"] == "target34"
    assert signal["entry"]["total_cost_usd"] >= 1.0
    assert signal["eligible_for_main_pnl"] is False
    validate_state(state, contract())


def test_missing_exact_target_never_falls_back_to_neighbor() -> None:
    card = causal_card()
    state, receipt = create_signal(
        event(card, include_target=False), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31Z",
    )
    assert receipt["reason_code"] == "EXACT_NEXT_MARKET_MISSING"
    assert state["signals"] == {}


def test_isolated_causal_model_card_reaches_exact_fast_book() -> None:
    legacy = causal_card()
    card = isolated_causal_card(legacy)
    state, receipt = create_signal(
        event(legacy), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31Z",
    )
    assert receipt["status"] == "SIGNAL_CREATED"
    signal = next(iter(state["signals"].values()))
    assert signal["exact_token_id"] == card["exact_token_id"]
    assert signal["entry_book"]["book_hash"] == "target34"
    assert signal["full"] == {
        "calibrated_p_next": signal["full"]["calibrated_p_next"],
        "card_id": "isolated-card-1",
        "generation_id": card["capture_generation_id"],
        "atomic_capture_id": "atomic-1",
        "transition_evaluation_id": "evaluation-1",
        "model_source": "source_lead_causal_model_card_v1",
        "formula_changed": False,
    }


def test_jump_larger_than_one_is_diagnostic_not_entry() -> None:
    card = causal_card()
    state, receipt = create_signal(
        event(card, fast_value=35.0), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31Z",
    )
    assert receipt["reason_code"] == "LEADING_JUMP_GREATER_THAN_ONE_DIAGNOSTIC_ONLY"
    assert state["signals"] == {}


def test_authoritative_card_before_fast_invalidates_stale_apparent_lead() -> None:
    row = event(causal_card())
    row["market_identity"]["event_slug"] = "highest-temperature-in-busan-on-august-21-2026"
    proof = {
        "schema_version": "source_lead_causal_model_card_v1",
        "card_id": "official-already-34", "station": "RKPK",
        "local_date": "2026-08-21",
        "event_slug": row["market_identity"]["event_slug"],
        "official_provider": "NOAA_WRH", "official_reached": 34.0,
        "target": 35.0, "exact_token_id": "yes35",
        "model_decision_at_utc": "2026-08-21T10:10:10+00:00",
        "model_recorded_at_utc": "2026-08-21T10:10:11+00:00",
    }
    assert authoritative_preceded_fast_card(row, [proof]) == proof


def test_late_or_wrong_exact_authoritative_card_does_not_invalidate_fast() -> None:
    row = event(causal_card())
    row["market_identity"]["event_slug"] = "highest-temperature-in-busan-on-august-21-2026"
    proof = {
        "schema_version": "source_lead_causal_model_card_v1",
        "card_id": "bad-proof", "station": "RKPK", "local_date": "2026-08-21",
        "event_slug": row["market_identity"]["event_slug"],
        "official_provider": "NOAA_WRH", "official_reached": 34.0,
        "target": 35.0, "exact_token_id": "yes35",
        "model_decision_at_utc": "2026-08-21T10:10:16+00:00",
        "model_recorded_at_utc": "2026-08-21T10:10:16+00:00",
    }
    assert authoritative_preceded_fast_card(row, [proof]) is None
    proof["model_decision_at_utc"] = proof["model_recorded_at_utc"] = "2026-08-21T10:10:10+00:00"
    proof["exact_token_id"] = "neighbor-token"
    assert authoritative_preceded_fast_card(row, [proof]) is None


def test_lifecycle_book_prefetch_is_exact_keyed_and_keeps_individual_failures() -> None:
    signals = [
        ("one", {"exact_token_id": "token-one"}),
        ("two", {"exact_token_id": "token-two"}),
    ]

    def fetch(token):
        if token == "token-two":
            raise RuntimeError("unavailable")
        return {"asset_id": token, "bids": [], "asks": []}

    fetched = fetch_signal_books(signals, fetch, max_workers=2)
    assert fetched["one"][0]["asset_id"] == "token-one"
    assert fetched["one"][1] is None
    assert fetched["two"][0] is None
    assert isinstance(fetched["two"][1], RuntimeError)


def test_lifecycle_uses_each_exact_books_causal_receive_clock() -> None:
    book = {
        "captured_at_utc": "2026-08-29T03:07:07.030489+00:00",
        "exchange_timestamp": None,
    }
    assert causal_book_clock(book) == book["captured_at_utc"]
    assert causal_book_clock({"captured_at_utc": "not-a-clock"}) == ""


def test_runtime_lifecycle_book_mapping_guard_is_bound() -> None:
    """Regression for the runtime-only Mapping NameError in the lifecycle loop."""
    assert source_lead_runner.Mapping is Mapping


def test_market_and_official_lags_are_separate_and_overlap_not_double_counted() -> None:
    card = causal_card()
    state, _ = create_signal(
        event(card), card, new_state(contract()), contract(),
        recorded_at_utc="2026-08-21T10:10:31Z", normal_overlap=True,
    )
    signal_id, signal = next(iter(state["signals"].items()))
    current = deepcopy(signal["entry_book"])
    current.update(best_ask=0.33, book_hash="later")
    signal = observe_market(
        signal, current, contract(), observed_at_utc="2026-08-21T10:15:30Z",
        authoritative_confirmed_at_utc="2026-08-21T10:14:15Z", fast_lead_seconds=240,
    )
    state["signals"][signal_id] = signal
    from core.source_lead_shadow_v1 import seal
    state = seal(state)
    report = build_report(state, contract(), generated_at_utc="2026-08-21T10:16:00Z")
    assert signal["operational_to_official_seconds"] == 240
    assert signal["operational_to_market_seconds"] == 315
    assert signal["official_to_market_seconds"] == 75
    assert report["overlap_with_normal"] == 1
    assert report["pnl_double_counted"] == 0


def _settlement_signal(*, station: str, target: float, shares: float, cost: float) -> dict:
    return {
        "signal_id": f"{station}-{target}",
        "station": station,
        "local_date": "2026-08-26",
        "target": target,
        "status": "CLOSED_OFFICIAL",
        "entry": {"shares": shares, "total_cost_usd": cost},
        "realized_tp_usd": None,
        "official_settlement": {
            "official_daily_max_native": 26.0,
            "target_hit": True,
            "official_hold_result_usd": shares - cost,
            "passport_sha256": "passport",
        },
    }


def _passport(station: str) -> dict:
    return {
        "status": "PROVEN",
        "source_finalized": True,
        "settlement_source_identity_status": "PROVEN",
        "station": station,
        "market_date": "2026-08-26",
        "official_daily_max_native": 26.0,
        "passport_sha256": "passport",
    }


def test_mexico_yes20_final26_is_exact_loss_and_preserves_old_receipt() -> None:
    corrected = apply_official_closeout(
        _settlement_signal(station="MMMX", target=20.0, shares=296.8, cost=1.04983),
        _passport("MMMX"),
    )
    settlement = corrected["official_settlement"]
    assert settlement["market_type"] == "EXACT"
    assert settlement["target_hit"] is False
    assert settlement["official_hold_result_usd"] == -1.04983
    assert corrected["settlement_audit_receipts"][0][
        "previous_official_settlement"
    ]["official_hold_result_usd"] == 295.75017
    assert corrected["settlement_audit_receipts"][0]["main_pnl_influence"] is False


def test_london_yes24_final26_is_exact_loss_and_exact26_is_win() -> None:
    london = apply_official_closeout(
        _settlement_signal(station="EGLC", target=24.0, shares=13.125, cost=1.04619),
        _passport("EGLC"),
    )
    assert london["official_settlement"]["target_hit"] is False
    assert london["official_settlement"]["official_hold_result_usd"] == -1.04619

    exact_winner = apply_official_closeout(
        _settlement_signal(station="EGLC", target=26.0, shares=4.0, cost=1.2),
        _passport("EGLC"),
    )
    assert exact_winner["official_settlement"]["target_hit"] is True
    assert exact_winner["official_settlement"]["official_hold_result_usd"] == 2.8


def test_official_closeout_keeps_realized_tp_separate() -> None:
    signal = _settlement_signal(station="EGLC", target=24.0, shares=13.125, cost=1.04619)
    signal.update(status="CLOSED_TP", realized_tp_usd=0.25)
    corrected = apply_official_closeout(signal, _passport("EGLC"))
    assert corrected["status"] == "CLOSED_TP"
    assert corrected["realized_tp_usd"] == 0.25
    assert corrected["official_settlement"]["official_hold_result_usd"] == -1.04619
