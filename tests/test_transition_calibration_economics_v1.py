from __future__ import annotations

from core.transition_calibration_economics_v1 import (
    freeze_edge_eligibility, settle_hold_shadow,
)


def edge():
    return {
        "status": "ACCEPTED", "observation_id": "edge-1",
        "probability_observation_id": "prob-1", "station": "LTAC",
        "station_local_date": "2026-08-22", "generation_id": "g1",
        "target_token_id": "yes-31", "contract_version": "edge-v1",
        "market": {"book_received_at": "2026-08-22T10:00:03Z"},
        "execution": {"filled_quantity": "6", "gross_cost": "2.6"},
        "raw_edge": {"FULL_CONTROL": "0.12", "SIMPLIFIED_SHADOW": "-0.01"},
        "fee_status": "UNKNOWN", "net_edge_status": "NET_EDGE_UNKNOWN",
    }


def outcome(**changes):
    return {
        "status": "PROVEN", "token_id": "yes-31", "target_won": True,
        "outcome_known_at_utc": "2026-08-23T01:00:00Z",
        "source": "official_settlement", **changes,
    }


def test_raw_eligibility_is_frozen_before_outcome_and_models_are_not_summed():
    value = freeze_edge_eligibility(edge())
    assert value["status"] == "FROZEN"
    assert value["raw_lines"]["FULL_CONTROL"]["eligible"] is True
    assert value["raw_lines"]["SIMPLIFIED_SHADOW"]["eligible"] is False
    assert value["calibrated_positive_edge_status"] == "NOT_ELIGIBLE_NET_COST_UNKNOWN"
    assert value["economic_action"] == "NONE"
    assert value["safety"]["position_creation_allowed"] is False


def test_official_hold_economics_remains_gross_when_fee_unknown():
    frozen = freeze_edge_eligibility(edge())
    value = settle_hold_shadow(frozen, outcome())
    assert value["status"] == "SETTLED_SHADOW"
    full = value["raw_lines"]["FULL_CONTROL"]
    simple = value["raw_lines"]["SIMPLIFIED_SHADOW"]
    assert full["hypothetical_entry"] is True
    assert full["gross_proceeds"] == "6"
    assert full["gross_pnl"] == "3.4"
    assert full["net_pnl_status"] == "NET_ECONOMICS_UNKNOWN"
    assert simple["hypothetical_entry"] is False
    assert simple["gross_pnl"] is None


def test_outcome_cannot_change_eligibility_or_arrive_before_entry():
    frozen = freeze_edge_eligibility(edge())
    before = dict(frozen)
    invalid = settle_hold_shadow(
        frozen, outcome(outcome_known_at_utc="2026-08-22T09:59:00Z"),
    )
    assert invalid["reason_code"] == "OUTCOME_CLOCK_INVALID"
    assert frozen == before


def test_missing_outcome_waits_and_identity_mismatch_fails_closed():
    frozen = freeze_edge_eligibility(edge())
    assert settle_hold_shadow(frozen, {"status": "WAITING"})["status"] == "WAITING"
    assert settle_hold_shadow(frozen, outcome(token_id="wrong"))["reason_code"] == "OUTCOME_TOKEN_MISMATCH"


def test_records_are_idempotent_and_have_no_economic_authority():
    first = freeze_edge_eligibility(edge())
    second = freeze_edge_eligibility(edge())
    assert first == second
    settled_first = settle_hold_shadow(first, outcome())
    settled_second = settle_hold_shadow(second, outcome())
    assert settled_first == settled_second
    assert all(
        value is False for key, value in settled_first["safety"].items()
        if key != "shadow_only"
    )
