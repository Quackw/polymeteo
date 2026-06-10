"""Local IO and formatting helpers for Paris dual-readiness reports."""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


def json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def temp_bucket_sort_key(bucket: str) -> Tuple[int, int]:
    text = str(bucket or "")
    if text.startswith("≤"):
        return (0, int(text[1:] or 0))
    if text.startswith("≥"):
        return (2, int(text[1:] or 999))
    try:
        return (1, int(text))
    except ValueError:
        return (9, 999)


def present_floats(values: Iterable[Any]) -> List[float]:
    output = []
    for value in values:
        number = _safe_float(value)
        if number is not None:
            output.append(number)
    return output


def present_local_hours(values: Iterable[Any]) -> List[float]:
    output = []
    for value in values:
        text = str(value or "")
        if ":" not in text:
            continue
        try:
            hour, minute = text.split(":", 1)
            output.append(int(hour) + int(minute[:2]) / 60)
        except ValueError:
            continue
    return output


def mean_present(values: Iterable[Any]) -> Optional[float]:
    numbers = present_floats(values)
    return mean(numbers) if numbers else None


def top_counter(values: Iterable[Any], limit: int = 3) -> str:
    counter = Counter(str(value) for value in values if value not in ("", None))
    return ", ".join(f"{key}:{count}" for key, count in counter.most_common(limit))


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == "M":
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def fmt(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def _one_hour():
    from datetime import timedelta

    return timedelta(hours=1)


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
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


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

