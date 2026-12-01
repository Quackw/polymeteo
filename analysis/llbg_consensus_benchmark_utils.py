from __future__ import annotations

import csv
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Optional[float], digits: int = 3) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _same_integer_bucket(actual: Optional[float], predicted: Optional[float]) -> bool:
    if actual is None or predicted is None:
        return False
    return int(math.floor(actual + 0.5)) == int(math.floor(predicted + 0.5))


def _mean(values: Sequence[float]) -> Optional[float]:
    clean = [value for value in values if math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def _rmse(errors: Sequence[float]) -> Optional[float]:
    clean = [value for value in errors if math.isfinite(value)]
    if not clean:
        return None
    return math.sqrt(sum(value * value for value in clean) / len(clean))


def _calibration_slope(actuals: Sequence[float], predictions: Sequence[float]) -> Optional[float]:
    pairs = [(actual, pred) for actual, pred in zip(actuals, predictions) if math.isfinite(actual) and math.isfinite(pred)]
    if len(pairs) < 2:
        return None
    actual_values = [pair[0] for pair in pairs]
    pred_values = [pair[1] for pair in pairs]
    pred_mean = sum(pred_values) / len(pred_values)
    actual_mean = sum(actual_values) / len(actual_values)
    denominator = sum((pred - pred_mean) ** 2 for pred in pred_values)
    if abs(denominator) < 1e-9:
        return None
    numerator = sum((pred - pred_mean) * (actual - actual_mean) for actual, pred in pairs)
    return numerator / denominator


def _corr(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    pairs = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y)]
    if len(pairs) < 3:
        return None
    x_values = [pair[0] for pair in pairs]
    y_values = [pair[1] for pair in pairs]
    x_mean = sum(x_values) / len(x_values)
    y_mean = sum(y_values) / len(y_values)
    numerator = sum((x - x_mean) * (y - y_mean) for x, y in pairs)
    x_den = math.sqrt(sum((x - x_mean) ** 2 for x in x_values))
    y_den = math.sqrt(sum((y - y_mean) ** 2 for y in y_values))
    if x_den == 0 or y_den == 0:
        return None
    return numerator / (x_den * y_den)


def _parse_hour(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if "T" in text:
        try:
            return datetime.fromisoformat(text).hour
        except ValueError:
            return None
    if ":" in text:
        try:
            return int(text.split(":", 1)[0])
        except ValueError:
            return None
    return None


def _average(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [value for value in values if value is not None and math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def _markdown_table(rows: Sequence[Dict[str, Any]], columns: Sequence[str]) -> List[str]:
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_clean(row.get(column)) for column in columns) + " |")
    if not rows:
        lines.append("| " + " | ".join("-" for _ in columns) + " |")
    return lines
