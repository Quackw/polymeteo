#!/usr/bin/env python3
"""Walk-forward feature-group ablation for the diagnostic P(next) model."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_v2 import parse_time
from work.evaluate_transition_pnext_baseline_v2 import metrics
from work.evaluate_transition_pnext_feature_baseline_v2 import extract, fit, predict
from work.evaluate_transition_pnext_walk_forward_v2 import complete_item, station_day_macro


FEATURE_NAMES = (
    "forecast_minus_observed", "model_disagreement",
    "heating_velocity", "heating_acceleration", "time_since_last_high",
    "number_of_recent_highs", "time_to_peak_p50", "wind_speed_knots",
    "cloud_CLR", "cloud_FEW", "cloud_SCT", "cloud_BKN", "cloud_OVC",
    "precip_any", "rain_or_shower", "thunder", "fog_or_mist",
    "plateau_rate", "reheat_rate", "reversal_rate", "market_unit_f",
)
GROUPS = {
    "FULL": (),
    "WITHOUT_FORECAST": (0, 1),
    "WITHOUT_MOMENTUM": (2, 3, 4, 5),
    "WITHOUT_TIMING": (6,),
    "WITHOUT_WEATHER": tuple(range(7, 17)),
    "WITHOUT_CITY_HISTORY": (17, 18, 19),
    "WITHOUT_UNIT_CONTROL": (20,),
}


def drop(vector, indices):
    excluded = set(indices)
    return [value for index, value in enumerate(vector) if index not in excluded]


def evaluate(rows, contexts):
    dates = sorted({row["market_date"] for row in rows})
    records = []
    folds = []
    for validation_date in dates:
        validation_candidates = [row for row in rows if row["market_date"] == validation_date]
        validation_start = min(parse_time(row["decision_at_utc"]) for row in validation_candidates)
        train_candidates = [
            row for row in rows
            if row["market_date"] < validation_date
            and parse_time(row.get("label_known_at_utc")) < validation_start
        ]
        train = [
            item for row in train_candidates
            if (item := complete_item(row, contexts[row["dataset_row_id"]])) is not None
        ]
        validation = [
            item for row in validation_candidates
            if (item := complete_item(row, contexts[row["dataset_row_id"]])) is not None
        ]
        train_y = [bool(row["target_next_reached"]) for row, _ in train]
        if not train or not validation or len(set(train_y)) < 2:
            folds.append({"validation_date": validation_date, "status": "NO_EVIDENCE"})
            continue
        val_y = [bool(row["target_next_reached"]) for row, _ in validation]
        probabilities = {}
        for group, indices in GROUPS.items():
            model = fit([drop(vector, indices) for _, vector in train], train_y)
            probabilities[group] = predict(
                model, [drop(vector, indices) for _, vector in validation],
            )
        for index, ((row, _), label) in enumerate(zip(validation, val_y)):
            record = {
                "station": row["station"],
                "market_date": row["market_date"],
                "label": label,
            }
            record.update({group: values[index] for group, values in probabilities.items()})
            records.append(record)
        folds.append({
            "validation_date": validation_date,
            "status": "EVALUATED_SHADOW_ONLY",
            "train_count": len(train),
            "validation_count": len(validation),
        })
    aggregate = {}
    macro = {}
    labels = [row["label"] for row in records]
    for group in GROUPS:
        aggregate[group] = metrics(labels, [row[group] for row in records])
        macro[group] = station_day_macro(records, group)
    full_brier = aggregate["FULL"]["brier"]
    full_macro_brier = macro["FULL"]["macro_brier"]
    contribution = {
        group: {
            "transition_brier_increase_when_removed": aggregate[group]["brier"] - full_brier,
            "station_day_macro_brier_increase_when_removed": macro[group]["macro_brier"] - full_macro_brier,
            "interpretation": "POSITIVE_MEANS_GROUP_HELPS;_NEGATIVE_MEANS_REMOVAL_IMPROVES",
        }
        for group in GROUPS if group != "FULL"
    }
    return {
        "schema_version": "transition_pnext_ablation_v2_v1",
        "model_scope": "DIAGNOSTIC_ONLY",
        "feature_names": list(FEATURE_NAMES),
        "removed_feature_groups": {
            group: [FEATURE_NAMES[index] for index in indices]
            for group, indices in GROUPS.items() if group != "FULL"
        },
        "evaluated_fold_count": sum(row["status"] == "EVALUATED_SHADOW_ONLY" for row in folds),
        "prediction_count": len(records),
        "station_day_count": len({(row["station"], row["market_date"]) for row in records}),
        "folds": folds,
        "aggregate_transition_metrics": aggregate,
        "station_day_equal_weight_metrics": macro,
        "ablation_contribution": contribution,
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
        "ablation_contribution": report["ablation_contribution"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

