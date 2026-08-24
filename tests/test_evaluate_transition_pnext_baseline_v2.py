from work.evaluate_transition_pnext_baseline_v2 import metrics


def test_perfect_probabilities_have_better_brier_than_constant() -> None:
    labels = [True, False, True, False]
    assert metrics(labels, [0.99, 0.01, 0.99, 0.01])["brier"] < metrics(labels, [0.5] * 4)["brier"]


def test_metrics_keep_probability_calibration_bins() -> None:
    result = metrics([True, False], [0.8, 0.2])
    assert sum(item["count"] for item in result["calibration_bins"]) == 2
