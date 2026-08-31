from __future__ import annotations

from copy import deepcopy

from core.source_lead_causal_model_v1 import build_card, new_state, process, validate_state
from tests.test_source_lead_shadow_v1 import contract
from tests.test_transition_canary_readiness_v2 import executable_bundle
from tests.test_transition_shadow_observer_v1 import profiles
from tests.test_transition_shadow_probability_v1 import registry


def timing() -> dict:
    return {"rows": [{
        "station": "RKPK", "local_date": "2026-08-21",
        "fifth_layer_verdict": "PROVEN",
        "source_cutoff_utc": "2026-08-21T10:00:00Z",
        "as_of_utc": "2026-08-21T10:10:20Z",
        "minutes_to_peak": {"p50": 120.0}, "phase": "PEAK_WINDOW",
    }]}


def evidence() -> tuple[dict, dict]:
    bundle = executable_bundle()
    passport = deepcopy(bundle["atomic_probability_passport"])
    generation = passport["capture_generation_id"]
    event = passport["events"][0]
    event["capture_generation_id"] = generation
    event["source_status"] = "complete"
    role = event["ladder_roles"]["higher_step_1_yes"]
    role["capture_generation_id"] = generation
    row = {
        "verdict": "GREEN", "new_positive_paper_entry_allowed": True,
        "station": "RKPK", "city": "Busan", "local_date": "2026-08-21",
        "event_slug": "busan-2026-08-21", "capture_generation_id": generation,
        "source_authority": {
            "authorized_max_c": 33.0,
            "event_source_contract_required": True,
            "event_source_contract_status": "PROVEN",
            "event_source_contract_provider": "NOAA_WRH",
            "event_source_contract_hash": "authority-hash",
        },
        "book_coverage": {
            "event_source_contract_match_status": "EXACT_MATCH",
            "event_source_contract": {
                "settlement_identity_status": "MATCH",
                "declared_station_code": "RKPK", "local_date": "2026-08-21",
                "market_unit": "C", "configured_timezone": "Asia/Seoul",
            },
        },
    }
    return row, passport


def test_authoritative_advance_freezes_two_model_outputs_without_mutations() -> None:
    row, passport = evidence()
    card, receipt = build_card(
        row, passport, timing(), registry(), profiles(), previous_value=32.0,
        recorded_at_utc="2026-08-21T10:10:40Z",
    )
    assert receipt["status"] == "PROVEN"
    assert card is not None
    assert card["official_reached"] == 33.0
    assert card["target"] == 34.0
    assert card["exact_token_id"]
    assert {value["model_role"] for value in card["probability_outputs"]} == {
        "FULL_CONTROL", "SIMPLIFIED_SHADOW",
    }
    assert card["atomic_capture_id"]
    assert card["transition_evaluation_id"]
    assert card["safety"]["trading_mutations"] == 0


def test_generation_mismatch_fails_closed() -> None:
    row, passport = evidence()
    row["capture_generation_id"] = "neighbor-generation"
    card, receipt = build_card(
        row, passport, timing(), registry(), profiles(), previous_value=32.0,
        recorded_at_utc="2026-08-21T10:10:40Z",
    )
    assert card is None
    assert receipt["reason_code"] == "CAUSAL_ATOMIC_MODEL_SNAPSHOT_UNPROVEN"


def test_first_observation_is_baseline_and_only_forward_advance_builds_card() -> None:
    row, passport = evidence()
    payload = {"rows": [row]}
    state = new_state(contract())
    state, receipts = process(
        state, payload, passport, timing(), registry(), profiles(), contract(),
        recorded_at_utc="2026-08-21T10:10:40Z",
    )
    assert receipts[0]["status"] == "BASELINE_ONLY"
    assert state["cards"] == {}
    validate_state(state, contract())


def test_non_adjacent_advance_is_never_scored_as_exact_next() -> None:
    row, passport = evidence()
    card, receipt = build_card(
        row, passport, timing(), registry(), profiles(), previous_value=31.0,
        recorded_at_utc="2026-08-21T10:10:40Z",
    )
    assert card is None
    assert receipt["reason_code"] == "NON_ADJACENT_AUTHORITATIVE_ADVANCE"
