from __future__ import annotations

"""Compatibility wrapper for the relocated Ankara recent archive repair module."""

from pathlib import Path

from legacy.project_ankara_recent_archive_repair import *  # noqa: F401,F403
from legacy.project_ankara_recent_archive_repair import run_ankara_recent_archive_repair


if __name__ == "__main__":
    import sys

    result = run_ankara_recent_archive_repair(Path("."), fetch="--fetch" in sys.argv)
    print(
        "Ankara recent archive repair: "
        f"primary_dates={result['primary_dates']} repaired_dates={result['repaired_dates']} "
        f"matches={result['matches']}/{result['comparable']} mismatches={result['mismatches']} "
        f"casebook={result['casebook_rows']}"
    )
