#!/usr/bin/env python3
"""Deterministic, dependency-free causal feature baseline for P(next)."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.evaluate_transition_pnext_baseline_v2 import metrics
from core.transition_pnext_feature_vector_v1 import (
    CLOUDS, NUMERIC, causal_clock_reason, extract,
)


def fit(train_x, train_y, *, iterations=800, learning_rate=0.05, l2=0.01):
    width = len(train_x[0])
    means = [sum(row[j] for row in train_x) / len(train_x) for j in range(width)]
    scales = []
    for j in range(width):
        variance = sum((row[j] - means[j]) ** 2 for row in train_x) / len(train_x)
        scales.append(math.sqrt(variance) if variance > 1e-12 else 1.0)
    standardized = [[(row[j] - means[j]) / scales[j] for j in range(width)] for row in train_x]
    rate = sum(train_y) / len(train_y)
    intercept = math.log(rate / (1.0 - rate))
    weights = [0.0] * width
    for _ in range(iterations):
        grad_b = 0.0
        grad_w = [0.0] * width
        for row, label in zip(standardized, train_y):
            score = max(-30.0, min(30.0, intercept + sum(w * x for w, x in zip(weights, row))))
            error = 1.0 / (1.0 + math.exp(-score)) - float(label)
            grad_b += error
            for j, value in enumerate(row):
                grad_w[j] += error * value
        intercept -= learning_rate * grad_b / len(train_y)
        for j in range(width):
            weights[j] -= learning_rate * (grad_w[j] / len(train_y) + l2 * weights[j])
    return {"means": means, "scales": scales, "weights": weights, "intercept": intercept}


def predict(model, rows):
    result = []
    for row in rows:
        values = [(value - mean) / scale for value, mean, scale in zip(row, model["means"], model["scales"])]
        score = max(-30.0, min(30.0, model["intercept"] + sum(w * x for w, x in zip(model["weights"], values))))
        result.append(1.0 / (1.0 + math.exp(-score)))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labelled", type=Path, required=True)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    rows = {row["dataset_row_id"]: row for row in map(json.loads, args.labelled.open())}
    contexts = {row["dataset_row_id"]: row for row in map(json.loads, args.contexts.open())}
    split = json.loads(args.split.read_text())
    exclusion_counts = Counter()
    def usable(ids):
        result = []
        for row_id in ids:
            clock_reason = causal_clock_reason(rows[row_id], contexts[row_id])
            if clock_reason is not None:
                raise ValueError(clock_reason)
            vector = extract(rows[row_id], contexts[row_id])
            if vector is not None:
                result.append((rows[row_id], vector))
            else:
                exclusion_counts["MISSING_REQUIRED_CAUSAL_FEATURE"] += 1
        return result
    train = usable(split["train_dataset_row_ids"])
    validation = usable(split["validation_dataset_row_ids"])
    train_x = [vector for _, vector in train]
    train_y = [bool(row["target_next_reached"]) for row, _ in train]
    val_x = [vector for _, vector in validation]
    val_y = [bool(row["target_next_reached"]) for row, _ in validation]
    model = fit(train_x, train_y)
    feature_probability = predict(model, val_x)
    global_rate = sum(train_y) / len(train_y)
    station_counts = defaultdict(Counter)
    for row, _ in train:
        station_counts[row["station"]]["n"] += 1
        station_counts[row["station"]]["yes"] += bool(row["target_next_reached"])
    alpha = 10.0
    station_probability = [
        (station_counts[row["station"]]["yes"] + alpha * global_rate)
        / (station_counts[row["station"]]["n"] + alpha)
        for row, _ in validation
    ]
    rolling_history_probability = [
        1.0 - float(contexts[row["dataset_row_id"]]["historical_plateau_context"]["rate"])
        for row, _ in validation
    ]
    feature_names = list(NUMERIC) + ["time_to_peak_p50", "wind_speed_knots"] + [f"cloud_{v}" for v in CLOUDS] + ["precip_any", "rain_or_shower", "thunder", "fog_or_mist", "plateau_rate", "reheat_rate", "reversal_rate", "market_unit_f"]
    feature_metrics = metrics(val_y, feature_probability)
    rolling_metrics = metrics(val_y, rolling_history_probability)
    report = {
        "schema_version": "transition_pnext_feature_baseline_v2_v1",
        "model_scope": "DIAGNOSTIC_ONLY",
        "train_split_count": len(split["train_dataset_row_ids"]),
        "validation_split_count": len(split["validation_dataset_row_ids"]),
        "complete_train_count": len(train),
        "complete_validation_count": len(validation),
        "feature_count": len(train_x[0]),
        "features": feature_names,
        "standardized_coefficients": dict(zip(feature_names, model["weights"])),
        "excluded_missing_required_feature_count": dict(exclusion_counts).get("MISSING_REQUIRED_CAUSAL_FEATURE", 0),
        "causal_clock_violations": 0,
        "baselines_same_complete_validation": {
            "global_constant": metrics(val_y, [global_rate] * len(val_y)),
            "station_beta_smoothed": metrics(val_y, station_probability),
            "causal_rolling_history": rolling_metrics,
            "causal_feature_logistic": feature_metrics,
        },
        "improvement_vs_causal_rolling_history": {
            "brier_reduction": rolling_metrics["brier"] - feature_metrics["brier"],
            "log_loss_reduction": rolling_metrics["log_loss"] - feature_metrics["log_loss"],
            "accuracy_gain": feature_metrics["accuracy_at_0_5"] - rolling_metrics["accuracy_at_0_5"],
        },
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
    }
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
