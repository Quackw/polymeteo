from __future__ import annotations

"""Compatibility wrapper for the relocated Ankara pilot log module."""

from pathlib import Path

from experiments.project_ankara_pilot_log import *  # noqa: F401,F403
from experiments.project_ankara_pilot_log import initialize_ankara_pilot_log


if __name__ == "__main__":
    result = initialize_ankara_pilot_log(Path("."))
    print(
        "Ankara pilot log: "
        f"decisions={result['logged_decisions']} clean={result['clean_decisions']}/10 "
        f"gate={result['promotion_gate_ready']}"
    )
