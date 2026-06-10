from __future__ import annotations

from typing import Iterable, Sequence


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def _metric(value, digits: int = 2):
    if value in (None, ""):
        return ""
    return f"{float(value):.{digits}f}"


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)
