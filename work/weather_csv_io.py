from __future__ import annotations

import csv
import os
import time
from pathlib import Path
from typing import Any, Iterable


def read_csv_snapshot(
    path: Path,
    *,
    attempts: int = 3,
    retry_delay_seconds: float = 0.05,
) -> list[dict[str, str]]:
    if not path.exists():
        return []

    for attempt in range(attempts):
        try:
            with path.open("r", encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        except (UnicodeDecodeError, FileNotFoundError):
            if attempt + 1 >= attempts:
                raise
            time.sleep(retry_delay_seconds)
    return []


def write_csv_atomic(
    path: Path,
    rows: Iterable[dict[str, Any]],
    *,
    fieldnames: list[str],
    extrasaction: str = "raise",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=fieldnames,
                extrasaction=extrasaction,
            )
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in fieldnames})
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
