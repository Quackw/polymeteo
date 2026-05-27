#!/usr/bin/env python3
from __future__ import annotations

"""Guardrail for city-only work.

This script intentionally does not change any files. It verifies that the
current process is running in the dedicated city worktree and branch.
"""

import subprocess
import sys
from pathlib import Path


EXPECTED_BRANCH = "codex/goroda"
EXPECTED_ROOT = Path("/Users/mac/Projects/polymeteo-goroda")


def git_value(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def main() -> int:
    root = Path(git_value("rev-parse", "--show-toplevel"))
    branch = git_value("branch", "--show-current")
    ok = root == EXPECTED_ROOT and branch == EXPECTED_BRANCH
    status = "OK" if ok else "FAIL"
    print(f"goroda_env {status} root={root} branch={branch}")
    if not ok:
        print(f"expected root={EXPECTED_ROOT} branch={EXPECTED_BRANCH}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
