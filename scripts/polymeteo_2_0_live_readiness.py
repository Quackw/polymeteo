#!/usr/bin/env python3
"""Check whether Polymeteo can place real Polymarket orders safely."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_polymarket_live_executor import LIVE_READINESS_MD, run_live_readiness_report  # noqa: E402


def main() -> int:
    payload = run_live_readiness_report()
    blockers = payload.get("blockers") or []
    print(
        "live_readiness "
        f"status={payload.get('status')} "
        f"blockers={len(blockers)} "
        f"report={LIVE_READINESS_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
