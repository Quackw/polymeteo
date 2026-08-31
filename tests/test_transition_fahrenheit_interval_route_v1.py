from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    transition_event_identity,
)
from tests.test_transition_dataset_adapters_v2 import busan_bundle


def test_fahrenheit_range_reaches_exact_contiguous_market_interval() -> None:
    value = busan_bundle()
    request = value["request"]
    event = value["atomic_probability_passport"]["events"][0]
    reached_bucket = {
        "bucket_label": "82", "bucket_market_unit": 82,
        "bucket_interval_c": {"low": 27.5, "high": 28.611111},
        "token_id": "yes-82-83", "condition_id": "c82", "market_slug": "m82",
        "side": "YES",
    }
    target_bucket = {
        "bucket_label": "84", "bucket_market_unit": 84,
        "bucket_interval_c": {"low": 28.611111, "high": 29.722222},
        "token_id": "yes-84-85", "condition_id": "c84", "market_slug": "m84",
        "side": "YES",
    }
    _, transition_id = transition_event_identity(
        station="KATL", local_date=request["local_date"], source_event_id="obs-82",
        reached_bucket=reached_bucket, target_bucket=target_bucket,
    )
    request.update({
        "request_id": transition_id, "transition_event_id": transition_id,
        "transition_identity_schema_version": MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
        "source_event_id": "obs-82", "station": "KATL",
        "previous_max_native": 81.0, "new_max_native": 82.0,
        "reached_temperature": 82.0, "target_temperature": 84.0,
        "native_unit": "F", "market_unit": "F",
        "reached_bucket": reached_bucket, "target_bucket": target_bucket,
    })
    event.update({"icao": "KATL", "weather": {"running_daily_max_c": 28.0}})
    event["ladder_roles"]["current_yes"] = {
        **reached_bucket, "present": True,
        "capture_generation_id": event["capture_generation_id"],
    }
    event["ladder_roles"]["higher_step_1_yes"].update({
        **target_bucket,
        "capture_generation_id": event["capture_generation_id"],
    })

    result = adapt_station_max_jump_bundle(value)
    assert result.status == "FROZEN_PENDING_LABEL"
    assert result.row is not None
    assert result.row["exact_next"]["token_id"] == "yes-84-85"
    assert result.row["exact_next"]["bucket_native_value"] == 84
