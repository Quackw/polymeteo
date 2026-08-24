"""Versioned, read-only P(next) output for registered Transition V2 shadows."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time
from core.transition_pnext_feature_vector_v1 import FEATURE_NAMES, causal_clock_reason, extract
from core.transition_shadow_model_registry_v1 import apply_platt, validate_registry


SCHEMA = "transition_shadow_probability_output_v1"


def _probability(model, vector):
    base = model["base_model"]
    standardized = [
        (value - mean) / scale
        for value, mean, scale in zip(vector, base["means"], base["scales"])
    ]
    score = max(-30.0, min(30.0, float(base["intercept"]) + sum(
        weight * value for weight, value in zip(base["weights"], standardized)
    )))
    return 1.0 / (1.0 + math.exp(-score))


def _select(full_vector, feature_names):
    values = dict(zip(FEATURE_NAMES, full_vector))
    return [values[name] for name in feature_names]


def score_registered_shadows(registry: Mapping[str, Any], row: Mapping[str, Any], context: Mapping[str, Any]):
    validate_registry(registry)
    decision = parse_time(row.get("decision_at_utc"))
    boundary = parse_time(registry.get("shadow_activation_boundary_utc"))
    if decision is None or boundary is None or decision <= boundary:
        raise ValueError("SHADOW_PROBABILITY_OUTSIDE_FORWARD_BOUNDARY")
    clock_reason = causal_clock_reason(row, context, require_label=False)
    if clock_reason is not None:
        raise ValueError(clock_reason)
    full_vector = extract(row, context)
    if full_vector is None:
        raise ValueError("SHADOW_PROBABILITY_FEATURES_INCOMPLETE")
    outputs = []
    for model in registry["models"]:
        vector = _select(full_vector, model["features"])
        raw = _probability(model, vector)
        calibration = model["calibration"]
        calibrated = apply_platt(calibration["parameters"], raw)
        identity = {
            "dataset_row_id": row.get("dataset_row_id"),
            "model_version": model["model_version"],
            "feature_schema_version": model["feature_schema_version"],
            "calibration_version": calibration["calibration_version"],
            "decision_at_utc": row.get("decision_at_utc"),
        }
        output_id = hashlib.sha256(json.dumps(
            identity, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()
        outputs.append({
            "schema_version": SCHEMA,
            "probability_output_id": output_id,
            "dataset_row_id": row.get("dataset_row_id"),
            "station": row.get("station"),
            "market_date": row.get("market_date"),
            "reached_value": row.get("reached_value"),
            "exact_next": row.get("exact_next"),
            "decision_at_utc": row.get("decision_at_utc"),
            "transition_probability_raw": raw,
            "calibrated_p_next": calibrated,
            "transition_class": "UNASSIGNED_UNTIL_PROBABILITY_BANDS_PROVEN",
            "model_role": model["role"],
            "model_version": model["model_version"],
            "feature_schema_version": model["feature_schema_version"],
            "calibration_version": calibration["calibration_version"],
            "training_cutoff_utc": model["training_cutoff_utc"],
            "feature_generation_id": output_id,
            "evidence_grade": "PARTIAL_FORWARD_UNVALIDATED",
            "status": "SHADOW_PROBABILITY_ONLY",
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "decision_influence": False,
                "economic_eligible": False,
            },
        })
    return outputs

