from __future__ import annotations

import json
from pathlib import Path

from core.transition_calibration_edge_v1 import build_edge_observation


ROOT = Path(__file__).resolve().parents[1]


def contract():
    return json.loads((ROOT / "config/transition_calibration_edge_v1.json").read_text())


def receipt():
    common = {
        "dataset_row_id": "row-1", "decision_at_utc": "2026-08-22T10:00:00Z",
        "station": "UUWW", "market_date": "2026-08-22",
        "reached_value": 20, "exact_next": {
            "token_id": "yes-21", "side": "YES", "bucket_label": "21",
            "condition_id": "0xcondition21", "market_id": "market-21",
        },
    }
    return {
        "status": "SCORED", "shadow_observation_id": "shadow-1", **common,
        "probability_outputs": [
            {**common, "model_role": "FULL_CONTROL", "transition_probability_raw": 0.7, "calibrated_p_next": 0.68},
            {**common, "model_role": "SIMPLIFIED_SHADOW", "transition_probability_raw": 0.6, "calibrated_p_next": 0.59},
        ],
    }


def book():
    return {
        "station": "UUWW", "station_local_date": "2026-08-22",
        "generation_id": "shadow-1",
        "token_id": "yes-21", "side": "YES", "bucket_label": "21",
        "asset_id": "yes-21", "condition_id": "0xcondition21",
        "book_market": "0xcondition21", "market_id": "market-21",
        "book_requested_at": "2026-08-22T10:00:01Z",
        "market_snapshot_time": "2026-08-22T10:00:02Z",
        "book_received_at": "2026-08-22T10:00:03Z",
        "causal_attempt": 1, "first_valid_causal_result": True,
        "minimum_order_shares": "5", "minimum_order_notional": "0",
        "bids": [{"price": "0.39", "size": "20"}],
        "asks": [{"price": "0.40", "size": "2"}, {"price": "0.45", "size": "10"}],
    }


def test_causal_vwap_and_raw_edge_are_decimal_and_non_economic():
    result = build_edge_observation(receipt(), book(), contract())
    assert result["status"] == "ACCEPTED"
    assert result["execution"]["vwap_per_1_payout"] == "0.4333333333333333333333333333"
    assert result["raw_edge"]["FULL_CONTROL"] == "0.2666666666666666666666666667"
    assert result["market"]["midpoint_reference_probability"] == "0.395"
    assert result["net_edge_status"] == "NET_EDGE_UNKNOWN"
    assert result["economic_action"] == "NONE"
    assert result["safety"]["order_path_allowed"] is False


def test_missing_market_and_unknown_minimum_are_visible_waiting():
    assert build_edge_observation(receipt(), None, contract())["reason_code"] == "CAUSAL_MARKET_EVIDENCE_MISSING"
    value = book()
    value.pop("minimum_order_shares")
    value.pop("minimum_order_notional")
    assert build_edge_observation(receipt(), value, contract())["reason_code"] == "MARKET_MIN_ORDER_EVIDENCE_MISSING"


def test_future_backdating_identity_mismatch_and_depth_fail_closed():
    value = book()
    value["book_requested_at"] = "2026-08-22T09:59:59Z"
    assert build_edge_observation(receipt(), value, contract())["reason_code"] == "CAUSAL_MARKET_CLOCK_INVALID"
    value = book()
    value["token_id"] = "wrong"
    assert build_edge_observation(receipt(), value, contract())["reason_code"] == "CAUSAL_MARKET_IDENTITY_MISMATCH"
    value = book()
    value["asks"] = [{"price": "0.40", "size": "1"}]
    result = build_edge_observation(receipt(), value, contract())
    assert result["reason_code"] == "NON_EXECUTABLE_DEPTH"
    assert result["execution"]["fill_ratio"] == "0.1666666666666666666666666667"


def test_invalid_probability_and_crossed_book_fail_closed():
    value = receipt()
    value["probability_outputs"][0]["transition_probability_raw"] = float("nan")
    assert build_edge_observation(value, book(), contract())["reason_code"] == "PROBABILITY_OUT_OF_RANGE"
    value = book()
    value["bids"] = [{"price": "0.50", "size": "20"}]
    assert build_edge_observation(receipt(), value, contract())["reason_code"] == "MARKET_BOOK_CROSSED"


def test_observation_is_idempotent_and_has_no_reachable_economic_authority():
    first = build_edge_observation(receipt(), book(), contract())
    second = build_edge_observation(receipt(), book(), contract())
    assert first == second
    assert first["observation_id"] == second["observation_id"]
    assert all(value is False for key, value in first["safety"].items() if key != "shadow_only")
