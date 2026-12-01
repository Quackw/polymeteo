from __future__ import annotations

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from analysis.transition_feature_coverage_v2 import (
    REQUIRED_FEATURES,
    audit_dataset_row,
    summarize_coverage,
)
from tests.test_transition_dataset_adapters_v2 import busan_bundle


def test_partial_real_shaped_row_is_not_declared_model_ready() -> None:
    row = adapt_station_max_jump_bundle(busan_bundle()).row
    assert row is not None
    audit = audit_dataset_row(row)
    assert audit["feature_status"]["station"]["status"] == "PROVEN"
    assert audit["feature_status"]["city"]["status"] == "PROVEN"
    assert audit["feature_status"]["season"]["status"] == "PROVEN"
    assert audit["feature_status"]["source_latency"]["status"] == "PROVEN"
    assert audit["feature_status"]["heating_velocity"]["status"] == "MISSING"
    assert audit["model_ready"] is False


def test_future_feature_is_never_counted_as_covered() -> None:
    row = adapt_station_max_jump_bundle(busan_bundle()).row
    assert row is not None
    row["feature_snapshot"]["wind"] = {
        "value": 8,
        "observed_at_utc": "2026-08-21T01:52:00+00:00",
        "known_at_utc": "2026-08-21T02:00:00+00:00",
        "evidence_grade": "PROVEN_LATER",
    }
    audit = audit_dataset_row(row)
    assert audit["feature_status"]["wind"]["status"] == "FUTURE"
    assert audit["model_ready"] is False


def test_complete_synthetic_contract_is_ready_without_setting_threshold() -> None:
    row = adapt_station_max_jump_bundle(busan_bundle()).row
    assert row is not None
    for name in REQUIRED_FEATURES:
        if name in {"station", "date", "reached", "target_next", "source_state"}:
            continue
        if name == "source_latency":
            continue
        row["feature_snapshot"][name] = {
            "value": 1,
            "observed_at_utc": "2026-08-21T01:52:00+00:00",
            "known_at_utc": "2026-08-21T01:52:30+00:00",
            "evidence_grade": "PROVEN",
        }
    audit = audit_dataset_row(row)
    assert audit["model_ready"] is True
    summary = summarize_coverage([row])
    assert summary["decision"] == "READY_FOR_BASELINE"
    assert "threshold" not in summary


def test_empty_coverage_is_not_ready() -> None:
    summary = summarize_coverage([])
    assert summary["decision"] == "NOT_READY_FOR_MODEL"
    assert summary["row_count"] == 0
