from __future__ import annotations

"""Compatibility wrapper for the relocated Paris dual readiness module."""

from pathlib import Path

from legacy.project_paris_dual_readiness import *  # noqa: F401,F403
from legacy.project_paris_dual_readiness import write_paris_dual_readiness_outputs


if __name__ == "__main__":
    outputs = write_paris_dual_readiness_outputs(Path("."))
    print(
        "Paris dual readiness: "
        f"passport={outputs['readiness_passport']} matrix={outputs['readiness_matrix']}"
    )
