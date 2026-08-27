"""Versioned, read-only P(next) output for registered Transition V2 shadows."""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time
from core.transition_pnext_feature_vector_v1 import (
    FEATURE_NAMES, causal_clock_reason, extract, missing_required_features,
)
from core.transition_shadow_model_registry_v1 import apply_platt, validate_registry


SCHEMA = "transition_shadow_probability_output_v1"
COLD_START_SCHEMA = "transition_cold_start_probability_output_v1"
HISTORY_RATE_FEATURES = {
    "plateau_rate": "historical_plateau_context",
    "reheat_rate": "historical_reheat_context",
    "reversal_rate": "historical_reversal_context",
}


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


def score_cold_start_research(
    registry: Mapping[str, Any], row: Mapping[str, Any], context: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Score a visibly imputed research-only estimate for unseen stations.

    The strict paired model remains unchanged and must still reject the row.
    This lane is available only when the *only* missing inputs are the three
    prior-station history rates.  Each frozen model receives its own frozen
    training mean for those rates, making the imputed standardized
    contribution exactly zero.  No market price or post-decision information
    is used and the result has no economic permissions.
    """

    validate_registry(registry)
    decision = parse_time(row.get("decision_at_utc"))
    boundary = parse_time(registry.get("shadow_activation_boundary_utc"))
    if decision is None or boundary is None or decision <= boundary:
        raise ValueError("COLD_START_OUTSIDE_FORWARD_BOUNDARY")
    clock_reason = causal_clock_reason(row, context, require_label=False)
    if clock_reason is not None:
        raise ValueError(clock_reason)
    missing = set(missing_required_features(row, context))
    allowed = {
        "historical_plateau_context.rate",
        "historical_reheat_context.rate",
        "historical_reversal_context.rate",
    }
    if not missing or not missing <= allowed:
        raise ValueError("COLD_START_NON_HISTORY_FEATURES_INCOMPLETE")

    outputs = []
    for model in registry["models"]:
        means = dict(zip(model["features"], model["base_model"]["means"]))
        imputed_context = deepcopy(dict(context))
        imputation: dict[str, float] = {}
        for feature_name, context_name in HISTORY_RATE_FEATURES.items():
            target = imputed_context.setdefault(context_name, {})
            if not isinstance(target.get("rate"), (int, float)):
                if feature_name not in means:
                    raise ValueError("COLD_START_MODEL_HISTORY_MEAN_MISSING")
                target["rate"] = float(means[feature_name])
                imputation[feature_name] = float(means[feature_name])
        full_vector = extract(row, imputed_context)
        if full_vector is None:
            raise ValueError("COLD_START_FEATURE_VECTOR_INCOMPLETE")
        vector = _select(full_vector, model["features"])
        raw = _probability(model, vector)
        calibration = model["calibration"]
        calibrated = apply_platt(calibration["parameters"], raw)
        identity = {
            "dataset_row_id": row.get("dataset_row_id"),
            "base_model_version": model["model_version"],
            "calibration_version": calibration["calibration_version"],
            "decision_at_utc": row.get("decision_at_utc"),
            "imputation": imputation,
            "schema": COLD_START_SCHEMA,
        }
        output_id = hashlib.sha256(json.dumps(
            identity, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()
        outputs.append({
            "schema_version": COLD_START_SCHEMA,
            "probability_output_id": output_id,
            "dataset_row_id": row.get("dataset_row_id"),
            "station": row.get("station"),
            "market_date": row.get("market_date"),
            "reached_value": row.get("reached_value"),
            "exact_next": row.get("exact_next"),
            "decision_at_utc": row.get("decision_at_utc"),
            "transition_probability_raw": raw,
            "calibrated_p_next": calibrated,
            "model_role": f"{model['role']}_COLD_START_RESEARCH",
            "base_model_version": model["model_version"],
            "feature_schema_version": model["feature_schema_version"],
            "calibration_version": calibration["calibration_version"],
            "imputation_method": "FROZEN_MODEL_TRAINING_MEAN_ZERO_STANDARDIZED_EFFECT",
            "imputed_features": imputation,
            "evidence_grade": "RESEARCH_ONLY_COLD_START_UNVALIDATED",
            "status": "SHADOW_COLD_START_RESEARCH_ONLY",
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "decision_influence": False,
                "economic_eligible": False,
                "paper_entry_allowed": False,
                "owner_creation_allowed": False,
            },
        })
    return outputs
