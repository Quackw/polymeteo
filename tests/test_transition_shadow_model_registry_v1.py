from copy import deepcopy

import pytest

from core.transition_shadow_model_registry_v1 import (
    FEATURE_NAMES, FEATURE_SCHEMA, FULL_CALIBRATION, FULL_MODEL, SCHEMA,
    SIMPLIFIED_CALIBRATION, SIMPLIFIED_FEATURES, SIMPLIFIED_MODEL,
    apply_platt, fit_platt, safety_summary, validate_registry,
)


def registry():
    boundary = "2026-08-21T10:00:00+00:00"
    models = []
    for version, role, features, calibration in (
        (FULL_MODEL, "FULL_CONTROL", FEATURE_NAMES, FULL_CALIBRATION),
        (SIMPLIFIED_MODEL, "SIMPLIFIED_SHADOW", SIMPLIFIED_FEATURES, SIMPLIFIED_CALIBRATION),
    ):
        models.append({
            "model_version": version,
            "role": role,
            "feature_schema_version": FEATURE_SCHEMA,
            "features": list(features),
            "training_cutoff_utc": boundary,
            "calibration": {
                "calibration_version": calibration,
                "status": "CAUSAL_OOF_FITTED_FORWARD_UNVALIDATED",
            },
            "economic_eligible": False,
        })
    return {
        "schema_version": SCHEMA,
        "shadow_activation_boundary_utc": boundary,
        "training_cutoff_utc": boundary,
        "models": models,
        "runtime_consumers": [],
        "safety": {
            "paper_only": True, "shadow_only": True,
            "decision_influence": False, "economic_activation": False,
            "paper_entry_allowed": False, "owner_creation_allowed": False,
            "bucket_selection_allowed": False, "sizing_allowed": False,
            "tp_allowed": False, "live_trading_enabled": False,
            "real_orders_enabled": False, "production_risk_enabled": False,
            "telegram_decision_influence": False,
        },
    }


def test_registry_has_two_distinct_non_economic_roles() -> None:
    summary = safety_summary(registry())
    assert summary["registered_model_roles"] == ["FULL_CONTROL", "SIMPLIFIED_SHADOW"]
    assert summary["runtime_consumers"] == 0
    assert summary["paper_entry_allowed"] is False
    assert summary["bucket_selection_allowed"] is False


@pytest.mark.parametrize("permission", [
    "decision_influence", "economic_activation", "paper_entry_allowed",
    "owner_creation_allowed", "bucket_selection_allowed", "sizing_allowed",
    "tp_allowed", "live_trading_enabled", "real_orders_enabled",
    "production_risk_enabled", "telegram_decision_influence",
])
def test_registry_rejects_every_trading_permission(permission) -> None:
    changed = deepcopy(registry())
    changed["safety"][permission] = True
    with pytest.raises(ValueError, match="REGISTRY_TRADING_PERMISSION_FORBIDDEN"):
        validate_registry(changed)


def test_registry_rejects_runtime_consumer() -> None:
    changed = deepcopy(registry())
    changed["runtime_consumers"] = ["paper_entry"]
    with pytest.raises(ValueError, match="REGISTRY_RUNTIME_CONSUMER_FORBIDDEN"):
        validate_registry(changed)


def test_platt_calibration_is_deterministic_and_bounded() -> None:
    probabilities = [0.1, 0.2, 0.8, 0.9]
    labels = [False, False, True, True]
    first = fit_platt(probabilities, labels, iterations=100)
    second = fit_platt(probabilities, labels, iterations=100)
    assert first == second
    assert 0.0 < apply_platt(first, 0.5) < 1.0
