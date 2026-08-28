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
            # macOS may create AppleDouble sidecars (``._name.py``) while a
            # release is copied to Linux.  They are binary metadata, not
            # Python entrypoints, and must not make the observer fail its
            # source-code syntax gate.
            if path.name.startswith("._"):
                continue
            checked += 1
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except UnicodeDecodeError as exc:
                failures.append(f"{path}: invalid UTF-8: {exc}")
            except SyntaxError as exc:
                failures.append(f"{path}: line {exc.lineno}: {exc.msg}")

    if checked == 0:
        raise SystemExit(f"Active code syntax check found no Python files under {args.root}")
    if failures:
        raise SystemExit("Active code syntax check failed:\n- " + "\n- ".join(failures))
    print(f"Active code syntax check ok: {checked} files")


if __name__ == "__main__":
    main()
