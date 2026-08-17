#!/usr/bin/env python3
from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
ACTIVE_DIRS = [
    ROOT / "work",
    ROOT / "weather_brain/core/04_current_code",
]


def main() -> None:
    failures: list[str] = []
    checked = 0
    for directory in ACTIVE_DIRS:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.py")):
            checked += 1
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except SyntaxError as exc:
                failures.append(f"{path}: line {exc.lineno}: {exc.msg}")

    if failures:
        raise SystemExit("Active code syntax check failed:\n- " + "\n- ".join(failures))
    print(f"Active code syntax check ok: {checked} files")


if __name__ == "__main__":
    main()
