#!/usr/bin/env python3
"""Compatibility wrapper for the priority truth backfill repair tool."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.backfill.weather_brain_priority_truth_backfill import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
