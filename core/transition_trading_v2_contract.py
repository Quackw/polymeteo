"""Frozen safety contract for the Transition Trading V2 economic boundary.

This module deliberately contains no probability, freshness, price, or value
thresholds.  It defines who may create a new V2 paper position and keeps the
new path disabled until the separately proven activation prerequisites exist.
Legacy positions are outside this contract and remain closeout-only under
their original cohort contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


COHORT = "TRANSITION_TRADING_V2"
EARLY_FORECAST_VALUE = "EARLY_FORECAST_VALUE"
REQUIRED_GATES = (
    "source",
    "heating",
    "reached",
    "p_next",
    "exact_next",
    "execution",
    "value",
    "owner",
    "causal_integrity",
)


@dataclass(frozen=True)
class ContractDecision:
    status: str
    reason_code: str
    economic_entry_allowed: bool = False
    owner_creation_allowed: bool = False


def validate_contract(config: Mapping[str, Any]) -> None:
    """Reject any configuration that weakens the frozen safety boundary."""
    if config.get("cohort_id") != COHORT:
        raise ValueError("SYSTEM_COHORT_ID_MISMATCH")
    safety = config.get("safety") or {}
    required_false = (
        "live_trading_enabled",
        "real_orders_enabled",
        "production_risk_enabled",
        "telegram_decision_influence",
    )
    if any(safety.get(field) is not False for field in required_false):
        raise ValueError("SYSTEM_SAFETY_CONTRACT_INVALID")
    legacy = config.get("legacy") or {}
    if legacy.get("positions_rewritten") is not False:
        raise ValueError("SYSTEM_LEGACY_POSITION_REWRITE_FORBIDDEN")
    if legacy.get("pnl_rewritten") is not False:
        raise ValueError("SYSTEM_LEGACY_PNL_REWRITE_FORBIDDEN")
    early = config.get("early_forecast_value") or {}
    if any(early.get(field) is not False for field in (
        "economic_entry", "owner_creation", "position_creation",
    )):
        raise ValueError("SYSTEM_EARLY_FORECAST_ECONOMIC_PERMISSION_FORBIDDEN")
    activation = config.get("activation") or {}
    if activation.get("economic_enabled") is not False:
        raise ValueError("SYSTEM_V2_MUST_START_DISABLED")
    if activation.get("activated_at_utc") is not None:
        raise ValueError("SYSTEM_PREMATURE_ACTIVATION_BOUNDARY")


def evaluate_entry_boundary(
    config: Mapping[str, Any],
    *,
    strategy: str,
    cohort_id: str,
    gates: Mapping[str, str] | None = None,
) -> ContractDecision:
    """Evaluate only boundary permissions; never select a bucket or price.

    The disabled Stage-1 contract always returns a visible non-entry verdict.
    A future activation implementation must be a new reviewed change and may
    only grant permission when every named upstream gate is explicitly PASS.
    """
    validate_contract(config)
    if strategy == EARLY_FORECAST_VALUE:
        return ContractDecision("OBSERVATION_ONLY", "OWNER_EARLY_FORECAST_DISABLED")
    if cohort_id != COHORT:
        return ContractDecision("REJECTED", "OWNER_COHORT_MISMATCH")
    activation = config.get("activation") or {}
    if not activation.get("economic_enabled"):
        return ContractDecision("OBSERVATION_ONLY", "OWNER_V2_NOT_ACTIVATED")
    gate_values = gates or {}
    missing = [name for name in REQUIRED_GATES if gate_values.get(name) != "PASS"]
    if missing:
        return ContractDecision("REJECTED", f"SYSTEM_REQUIRED_GATE_NOT_PASS:{missing[0]}")
    return ContractDecision("ENTRY", "WEATHER_EXECUTION_VALUE_PASS", True, True)


def safety_summary(config: Mapping[str, Any]) -> dict[str, Any]:
    validate_contract(config)
    return {
        "cohort_id": COHORT,
        "economic_enabled": False,
        "early_forecast_economic_entry": False,
        "legacy_positions_rewritten": False,
        "legacy_pnl_rewritten": False,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
        "telegram_sent": False,
    }

