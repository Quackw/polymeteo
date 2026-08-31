import json
from pathlib import Path

import pytest

from core.transition_shadow_probability_v1 import score_registered_shadows


ROOT = Path(__file__).resolve().parents[1]


def registry():
    return json.loads((ROOT / "config/transition_trading_v2_shadow_model_registry_v1.json").read_text())


def row(decision="2026-08-21T10:10:42+00:00"):
    snapshot = {}
    for name, value in {
        "forecast_minus_observed": 1.0,
        "model_disagreement": 0.5,
        "heating_velocity": 1.0,
        "heating_acceleration": 0.1,
        "time_since_last_high": 900.0,
        "number_of_recent_highs": 1.0,
    }.items():
        snapshot[name] = {
            "value": value,
            "observed_at_utc": "2026-08-21T10:00:00+00:00",
            "known_at_utc": "2026-08-21T10:01:00+00:00",
        }
    for name, value in {
        "time_to_peak": {"p50": 120.0},
        "wind": {"speed_knots": 5.0},
        "cloud": "CLR",
        "precipitation": [],
    }.items():
        snapshot[name] = {
            "value": value,
            "observed_at_utc": "2026-08-21T10:00:00+00:00",
            "known_at_utc": "2026-08-21T10:01:00+00:00",
        }
    return {
        "dataset_row_id": "future-row-1",
        "station": "TEST",
        "market_date": "2026-08-21",
        "market_units": "C",
        "reached_value": 30,
        "exact_next": {"bucket_label": "31C", "token_id": "yes31"},
        "decision_at_utc": decision,
        "feature_snapshot": snapshot,
    }


def context():
    return {
        "latest_history_known_at_utc": "2026-08-21T09:00:00+00:00",
        "historical_plateau_context": {"rate": 0.2},
        "historical_reheat_context": {"rate": 0.3},
        "historical_reversal_context": {"rate": 0.1},
    }


def test_scores_both_registered_models_without_economic_authority() -> None:
    outputs = score_registered_shadows(registry(), row(), context())
    assert {output["model_role"] for output in outputs} == {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
    assert len({output["probability_output_id"] for output in outputs}) == 2
    for output in outputs:
        assert 0.0 < output["transition_probability_raw"] < 1.0
        assert 0.0 < output["calibrated_p_next"] < 1.0
        assert output["transition_class"] == "UNASSIGNED_UNTIL_PROBABILITY_BANDS_PROVEN"
        assert output["status"] == "SHADOW_PROBABILITY_ONLY"
        assert output["safety"]["decision_influence"] is False
        assert output["safety"]["economic_eligible"] is False


def test_rejects_rows_at_or_before_shadow_boundary() -> None:
    with pytest.raises(ValueError, match="OUTSIDE_FORWARD_BOUNDARY"):
        score_registered_shadows(
            registry(), row("2026-08-21T10:09:42+00:00"), context(),
        )


def test_rejects_future_feature_clock() -> None:
    changed = row()
    changed["feature_snapshot"]["cloud"]["known_at_utc"] = "2026-08-21T10:11:00+00:00"
    with pytest.raises(ValueError, match="FEATURE_CLOCK_INVALID:cloud"):
        score_registered_shadows(registry(), changed, context())
