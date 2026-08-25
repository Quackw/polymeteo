from __future__ import annotations

from copy import deepcopy

import pytest

from core.transition_natural_paper_bridge_v1 import new_state as new_main_state, process_card
from core.transition_owner_blocked_shadow_v1 import (
    build_opportunity_cost, evaluate_shadow_book, new_state,
    process_blocked_card, process_lifecycle_event,
)
from tests.test_transition_natural_paper_bridge_v1 import distinct_card, multi_contract
from tests.test_transition_natural_paper_lifecycle_v1 import book, contract as lifecycle_contract


def shadow_contract() -> dict:
    return {
        "schema_version": "transition_owner_blocked_shadow_contract_v1",
        "contract_id": "TEST_OWNER_BLOCKED_SHADOW",
        "status": "ACTIVE_OWNER_BLOCKED_SHADOW",
        "activated_at_utc": "2026-08-20T00:00:00Z",
        "owner_rule": "ONE_STATION_DAY_ONE_ECONOMIC_OWNER_UNCHANGED",
        "paper_entry_allowed": False,
        "shadow_only": True,
        "safety": {
            "main_owner_mutations": False, "main_position_mutations": False,
            "main_pnl_influence": False, "live_trading_enabled": False,
            "real_orders_enabled": False, "production_risk_enabled": False,
            "telegram_sent": False,
        },
    }


def owner_and_blocked(index: int = 2):
    first = distinct_card(1, station="TPE", date="2026-08-25")
    main, entry = process_card(first, new_main_state(), multi_contract())
    assert entry["status"] == "ENTRY"
    blocked = distinct_card(index, station="TPE", date="2026-08-25")
    main, rejection = process_card(blocked, main, multi_contract())
    assert rejection["reason_code"] == "STATION_DAY_OWNER_ALREADY_EXISTS"
    return main, blocked, rejection


def owner_only():
    first = distinct_card(1, station="TPE", date="2026-08-25")
    main, entry = process_card(first, new_main_state(), multi_contract())
    assert entry["status"] == "ENTRY"
    return main


def create_shadow(index: int = 2, state=None):
    main, card, rejection = owner_and_blocked(index)
    shadow, receipt = process_blocked_card(
        card, rejection, main, state or new_state(), shadow_contract(),
    )
    return main, shadow, receipt


def test_a_no_owner_means_main_entry_and_no_shadow() -> None:
    card = distinct_card(1)
    main, entry = process_card(card, new_main_state(), multi_contract())
    shadow, receipt = process_blocked_card(card, entry, main, new_state(), shadow_contract())
    assert entry["status"] == "ENTRY"
    assert receipt["reason_code"] == "NOT_OWNER_ONLY_BLOCKED"
    assert shadow["positions"] == {}


def test_b_owner_only_rejection_creates_linked_shadow_without_main_mutation() -> None:
    main, card, rejection = owner_and_blocked()
    before = deepcopy(main)
    shadow, receipt = process_blocked_card(card, rejection, main, new_state(), shadow_contract())
    assert receipt["status"] == "SHADOW_ENTRY"
    row = next(iter(shadow["positions"].values()))
    assert row["blocked_rank"] == 1
    assert row["actual_owner_id"] == next(iter(main["owners"].values()))
    assert row["model_observations"]["FULL_CONTROL"]
    assert row["model_observations"]["SIMPLIFIED_SHADOW"]
    assert row["eligible_for_main_proof_pnl"] is False
    assert main == before


def test_c_non_adjacent_bucket_never_creates_owner_blocked_shadow() -> None:
    main = owner_only()
    card = distinct_card(2, station="TPE", date="2026-08-25")
    card["stages"]["reached"]["evidence"]["reached_value"] = 18
    card["stages"]["exact_next"]["evidence"].update({"bucket_label": "20", "bucket_native_value": 20})
    main, rejection = process_card(card, main, multi_contract())
    shadow, receipt = process_blocked_card(card, rejection, main, new_state(), shadow_contract())
    assert rejection["reason_code"] == "EXACT_NEXT_MARKET_MISSING"
    assert receipt["reason_code"] == "NOT_OWNER_ONLY_BLOCKED"
    assert shadow["positions"] == {}


def test_d_other_eligibility_failure_never_creates_shadow() -> None:
    main = owner_only()
    card = distinct_card(2, station="TPE", date="2026-08-25")
    card["stages"]["execution"]["status"] = "NEEDS_EVIDENCE"
    main, rejection = process_card(card, main, multi_contract())
    shadow, receipt = process_blocked_card(card, rejection, main, new_state(), shadow_contract())
    assert rejection["reason_code"] == "CARD_STAGE_NOT_PROVEN"
    assert receipt["reason_code"] == "NOT_OWNER_ONLY_BLOCKED"
    assert shadow["positions"] == {}


def test_e_shadow_tp_requires_same_token_and_full_executable_bid_depth() -> None:
    _, shadow, _ = create_shadow()
    row = next(iter(shadow["positions"].values()))
    insufficient = book(row, bid=0.99, size=float(row["shares"]) - 0.01)
    failed = evaluate_shadow_book(
        row, insufficient, lifecycle_contract(), observed_at_utc="2026-08-25T00:08:01Z",
    )
    assert failed["reason_code"] == "CURRENT_BOOK_FULL_BID_DEPTH_INSUFFICIENT"
    wrong = book(row, bid=0.99)
    wrong["token_id"] = "neighbor"
    assert "MISMATCH" in evaluate_shadow_book(
        row, wrong, lifecycle_contract(), observed_at_utc="2026-08-25T00:08:01Z",
    )["reason_code"]
    proven = evaluate_shadow_book(
        row, book(row, bid=0.90), lifecycle_contract(), observed_at_utc="2026-08-25T00:08:01Z",
    )
    assert proven["lifecycle_event"]["event_type"] == "TP_EXIT"
    assert proven["lifecycle_event"]["proof_status"] == "PROVEN_OWNER_BLOCKED_SHADOW_LIFECYCLE"
    shadow, lifecycle = process_lifecycle_event(
        proven["lifecycle_event"], shadow, shadow_contract(),
    )
    assert lifecycle["reason_code"] == "SHADOW_EXECUTABLE_TP_RECORDED"
    assert next(iter(shadow["positions"].values()))["realized_shadow_tp_usd"] is not None


def test_f_multiple_blocked_transitions_have_stable_separate_rank() -> None:
    first = distinct_card(1, station="TPE", date="2026-08-25")
    main, _ = process_card(first, new_main_state(), multi_contract())
    shadow = new_state()
    for index in (2, 3):
        card = distinct_card(index, station="TPE", date="2026-08-25")
        main, rejection = process_card(card, main, multi_contract())
        shadow, receipt = process_blocked_card(card, rejection, main, shadow, shadow_contract())
        assert receipt["status"] == "SHADOW_ENTRY"
    assert sorted(row["blocked_rank"] for row in shadow["positions"].values()) == [1, 2]
    assert len(main["owners"]) == len(main["positions"]) == 1


def test_g_shadow_pnl_is_alternative_and_never_main_proof_pnl() -> None:
    main, shadow, _ = create_shadow()
    row = next(iter(shadow["positions"].values()))
    evaluation = evaluate_shadow_book(
        row, book(row, bid=0.90), lifecycle_contract(), observed_at_utc="2026-08-25T00:08:01Z",
    )
    shadow, _ = process_lifecycle_event(evaluation["lifecycle_event"], shadow, shadow_contract())
    report = build_opportunity_cost(main, shadow)
    assert report["blocked_1"]["realized_tp_count"] == 1
    assert report["owner"]["realized_tp_count"] == 0
    assert report["overlapping_shadow_included_in_strategy_profit"] is False
    assert report["main_proof_pnl_changed"] is False
    assert report["live_order_mutations"] == 0
