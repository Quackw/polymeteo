from copy import deepcopy

import pytest

from core.transition_weather_decision_v2 import build_shadow_weather_decision


def row():
    return {
        "dataset_row_id": "row-1", "generation_id": "gen-1",
        "reached_event_id": "reached-1", "station": "TEST",
        "market_date": "2026-08-21", "reached_value": 30,
        "observed_at_utc": "2026-08-21T10:00:00+00:00",
        "decision_at_utc": "2026-08-21T10:10:42+00:00",
        "source_state": "FAST_LEADS",
        "exact_next": {"bucket_label": "31C", "token_id": "yes31"},
        "feature_snapshot": {
            "forecast": {"value": 31},
            "operational_previous_max_native": {
                "value": 29, "evidence_grade": "PROVEN",
                "provenance": "station_max_jump_atomic_request_v1",
            },
            "operational_reached_native": {
                "value": 30, "evidence_grade": "PROVEN",
                "provenance": "station_max_jump_atomic_request_v1",
            },
        },
        "previous_reached_value": 29,
    }


def probability():
    return {
        "schema_version": "transition_shadow_probability_output_v1",
        "status": "SHADOW_PROBABILITY_ONLY", "dataset_row_id": "row-1",
        "probability_output_id": "prob-1", "station": "TEST",
        "market_date": "2026-08-21",
        "decision_at_utc": "2026-08-21T10:10:42+00:00",
        "exact_next": {"bucket_label": "31C", "token_id": "yes31"},
        "transition_probability_raw": 0.7, "calibrated_p_next": 0.72,
        "model_version": "transition_pnext_full_control_v1",
        "feature_schema_version": "transition_pnext_features_v1",
        "calibration_version": "transition_pnext_full_platt_oof_v1",
    }


def test_builds_immutable_shadow_decision_without_price_or_authority() -> None:
    decision = build_shadow_weather_decision(
        row(), probability(), heating_state="HEATING_CONFIRMED",
    )
    assert decision["status"] == "SHADOW_WEATHER_DECISION_ONLY"
    assert decision["probability_output_id"] == "prob-1"
    assert decision["heating_evidence_receipt"] == {
        "status": "PROVEN",
        "reason_code": "OBSERVED_RUNNING_MAX_ADVANCE_PROVEN",
        "heating_state": "HEATING_CONFIRMED",
        "previous_reached_value": 29.0,
        "reached_value": 30.0,
        "generation_id": "gen-1",
        "reached_event_id": "reached-1",
        "dataset_row_id": "row-1",
        "observed_at_utc": "2026-08-21T10:00:00+00:00",
        "decision_at_utc": "2026-08-21T10:10:42+00:00",
        "evidence_provenance": [
            "station_max_jump_atomic_request_v1",
            "station_max_jump_atomic_request_v1",
        ],
        "derived_from_clock_or_forecast_only": False,
        "decision_influence": False,
    }
    assert decision["price_used_for_selection"] is False
    assert "price" not in decision
    assert decision["safety"]["decision_influence"] is False
    assert decision["safety"]["owner_creation_allowed"] is False
    assert decision["safety"]["paper_entry_allowed"] is False


def test_rejects_probability_from_another_causal_row() -> None:
    changed = deepcopy(probability())
    changed["dataset_row_id"] = "other"
    with pytest.raises(ValueError, match="CAUSAL_ROW_MISMATCH"):
        build_shadow_weather_decision(row(), changed, heating_state="HEATING_CONFIRMED")


def test_rejects_price_driven_exact_next_change() -> None:
    changed = deepcopy(probability())
    changed["exact_next"]["token_id"] = "cheaper-token"
    with pytest.raises(ValueError, match="EXACT_NEXT_MISMATCH"):
        build_shadow_weather_decision(row(), changed, heating_state="HEATING_CONFIRMED")


def test_requires_confirmed_heating_and_actionable_source() -> None:
    with pytest.raises(ValueError, match="HEATING_NOT_CONFIRMED"):
        build_shadow_weather_decision(row(), probability(), heating_state="WATCHING")
    changed = row()
    changed["source_state"] = "CONFLICT"
    with pytest.raises(ValueError, match="SOURCE_NOT_ACTIONABLE"):
        build_shadow_weather_decision(changed, probability(), heating_state="HEATING_CONFIRMED")


def test_rejects_asserted_heating_without_observed_running_max_advance() -> None:
    changed = row()
    changed["previous_reached_value"] = 30
    changed["feature_snapshot"]["operational_previous_max_native"]["value"] = 30
    with pytest.raises(ValueError, match="OBSERVED_HEATING_TRANSITION_INVALID"):
        build_shadow_weather_decision(
            changed, probability(), heating_state="HEATING_CONFIRMED",
        )
