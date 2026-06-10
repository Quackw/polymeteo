from __future__ import annotations

"""Compatibility wrapper for the relocated Paris Tmin evidence refresh module."""

from pathlib import Path

from legacy.project_paris_tmin_evidence_refresh import *  # noqa: F401,F403
from legacy.project_paris_tmin_evidence_refresh import refresh_paris_tmin_evidence


if __name__ == "__main__":
    result = refresh_paris_tmin_evidence(Path("."))
    print(
        "Paris Tmin evidence refresh: "
        f"events={result['events_available']} fetched={result['events_fetched']} "
        f"clob_written={result['clob_files_written']} readiness={result['readiness']}"
    )
