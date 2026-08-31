from __future__ import annotations

from core.transition_calibration_evaluation_adapter_v1 import build_evaluation_rows


def receipt(identity="s1"):
    return {
        "shadow_observation_id": identity, "status": "SCORED", "dataset_row_id": "r1",
        "station": "EFHK", "market_date": "2026-08-21",
        "decision_at_utc": "2026-08-21T10:00:00Z",
        "probability_outputs": [
            {"model_role": "FULL_CONTROL", "transition_probability_raw": 0.6},
            {"model_role": "SIMPLIFIED_SHADOW", "transition_probability_raw": 0.55},
        ],
    }


def outcome(identity="s1"):
    return {
        "shadow_observation_id": identity, "status": "LABELLED",
        "label_known_at_utc": "2026-08-21T23:00:00Z", "target_next_reached": True,
        "label_evidence": {"closeout_reason": "official_station_date_daily_max_finalized"},
    }


def test_join_preserves_raw_probability_and_does_not_invent_market():
    rows, report = build_evaluation_rows([receipt()], [outcome()])
    assert rows[0]["full_raw"] == 0.6
    assert rows[0]["market_midpoint"] is None
    assert rows[0]["market_status"] == "WAITING_CAUSAL_REQUEST_RECEIVE_BOOK"
    assert report["market_midpoint_waiting_count"] == 1
    assert report["safety"]["future_market_fill_allowed"] is False


def test_missing_receipt_is_visible_rejection():
    rows, report = build_evaluation_rows([], [outcome()])
    assert rows == []
    assert report["rejection_reasons"] == {"PROBABILITY_RECEIPT_MISSING": 1}


def test_observer_rerun_timestamp_difference_is_deduplicated():
    first = receipt()
    first["observer_recorded_at_utc"] = "2026-08-21T10:01:00Z"
    second = dict(first)
    second["observer_recorded_at_utc"] = "2026-08-21T10:02:00Z"
    rows, report = build_evaluation_rows([first, second], [outcome()])
    assert len(rows) == 1
    assert report["probability_receipt_count"] == 1

