#!/usr/bin/env python3
"""Expanding, date-ordered shadow evaluation for Transition Trading V2."""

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

from core.transition_dataset_v2 import parse_time
from work.evaluate_transition_pnext_baseline_v2 import metrics
from work.evaluate_transition_pnext_feature_baseline_v2 import (
    causal_clock_reason, extract, fit, predict,
)


def complete_item(row, context):
    reason = causal_clock_reason(row, context)
    if reason is not None:
        raise ValueError(reason)
    vector = extract(row, context)
    return (row, vector) if vector is not None else None


def station_day_macro(records, probability_name):
    grouped = defaultdict(list)
    for record in records:
        grouped[(record["station"], record["market_date"])].append(record)
    day_scores = []
    for day_records in grouped.values():
        labels = [record["label"] for record in day_records]
        probabilities = [record[probability_name] for record in day_records]
        result = metrics(labels, probabilities)
        day_scores.append(result)
    return {
        "station_day_count": len(day_scores),
        "macro_brier": sum(value["brier"] for value in day_scores) / len(day_scores),
        "macro_log_loss": sum(value["log_loss"] for value in day_scores) / len(day_scores),
        "macro_accuracy_at_0_5": sum(value["accuracy_at_0_5"] for value in day_scores) / len(day_scores),
    }


def calibration_error(metric_result):
    total = metric_result["count"]
    return sum(
        row["count"] / total * abs(row["mean_probability"] - row["observed_rate"])
        for row in metric_result["calibration_bins"]
    )


def descriptive_slices(records, key):
    grouped = defaultdict(list)
    for record in records:
        grouped[str(record[key])].append(record)
    result = {}
    for value, rows in sorted(grouped.items()):
        labels = [row["label"] for row in rows]
        probabilities = [row["feature_probability"] for row in rows]
        summary = metrics(labels, probabilities)
        result[value] = {
            "count": len(rows),
            "station_day_count": len({(row["station"], row["market_date"]) for row in rows}),
            "base_rate": sum(labels) / len(labels),
            "brier": summary["brier"],
            "log_loss": summary["log_loss"],
            "accuracy_at_0_5": summary["accuracy_at_0_5"],
            "status": "DESCRIPTIVE_ONLY_NOT_ACTIVATION_EVIDENCE",
        }
    return result


def time_to_peak_band(value):
    if value <= 0:
        return "AT_OR_AFTER_P50_PEAK"
    if value <= 60:
        return "P50_PEAK_IN_0_TO_60M"
    if value <= 120:
        return "P50_PEAK_IN_60_TO_120M"
    return "P50_PEAK_MORE_THAN_120M"


def evaluate(rows, contexts):
    dates = sorted({row["market_date"] for row in rows})
    records = []
    folds = []
    missing = Counter()
    missing_ids = defaultdict(set)
    for validation_date in dates:
        validation_candidates = [row for row in rows if row["market_date"] == validation_date]
        validation_start = min(parse_time(row["decision_at_utc"]) for row in validation_candidates)
        train_candidates = [
            row for row in rows
            if row["market_date"] < validation_date
            and parse_time(row.get("label_known_at_utc")) < validation_start
        ]
        train = []
        validation = []
        for name, candidates, target in (
            ("train", train_candidates, train),
            ("validation", validation_candidates, validation),
        ):
            for row in candidates:
                item = complete_item(row, contexts[row["dataset_row_id"]])
                if item is None:
                    missing[f"{name}_missing_required_feature"] += 1
                    missing_ids[name].add(row["dataset_row_id"])
                else:
                    target.append(item)
        train_y = [bool(row["target_next_reached"]) for row, _ in train]
        if not train or not validation or len(set(train_y)) < 2:
            folds.append({
                "validation_date": validation_date,
                "status": "NO_EVIDENCE",
                "train_complete_count": len(train),
                "validation_complete_count": len(validation),
                "reason": "NO_PRIOR_COMPLETE_TWO_CLASS_TRAINING_DATA",
            })
            continue
        train_x = [vector for _, vector in train]
        val_x = [vector for _, vector in validation]
        val_y = [bool(row["target_next_reached"]) for row, _ in validation]
        model = fit(train_x, train_y)
        feature_probabilities = predict(model, val_x)
        global_rate = sum(train_y) / len(train_y)
        station_counts = defaultdict(Counter)
        for row, _ in train:
            station_counts[row["station"]]["n"] += 1
            station_counts[row["station"]]["yes"] += bool(row["target_next_reached"])
        alpha = 10.0
        fold_records = []
        for (row, vector), label, feature_probability in zip(validation, val_y, feature_probabilities):
            history_probability = 1.0 - float(
                contexts[row["dataset_row_id"]]["historical_plateau_context"]["rate"]
            )
            station_probability = (
                station_counts[row["station"]]["yes"] + alpha * global_rate
            ) / (station_counts[row["station"]]["n"] + alpha)
            record = {
                "dataset_row_id": row["dataset_row_id"],
                "station": row["station"],
                "market_date": row["market_date"],
                "market_units": row.get("market_units"),
                "source_state": row.get("source_state"),
                "reached_transition": f"{row.get('reached_value')}->{(row.get('exact_next') or {}).get('bucket_label')}",
                "time_to_peak_band": time_to_peak_band(vector[6]),
                "label": label,
                "feature_probability": feature_probability,
                "history_probability": history_probability,
                "station_probability": station_probability,
                "global_probability": global_rate,
            }
            records.append(record)
            fold_records.append(record)
        fold_feature_metrics = metrics(
            [row["label"] for row in fold_records],
            [row["feature_probability"] for row in fold_records],
        )
        folds.append({
            "validation_date": validation_date,
            "status": "EVALUATED_SHADOW_ONLY",
            "training_cutoff_utc": validation_start.isoformat(),
            "train_complete_count": len(train),
            "validation_complete_count": len(validation),
            "validation_station_day_count": len({row["station"] for row in fold_records}),
            "feature_brier": fold_feature_metrics["brier"],
            "feature_log_loss": fold_feature_metrics["log_loss"],
            "feature_accuracy_at_0_5": fold_feature_metrics["accuracy_at_0_5"],
        })
    if not records:
        raise ValueError("NO_WALK_FORWARD_RECORDS")
    labels = [row["label"] for row in records]
    probability_fields = (
        "global_probability", "station_probability", "history_probability", "feature_probability",
    )
    aggregate = {}
    macro = {}
    for field in probability_fields:
        result = metrics(labels, [row[field] for row in records])
        result["expected_calibration_error_10_bins"] = calibration_error(result)
        aggregate[field] = result
        macro[field] = station_day_macro(records, field)
    return {
        "schema_version": "transition_pnext_walk_forward_v2_v1",
        "model_scope": "DIAGNOSTIC_ONLY",
        "walk_forward_rule": "expanding_prior_market_dates_with_labels_known_before_each_validation_date_first_decision",
        "date_count": len(dates),
        "evaluated_fold_count": sum(fold["status"] == "EVALUATED_SHADOW_ONLY" for fold in folds),
        "no_evidence_fold_count": sum(fold["status"] == "NO_EVIDENCE" for fold in folds),
        "prediction_count": len(records),
        "station_day_count": len({(row["station"], row["market_date"]) for row in records}),
        "causal_clock_violations": 0,
        "missing_required_feature_counts": dict(missing),
        "unique_missing_required_feature_rows": {
            name: len(row_ids) for name, row_ids in sorted(missing_ids.items())
        },
        "folds": folds,
        "aggregate_transition_metrics": aggregate,
        "station_day_equal_weight_metrics": macro,
        "descriptive_slices": {
            "by_station": descriptive_slices(records, "station"),
            "by_market_units": descriptive_slices(records, "market_units"),
            "by_source_state": descriptive_slices(records, "source_state"),
            "by_time_to_peak_band": descriptive_slices(records, "time_to_peak_band"),
            "by_reached_transition": descriptive_slices(records, "reached_transition"),
        },
        "limitations": {
            "climate_regime": "NO_CANONICAL_REGIME_FIELD_IN_FROZEN_ROWS",
            "season": "ARCHIVE_ONLY_COVERS_JJA",
            "subgroup_threshold": "NOT_INVENTED;_COUNTS_EXPOSED_DESCRIPTIVELY",
        },
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "economic_activation": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labelled", type=Path, required=True)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.labelled.open() if line.strip()]
    contexts = {
        row["dataset_row_id"]: row
        for row in (json.loads(line) for line in args.contexts.open() if line.strip())
    }
    report = evaluate(rows, contexts)
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "prediction_count": report["prediction_count"],
        "station_day_count": report["station_day_count"],
        "evaluated_fold_count": report["evaluated_fold_count"],
        "no_evidence_fold_count": report["no_evidence_fold_count"],
        "aggregate_transition_metrics": report["aggregate_transition_metrics"],
        "station_day_equal_weight_metrics": report["station_day_equal_weight_metrics"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
