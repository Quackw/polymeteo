"""Frozen, non-economic registry contract for Transition Trading V2 models."""

from __future__ import annotations

import math
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time
from core.transition_pnext_feature_vector_v1 import FEATURE_NAMES


SCHEMA = "transition_shadow_model_registry_v1"
FULL_MODEL = "transition_pnext_full_control_v1"
SIMPLIFIED_MODEL = "transition_pnext_simplified_shadow_v1"
FULL_CALIBRATION = "transition_pnext_full_platt_oof_v1"
SIMPLIFIED_CALIBRATION = "transition_pnext_simplified_platt_oof_v1"
FEATURE_SCHEMA = "transition_pnext_features_v1"

SIMPLIFIED_REMOVED = (
    "heating_velocity", "heating_acceleration", "time_since_last_high",
    "number_of_recent_highs", "wind_speed_knots", "cloud_CLR", "cloud_FEW",
    "cloud_SCT", "cloud_BKN", "cloud_OVC", "precip_any", "rain_or_shower",
    "thunder", "fog_or_mist",
)
SIMPLIFIED_FEATURES = tuple(
    name for name in FEATURE_NAMES if name not in SIMPLIFIED_REMOVED
)


def fit_platt(probabilities, labels, *, iterations=800, learning_rate=0.05, l2=0.01):
    if not probabilities or len(probabilities) != len(labels) or len(set(labels)) < 2:
        raise ValueError("CALIBRATION_TRAINING_DATA_INVALID")
    logits = [math.log(max(1e-9, min(1 - 1e-9, p)) / max(1e-9, 1 - p)) for p in probabilities]
    slope = 1.0
    intercept = 0.0
    for _ in range(iterations):
        grad_slope = 0.0
        grad_intercept = 0.0
        for logit, label in zip(logits, labels):
            score = max(-30.0, min(30.0, slope * logit + intercept))
            error = 1.0 / (1.0 + math.exp(-score)) - float(label)
            grad_slope += error * logit
            grad_intercept += error
        slope -= learning_rate * (grad_slope / len(labels) + l2 * (slope - 1.0))
        intercept -= learning_rate * grad_intercept / len(labels)
    return {"method": "PLATT_LOGIT", "slope": slope, "intercept": intercept}


def apply_platt(calibration, probability):
    clipped = max(1e-9, min(1 - 1e-9, float(probability)))
    logit = math.log(clipped / (1.0 - clipped))
    score = max(-30.0, min(30.0, float(calibration["slope"]) * logit + float(calibration["intercept"])))
    return 1.0 / (1.0 + math.exp(-score))


def validate_registry(registry: Mapping[str, Any]) -> None:
    if registry.get("schema_version") != SCHEMA:
        raise ValueError("REGISTRY_SCHEMA_MISMATCH")
    boundary = parse_time(registry.get("shadow_activation_boundary_utc"))
    cutoff = parse_time(registry.get("training_cutoff_utc"))
    if boundary is None or cutoff is None or cutoff != boundary:
        raise ValueError("REGISTRY_CAUSAL_BOUNDARY_INVALID")
    safety = registry.get("safety") or {}
    required_false = (
        "decision_influence", "economic_activation", "paper_entry_allowed",
        "owner_creation_allowed", "bucket_selection_allowed", "sizing_allowed",
        "tp_allowed", "live_trading_enabled", "real_orders_enabled",
        "production_risk_enabled", "telegram_decision_influence",
    )
    if any(safety.get(name) is not False for name in required_false):
        raise ValueError("REGISTRY_TRADING_PERMISSION_FORBIDDEN")
    if safety.get("paper_only") is not True or safety.get("shadow_only") is not True:
        raise ValueError("REGISTRY_SHADOW_SAFETY_INVALID")
    if registry.get("runtime_consumers") != []:
        raise ValueError("REGISTRY_RUNTIME_CONSUMER_FORBIDDEN")
    models = registry.get("models") or []
    if {model.get("model_version") for model in models} != {FULL_MODEL, SIMPLIFIED_MODEL}:
        raise ValueError("REGISTRY_MODEL_SET_INVALID")
    expected = {
        FULL_MODEL: ("FULL_CONTROL", list(FEATURE_NAMES), FULL_CALIBRATION),
        SIMPLIFIED_MODEL: ("SIMPLIFIED_SHADOW", list(SIMPLIFIED_FEATURES), SIMPLIFIED_CALIBRATION),
    }
    for model in models:
        role, features, calibration_version = expected[model["model_version"]]
        if model.get("role") != role or model.get("feature_schema_version") != FEATURE_SCHEMA:
            raise ValueError("REGISTRY_MODEL_IDENTITY_INVALID")
        if model.get("features") != features:
            raise ValueError("REGISTRY_FEATURE_SCHEMA_INVALID")
        if model.get("training_cutoff_utc") != registry.get("training_cutoff_utc"):
            raise ValueError("REGISTRY_MODEL_CUTOFF_MISMATCH")
        calibration = model.get("calibration") or {}
        if calibration.get("calibration_version") != calibration_version:
            raise ValueError("REGISTRY_CALIBRATION_VERSION_INVALID")
        if calibration.get("status") != "CAUSAL_OOF_FITTED_FORWARD_UNVALIDATED":
            raise ValueError("REGISTRY_CALIBRATION_STATUS_INVALID")
        if model.get("economic_eligible") is not False:
            raise ValueError("REGISTRY_MODEL_ECONOMIC_PERMISSION_FORBIDDEN")


def safety_summary(registry: Mapping[str, Any]) -> dict[str, Any]:
    validate_registry(registry)
    return {
        "registered_model_roles": sorted(model["role"] for model in registry["models"]),
        "shadow_activation_boundary_utc": registry["shadow_activation_boundary_utc"],
        "runtime_consumers": 0,
        "decision_influence": False,
        "economic_activation": False,
        "paper_entry_allowed": False,
        "owner_creation_allowed": False,
        "bucket_selection_allowed": False,
        "sizing_allowed": False,
        "tp_allowed": False,
        "orders_sent": False,
    }
