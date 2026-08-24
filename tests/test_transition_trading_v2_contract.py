from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from core.transition_trading_v2_contract import (
    COHORT,
    EARLY_FORECAST_VALUE,
    REQUIRED_GATES,
    evaluate_entry_boundary,
    safety_summary,
    validate_contract,
)


ROOT = Path(__file__).resolve().parents[1]


def contract() -> dict:
    return json.loads((ROOT / "config/transition_trading_v2.json").read_text())


def test_contract_starts_disabled_and_preserves_legacy() -> None:
    summary = safety_summary(contract())
    assert summary["economic_enabled"] is False
    assert summary["early_forecast_economic_entry"] is False
    assert summary["legacy_positions_rewritten"] is False
    assert summary["legacy_pnl_rewritten"] is False
    assert summary["live_changed"] is False
    assert summary["orders_sent"] is False


def test_early_forecast_is_observation_only_even_with_all_gates() -> None:
    decision = evaluate_entry_boundary(
        contract(), strategy=EARLY_FORECAST_VALUE, cohort_id=COHORT,
        gates={name: "PASS" for name in REQUIRED_GATES},
    )
    assert decision.status == "OBSERVATION_ONLY"
    assert decision.reason_code == "OWNER_EARLY_FORECAST_DISABLED"
    assert decision.economic_entry_allowed is False
    assert decision.owner_creation_allowed is False


def test_v2_cannot_enter_before_activation() -> None:
    decision = evaluate_entry_boundary(
        contract(), strategy=COHORT, cohort_id=COHORT,
        gates={name: "PASS" for name in REQUIRED_GATES},
    )
    assert decision.status == "OBSERVATION_ONLY"
    assert decision.reason_code == "OWNER_V2_NOT_ACTIVATED"


@pytest.mark.parametrize(
    "path,value",
    [
        (("activation", "economic_enabled"), True),
        (("activation", "activated_at_utc"), "2026-08-21T08:00:00Z"),
        (("early_forecast_value", "economic_entry"), True),
        (("early_forecast_value", "owner_creation"), True),
        (("early_forecast_value", "position_creation"), True),
        (("legacy", "positions_rewritten"), True),
        (("legacy", "pnl_rewritten"), True),
        (("safety", "live_trading_enabled"), True),
        (("safety", "real_orders_enabled"), True),
        (("safety", "production_risk_enabled"), True),
        (("safety", "telegram_decision_influence"), True),
    ],
)
def test_contract_rejects_unsafe_mutations(path: tuple[str, str], value: object) -> None:
    changed = deepcopy(contract())
    changed[path[0]][path[1]] = value
    with pytest.raises(ValueError):
        validate_contract(changed)


def test_other_cohort_is_never_claimed_by_v2() -> None:
    decision = evaluate_entry_boundary(
        contract(), strategy=COHORT, cohort_id="LEGACY",
    )
    assert decision.status == "REJECTED"
    assert decision.reason_code == "OWNER_COHORT_MISMATCH"

