#!/usr/bin/env python3
"""Build frozen FULL/SIMPLIFIED shadow P(next) models and causal calibration."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_v2 import parse_time
from core.transition_shadow_model_registry_v1 import (
    FEATURE_NAMES, FEATURE_SCHEMA, FULL_CALIBRATION, FULL_MODEL, SCHEMA,
    SIMPLIFIED_CALIBRATION, SIMPLIFIED_FEATURES, SIMPLIFIED_MODEL,
    SIMPLIFIED_REMOVED, fit_platt, validate_registry,
)
from work.evaluate_transition_pnext_feature_baseline_v2 import fit, predict
from work.evaluate_transition_pnext_walk_forward_v2 import complete_item


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def select(vector, names):
    by_name = dict(zip(FEATURE_NAMES, vector))
    return [by_name[name] for name in names]


def oof_predictions(rows, contexts, feature_names, *, boundary):
    results = []
    for validation_date in sorted({row["market_date"] for row in rows}):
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
            if parse_time(row.get("label_known_at_utc")) < boundary
            and (item := complete_item(row, contexts[row["dataset_row_id"]])) is not None
        ]
        labels = [bool(row["target_next_reached"]) for row, _ in train]
        if not train or not validation or len(set(labels)) < 2:
            continue
        model = fit([select(vector, feature_names) for _, vector in train], labels)
        probabilities = predict(model, [select(vector, feature_names) for _, vector in validation])
        results.extend(
            (probability, bool(row["target_next_reached"]))
            for (row, _), probability in zip(validation, probabilities)
        )
    return results


def model_entry(rows, contexts, feature_names, *, model_version, role,
                calibration_version, boundary):
    eligible = []
    for row in rows:
        if parse_time(row.get("label_known_at_utc")) >= boundary:
            continue
        item = complete_item(row, contexts[row["dataset_row_id"]])
        if item is not None:
            eligible.append(item)
    labels = [bool(row["target_next_reached"]) for row, _ in eligible]
    model = fit([select(vector, feature_names) for _, vector in eligible], labels)
    oof = oof_predictions(rows, contexts, feature_names, boundary=boundary)
    calibration = fit_platt(
        [probability for probability, _ in oof],
        [label for _, label in oof],
    )
    return {
        "model_version": model_version,
        "role": role,
        "feature_schema_version": FEATURE_SCHEMA,
        "features": list(feature_names),
        "removed_features": [name for name in FEATURE_NAMES if name not in feature_names],
        "training_cutoff_utc": boundary.isoformat(),
        "training_row_count": len(eligible),
        "training_station_day_count": len({(row["station"], row["market_date"]) for row, _ in eligible}),
        "training_market_date_max": max(row["market_date"] for row, _ in eligible),
        "base_model": {
            "method": "FIXED_LOGISTIC_L2_V1",
            "intercept": model["intercept"],
            "weights": model["weights"],
            "means": model["means"],
            "scales": model["scales"],
        },
        "calibration": {
            "calibration_version": calibration_version,
            "status": "CAUSAL_OOF_FITTED_FORWARD_UNVALIDATED",
            "training_method": "EXPANDING_DATE_ORDERED_OUT_OF_FOLD_PLATT",
            "training_sample_count": len(oof),
            "parameters": calibration,
            "eligible_for_economic_probability": False,
        },
        "economic_eligible": False,
        "decision_influence": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labelled", type=Path, required=True)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--boundary-utc", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    boundary = parse_time(args.boundary_utc)
    if boundary is None:
        raise ValueError("SHADOW_ACTIVATION_BOUNDARY_INVALID")
    rows = [json.loads(line) for line in args.labelled.open() if line.strip()]
    contexts = {
        row["dataset_row_id"]: row
        for row in (json.loads(line) for line in args.contexts.open() if line.strip())
    }
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    registry = {
        "schema_version": SCHEMA,
        "registered_at_utc": boundary.isoformat(),
        "shadow_activation_boundary_utc": boundary.isoformat(),
        "training_cutoff_utc": boundary.isoformat(),
        "repository_head": head,
        "dataset_sources": {
            "labelled_sha256": sha256(args.labelled),
            "contexts_sha256": sha256(args.contexts),
            "labelled_row_count": len(rows),
        },
        "models": [
            model_entry(
                rows, contexts, FEATURE_NAMES, model_version=FULL_MODEL,
                role="FULL_CONTROL", calibration_version=FULL_CALIBRATION,
                boundary=boundary,
            ),
            model_entry(
                rows, contexts, SIMPLIFIED_FEATURES, model_version=SIMPLIFIED_MODEL,
                role="SIMPLIFIED_SHADOW",
                calibration_version=SIMPLIFIED_CALIBRATION, boundary=boundary,
            ),
        ],
        "comparison_contract": {
            "forward_only_after_boundary": True,
            "same_natural_station_days": True,
            "historical_results_are_training_not_forward_proof": True,
            "full_control_feature_schema_frozen": True,
            "simplified_removed_features": list(SIMPLIFIED_REMOVED),
            "thresholds_defined": False,
        },
        "runtime_consumers": [],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "economic_activation": False,
            "paper_entry_allowed": False,
            "owner_creation_allowed": False,
            "bucket_selection_allowed": False,
            "sizing_allowed": False,
            "tp_allowed": False,
            "live_trading_enabled": False,
            "real_orders_enabled": False,
            "production_risk_enabled": False,
            "telegram_decision_influence": False,
        },
    }
    validate_registry(registry)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "schema_version": registry["schema_version"],
        "shadow_activation_boundary_utc": registry["shadow_activation_boundary_utc"],
        "models": [
            {
                "model_version": model["model_version"],
                "role": model["role"],
                "features": len(model["features"]),
                "training_rows": model["training_row_count"],
                "calibration_samples": model["calibration"]["training_sample_count"],
                "calibration_status": model["calibration"]["status"],
            }
            for model in registry["models"]
        ],
        "safety": registry["safety"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

