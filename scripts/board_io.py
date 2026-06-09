#!/usr/bin/env python3
"""Shared IO helpers for read-only board/report scripts.

This module is intentionally small. It centralizes the boring JSON/CSV/Markdown
write pattern without changing forecast, trading, Telegram, or truth logic.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_json(path: Path, default: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
    fallback: Mapping[str, Any] = {} if default is None else default
    if not path.exists():
        return fallback
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback
    return payload if isinstance(payload, Mapping) else fallback


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _rows_from_payload(payload: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, Mapping)]


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path | None = None,
    output_csv: Path | None = None,
    render_markdown: Callable[[Mapping[str, Any]], str] | None = None,
    csv_fieldnames: Sequence[str] | None = None,
    csv_rows: Callable[[Mapping[str, Any]], Iterable[Mapping[str, Any]]] | None = None,
) -> None:
    write_json(output_json, payload)
    if output_md is not None and render_markdown is not None:
        output_md.write_text(render_markdown(payload), encoding="utf-8")
    if output_csv is not None and csv_fieldnames is not None:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        rows = csv_rows(payload) if csv_rows is not None else _rows_from_payload(payload)
        with output_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(csv_fieldnames), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
