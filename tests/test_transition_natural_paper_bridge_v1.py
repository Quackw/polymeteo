from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from core.transition_canary_readiness_v2 import build_canary1_card
from core.transition_natural_paper_bridge_v1 import (
    build_proof_accounting, new_state, process_card, process_lifecycle_event,
    run_disabled_canaries,
)
from tests.test_transition_canary_readiness_v2 import (
    executable_bundle, execution_contract, heating_decision, receipt,
    registry_with_value_policy, value_policy,
)


ROOT = Path(__file__).resolve().parents[1]


def disabled_contract() -> dict:
    return json.loads((ROOT / "config/transition_v2_natural_paper_bridge_v1.json").read_text())


def active_contract() -> dict:
    value = disabled_contract()
    value.update({
        "contract_id": "TEST_ACTIVE_SINGLE_NATURAL_CANARY",
        "status": "ACTIVE_SINGLE_NATURAL_CANARY",
        "activated_at_utc": "2026-08-21T00:00:00Z",
    })
    value["safety"].update({
        "activation_allowed": True,
        "owner_creation_allowed": True,
        "paper_entry_allowed": True,
    })
    return value


def multi_contract() -> dict:
    value = active_contract()
    value.update({
        "contract_id": "TEST_ACTIVE_MULTI_STATION_DAY",
        "status": "ACTIVE_MULTI_STATION_DAY",
        "maximum_new_positions": None,
        "portfolio_mode": "INDEPENDENT_STATION_DAY",
        "single_canary_proof_id": "TEST_PROVEN_SINGLE_NATURAL_CANARY",
    })
    return value


def proven_card() -> dict:
    bundle = executable_bundle()
    scored = receipt(bundle)
    return build_canary1_card(
        bundle, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(bundle, scored)],
        execution_contract=execution_contract(), value_policy=value_policy(),
    )


def distinct_card(index: int, *, station: str | None = None, date: str | None = None) -> dict:
    card = proven_card()
    station = station or f"T{index:03d}"
    date = date or f"2026-08-{21 + index:02d}"
    request_id = f"request-{index}"
    token = f"token-{index}"
    book_hash = f"book-{index}"
    card.update({
        "canary_card_id": f"card-{index}", "station": station,
        "market_date": date, "source_request_id": request_id,
    })
    card["stages"]["operator_card"]["evidence"].update({
        "station": station, "market_date": date,
    })
    card["stages"]["source"]["evidence"]["source_request_id"] = request_id
    card["stages"]["reached"]["evidence"]["reached_event_id"] = request_id
    card["stages"]["exact_next"]["evidence"].update({
        "token_id": token, "book_hash": book_hash,
    })
    card["stages"]["book"]["evidence"].update({
        "token_id": token, "book_hash": book_hash,
    })
    return card


def lifecycle_event(position: dict, event_id: str, event_type: str, **extra: object) -> dict:
    return {
        "event_id": event_id, "event_type": event_type,
        "position_id": position["position_id"], "owner_id": position["owner_id"],
        "token_id": position["token_id"], "at_utc": "2026-08-24T10:00:00Z",
        "proof_status": "PROVEN_EXISTING_PAPER_LIFECYCLE", **extra,
    }


def proof_exclusions(position_id: str) -> dict:
    return {
        "schema_version": "transition_v2_paper_proof_exclusions_v1",
        "contract_id": "TEST_ADJACENT_PROOF_EXCLUSIONS",
        "status": "FROZEN_PROOF_ONLY",
        "positions": [{
            "position_id": position_id,
            "eligible_for_strategy_profit_proof": False,
            "reason_code": "PNEXT_TARGET_NOT_ADJACENT",
        }],
        "safety": {
            "paper_state_rewritten": False,
            "lifecycle_changed": False,
            "trading_logic_changed": False,
        },
    }


def evidence_classification_contract() -> dict:
    return {
        "schema_version": "transition_v2_paper_evidence_classification_v1",
        "contract_id": "TEST_PAPER_EVIDENCE_CLASSIFICATION",
        "status": "ACTIVE_REPORT_ONLY",
        "paper_state_rewritten": False,
        "lifecycle_activation_boundary_utc": "2026-08-25T00:07:00Z",
        "minimum_1usd_activation_boundary_utc": "2026-08-25T18:29:59Z",
        "activation_batch_window_seconds": 300,
        "maximum_lifecycle_observation_gap_seconds": 600,
        "minimum_strict_tp_for_profit_claim": 3,
        "safety": {
            "trading_logic_changed": False,
            "entry_changed": False,
            "tp_changed": False,
            "live_trading_enabled": False,
            "real_orders_enabled": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def entered_position(index: int, entry_at: str) -> tuple[dict, dict]:
    card = distinct_card(index)
    card["stages"]["book"]["evidence"]["captured_at_utc"] = entry_at
    state, _ = process_card(card, new_state(), multi_contract())
    return state, next(iter(state["positions"].values()))


def close_position(state: dict, position: dict, *, exit_at: str, event_id: str) -> dict:
    event = lifecycle_event(
        position, event_id, "TP_EXIT", net_executable_proceeds_usd=1.40,
        evidence={
            "book_hash": f"exit-{event_id}",
            "book_captured_at_utc": exit_at,
            "levels_used": [{"price": 0.28, "shares": 5.0}],
        },
    )
    event["at_utc"] = exit_at
    state, receipt_row = process_lifecycle_event(event, state, multi_contract())
    assert receipt_row["status"] == "PROVEN"
    return state


def test_repository_contract_is_disabled_and_cannot_create_owner_or_position() -> None:
    state, receipt_row = process_card(proven_card(), new_state(), disabled_contract())
    assert receipt_row["reason_code"] == "ACTIVATION_DISABLED"
    assert receipt_row["economic_action"] == "NONE"
    assert state["owners"] == {}
    assert state["positions"] == {}


def test_two_disabled_canaries_prove_zero_economic_mutation() -> None:
    first = proven_card()
    second = deepcopy(first)
    second["canary_card_id"] = "second-card"
    result = run_disabled_canaries([first, second], disabled_contract())
    assert result["status"] == "PROVEN"
    assert result["owner_mutations"] == 0
    assert result["paper_position_mutations"] == 0


def test_explicit_test_activation_creates_one_full_control_paper_owner() -> None:
    state, receipt_row = process_card(proven_card(), new_state(), active_contract())
    assert receipt_row["status"] == "ENTRY"
    assert receipt_row["economic_action"] == "PAPER_ONLY"
    assert len(state["owners"]) == len(state["positions"]) == 1
    position = next(iter(state["positions"].values()))
    assert position["model_role"] == "FULL_CONTROL"
    assert position["comparison_economic_influence"] is False
    assert position["token_id"] == "busan-yes34-token"
    assert position["book_hash"] == "book-1"
    assert position["entry_total_cost_usd"] == 1.04
    assert position["realized_paper_tp_usd"] is None
    assert position["open_mark_usd"] is None
    assert position["official_settlement"] is None


def test_simplified_pass_never_rescues_rejected_full_control() -> None:
    card = proven_card()
    rows = card["stages"]["value"]["evidence"]["observations"]
    next(row for row in rows if row["model_role"] == "FULL_CONTROL")["value_status"] = "REJECTED_PRICE_NO_EDGE"
    state, receipt_row = process_card(card, new_state(), active_contract())
    assert receipt_row["reason_code"] == "FULL_CONTROL_VALUE_REJECTED"
    assert state["owners"] == {}


def test_generation_or_book_identity_mismatch_has_no_fallback() -> None:
    card = proven_card()
    card["stages"]["book"]["evidence"]["capture_generation_id"] = "other"
    state, receipt_row = process_card(card, new_state(), active_contract())
    assert receipt_row["reason_code"] == "CAUSAL_BOOK_IDENTITY_MISMATCH"
    assert state["positions"] == {}


def test_bridge_defense_rejects_forged_sub_one_dollar_execution() -> None:
    card = proven_card()
    execution = card["stages"]["execution"]["evidence"]
    execution.update({
        "shares": 5.0,
        "average_ask": 0.06,
        "gross_book_cost_usd": 0.30,
        "venue_minimum_shares": 5.0,
        "safe_minimum_contract": "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
    })
    card["stages"]["fee"]["evidence"].update({
        "fee_usd": 0.0141,
        "total_cost_after_fee_usd": 0.3141,
    })

    state, receipt_row = process_card(card, new_state(), active_contract())
    assert receipt_row["status"] == "REJECTED"
    assert receipt_row["reason_code"] == "INSUFFICIENT_DEPTH_FOR_MIN_1USD"
    assert state["owners"] == {}
    assert state["positions"] == {}


def test_amsterdam_far_bucket_cannot_create_paper_owner() -> None:
    card = proven_card()
    card["station"] = "EHAM"
    card["market_date"] = "2026-08-25"
    card["stages"]["operator_card"]["evidence"].update({
        "station": "EHAM", "market_date": "2026-08-25",
    })
    card["stages"]["reached"]["evidence"]["reached_value"] = 17.0
    card["stages"]["exact_next"]["evidence"]["bucket_label"] = "21"
    state, receipt_row = process_card(card, new_state(), multi_contract())
    assert receipt_row["status"] == "REJECTED"
    assert receipt_row["reason_code"] == "EXACT_NEXT_MARKET_MISSING"
    assert receipt_row["economic_action"] == "NONE"
    assert state["owners"] == {}
    assert state["positions"] == {}


def test_fahrenheit_market_interval_card_uses_nested_exact_target_identity() -> None:
    card = proven_card()
    reached_bucket = {
        "bucket_label": "94", "bucket_market_unit": 94.0,
        "bucket_interval_c": {"low": 34.166667, "high": 35.277778},
        "token_id": "austin-94-95-token", "condition_id": "reached-condition",
        "market_slug": "austin-94-95f", "side": "YES",
    }
    target_bucket = {
        "bucket_label": "96", "bucket_market_unit": 96.0,
        "bucket_interval_c": {"low": 35.277778, "high": 36.388889},
        "token_id": "austin-96-97-token", "condition_id": "target-condition",
        "market_slug": "austin-96-97f", "side": "YES",
    }
    card.update({
        "transition_identity_schema_version": "transition_market_interval_identity_v1",
        "reached_temperature": 95.0,
        "target_temperature": 96.0,
        "reached_bucket": reached_bucket,
        "target_bucket": target_bucket,
        "token_id": target_bucket["token_id"],
    })
    card["stages"]["reached"]["evidence"]["reached_value"] = 95.0
    card["stages"]["exact_next"]["evidence"].update({
        "expected_next_value": 96.0,
        "target_bucket": target_bucket,
        "token_id": target_bucket["token_id"],
    })
    card["stages"]["book"]["evidence"]["token_id"] = target_bucket["token_id"]

    state, receipt_row = process_card(card, new_state(), multi_contract())

    assert receipt_row["status"] == "ENTRY"
    assert receipt_row["reason_code"] == "MULTI_STATION_DAY_PAPER_FILLED"
    assert next(iter(state["positions"].values()))["token_id"] == target_bucket["token_id"]


def test_fahrenheit_market_interval_card_rejects_nested_target_mismatch() -> None:
    card = proven_card()
    expected = {
        "bucket_label": "96", "bucket_market_unit": 96.0,
        "bucket_interval_c": {"low": 35.277778, "high": 36.388889},
        "token_id": "austin-96-97-token", "condition_id": "target-condition",
        "market_slug": "austin-96-97f", "side": "YES",
    }
    actual = deepcopy(expected)
    actual["token_id"] = "wrong-neighbor-token"
    card.update({
        "transition_identity_schema_version": "transition_market_interval_identity_v1",
        "target_bucket": expected,
    })
    card["stages"]["reached"]["evidence"]["reached_value"] = 95.0
    card["stages"]["exact_next"]["evidence"]["target_bucket"] = actual

    state, receipt_row = process_card(card, new_state(), multi_contract())

    assert receipt_row["status"] == "REJECTED"
    assert receipt_row["reason_code"] == "EXACT_NEXT_MARKET_MISSING"
    assert state["positions"] == {}


def test_token_or_book_hash_mismatch_has_no_fallback() -> None:
    for field, value in (("token_id", "other"), ("book_hash", "other")):
        card = proven_card()
        card["stages"]["book"]["evidence"][field] = value
        state, receipt_row = process_card(card, new_state(), active_contract())
        assert receipt_row["reason_code"] == "CAUSAL_BOOK_IDENTITY_MISMATCH"
        assert state["positions"] == {}


def test_pre_boundary_card_and_preexisting_baseline_never_enter() -> None:
    card = proven_card()
    contract = active_contract()
    contract["activated_at_utc"] = "2026-08-22T00:00:00Z"
    state, receipt_row = process_card(card, new_state(), contract)
    assert receipt_row["reason_code"] == "CARD_NOT_AFTER_ACTIVATION_BOUNDARY"
    baseline = new_state(baseline_card_ids=[card["canary_card_id"]])
    state, receipt_row = process_card(card, baseline, active_contract())
    assert receipt_row["reason_code"] == "PRE_ACTIVATION_BASELINE_CARD"
    assert state["positions"] == {}


def test_duplicate_and_second_station_day_cannot_create_extra_position() -> None:
    card = proven_card()
    state, _ = process_card(card, new_state(), active_contract())
    state, duplicate = process_card(card, state, active_contract())
    assert duplicate["reason_code"] == "IDEMPOTENT_DUPLICATE"
    other = deepcopy(card)
    other["canary_card_id"] = "other-card"
    other["station"] = "OTHER"
    other["market_date"] = "2026-08-22"
    other["stages"]["operator_card"]["evidence"].update({
        "station": "OTHER", "market_date": "2026-08-22",
    })
    state, capped = process_card(other, state, active_contract())
    assert capped["reason_code"] == "SINGLE_NATURAL_CANARY_CAP_REACHED"
    assert len(state["positions"]) == 1


def test_two_different_station_days_create_two_independent_owners() -> None:
    state = new_state()
    for card in (distinct_card(1), distinct_card(2)):
        state, receipt_row = process_card(card, state, multi_contract())
        assert receipt_row["status"] == "ENTRY"
    assert len(state["owners"]) == len(state["positions"]) == 2


def test_five_different_station_days_create_five_independent_owners() -> None:
    state = new_state()
    for index in range(1, 6):
        state, receipt_row = process_card(distinct_card(index), state, multi_contract())
        assert receipt_row["reason_code"] == "MULTI_STATION_DAY_PAPER_FILLED"
    assert len(state["owners"]) == len(state["positions"]) == 5


def test_multi_activation_without_single_natural_canary_proof_fails_closed() -> None:
    contract = multi_contract()
    contract["single_canary_proof_id"] = None
    with pytest.raises(ValueError, match="MULTI_CONTRACT_INCOMPLETE"):
        process_card(distinct_card(1), new_state(), contract)


def test_two_transitions_same_station_day_keep_one_owner() -> None:
    first = distinct_card(1, station="LONDON", date="2026-08-25")
    second = distinct_card(2, station="LONDON", date="2026-08-25")
    state, _ = process_card(first, new_state(), multi_contract())
    state, receipt_row = process_card(second, state, multi_contract())
    assert receipt_row["reason_code"] == "STATION_DAY_OWNER_ALREADY_EXISTS"
    assert len(state["owners"]) == len(state["positions"]) == 1


def test_multi_degree_refresh_cannot_replace_existing_exact_token_position() -> None:
    first = distinct_card(1, station="TEST", date="2026-08-25")
    first["stages"]["reached"]["evidence"]["reached_value"] = 18.0
    first["stages"]["exact_next"]["evidence"].update({
        "bucket_label": "19", "bucket_native_value": 19,
    })
    state, entry = process_card(first, new_state(), multi_contract())
    assert entry["status"] == "ENTRY"
    existing = next(iter(state["positions"].values())).copy()

    later = distinct_card(2, station="TEST", date="2026-08-25")
    later["stages"]["reached"]["evidence"]["reached_value"] = 20.0
    later["stages"]["exact_next"]["evidence"].update({
        "bucket_label": "21", "bucket_native_value": 21,
    })
    state, rejected = process_card(later, state, multi_contract())

    assert rejected["reason_code"] == "STATION_DAY_OWNER_ALREADY_EXISTS"
    unchanged = next(iter(state["positions"].values()))
    assert unchanged["position_id"] == existing["position_id"]
    assert unchanged["token_id"] == existing["token_id"]
    assert unchanged["status"] == existing["status"]


def test_process_restart_and_replay_create_no_duplicate() -> None:
    card = distinct_card(1)
    state, _ = process_card(card, new_state(), multi_contract())
    restarted = deepcopy(state)
    restarted, receipt_row = process_card(card, restarted, multi_contract())
    assert receipt_row["reason_code"] == "IDEMPOTENT_DUPLICATE"
    assert len(restarted["owners"]) == len(restarted["positions"]) == 1


def test_closing_one_position_does_not_touch_other_or_mix_pnl() -> None:
    state = new_state()
    for card in (distinct_card(1), distinct_card(2)):
        state, _ = process_card(card, state, multi_contract())
    first, second = list(state["positions"].values())
    state, receipt_row = process_lifecycle_event(
        lifecycle_event(
            first, "tp-first", "TP_EXIT", net_executable_proceeds_usd=1.40,
        ), state, multi_contract(),
    )
    assert receipt_row["status"] == "PROVEN"
    closed = state["positions"][first["position_id"]]
    untouched = state["positions"][second["position_id"]]
    assert closed["status"] == "CLOSED_TP"
    assert closed["realized_paper_tp_usd"] == pytest.approx(0.36)
    assert closed["open_mark_usd"] is None
    assert untouched["status"] == "PAPER_FILLED"
    assert untouched["realized_paper_tp_usd"] is None


def test_non_adjacent_historical_position_is_excluded_from_proof_not_rewritten() -> None:
    state = new_state()
    for card in (distinct_card(1), distinct_card(2)):
        state, _ = process_card(card, state, multi_contract())
    first, second = list(state["positions"].values())
    state, _ = process_lifecycle_event(
        lifecycle_event(first, "tp-first", "TP_EXIT", net_executable_proceeds_usd=1.40),
        state, multi_contract(),
    )
    before = deepcopy(state)
    report = build_proof_accounting(state, proof_exclusions(first["position_id"]))
    assert report["excluded_diagnostic"]["position_count"] == 1
    assert report["excluded_diagnostic"]["realized_paper_tp_usd"] == pytest.approx(0.36)
    assert report["included"]["position_count"] == 1
    assert report["included"]["realized_paper_tp_usd"] == 0
    assert report["paper_state_mutations"] == report["live_order_mutations"] == 0
    assert state == before
    assert second["position_id"] not in report["excluded_position_ids"]


def test_evidence_classification_separates_legacy_pre_1usd_and_strict_tp() -> None:
    combined = new_state()
    evaluations = []
    cases = [
        (10, "2026-08-24T20:00:00Z", "2026-08-25T00:08:00Z", "legacy_partial"),
        (11, "2026-08-24T23:42:00Z", "2026-08-25T01:51:00Z", "legacy_partial"),
        (12, "2026-08-25T01:05:00Z", "2026-08-25T02:09:00Z", "lifecycle_forward_pre_1usd"),
        (13, "2026-08-25T19:00:00Z", "2026-08-25T19:10:00Z", "strict_post_boundary"),
    ]
    for index, entry_at, exit_at, _ in cases:
        card = distinct_card(index)
        card["stages"]["book"]["evidence"]["captured_at_utc"] = entry_at
        combined, receipt_row = process_card(card, combined, multi_contract())
        assert receipt_row["status"] == "ENTRY"
        position = next(
            row for row in combined["positions"].values()
            if row["card_id"] == card["canary_card_id"]
        )
        combined = close_position(
            combined, position, exit_at=exit_at, event_id=f"tp-{index}",
        )
        if index == 10:
            evaluations.append({"position_id": position["position_id"], "token_id": position["token_id"], "status": "PROVEN", "observed_at_utc": exit_at})
        elif index == 11:
            evaluations.append({"position_id": position["position_id"], "token_id": position["token_id"], "status": "PROVEN", "observed_at_utc": "2026-08-25T00:08:00Z"})
        elif index == 12:
            evaluations.extend({
                "position_id": position["position_id"], "token_id": position["token_id"],
                "status": "PROVEN", "observed_at_utc": clock,
            } for clock in ("2026-08-25T01:06:00Z", "2026-08-25T01:15:00Z", "2026-08-25T01:24:00Z",
                            "2026-08-25T01:33:00Z", "2026-08-25T01:42:00Z", "2026-08-25T01:51:00Z",
                            "2026-08-25T02:00:00Z", exit_at))
        else:
            evaluations.extend({
                "position_id": position["position_id"], "token_id": position["token_id"],
                "status": "PROVEN", "observed_at_utc": clock,
            } for clock in ("2026-08-25T19:01:00Z", "2026-08-25T19:06:00Z", exit_at))

    exclusions = proof_exclusions(next(iter(combined["positions"])))
    exclusions["positions"] = []
    report = build_proof_accounting(
        combined, exclusions,
        evidence_contract=evidence_classification_contract(),
        lifecycle_evaluations=evaluations,
    )
    classified = report["evidence_classification"]
    assert classified["legacy_partial_tp"]["realized_paper_tp_count"] == 2
    assert classified["lifecycle_forward_pre_1usd_tp"]["realized_paper_tp_count"] == 1
    assert classified["strict_post_boundary_tp"]["realized_paper_tp_count"] == 1
    assert classified["post_boundary_needs_evidence_tp"]["realized_paper_tp_count"] == 0
    reasons = {row["reason_code"] for row in classified["positions"]}
    assert reasons == {
        "PRE_LIFECYCLE_ACTIVATION_BATCH",
        "LIFECYCLE_START_GAP",
        "LIFECYCLE_FORWARD_PRE_MIN_1USD_BOUNDARY",
        "STRICT_FORWARD_TP_PROVEN",
    }
    assert classified["minimum_strict_tp_for_profit_claim"] == 3
    assert classified["strict_profit_claim_allowed"] is False
    assert classified["historical_state_rewritten"] is False
    assert classified["paper_state_mutations"] == classified["live_order_mutations"] == 0


def test_post_boundary_tp_without_continuous_lifecycle_is_not_strict() -> None:
    state, position = entered_position(20, "2026-08-25T19:00:00Z")
    state = close_position(
        state, position, exit_at="2026-08-25T19:30:00Z", event_id="tp-gap",
    )
    exclusions = proof_exclusions(position["position_id"])
    exclusions["positions"] = []
    report = build_proof_accounting(
        state, exclusions,
        evidence_contract=evidence_classification_contract(),
        lifecycle_evaluations=[{
            "position_id": position["position_id"],
            "token_id": position["token_id"],
            "status": "PROVEN",
            "observed_at_utc": "2026-08-25T19:20:00Z",
        }],
    )["evidence_classification"]
    assert report["strict_post_boundary_tp"]["realized_paper_tp_count"] == 0
    assert report["post_boundary_needs_evidence_tp"]["realized_paper_tp_count"] == 1
    row = report["positions"][0]
    assert row["reason_code"] == "CONTINUOUS_LIFECYCLE_UNPROVEN"
    assert report["strict_profit_claim_allowed"] is False


def test_simultaneous_open_positions_keep_separate_marks_and_official_results() -> None:
    state = new_state()
    for card in (distinct_card(1), distinct_card(2)):
        state, _ = process_card(card, state, multi_contract())
    first, second = list(state["positions"].values())
    state, _ = process_lifecycle_event(
        lifecycle_event(first, "mark-first", "MARK", net_executable_proceeds_usd=1.10),
        state, multi_contract(),
    )
    state, _ = process_lifecycle_event(
        lifecycle_event(second, "mark-second", "MARK", net_executable_proceeds_usd=0.90),
        state, multi_contract(),
    )
    assert state["positions"][first["position_id"]]["open_mark_usd"] == pytest.approx(0.06)
    assert state["positions"][second["position_id"]]["open_mark_usd"] == pytest.approx(-0.14)
    assert all(row["realized_paper_tp_usd"] is None for row in state["positions"].values())
    state, _ = process_lifecycle_event(
        lifecycle_event(
            first, "official-first", "OFFICIAL_CLOSEOUT",
            winner_token_id=first["token_id"], source_finalized=True,
        ), state, multi_contract(),
    )
    official = state["positions"][first["position_id"]]["official_settlement"]
    assert official["official_hold_result_usd"] == pytest.approx(3.96)
    assert state["positions"][second["position_id"]]["official_settlement"] is None


def test_lifecycle_replay_and_live_mutations_are_zero() -> None:
    state, _ = process_card(distinct_card(1), new_state(), multi_contract())
    position = next(iter(state["positions"].values()))
    event = lifecycle_event(position, "mark", "MARK", net_executable_proceeds_usd=1.10)
    state, first = process_lifecycle_event(event, state, multi_contract())
    state, duplicate = process_lifecycle_event(event, state, multi_contract())
    assert first["live_order_mutations"] == duplicate["live_order_mutations"] == 0
    assert duplicate["reason_code"] == "IDEMPOTENT_LIFECYCLE_DUPLICATE"
    assert state["positions"][position["position_id"]]["lifecycle_event_ids"] == ["mark"]


def test_tampered_state_and_unsafe_contract_fail_closed() -> None:
    state = new_state()
    state["positions"]["injected"] = {}
    with pytest.raises(ValueError, match="STATE_INTEGRITY_INVALID"):
        process_card(proven_card(), state, disabled_contract())
    contract = disabled_contract()
    contract["safety"]["paper_entry_allowed"] = True
    with pytest.raises(ValueError, match="DISABLED_CONTRACT_CAN_MUTATE"):
        process_card(proven_card(), new_state(), contract)
