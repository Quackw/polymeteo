from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.transition_calibration_walk_forward_v1 import walk_forward


ROOT = Path(__file__).resolve().parents[1]


def manifest():
    value = json.loads((ROOT / "config/transition_calibration_manifest_v1.json").read_text())
    value["uncertainty"]["bootstrap_replicates"] = 100
    return value


def rows(days=26):
    result = []
    for day in range(1, days + 1):
        label = day % 2 == 0
        decision = f"2026-07-{day:02d}T10:00:00Z"
        known = f"2026-07-{day:02d}T23:00:00Z"
        result.append({
            "observation_id": f"obs-{day}", "station": f"S{day % 3}",
            "station_local_date": f"2026-07-{day:02d}",
            "decision_at_utc": decision, "label_known_at_utc": known,
            "label": label, "full_raw": 0.8 if label else 0.2,
            "simplified_raw": 0.7 if label else 0.3,
            "market_midpoint": 0.6 if label else 0.4,
        })
    return result


def test_walk_forward_uses_only_prior_completed_station_days():
    report = walk_forward(rows(), manifest())
    assert report["independent_station_day_count"] == 26
    fold_21 = report["folds"][20]
    assert fold_21["training_observation_count"] == 20
    assert fold_21["eligibility"]["status"] == "ELIGIBLE"
    pred_20 = report["predictions"][19]
    pred_21 = report["predictions"][20]
    assert pred_20["calibration_status"] == "RAW_AS_IDENTITY_FALLBACK"
    assert pred_21["calibration_status"] == "CALIBRATED"
    assert report["safety"]["economic_authority"] is False


def test_four_lines_and_paired_station_day_metrics_are_reported():
    report = walk_forward(rows(), manifest())
    assert {"full_raw", "full_calibrated", "simplified_raw", "simplified_calibrated", "market_midpoint", "baseline_probability"} <= set(report["metrics"])
    assert report["metrics"]["full_raw"]["weighting_contract"].startswith("EQUAL_TOTAL_WEIGHT")
    assert report["metrics"]["full_vs_simplified_raw"]["paired_station_day_count"] == 25


def test_missing_market_remains_missing_not_future_filled():
    value = rows()
    value[-1]["market_midpoint"] = None
    report = walk_forward(value, manifest())
    assert report["market_missing_count"] == 1
    assert report["metrics"]["market_midpoint"]["observation_count"] == 24


def test_duplicate_and_bad_probability_fail_closed():
    value = rows()
    value.append(dict(value[-1]))
    with pytest.raises(ValueError, match="WALK_FORWARD_DUPLICATE_OBSERVATION"):
        walk_forward(value, manifest())
    value = rows()
    value[-1]["full_raw"] = 1.1
    with pytest.raises(ValueError, match="WALK_FORWARD_PROBABILITY_INVALID"):
        walk_forward(value, manifest())


def test_same_station_day_rows_do_not_become_independent_days():
    value = rows()
    duplicate_transition = dict(value[-1])
    duplicate_transition["observation_id"] = "second-transition-same-day"
    duplicate_transition["decision_at_utc"] = "2026-07-26T11:00:00Z"
    value.append(duplicate_transition)
    report = walk_forward(value, manifest())
    assert report["observation_count"] == 27
    assert report["independent_station_day_count"] == 26

