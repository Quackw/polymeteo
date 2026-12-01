#!/usr/bin/env python3
"""Build two isolated Canary 2 paths without touching any runtime state."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.transition_canary2_v1 import (  # noqa: E402
    build_isolated_canary2_path,
    build_isolated_canary2_suite,
)


def read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--scenario", action="append", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    contract = read(args.contract)
    receipts = [build_isolated_canary2_path(read(path), contract) for path in args.scenario]
    suite = build_isolated_canary2_suite(receipts)
    write(args.output, suite)
    print(json.dumps({
        "status": suite["status"], "reason_code": suite["reason_code"],
        "economic_action": suite["economic_action"],
        "activation_allowed": suite["safety"]["activation_allowed"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
