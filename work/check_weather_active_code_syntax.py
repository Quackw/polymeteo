#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import os
from pathlib import Path


DEFAULT_ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    active_dirs = [
        args.root / "work",
        args.root / "weather_brain/core/04_current_code",
    ]
    failures: list[str] = []
    checked = 0
    for directory in active_dirs:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.py")):
            checked += 1
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except SyntaxError as exc:
                failures.append(f"{path}: line {exc.lineno}: {exc.msg}")

    if checked == 0:
        raise SystemExit(f"Active code syntax check found no Python files under {args.root}")
    if failures:
        raise SystemExit("Active code syntax check failed:\n- " + "\n- ".join(failures))
    print(f"Active code syntax check ok: {checked} files")


if __name__ == "__main__":
    main()
