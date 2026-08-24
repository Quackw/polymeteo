"""Pre-registered station-day walk-forward calibration for Transition V2.

Input rows contain probabilities already produced by frozen FULL/SIMPLIFIED
models.  This module does not retrain those models.  It fits only the declared
Platt calibrators on prior completed station-days and evaluates four read-only
lines: FULL, SIMPLIFIED, MARKET midpoint, and a prior-data base rate.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import hashlib
import json
import math
from typing import Any, Iterable, Mapping

from core.transition_calibration_metrics_v1 import (
    calibration_eligibility, paired_difference_metrics, station_day_metrics,
)
from core.transition_dataset_v2 import parse_time


SCHEMA = "transition_calibration_walk_forward_v1"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _probability(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("WALK_FORWARD_PROBABILITY_INVALID")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError("WALK_FORWARD_PROBABILITY_INVALID") from None
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("WALK_FORWARD_PROBABILITY_INVALID")
    return result


def _station_day_weights(rows: list[Mapping[str, Any]]) -> list[float]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        counts[(str(row["station"]), str(row["station_local_date"]))] += 1
    return [1.0 / counts[(str(row["station"]), str(row["station_local_date"]))] for row in rows]


def _fit_weighted_platt(rows: list[Mapping[str, Any]], field: str, manifest: Mapping[str, Any]) -> dict[str, Any]:
    method = manifest["calibration_method"]
    weights = _station_day_weights(rows)
    clip = float(method["probability_clip"])
    logits = []
    labels = []
    for row in rows:
        probability = min(1 - clip, max(clip, _probability(row[field])))
        logits.append(math.log(probability / (1 - probability)))
        labels.append(float(row["label"]))
    slope = float(method["initial_slope"])
    intercept = float(method["initial_intercept"])
    learning_rate = float(method["learning_rate"])
    l2 = float(method["l2"])
    total_weight = sum(weights)
    for _ in range(int(method["iterations"])):
        gradient_slope = gradient_intercept = 0.0
        for logit, label, weight in zip(logits, labels, weights):
            score = max(-30.0, min(30.0, slope * logit + intercept))
            error = 1.0 / (1.0 + math.exp(-score)) - label
            gradient_slope += weight * error * logit
            gradient_intercept += weight * error
        slope -= learning_rate * (gradient_slope / total_weight + l2 * (slope - 1.0))
        intercept -= learning_rate * gradient_intercept / total_weight
    identity = {
        "method": "STATION_DAY_WEIGHTED_PLATT_LOGIT",
        "field": field,
        "training_row_ids": sorted(str(row["observation_id"]) for row in rows),
        "hyperparameters": dict(method),
    }
    return {
        "calibration_id": _digest(identity),
        "method": "STATION_DAY_WEIGHTED_PLATT_LOGIT",
        "slope": slope,
        "intercept": intercept,
        "training_observation_count": len(rows),
        "training_station_day_count": len({(row["station"], row["station_local_date"]) for row in rows}),
    }


def _apply(calibration: Mapping[str, Any], value: Any, clip: float) -> float:
    probability = min(1 - clip, max(clip, _probability(value)))
    logit = math.log(probability / (1 - probability))
    score = max(-30.0, min(30.0, float(calibration["slope"]) * logit + float(calibration["intercept"])))
    return 1.0 / (1.0 + math.exp(-score))


def _normalize(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    result = []
    seen = set()
    for raw in rows:
        row = dict(raw)
        required = ("observation_id", "station", "station_local_date", "decision_at_utc", "label_known_at_utc")
        if any(not row.get(name) for name in required) or not isinstance(row.get("label"), bool):
            raise ValueError("WALK_FORWARD_ROW_IDENTITY_OR_LABEL_INVALID")
        decision = parse_time(row["decision_at_utc"])
        label_known = parse_time(row["label_known_at_utc"])
        if decision is None or label_known is None or label_known <= decision:
            raise ValueError("WALK_FORWARD_ROW_CLOCK_INVALID")
        if row["observation_id"] in seen:
            raise ValueError("WALK_FORWARD_DUPLICATE_OBSERVATION")
        seen.add(row["observation_id"])
        row["full_raw"] = _probability(row.get("full_raw"))
        row["simplified_raw"] = _probability(row.get("simplified_raw"))
        if row.get("market_midpoint") is not None:
            row["market_midpoint"] = _probability(row["market_midpoint"])
        row["_decision"] = decision
        row["_label_known"] = label_known
        result.append(row)
    return sorted(result, key=lambda row: (row["_decision"], row["observation_id"]))


def walk_forward(rows: Iterable[Mapping[str, Any]], manifest: Mapping[str, Any]) -> dict[str, Any]:
    if manifest.get("schema_version") != "transition_calibration_manifest_v1":
        raise ValueError("CALIBRATION_MANIFEST_SCHEMA_INVALID")
    normalized = _normalize(rows)
    day_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in normalized:
        day_groups[(row["station"], row["station_local_date"])].append(row)
    predictions = []
    folds = []
    clip = float(manifest["calibration_method"]["probability_clip"])
    for day in sorted(day_groups, key=lambda key: min(row["_decision"] for row in day_groups[key])):
        validation = day_groups[day]
        validation_start = min(row["_decision"] for row in validation)
        training = [
            row for other_day, values in day_groups.items() if other_day != day
            for row in values
            if max(value["_decision"] for value in values) < validation_start
            and row["_label_known"] < validation_start
        ]
        eligibility = calibration_eligibility(training)
        base_rate = None
        if training:
            weights = _station_day_weights(training)
            base_rate = sum(weight * float(row["label"]) for row, weight in zip(training, weights)) / sum(weights)
        calibrators = {}
        if eligibility["status"] == "ELIGIBLE":
            calibrators = {
                "full": _fit_weighted_platt(training, "full_raw", manifest),
                "simplified": _fit_weighted_platt(training, "simplified_raw", manifest),
            }
        fold_id = _digest({
            "validation_station_day": day,
            "training_observation_ids": sorted(row["observation_id"] for row in training),
            "manifest_version": manifest["manifest_version"],
        })
        folds.append({
            "fold_id": fold_id,
            "validation_station_day": list(day),
            "validation_start_utc": validation_start.isoformat(),
            "training_observation_count": len(training),
            "eligibility": eligibility,
            "calibrators": calibrators,
            "base_rate_available": base_rate is not None,
        })
        for row in validation:
            full_calibrated = (
                _apply(calibrators["full"], row["full_raw"], clip)
                if calibrators else row["full_raw"]
            )
            simplified_calibrated = (
                _apply(calibrators["simplified"], row["simplified_raw"], clip)
                if calibrators else row["simplified_raw"]
            )
            predictions.append({
                "observation_id": row["observation_id"],
                "station": row["station"],
                "station_local_date": row["station_local_date"],
                "decision_at_utc": row["decision_at_utc"],
                "label": row["label"],
                "full_raw": row["full_raw"],
                "full_calibrated": full_calibrated,
                "simplified_raw": row["simplified_raw"],
                "simplified_calibrated": simplified_calibrated,
                "market_midpoint": row.get("market_midpoint"),
                "baseline_probability": base_rate,
                "calibration_status": (
                    "CALIBRATED" if calibrators else "RAW_AS_IDENTITY_FALLBACK"
                ),
                "fold_id": fold_id,
            })

    evaluable = [row for row in predictions if row["baseline_probability"] is not None]
    metrics = {}
    if evaluable:
        for field in ("full_raw", "full_calibrated", "simplified_raw", "simplified_calibrated", "baseline_probability"):
            metrics[field] = station_day_metrics(
                evaluable, field,
                bootstrap_replicates=int(manifest["uncertainty"]["bootstrap_replicates"]),
                bootstrap_seed=int(manifest["uncertainty"]["bootstrap_seed"]),
            )
        market_rows = [row for row in evaluable if row["market_midpoint"] is not None]
        if market_rows:
            metrics["market_midpoint"] = station_day_metrics(
                market_rows, "market_midpoint",
                bootstrap_replicates=int(manifest["uncertainty"]["bootstrap_replicates"]),
                bootstrap_seed=int(manifest["uncertainty"]["bootstrap_seed"]),
            )
        metrics["full_vs_simplified_raw"] = paired_difference_metrics(
            evaluable, "full_raw", "simplified_raw",
            bootstrap_replicates=int(manifest["uncertainty"]["bootstrap_replicates"]),
            bootstrap_seed=int(manifest["uncertainty"]["bootstrap_seed"]),
        )
    return {
        "schema_version": SCHEMA,
        "manifest_version": manifest["manifest_version"],
        "input_sha256": _digest([
            {key: value for key, value in row.items() if not key.startswith("_")}
            for row in normalized
        ]),
        "observation_count": len(normalized),
        "independent_station_day_count": len(day_groups),
        "folds": folds,
        "predictions": predictions,
        "metrics": metrics,
        "market_missing_count": sum(row.get("market_midpoint") is None for row in predictions),
        "safety": {
            "shadow_only": True, "economic_authority": False,
            "decision_influence": False, "paper_entry_allowed": False,
        },
    }

