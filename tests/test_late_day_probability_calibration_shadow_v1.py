from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from core.late_day_probability_calibration import (
    calibrate_surface,
    stable_conditional_interval_probability,
)
from work.build_late_day_probability_calibration_shadow_v1 import build_report


ROOT = Path(__file__).resolve().parents[1]


def contract() -> dict:
    value = json.loads(
        (ROOT / "config" / "late_day_probability_calibration_shadow_v1.contract").read_text()
    )
    value["activation_boundary_utc"] = "2026-09-01T00:00:00+00:00"
    return value


def passport(*, hour: int = 16, compatibility: str = "PROVEN") -> dict:
    captured = f"2026-09-01T{hour:02d}:00:00+00:00"
    surface_rows = [
        {"bucket_label": "25", "bucket_market_unit": 25, "interval_c": {"low": None, "high": 25.5}, "probability": 0.2},
        {"bucket_label": "26", "bucket_market_unit": 26, "interval_c": {"low": 25.5, "high": 26.5}, "probability": 0.5},
        {"bucket_label": "≥27", "bucket_market_unit": 27, "interval_c": {"low": 26.5, "high": None}, "probability": 0.3},
    ]
    ladder = [
        {
            "side": "YES", "bucket_label": row["bucket_label"],
            "bucket_interval_c": row["interval_c"], "token_id": f"yes-{index}",
            "market_slug": f"bucket-{index}", "condition_id": f"condition-{index}",
            "book_hash": f"book-{index}", "book_timestamp": "1",
            "captured_at_utc": captured, "best_ask": 0.4, "best_bid": 0.3,
            "ask_depth_usd": 10, "bid_depth_usd": 10,
        }
        for index, row in enumerate(surface_rows)
    ]
    return {
        "schema_version": "atomic_probability_passport_v1",
        "probability_formula_version": "market_interval_exact_run_calibrated_normal_v3",
        "capture_generation_id": "generation-1",
        "captured_at_utc": captured,
        "generated_at_utc": captured,
        "safety": {
            "paper_only": True, "decision_influence": False, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
        "events": [{
            "icao": "TEST", "local_date": "2026-09-01", "event_slug": "test-event",
            "capture_generation_id": "generation-1", "captured_at_utc": captured,
            "model": {
                "mean_true_tmax_c": 26.0, "std_true_tmax_c": 1.0,
                "calibration_compatibility": {"status": compatibility},
            },
            "weather": {"wu_intraday_settlement_station_observation": {"timezone": "UTC"}},
            "probability_surface": {
                "status": "available", "interval_topology": "complete",
                "conditioning_floor_c": 24.0, "rows": surface_rows,
                "total_probability_mass": 1.0,
            },
            "market_ladder": ladder,
        }],
    }


def test_survival_arithmetic_keeps_extreme_conditional_mass() -> None:
    rows = [
        {"bucket_label": "≤26", "bucket_market_unit": 26, "interval_c": {"low": None, "high": 26.5}},
        {"bucket_label": "27", "bucket_market_unit": 27, "interval_c": {"low": 26.5, "high": 27.5}},
        {"bucket_label": "≥28", "bucket_market_unit": 28, "interval_c": {"low": 27.5, "high": None}},
    ]
    result = calibrate_surface(
        rows, mean=23.451, std=0.746, observed_floor=26.0,
        delta_mean_c=-1.1015625, sigma_multiplier=0.6065306597126334,
    )
    assert result["total_probability_mass"] == pytest.approx(1.0, abs=1e-7)
    assert result["rows"][0]["probability"] > 0


def test_floor_still_makes_lower_bucket_impossible() -> None:
    assert stable_conditional_interval_probability(24.5, 25.5, 24.0, 1.0, 26.0) == 0.0


def test_builder_applies_only_at_late_anchor_and_retains_baseline() -> None:
    report = build_report(
        passport(hour=16), contract(),
        generated_at=datetime(2026, 9, 1, 16, 1, tzinfo=timezone.utc),
    )
    row = report["events"][0]
    assert row["application_status"] == "APPLIED"
    assert row["candidate_confidence_status"] == "UNCALIBRATED"
    assert row["baseline"]["modal"]["bucket_label"] == "26"
    assert row["candidate"]["total_probability_mass"] == pytest.approx(1.0, abs=0.001)
    assert row["candidate_market"]["decision_influence"] is False
    assert report["safety"]["shadow_only"] is True


def test_builder_preserves_morning_and_incompatible_rows_as_not_applied() -> None:
    morning = build_report(
        passport(hour=10), contract(),
        generated_at=datetime(2026, 9, 1, 10, 1, tzinfo=timezone.utc),
    )["events"][0]
    incompatible = build_report(
        passport(hour=16, compatibility="NO_EVIDENCE"), contract(),
        generated_at=datetime(2026, 9, 1, 16, 1, tzinfo=timezone.utc),
    )["events"][0]
    assert morning["application_status"] == "NOT_APPLIED"
    assert morning["reasons"] == ["outside_predeclared_late_day_anchor"]
    assert incompatible["application_status"] == "NOT_APPLIED"
    assert "calibration_compatibility_not_proven" in incompatible["reasons"]
    assert "candidate" not in morning
    assert "candidate" not in incompatible


def test_contract_cannot_gain_monetary_authority() -> None:
    unsafe = contract()
    unsafe["safety"]["decision_influence"] = True
    with pytest.raises(ValueError, match="safety mismatch"):
        build_report(
            passport(hour=16), unsafe,
            generated_at=datetime(2026, 9, 1, 16, 1, tzinfo=timezone.utc),
        )


def test_pre_activation_snapshot_is_retained_but_not_applied() -> None:
    frozen = contract()
    frozen["activation_boundary_utc"] = "2026-09-02T00:00:00+00:00"
    row = build_report(
        passport(hour=16), frozen,
        generated_at=datetime(2026, 9, 2, 0, 1, tzinfo=timezone.utc),
    )["events"][0]
    assert row["application_status"] == "NOT_APPLIED"
    assert "before_activation_boundary" in row["reasons"]
