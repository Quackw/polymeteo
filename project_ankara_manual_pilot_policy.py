from __future__ import annotations

"""Compatibility wrapper for the relocated Ankara manual pilot policy module."""

from pathlib import Path

from experiments.project_ankara_manual_pilot_policy import *  # noqa: F401,F403
from experiments.project_ankara_manual_pilot_policy import build_ankara_manual_pilot_policy


if __name__ == "__main__":
    result = build_ankara_manual_pilot_policy(Path("."))
    print(
        "Ankara manual pilot policy: "
        f"state={result['policy_state']} max_daily={result['max_daily_risk_units']}PRU "
        f"max_market={result['max_market_risk_units']}PRU"
    )
