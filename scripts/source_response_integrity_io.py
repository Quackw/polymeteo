"""Input/output helpers for source response integrity audit.

These helpers are intentionally narrow and read/write only explicit report
paths passed by the caller. They do not classify source quality, change gates,
send Telegram messages, or touch live/order state.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
