#!/usr/bin/env python3
"""Check whether Polymeteo can place real Polymarket orders safely."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_polymarket_live_executor import LIVE_READINESS_MD, run_live_readiness_report  # noqa: E402


def load_env_file(path: Path) -> None:
    """Load deployment .env values before checking readiness.

    The server operator normally stores live credentials in /opt/polymeteo/.env.
    Make the readiness command deterministic so a direct script run does not
    accidentally ignore that file and report false missing-key blockers.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        try:
            parts = shlex.split(value.strip(), comments=False, posix=True)
        except ValueError:
            parts = [value.strip().strip("\"'")]
        os.environ[key] = parts[0] if parts else ""


def main() -> int:
    load_env_file(REPO_ROOT / ".env")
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
