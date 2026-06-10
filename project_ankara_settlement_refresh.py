from __future__ import annotations

"""Compatibility wrapper for the relocated Ankara settlement refresh module."""

from pathlib import Path

from legacy.project_ankara_settlement_refresh import *  # noqa: F401,F403
from legacy.project_ankara_settlement_refresh import refresh_ankara_settlement


if __name__ == "__main__":
    result = refresh_ankara_settlement(Path("."))
    print(
        "Ankara settlement refresh: "
        f"events={result['events_closed']} comparable={result['events_comparable']} "
        f"matches={result['matches']} mismatches={result['mismatches']} readiness={result['readiness']}"
    )
