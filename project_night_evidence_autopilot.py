from __future__ import annotations

"""Compatibility wrapper for the relocated night evidence autopilot module."""

from pathlib import Path

from experiments.project_night_evidence_autopilot import *  # noqa: F401,F403
from experiments.project_night_evidence_autopilot import run_night_evidence_autopilot


if __name__ == "__main__":
    result = run_night_evidence_autopilot(Path("."))
    print(
        "Night evidence autopilot: "
        f"summary={result['nightly_outputs']['summary']} "
        f"morning_brief={result['nightly_outputs']['operator_morning_brief']}"
    )
