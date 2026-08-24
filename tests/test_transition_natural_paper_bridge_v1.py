from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from core.transition_canary_readiness_v2 import build_canary1_card
from core.transition_natural_paper_bridge_v1 import (
    new_state, process_card, run_disabled_canaries,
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


def proven_card() -> dict:
    bundle = executable_bundle()
    scored = receipt(bundle)
    return build_canary1_card(
        bundle, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(bundle, scored)],
        execution_contract=execution_contract(), value_policy=value_policy(),
    )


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


def test_tampered_state_and_unsafe_contract_fail_closed() -> None:
    state = new_state()
    state["positions"]["injected"] = {}
    with pytest.raises(ValueError, match="STATE_INTEGRITY_INVALID"):
        process_card(proven_card(), state, disabled_contract())
    contract = disabled_contract()
    contract["safety"]["paper_entry_allowed"] = True
    with pytest.raises(ValueError, match="DISABLED_CONTRACT_CAN_MUTATE"):
        process_card(proven_card(), new_state(), contract)
