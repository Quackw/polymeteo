from __future__ import annotations

from copy import deepcopy

import pytest

from core.transition_canary_readiness_v2 import (
    build_activation_readiness,
    build_canary1_card,
)
from tests.test_transition_shadow_observer_v1 import (
    complete_bundle, profiles, profiles_without_station_history,
)
from tests.test_transition_shadow_probability_v1 import registry
from core.transition_shadow_observer_v1 import observe_bundle


def contract() -> dict:
    return {
        "early_forecast_value": {
            "economic_entry": False,
            "owner_creation": False,
            "position_creation": False,
        },
        "legacy": {"positions_rewritten": False, "pnl_rewritten": False},
    }


def executable_bundle(*, fee: float | None = None) -> dict:
    value = complete_bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role.update({
        "fetch_status": "ok",
        "best_bid": 0.19,
        "best_ask": 0.20,
        "spread": 0.01,
        "book_hash": "book-1",
        "order_min_size": 5.0,
        "asks_top": [{"price": 0.20, "size": 10.0}],
        "bids_top": [{"price": 0.19, "size": 10.0}],
        "fill_1usd": {
            "fully_filled": True,
            "cost_usd": 1.0,
            "shares": 5.0,
            "avg_price": 0.20,
        },
        "execution_cost_observation": {"fee_usd": fee},
    })
    return value


def receipt(value: dict) -> dict:
    return observe_bundle(
        registry(), profiles(), value,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )


def execution_contract(*, frozen_at: str = "2026-08-21T00:00:00Z") -> dict:
    return {
        "schema_version": "transition_v2_execution_observation_contract_v1",
        "contract_id": "TEST_FORWARD_FEE_V1",
        "status": "FROZEN_FORWARD_OBSERVATION_ONLY",
        "frozen_at_utc": frozen_at,
        "fee_rate": 0.05,
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    }


def value_policy(*, frozen_at: str = "2026-08-21T00:00:00Z") -> dict:
    return {
        "schema_version": "transition_v2_value_policy_contract_v1",
        "contract_id": "TEST_STRICT_POSITIVE_NET_VALUE_V1",
        "status": "FROZEN_FORWARD_OBSERVATION_ONLY",
        "frozen_at_utc": frozen_at,
        "formula": "calibrated_p_next - executable_vwap - fee_per_share",
        "comparison_operator": ">", "threshold": 0.0,
        "model_roles_evaluated_separately": [
            "FULL_CONTROL", "SIMPLIFIED_SHADOW",
        ],
        "models_summed": False,
        "safety": {
            "decision_influence": False, "economic_eligible": False,
            "paper_entry_allowed": False, "owner_creation_allowed": False,
            "activation_allowed": False,
        },
    }


def registry_with_value_policy() -> dict:
    value = deepcopy(registry())
    value["comparison_contract"].update({
        "thresholds_defined": True,
        "value_policy_contract_id": "TEST_STRICT_POSITIVE_NET_VALUE_V1",
    })
    return value


def heating_decision(value: dict, scored: dict) -> dict:
    probability = scored["probability_outputs"][0]
    return {
        "schema_version": "transition_weather_decision_v2_v1",
        "weather_decision_id": "weather-decision-1",
        "probability_output_id": probability["probability_output_id"],
        "generation_id": value["atomic_probability_passport"]["capture_generation_id"],
        "dataset_row_id": scored["dataset_row_id"],
        "station": scored["station"],
        "market_date": scored["market_date"],
        "reached": scored["reached_value"],
        "exact_next": scored["exact_next"],
        "heating_state": "HEATING_CONFIRMED",
        "reached_event_id": value["request"]["request_id"],
        "heating_evidence_receipt": {
            "status": "PROVEN", "heating_state": "HEATING_CONFIRMED",
            "generation_id": value["atomic_probability_passport"]["capture_generation_id"],
            "reached_event_id": value["request"]["request_id"],
            "dataset_row_id": scored["dataset_row_id"],
            "derived_from_clock_or_forecast_only": False,
            "decision_influence": False,
        },
        "status": "SHADOW_WEATHER_DECISION_ONLY",
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    }


def observer_report() -> dict:
    return {
        "source_bundle_count": 10,
        "preidentified_duplicate_receipt_count": 9,
        "new_receipt_count": 1,
        "journal_receipt_count": 20,
        "paired_scored_count": 8,
        "probability_output_count": 16,
    }


def outcomes(count: int = 17) -> dict:
    return {
        "labelled_transition_count": 56,
        "independent_station_day_count": count,
        "waiting_official_outcome_count": 121,
    }


def test_canary_card_proves_source_reached_book_and_execution_but_not_value_policy() -> None:
    value = executable_bundle()
    scored = receipt(value)
    card = build_canary1_card(
        value, scored, registry(), weather_decisions=[heating_decision(value, scored)],
        execution_contract=execution_contract(),
    )
    assert card["status"] == "PARTIAL"
    for stage in ("source", "heating", "reached", "p_next", "exact_next", "book", "execution", "fee"):
        assert card["stages"][stage]["status"] == "PROVEN"
    exact = card["stages"]["exact_next"]["evidence"]
    book = card["stages"]["book"]["evidence"]
    assert exact["token_id"] == book["token_id"]
    assert exact["capture_generation_id"] == book["capture_generation_id"]
    assert exact["book_hash"] == book["book_hash"]
    assert card["stages"]["value"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["value"]["reason_code"] == "VALUE_POLICY_SCHEMA_INVALID"
    assert card["economic_action"] == "NONE"
    assert card["safety"]["paper_entry_allowed"] is False


def test_unicode_city_preserves_observer_bundle_identity() -> None:
    value = executable_bundle()
    value["request"]["city"] = "Munich 🇩🇪"
    card = build_canary1_card(value, receipt(value), registry())
    assert card["stages"]["source"]["status"] == "PROVEN"
    assert card["stages"]["reached"]["status"] == "PROVEN"


def test_card_exposes_source_to_decision_latency_without_changing_decision() -> None:
    value = executable_bundle()
    value["causal_stage_timing"] = {
        "request_created_at_utc": "2026-08-21T10:08:05Z",
        "exact_event_resolved_at_utc": "2026-08-21T10:08:08Z",
        "exact_token_resolved_at_utc": "2026-08-21T10:08:08Z",
        "exact_book_fetch_completed_at_utc": "2026-08-21T10:08:09Z",
        "exact_event_slug": "event-1",
        "exact_token_id": "token-next",
        "book_snapshot_sha256": "a" * 64,
        "resolution_granularity": "combined_event_token_book_capture",
    }
    scored = receipt(value)
    request = value["request"]
    request["source_first_seen_at_utc"] = "2026-08-21T10:08:00Z"
    scored["source_bundle_sha256"] = __import__(
        "core.transition_canary_readiness_v2", fromlist=["_digest"]
    )._digest(value)

    card = build_canary1_card(value, scored, registry())

    timing = card["causal_timing"]
    assert timing["source_first_seen_at_utc"] == "2026-08-21T10:08:00Z"
    assert timing["source_first_seen_to_decision_seconds"] == 150.0
    assert timing["latency_sla_status"] == "PROVEN"
    assert timing["request_created_at_utc"] == "2026-08-21T10:08:05Z"
    assert timing["exact_event_slug"] == "event-1"
    assert timing["exact_token_id"] == "token-next"
    assert timing["book_snapshot_sha256"] == "a" * 64
    assert timing["source_first_seen_to_request_seconds"] == 5.0
    assert timing["request_to_exact_event_seconds"] == 3.0
    assert timing["exact_event_to_exact_token_seconds"] == 0.0
    assert timing["exact_token_to_book_seconds"] == 1.0


def test_card_propagates_fahrenheit_interval_route_boundary() -> None:
    value = executable_bundle()
    value["request"]["fahrenheit_interval_route_boundary_id"] = (
        "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
    )
    scored = receipt(value)
    scored["source_bundle_sha256"] = __import__(
        "core.transition_canary_readiness_v2", fromlist=["_digest"]
    )._digest(value)

    card = build_canary1_card(value, scored, registry())

    assert card["fahrenheit_interval_route_boundary_id"] == (
        "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
    )


def test_card_marks_latency_over_five_minutes_broken() -> None:
    value = executable_bundle()
    scored = receipt(value)
    value["request"]["source_first_seen_at_utc"] = "2026-08-21T10:00:00Z"
    scored["source_bundle_sha256"] = __import__(
        "core.transition_canary_readiness_v2", fromlist=["_digest"]
    )._digest(value)

    card = build_canary1_card(value, scored, registry())

    assert card["causal_timing"]["source_first_seen_to_decision_seconds"] == 630.0
    assert card["causal_timing"]["latency_sla_status"] == "BROKEN"


def test_missing_explicit_heating_is_visible_and_does_not_block_card_creation() -> None:
    value = executable_bundle()
    card = build_canary1_card(value, receipt(value), registry())
    assert card["stages"]["heating"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["heating"]["reason_code"] == "HEATING_CONFIRMED_RECEIPT_NOT_FOUND"
    assert card["stages"]["candidate_journal"]["status"] == "PROVEN"


def test_cold_start_research_is_visible_but_never_proves_strict_card() -> None:
    value = executable_bundle()
    rejected = observe_bundle(
        registry(), profiles_without_station_history(), value,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    card = build_canary1_card(value, rejected, registry())

    assert card["status"] == "PARTIAL"
    assert card["cold_start_research_available"] is True
    assert card["stages"]["p_next"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["value"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["cold_start_research"]["status"] == "PROVEN"
    assert card["economic_action"] == "NONE"
    assert card["safety"]["paper_entry_allowed"] is False


def test_fee_contract_never_backfills_an_older_book() -> None:
    value = executable_bundle()
    card = build_canary1_card(
        value, receipt(value), registry(),
        execution_contract=execution_contract(frozen_at="2026-08-22T09:00:00Z"),
    )
    assert card["stages"]["fee"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["fee"]["reason_code"] == "FEE_CONTRACT_POSTDATES_BOOK"


def test_value_policy_is_applied_separately_without_economic_action() -> None:
    value = executable_bundle()
    scored = receipt(value)
    card = build_canary1_card(
        value, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(value, scored)],
        execution_contract=execution_contract(), value_policy=value_policy(),
    )
    assert card["status"] == "PROVEN"
    stage = card["stages"]["value"]
    assert stage["status"] == "PROVEN"
    observations = stage["evidence"]["observations"]
    assert {row["model_role"] for row in observations} == {
        "FULL_CONTROL", "SIMPLIFIED_SHADOW",
    }
    assert all(
        row["value_status"] in {"VALUE_PASS", "REJECTED_PRICE_NO_EDGE"}
        for row in observations
    )
    assert stage["evidence"]["economic_action"] == "NONE"
    assert card["economic_action"] == "NONE"


def test_value_policy_never_backfills_an_older_book() -> None:
    value = executable_bundle()
    scored = receipt(value)
    card = build_canary1_card(
        value, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(value, scored)],
        execution_contract=execution_contract(),
        value_policy=value_policy(frozen_at="2026-08-22T09:00:00Z"),
    )
    assert card["stages"]["value"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["value"]["reason_code"] == "VALUE_POLICY_POSTDATES_BOOK"


def test_one_dollar_below_venue_minimum_is_normalized_before_execution_proof() -> None:
    value = executable_bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]
    role["best_ask"] = 0.29
    role["asks_top"] = [{"price": 0.29, "size": 10.0}]
    role["fill_1usd"] = {
        "fully_filled": True, "cost_usd": 1.0,
        "shares": 3.44827586, "avg_price": 0.29,
    }
    card = build_canary1_card(value, receipt(value), registry())
    execution = card["stages"]["execution"]
    assert execution["status"] == "PROVEN"
    assert execution["reason_code"] == "EXECUTABLE_MIN_1USD_VWAP_FILL_PROVEN"
    assert execution["evidence"]["shares"] == 5.0
    assert execution["evidence"]["gross_book_cost_usd"] == 1.45
    assert execution["evidence"]["venue_minimum_shares"] == 5.0
    assert execution["evidence"]["normalized"] is True


def test_five_cheap_shares_are_blocked_when_all_depth_is_only_thirty_cents() -> None:
    value = executable_bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]
    role.update({
        "best_bid": 0.05,
        "best_ask": 0.06,
        "asks_top": [{"price": 0.06, "size": 5.0}],
        "fill_1usd": {
            "fully_filled": False, "cost_usd": 0.30,
            "shares": 5.0, "avg_price": 0.06,
        },
    })

    card = build_canary1_card(value, receipt(value), registry())
    execution = card["stages"]["execution"]
    assert execution["status"] == "NO_EVIDENCE"
    assert execution["reason_code"] == "INSUFFICIENT_DEPTH_FOR_MIN_1USD"


def test_multiple_levels_are_used_to_prove_one_dollar_vwap() -> None:
    value = executable_bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]
    role.update({
        "best_bid": 0.05,
        "best_ask": 0.06,
        "asks_top": [
            {"price": 0.06, "size": 10.0},
            {"price": 0.10, "size": 10.0},
        ],
        "fill_1usd": {
            "fully_filled": True, "cost_usd": 1.0,
            "shares": 14.0, "avg_price": 1.0 / 14.0,
        },
    })

    card = build_canary1_card(value, receipt(value), registry())
    evidence = card["stages"]["execution"]["evidence"]
    assert evidence["shares"] == pytest.approx(14.0)
    assert evidence["gross_book_cost_usd"] == pytest.approx(1.0)
    assert evidence["average_ask"] == pytest.approx(1.0 / 14.0)
    assert evidence["ask_level_count_used"] == 2


def test_book_generation_mismatch_never_becomes_executable() -> None:
    value = executable_bundle()
    scored = receipt(value)
    value["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"][
        "capture_generation_id"
    ] = "other"
    # Keep the receipt tied to the now changed bundle to isolate book-generation validation.
    scored["source_bundle_sha256"] = __import__(
        "core.transition_canary_readiness_v2", fromlist=["_digest"]
    )._digest(value)
    card = build_canary1_card(value, scored, registry())
    assert card["stages"]["exact_next"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["execution"]["status"] == "NO_EVIDENCE"


def test_far_market_never_becomes_exact_next_or_value_card() -> None:
    value = executable_bundle()
    scored = receipt(value)
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]
    role["bucket_label"] = "37"
    scored["exact_next"] = {
        **scored["exact_next"],
        "bucket_label": "37",
        "bucket_bounds": {"low": 36.5, "high": 37.5},
    }
    for output in scored["probability_outputs"]:
        output["exact_next"] = dict(scored["exact_next"])
    scored["source_bundle_sha256"] = __import__(
        "core.transition_canary_readiness_v2", fromlist=["_digest"]
    )._digest(value)
    card = build_canary1_card(
        value, scored, registry_with_value_policy(),
        weather_decisions=[heating_decision(value, scored)],
        execution_contract=execution_contract(), value_policy=value_policy(),
    )
    assert card["status"] == "PARTIAL"
    assert card["stages"]["exact_next"]["reason_code"] == "EXACT_NEXT_MARKET_MISSING"
    assert card["stages"]["book"]["status"] == "NO_EVIDENCE"
    assert card["stages"]["value"]["status"] == "NO_EVIDENCE"


def test_current_readiness_is_blocked_without_20_canary2_and_value_policy() -> None:
    value = executable_bundle()
    card = build_canary1_card(value, receipt(value), registry())
    report = build_activation_readiness(
        observer_report(), outcomes(), registry(), contract(), [card], None, None,
    )
    assert report["status"] == "BLOCKED"
    assert report["gates"]["minimum_independent_outcomes"]["status"] == "WAITING"
    assert report["gates"]["canary1"]["status"] == "PARTIAL"
    assert report["gates"]["canary2"]["status"] == "NO_EVIDENCE"
    assert report["gates"]["value_policy_frozen"]["status"] == "NO_EVIDENCE"
    assert report["activation_allowed_by_this_report"] is False


def test_current_cycle_loss_is_contradicted_not_silently_ignored() -> None:
    observer = observer_report()
    observer["source_bundle_count"] = 11
    report = build_activation_readiness(
        observer, outcomes(), registry(), contract(), [], None, None,
    )
    assert report["gates"]["no_silent_candidate_loss_current_cycle"]["status"] == "CONTRADICTED"


def test_even_all_proven_evidence_never_activates_by_itself() -> None:
    value = executable_bundle(fee=0.01)
    changed_registry = registry_with_value_policy()
    scored = receipt(value)
    card = build_canary1_card(
        value, scored, changed_registry,
        weather_decisions=[heating_decision(value, scored)],
        execution_contract=execution_contract(),
        value_policy=value_policy(),
    )
    canary2 = {
        "schema_version": "transition_v2_canary2_receipt_v1",
        "status": "PROVEN",
        "economic_action": "ISOLATED_PAPER_ONLY",
    }
    report = build_activation_readiness(
        observer_report(), outcomes(20), changed_registry, contract(), [card], canary2,
        value_policy(),
    )
    assert report["status"] == "READY_FOR_ACTIVATION_REVIEW"
    assert report["prerequisites_satisfied"] is True
    assert report["activation_allowed_by_this_report"] is False
