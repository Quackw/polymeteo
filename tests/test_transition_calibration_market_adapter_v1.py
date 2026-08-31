from __future__ import annotations

from core.transition_calibration_market_adapter_v1 import adapt_atomic_bundle_market
from core.transition_calibration_edge_v1 import build_edge_observation
from core.transition_shadow_observer_v1 import sha256_json


def bundle():
    role = {
        "request_started_at_utc": "2026-08-22T10:00:01Z",
        "received_at_utc": "2026-08-22T10:00:02Z",
        "book_timestamp": "1787392801500",
        "capture_generation_id": "g1", "token_id": "t1", "side": "YES", "present": True,
        "bucket_label": "31", "order_min_size": 5, "min_tick": 0.01,
        "condition_id": "c1", "market_slug": "market-31",
        "bids_top": [{"price": 0.4, "size": 10}],
        "asks_top": [{"price": 0.5, "size": 10}],
        "book_hash": "hash", "fetch_status": "ok",
    }
    return {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "request": {"request_id": "r1", "station": "LTAC", "local_date": "2026-08-22"},
        "atomic_probability_passport": {"capture_generation_id": "g1", "events": [{
            "icao": "LTAC", "local_date": "2026-08-22", "capture_generation_id": "g1",
            "ladder_roles": {"higher_step_1_yes": role},
        }]},
        "request_attempt_count": 1,
        "request_attempt_history": [{"attempt": 1, "status": "PROVEN"}],
        "request_attempt_lineage_complete": True,
        "first_valid_request_attempt": True,
        "validation": {"status": "PROVEN", "reasons": []},
    }


def receipt(value):
    return {
        "source_request_id": "r1", "source_bundle_sha256": sha256_json(value),
        "station": "LTAC", "market_date": "2026-08-22", "capture_generation_id": "g1",
        "decision_at_utc": "2026-08-22T10:00:03Z", "shadow_observation_id": "eval1",
        "transition_evaluation_id": "eval1", "exact_next": {"token_id": "t1"},
    }


def test_future_bundle_preserves_full_causal_market_timeline():
    source = bundle()
    value, reason = adapt_atomic_bundle_market(source, receipt(source))
    assert reason == "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
    assert value["book_requested_at"] == "2026-08-22T10:00:01+00:00"
    assert value["book_received_at"] == "2026-08-22T10:00:02+00:00"
    assert value["causal_attempt"] == 1
    assert value["first_valid_causal_result"] is True
    assert value["economic_action"] == "NONE"


def test_subsecond_receive_clock_does_not_create_false_future_snapshot():
    source = bundle()
    role = source["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]
    role["request_started_at_utc"] = "2026-08-22T10:00:01.100000Z"
    role["book_timestamp"] = "1787392802242"
    role["received_at_utc"] = "2026-08-22T10:00:02.287431Z"
    expected = receipt(source)
    expected["decision_at_utc"] = "2026-08-22T10:00:02.500000Z"

    market, reason = adapt_atomic_bundle_market(source, expected)

    assert reason == "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
    assert market["market_snapshot_time"] == "2026-08-22T10:00:02.242000+00:00"
    assert market["book_received_at"] == "2026-08-22T10:00:02.287431+00:00"


def test_atomic_capture_time_is_enough_when_request_start_was_not_saved():
    value = bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role.pop("request_started_at_utc")
    role["captured_at_utc"] = role["received_at_utc"]
    adapted, reason = adapt_atomic_bundle_market(value, receipt(value))
    assert reason == "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
    assert adapted["book_requested_at"] is None


def test_generation_token_station_date_and_link_mismatches_are_distinct():
    value = bundle()
    expected = receipt(value)
    expected["capture_generation_id"] = "other"
    assert adapt_atomic_bundle_market(value, expected)[1] == "CAUSAL_BOOK_GENERATION_MISMATCH"

    expected = receipt(value); expected["exact_next"]["token_id"] = "other"
    assert adapt_atomic_bundle_market(value, expected)[1] == "CAUSAL_BOOK_TOKEN_MISMATCH"

    expected = receipt(value); expected["market_date"] = "2026-08-23"
    assert adapt_atomic_bundle_market(value, expected)[1] == "CAUSAL_BOOK_STATION_DATE_MISMATCH"

    expected = receipt(value); expected["source_request_id"] = "other"
    assert adapt_atomic_bundle_market(value, expected)[1] == "CAUSAL_BOOK_LINK_ID_LOST"


def test_later_book_is_not_accepted():
    value = bundle()
    role = value["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role["received_at_utc"] = "2026-08-22T10:00:04Z"
    adapted, reason = adapt_atomic_bundle_market(value, receipt(value))
    assert adapted is None
    assert reason == "CAUSAL_BOOK_SNAPSHOT_TOO_LATE"


def test_wellington_yes16_book_reaches_downstream_unchanged():
    source = bundle()
    source["request"].update({"request_id": "ffb8", "station": "NZWN"})
    source["atomic_probability_passport"]["events"][0].update({"icao": "NZWN"})
    role = source["atomic_probability_passport"]["events"][0]["ladder_roles"]["higher_step_1_yes"]
    role.update({
        "token_id": "88573185575679671155292421724362508827575127404336892985874458392152522915090",
        "book_hash": "4f51be9deac1589e897c3f66a858fcccb8434c29",
        "received_at_utc": "2026-08-22T02:00:23Z",
        "request_started_at_utc": "2026-08-22T02:00:22Z",
        "book_timestamp": "1787364017974",
    })
    expected = receipt(source)
    expected.update({
        "source_request_id": "ffb8", "station": "NZWN",
        "decision_at_utc": "2026-08-22T02:00:23Z",
    })
    expected["exact_next"]["token_id"] = role["token_id"]
    expected["exact_next"].update({
        "side": "YES", "bucket_label": role["bucket_label"],
        "condition_id": role["condition_id"], "market_id": role["market_slug"],
    })
    expected.update({
        "status": "SCORED", "dataset_row_id": "wellington-row",
        "probability_outputs": [
            {"model_role": "FULL_CONTROL", "transition_probability_raw": 0.135, "calibrated_p_next": 0.135},
            {"model_role": "SIMPLIFIED_SHADOW", "transition_probability_raw": 0.193, "calibrated_p_next": 0.193},
        ],
    })
    market, reason = adapt_atomic_bundle_market(source, expected)
    assert reason == "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
    assert market["token_id"] == role["token_id"]
    assert market["book_received_at"] == "2026-08-22T02:00:23+00:00"
    assert market["book_hash"] == role["book_hash"]
    assert market["book_age_at_evaluation_seconds"] == 0.0
    edge = build_edge_observation(expected, market, {
        "contract_version": "wellington-regression-v1",
        "research_quantity_shares": "6", "max_market_latency_seconds": "300",
        "fee_contract": {"status": "UNKNOWN"},
    })
    assert edge["status"] == "ACCEPTED"
    assert edge["reason_code"] != "CAUSAL_MARKET_EVIDENCE_MISSING"
    assert edge["market"]["causal_book_hash"] == role["book_hash"]
