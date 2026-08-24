#!/usr/bin/env python3
"""Evaluate non-economic causal P(next) baselines on the frozen date split."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path


def metrics(labels, probabilities):
    pairs = list(zip(labels, probabilities))
    brier = sum((p - float(y)) ** 2 for y, p in pairs) / len(pairs)
    logloss = -sum(
        float(y) * math.log(min(1 - 1e-9, max(1e-9, p)))
        + (1 - float(y)) * math.log(min(1 - 1e-9, max(1e-9, 1 - p)))
        for y, p in pairs
    ) / len(pairs)
    accuracy = sum((p >= 0.5) == bool(y) for y, p in pairs) / len(pairs)
    bins = []
    for low in [value / 10 for value in range(10)]:
        values = [(y, p) for y, p in pairs if low <= p < low + 0.1 or (low == 0.9 and p == 1.0)]
        if values:
            bins.append({
                "low": low, "high": low + 0.1, "count": len(values),
                "mean_probability": sum(p for _, p in values) / len(values),
                "observed_rate": sum(bool(y) for y, _ in values) / len(values),
            })
    return {"count": len(pairs), "brier": brier, "log_loss": logloss, "accuracy_at_0_5": accuracy, "calibration_bins": bins}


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
    train = [rows[row_id] for row_id in split["train_dataset_row_ids"]]
    validation = [rows[row_id] for row_id in split["validation_dataset_row_ids"]]
    global_rate = sum(bool(row["target_next_reached"]) for row in train) / len(train)
    station_counts = defaultdict(Counter)
    for row in train:
        station_counts[row["station"]]["n"] += 1
        station_counts[row["station"]]["yes"] += bool(row["target_next_reached"])
    labels = [bool(row["target_next_reached"]) for row in validation]
    constant = [global_rate] * len(validation)
    alpha = 10.0
    station_probability = [
        (station_counts[row["station"]]["yes"] + alpha * global_rate)
        / (station_counts[row["station"]]["n"] + alpha)
        for row in validation
    ]
    rolling_history = []
    for row in validation:
        context = contexts[row["dataset_row_id"]]
        plateau = context["historical_plateau_context"]
        rolling_history.append(1.0 - float(plateau["rate"]))
    report = {
        "schema_version": "transition_pnext_baseline_v2_v1",
        "model_scope": "DIAGNOSTIC_ONLY",
        "economic_authority": False,
        "train_count": len(train),
        "validation_count": len(validation),
        "train_global_next_reached_rate": global_rate,
        "validation_observed_next_reached_rate": sum(labels) / len(labels),
        "baselines": {
            "train_global_constant": metrics(labels, constant),
            "station_beta_smoothed": metrics(labels, station_probability),
            "causal_rolling_history": metrics(labels, rolling_history),
        },
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
    }
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
