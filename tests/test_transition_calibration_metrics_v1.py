from __future__ import annotations

import pytest

from core.transition_calibration_metrics_v1 import (
    calibration_eligibility, paired_difference_metrics, station_day_metrics,
)


def test_station_day_weighting_prevents_busy_day_from_dominating():
    rows = [
        {"station": "A", "station_local_date": "2026-08-01", "label": True, "p": 1.0},
        *[
            {"station": "B", "station_local_date": "2026-08-02", "label": False, "p": 1.0}
            for _ in range(9)
        ],
    ]
    result = station_day_metrics(rows, "p", bootstrap_replicates=100)
    assert result["observation_count"] == 10
    assert result["independent_station_day_count"] == 2
    assert result["brier"] == pytest.approx(0.5)
    assert result["accuracy_at_0_5"] == pytest.approx(0.5)
    assert result["uncertainty"]["status"] == "CLUSTER_BOOTSTRAP_STATION_DAY"


def test_fixed_bins_include_probability_one_in_final_bin():
    result = station_day_metrics([
        {"station": "A", "station_local_date": "2026-08-01", "label": True, "p": 1.0},
        {"station": "B", "station_local_date": "2026-08-02", "label": False, "p": 0.0},
    ], "p", bootstrap_replicates=100)
    assert result["calibration_bins"][9]["raw_row_count"] == 1
    assert result["calibration_bins"][0]["raw_row_count"] == 1
    assert result["ece_fixed_10_bins"] == 0.0


def test_calibrator_minimums_are_station_day_not_rows():
    insufficient = [
        {"station": "A", "station_local_date": f"2026-08-{day:02d}", "label": day <= 4}
        for day in range(1, 21)
    ]
    status = calibration_eligibility(insufficient)
    assert status["status"] == "INSUFFICIENT_EVIDENCE"
    assert status["yes_station_days"] == 4
    assert status["fallback"] == "RAW_AS_IDENTITY_FALLBACK"
    sufficient = [
        {"station": "A", "station_local_date": f"2026-08-{day:02d}", "label": day <= 5}
        for day in range(1, 21)
    ]
    assert calibration_eligibility(sufficient)["status"] == "ELIGIBLE"


def test_mixed_outcome_within_station_day_is_not_silently_fit():
    rows = [
        {"station": "A", "station_local_date": "2026-08-01", "label": True},
        {"station": "A", "station_local_date": "2026-08-01", "label": False},
    ]
    result = calibration_eligibility(rows)
    assert result["mixed_label_station_days"] == 1
    assert result["training_station_days"] == 1
    assert result["status"] == "INSUFFICIENT_EVIDENCE"


def test_invalid_probability_fails_closed_and_pair_is_explicit():
    rows = [
        {"station": "A", "station_local_date": "2026-08-01", "label": True, "full": 0.9, "simple": 0.8},
        {"station": "B", "station_local_date": "2026-08-02", "label": False, "full": 0.1, "simple": 0.4},
    ]
    paired = paired_difference_metrics(rows, "full", "simple", bootstrap_replicates=100)
    assert paired["paired_station_day_count"] == 2
    assert paired["brier_left_minus_right"] < 0
    rows[0]["full"] = float("inf")
    with pytest.raises(ValueError, match="METRIC_PROBABILITY_INVALID"):
        station_day_metrics(rows, "full", bootstrap_replicates=100)
