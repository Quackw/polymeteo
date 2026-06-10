from __future__ import annotations

"""Local artifact IO helpers for the Paris Tmin Telegram formatter."""

import csv
import json
from io import StringIO
from pathlib import Path
from typing import Any, Dict, List, Sequence


def _load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_series_events(path: Path) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [event for event in payload if isinstance(event, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [event for event in payload["events"] if isinstance(event, dict)]
    return []


def _load_recent_csv_rows(path: Path, *, tail_bytes: int = 2_000_000) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        header_bytes = handle.readline()
        if not header_bytes:
            return []
        header = header_bytes.decode("utf-8", errors="replace").strip()
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - tail_bytes)
        handle.seek(start)
        tail = handle.read().decode("utf-8", errors="replace")
    tail_lines = tail.splitlines()
    if not tail_lines:
        return []
    # If the tail starts mid-row, discard the partial row. If it starts at the
    # file beginning, discard the duplicate header instead.
    tail_lines = tail_lines[1:]
    if not tail_lines:
        return []
    return list(csv.DictReader(StringIO(header + "\n" + "\n".join(tail_lines))))


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
