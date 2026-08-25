from __future__ import annotations

from copy import deepcopy

import pytest

from core.transition_dataset_v2 import (
    attach_outcome_label,
    build_dataset_row,
    validate_training_cutoff,
)


def reached(*, station="RKPK", source_state="FAST_LEADS") -> dict:
    return {
        "reached_event_id": f"{station}-reached-33",
        "generation_id": f"{station}-g1",
        "station": station,
        "market_date": "2026-08-21",
        "timezone": "Asia/Seoul",
        "market_units": "C",
        "reached_value": 33,
        "previous_reached_value": 32,
        "observed_at_utc": "2026-08-21T01:46:45Z",
        "received_at_utc": "2026-08-21T01:52:56Z",
        "source_state": source_state,
        "source_evidence": "operational_same_station",
    }


def exact_next() -> dict:
    return {
        "bucket_label": "34",
        "token_id": "yes34-token",
        "market_id": "busan-aug21",
        "condition_id": "condition",
        "side": "YES",
        "bucket_bounds": {"low": 33.5, "high": 34.5},
    }


def features() -> list[dict]:
    return [
        {
            "name": "forecast_tmax_c",
            "value": 30.0,
            "observed_at_utc": "2026-08-21T00:00:00Z",
            "known_at_utc": "2026-08-21T00:05:00Z",
            "provenance": "forecast_snapshot",
            "evidence_grade": "PROVEN",
        },
        {
            "name": "operational_reached_c",
            "value": 33.0,
            "observed_at_utc": "2026-08-21T01:46:45Z",
            "known_at_utc": "2026-08-21T01:52:56Z",
            "provenance": "wu_fast_current",
            "evidence_grade": "PROVEN",
        },
    ]


def test_busan_reached33_is_frozen_even_when_forecast_is_30() -> None:
    result = build_dataset_row(
        reached(), exact_next=exact_next(), features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    )
    assert result.status == "FROZEN_PENDING_LABEL"
    assert result.row is not None
    assert result.row["reached_value"] == 33
    assert result.row["exact_next"]["bucket_label"] == "34"
    assert result.row["feature_snapshot"]["forecast_tmax_c"]["value"] == 30


def test_amsterdam_reached17_cannot_borrow_probability_for_yes21() -> None:
    amsterdam = reached(station="EHAM")
    amsterdam["reached_value"] = 17
    amsterdam["previous_reached_value"] = 16
    far_market = {
        **exact_next(),
        "bucket_label": "21",
        "token_id": "yes21-token",
        "bucket_bounds": {"low": 20.5, "high": 21.5},
    }
    result = build_dataset_row(
        amsterdam, exact_next=far_market, features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    )
    assert result.status == "REJECTED"
    assert result.reason_code == "TRANSITION_EXACT_NEXT_NOT_ADJACENT"
    assert result.row is None


def test_wellington_late_history_cannot_become_decision_feature() -> None:
    wellington_reached = reached(station="NZWN")
    wellington_reached["reached_value"] = 14
    wellington_reached["previous_reached_value"] = 13
    wellington_reached["observed_at_utc"] = "2026-08-21T01:20:00Z"
    wellington_reached["received_at_utc"] = "2026-08-21T01:25:00Z"
    late = features()
    late[1]["value"] = 14.0
    late[1]["observed_at_utc"] = "2026-08-21T01:20:00Z"
    late[1]["known_at_utc"] = "2026-08-21T01:25:00Z"
    late.append({
        "name": "strict_history_peak_c",
        "value": 15.0,
        "observed_at_utc": "2026-08-21T01:30:00Z",
        "known_at_utc": "2026-08-21T02:15:07Z",
        "provenance": "strict_history",
        "evidence_grade": "PROVEN_LATER",
    })
    wellington_exact = {
        **exact_next(), "bucket_label": "15", "token_id": "yes15-token",
        "bucket_bounds": {"low": 14.5, "high": 15.5},
    }
    result = build_dataset_row(
        wellington_reached, exact_next=wellington_exact, features=late,
        decision_at_utc="2026-08-21T01:31:00Z",
    )
    assert result.status == "REJECTED"
    assert result.reason_code == "CAUSAL_FEATURE_FROM_FUTURE:strict_history_peak_c"


def test_later_history_can_label_but_cannot_mutate_features() -> None:
    frozen = build_dataset_row(
        reached(), exact_next=exact_next(), features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    ).row
    assert frozen is not None
    before = deepcopy(frozen["feature_snapshot"])
    labelled = attach_outcome_label(
        frozen, next_reached=True,
        label_known_at_utc="2026-08-22T03:00:00Z",
        label_source="official_closeout",
    )
    assert labelled.status == "LABELLED"
    assert labelled.row is not None
    assert labelled.row["target_next_reached"] is True
    assert labelled.row["feature_snapshot"] == before


@pytest.mark.parametrize("source_state", ["CONFLICT", "INVALID"])
def test_conflict_or_invalid_source_never_freezes_row(source_state: str) -> None:
    result = build_dataset_row(
        reached(source_state=source_state), exact_next=exact_next(),
        features=features(), decision_at_utc="2026-08-21T01:53:00Z",
    )
    assert result.status == "REJECTED"
    assert result.reason_code == f"SOURCE_{source_state}"


def test_training_cutoff_rejects_future_label() -> None:
    frozen = build_dataset_row(
        reached(), exact_next=exact_next(), features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    ).row
    assert frozen is not None
    labelled = attach_outcome_label(
        frozen, next_reached=True,
        label_known_at_utc="2026-08-22T03:00:00Z",
        label_source="official_closeout",
    ).row
    assert labelled is not None
    with pytest.raises(ValueError, match="AT_OR_AFTER_CUTOFF"):
        validate_training_cutoff([labelled], cutoff_utc="2026-08-22T02:00:00Z")
    validate_training_cutoff([labelled], cutoff_utc="2026-08-23T00:00:00Z")


def test_row_identity_is_idempotent() -> None:
    first = build_dataset_row(
        reached(), exact_next=exact_next(), features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    ).row
    second = build_dataset_row(
        reached(), exact_next=exact_next(), features=features(),
        decision_at_utc="2026-08-21T01:53:00Z",
    ).row
    assert first is not None and second is not None
    assert first["dataset_row_id"] == second["dataset_row_id"]
    assert first["safety"]["decision_influence"] is False
