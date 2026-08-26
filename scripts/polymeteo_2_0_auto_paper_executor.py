#!/usr/bin/env python3
"""Run the Polymeteo 2.0 shadow-only auto paper executor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_paper_executor import run_auto_paper_executor  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-append", action="store_true", help="Build report without writing micro entries.")
    args = parser.parse_args()
    payload = run_auto_paper_executor(append=not args.no_append)
    summary = payload.get("summary") or {}
    print(
        "auto_paper_executor "
        f"selected={summary.get('selected', 0)} skipped={summary.get('skipped', 0)} "
        f"append={payload.get('append_enabled')} "
        f"report=reports/analysis/polymeteo_2_0_auto_paper_executor.json"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
