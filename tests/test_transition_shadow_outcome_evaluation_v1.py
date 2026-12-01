from analysis.transition_shadow_outcome_evaluation_v1 import evaluate_shadow_outcome
from tests.test_transition_outcome_labels_v2 import passport, row


def receipt() -> dict:
    return {
        "status": "SCORED", "probability_output_count": 2,
        "shadow_observation_id": "obs-1", "dataset_row_id": "row-1",
        "probability_outputs": [
            {"model_role": "FULL_CONTROL", "model_version": "full-v1", "calibration_version": "cal-v1", "calibrated_p_next": 0.8},
            {"model_role": "SIMPLIFIED_SHADOW", "model_version": "simple-v1", "calibration_version": "cal-v2", "calibrated_p_next": 0.6},
        ],
    }


def test_waits_for_proven_official_outcome_without_guessing() -> None:
    result = evaluate_shadow_outcome(receipt(), row(), None)
    assert result["status"] == "WAITING"
    assert result["reason_code"] == "OFFICIAL_OUTCOME_NOT_PROVEN"


def test_scores_both_models_against_same_positive_official_label() -> None:
    result = evaluate_shadow_outcome(receipt(), row(), passport(39))
    assert result["status"] == "LABELLED"
    assert result["target_next_reached"] is True
    assert [score["model_role"] for score in result["model_scores"]] == [
        "FULL_CONTROL", "SIMPLIFIED_SHADOW",
    ]
    assert result["model_scores"][0]["brier"] < result["model_scores"][1]["brier"]
    assert result["safety"]["decision_influence"] is False


def test_identity_mismatch_is_rejected_not_joined_by_temperature() -> None:
    changed = row(); changed["dataset_row_id"] = "other"
    result = evaluate_shadow_outcome(receipt(), changed, passport())
    assert result["reason_code"] == "OUTCOME_DATASET_ROW_ID_MISMATCH"


def test_negative_label_uses_probability_without_economic_threshold() -> None:
    result = evaluate_shadow_outcome(receipt(), row(), passport(36))
    assert result["target_next_reached"] is False
    assert result["model_scores"][0]["brier"] > result["model_scores"][1]["brier"]
