from __future__ import annotations

from copy import deepcopy

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle


def busan_bundle() -> dict:
    generation = "rkpk-20260821-015256"
    request = {
        "schema_version": "station_max_jump_atomic_request_v1",
        "request_id": "f891-busan-reached33",
        "station": "RKPK",
        "city": "Busan",
        "local_date": "2026-08-21",
        "previous_max_native": 32.0,
        "new_max_native": 33.0,
        "observed_at_utc": "2026-08-21T01:46:45Z",
        "captured_at_utc": "2026-08-21T01:52:56Z",
        "native_unit": "C",
        "market_unit": "C",
        "trigger_source": "wu_fast_current",
        "local_day_max_provenance": {"status": "PROVEN", "station": "RKPK"},
    }
    next_role = {
        "present": True,
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-21T01:53:02Z",
        "side": "YES",
        "bucket_label": "34",
        "bucket_market_unit": 34,
        "bucket_interval_c": {"low": 33.5, "high": 34.5},
        "token_id": "busan-yes34-token",
        "condition_id": "busan-condition",
        "market_slug": "highest-temperature-in-busan-on-august-21-2026-34c",
    }
    return {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "request": request,
        "atomic_probability_passport": {
            "capture_generation_id": generation,
            "events": [{
                "icao": "RKPK",
                "local_date": "2026-08-21",
                "capture_generation_id": generation,
                "captured_at_utc": "2026-08-21T01:53:10Z",
                "source_status": "complete",
                "weather": {"running_daily_max_c": 33.0},
                "ladder_roles": {"higher_step_1_yes": next_role},
            }],
        },
        "validation": {"status": "PROVEN", "reasons": []},
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
        },
    }


def test_actual_shaped_busan_bundle_freezes_real_exact_next_identity() -> None:
    result = adapt_station_max_jump_bundle(busan_bundle())
    assert result.status == "FROZEN_PENDING_LABEL"
    assert result.row is not None
    assert result.row["station"] == "RKPK"
    assert result.row["reached_value"] == 33
    assert result.row["exact_next"]["bucket_label"] == "34"
    assert result.row["exact_next"]["token_id"] == "busan-yes34-token"
    assert result.row["adapter_evidence"]["exact_next_identity_derived"] is False
    assert result.row["feature_snapshot"]["reached_to_atomic_seconds"]["value"] == 14
    assert result.row["safety"]["decision_influence"] is False


def test_multi_degree_jump_reanchors_reached_and_exact_next_without_synthetic_rows() -> None:
    value = busan_bundle()
    request = value["request"]
    event = value["atomic_probability_passport"]["events"][0]
    role = event["ladder_roles"]["higher_step_1_yes"]
    request.update({"previous_max_native": 31.0, "new_max_native": 33.0})
    role.update({
        "bucket_label": "34", "bucket_market_unit": 34,
        "bucket_interval_c": {"low": 33.5, "high": 34.5},
    })

    result = adapt_station_max_jump_bundle(value)

    assert result.status == "FROZEN_PENDING_LABEL"
    assert result.row is not None
    assert result.row["previous_reached_value"] == 31
    assert result.row["reached_value"] == 33
    assert result.row["exact_next"]["bucket_native_value"] == 34
    diagnostic = result.row["adapter_evidence"]["reached_advance"]
    assert diagnostic["reason_code"] == "REACHED_MULTI_DEGREE_ADVANCE"
    assert diagnostic["intermediate_levels"] == [32.0]
    assert diagnostic["intermediate_events_created"] is False


def test_plus_three_uses_only_new_reached_plus_one() -> None:
    value = busan_bundle()
    value["request"].update({"previous_max_native": 30.0, "new_max_native": 33.0})
    row = adapt_station_max_jump_bundle(value).row
    assert row is not None
    assert row["reached_value"] == 33
    assert row["exact_next"]["bucket_native_value"] == 34
    assert row["adapter_evidence"]["reached_advance"]["intermediate_levels"] == [31.0, 32.0]


def test_role_adjacent_to_stale_previous_max_is_rejected() -> None:
    value = busan_bundle()
    value["request"].update({"previous_max_native": 31.0, "new_max_native": 33.0})
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role.update({
        "bucket_label": "32", "bucket_market_unit": 32,
        "bucket_interval_c": {"low": 31.5, "high": 32.5},
    })
    result = adapt_station_max_jump_bundle(value)
    assert result.status == "REJECTED"
    assert result.reason_code == "TRANSITION_EXACT_NEXT_MARKET_MISSING"


def test_fahrenheit_multi_degree_uses_native_exact_next_not_celsius_bounds() -> None:
    value = busan_bundle()
    request = value["request"]
    event = value["atomic_probability_passport"]["events"][0]
    role = event["ladder_roles"]["higher_step_1_yes"]
    request.update({
        "station": "KATL", "previous_max_native": 88.0,
        "new_max_native": 90.0, "native_unit": "F", "market_unit": "F",
    })
    event.update({"icao": "KATL", "weather": {"running_daily_max_c": 32.222222}})
    role.update({
        "bucket_label": "91°F", "bucket_market_unit": 91,
        "bucket_interval_c": {"low": 32.5, "high": 33.5},
    })
    row = adapt_station_max_jump_bundle(value).row
    assert row is not None
    assert row["reached_value"] == 90
    assert row["exact_next"]["bucket_native_value"] == 91
    assert row["adapter_evidence"]["reached_advance"]["native_unit"] == "F"


def test_missing_real_token_is_visible_rejection_not_arithmetic_fallback() -> None:
    value = busan_bundle()
    value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]["token_id"] = None
    result = adapt_station_max_jump_bundle(value)
    assert result.status == "REJECTED"
    assert result.reason_code == "TRANSITION_EXACT_NEXT_IDENTITY_INCOMPLETE"


def test_structurally_missing_new_exact_next_has_no_neighbor_fallback() -> None:
    value = busan_bundle()
    value["request"].update({"previous_max_native": 31.0, "new_max_native": 33.0})
    value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ] = {"present": False, "status": "market_bucket_not_listed"}
    result = adapt_station_max_jump_bundle(value)
    assert result.status == "REJECTED"
    assert result.reason_code == "TRANSITION_EXACT_NEXT_MARKET_MISSING"


def test_generation_mismatch_is_rejected() -> None:
    value = busan_bundle()
    value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]["capture_generation_id"] = "old-generation"
    result = adapt_station_max_jump_bundle(value)
    assert result.reason_code == "TRANSITION_EXACT_NEXT_ROLE_NOT_PROVEN"


def test_unproven_bundle_and_unsafe_bundle_are_rejected() -> None:
    unproven = busan_bundle()
    unproven["validation"] = {"status": "NO_EVIDENCE", "reasons": ["book_missing"]}
    assert adapt_station_max_jump_bundle(unproven).reason_code == (
        "ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN"
    )
    unsafe = busan_bundle()
    unsafe["safety"]["decision_influence"] = True
    assert adapt_station_max_jump_bundle(unsafe).reason_code == (
        "ADAPTER_ATOMIC_SAFETY_NOT_PROVEN"
    )


def test_adapter_is_idempotent_and_does_not_mutate_bundle() -> None:
    value = busan_bundle()
    before = deepcopy(value)
    first = adapt_station_max_jump_bundle(value).row
    second = adapt_station_max_jump_bundle(value).row
    assert first is not None and second is not None
    assert first["dataset_row_id"] == second["dataset_row_id"]
    assert value == before


def test_late_decision_cannot_rewrite_reached_clock() -> None:
    value = busan_bundle()
    result = adapt_station_max_jump_bundle(
        value, decision_at_utc="2026-08-21T01:50:00Z"
    )
    assert result.reason_code == "CAUSAL_REACHED_CLOCK_INVALID"


def test_reached_superseded_before_book_is_not_paired_with_later_target() -> None:
    value = busan_bundle()
    value["atomic_probability_passport"]["events"][0]["weather"][
        "running_daily_max_c"
    ] = 34.0
    result = adapt_station_max_jump_bundle(value)
    assert result.status == "REJECTED"
    assert result.reason_code == "REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK"


def test_causal_temperature_sequence_derives_momentum_without_future_rows() -> None:
    value = busan_bundle()
    event = value["atomic_probability_passport"]["events"][0]
    event["weather"]["wu_intraday_settlement_station_observation"] = {
        "fetched_at_utc": "2026-08-21T01:52:40Z",
        "payload_quality_status": "PROVEN",
        "settlement_source_identity_status": "PROVEN",
        "normalized_observations": [
            {"observed_at_utc": "2026-08-21T00:00:00Z", "observed_at_local": "09:00", "temp_native": 30, "native_unit": "C"},
            {"observed_at_utc": "2026-08-21T00:30:00Z", "observed_at_local": "09:30", "temp_native": 31, "native_unit": "C"},
            {"observed_at_utc": "2026-08-21T01:00:00Z", "observed_at_local": "10:00", "temp_native": 33, "native_unit": "C"},
            {"observed_at_utc": "2026-08-21T02:00:00Z", "observed_at_local": "11:00", "temp_native": 99, "native_unit": "C"},
        ],
    }
    row = adapt_station_max_jump_bundle(value).row
    assert row is not None
    snapshot = row["feature_snapshot"]
    assert len(snapshot["recent_temperature_sequence"]["value"]) == 3
    assert snapshot["heating_velocity"]["value"] == 4.0
    assert snapshot["heating_acceleration"]["value"] == 4.0
    assert snapshot["time_since_last_high"]["value"] == 1800.0
