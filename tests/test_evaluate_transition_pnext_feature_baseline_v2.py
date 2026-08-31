from work.evaluate_transition_pnext_feature_baseline_v2 import (
    causal_clock_reason, extract, fit, predict,
)


def test_extract_rejects_missing_evidence_instead_of_imputing() -> None:
    assert extract({"feature_snapshot": {}}, {}) is None


def test_dependency_free_logistic_learns_simple_direction() -> None:
    model = fit([[-2.0], [-1.0], [1.0], [2.0]], [False, False, True, True], iterations=400)
    probabilities = predict(model, [[-1.5], [1.5]])
    assert probabilities[0] < 0.5 < probabilities[1]


def test_causal_clock_rejects_future_feature() -> None:
    row = {
        "decision_at_utc": "2026-08-20T10:00:00+00:00",
        "label_known_at_utc": "2026-08-21T00:00:00+00:00",
        "feature_snapshot": {
            "cloud": {
                "observed_at_utc": "2026-08-20T09:55:00+00:00",
                "known_at_utc": "2026-08-20T10:01:00+00:00",
            }
        },
    }
    assert causal_clock_reason(row, {}) == "FEATURE_CLOCK_INVALID:cloud"


def test_causal_clock_accepts_prior_features_and_history() -> None:
    row = {
        "decision_at_utc": "2026-08-20T10:00:00+00:00",
        "label_known_at_utc": "2026-08-21T00:00:00+00:00",
        "feature_snapshot": {
            "cloud": {
                "observed_at_utc": "2026-08-20T09:50:00+00:00",
                "known_at_utc": "2026-08-20T09:55:00+00:00",
            }
        },
    }
    context = {"latest_history_known_at_utc": "2026-08-19T23:00:00+00:00"}
    assert causal_clock_reason(row, context) is None
