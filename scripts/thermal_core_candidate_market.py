"""Market-label helpers for thermal core candidate generation.

Pure parsing/scoring helpers only. They do not read files, write reports,
publish Telegram messages, place orders, or alter live/risk state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Sequence

from core.project_thermal_core import parse_utc, safe_float


def row_time(row: Mapping[str, Any]) -> datetime:
    return parse_utc(row.get("timestamp_utc") or row.get("generated_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)


def yes_price(row: Mapping[str, Any]) -> Optional[float]:
    value = safe_float(row.get("market_prob"))
    if value is None:
        return None
    if value > 1.0:
        value /= 100.0
    if 0.0 < value < 1.0:
        return value
    return None


def bucket_label_values(row: Mapping[str, Any]) -> list[Any]:
    return [
        row.get("contract_label"),
        row.get("market_label"),
        row.get("outcome_label"),
        row.get("label"),
        row.get("question"),
        row.get("slug"),
    ]


def bucket_label_matches(label: Any, bucket: Any) -> bool:
    bucket_value = safe_float(bucket)
    if bucket_value is None:
        return False
    text = str(label or "").strip().lower()
    if not text:
        return False
    text = (
        text.replace("°f", "")
        .replace("°c", "")
        .replace("degrees", "")
        .replace("degree", "")
        .replace("fahrenheit", "")
        .replace("celsius", "")
        .replace(" ", "")
    )
    text = text.replace("orhigher", "+").replace("orabove", "+").replace("andhigher", "+")
    try:
        if text.startswith(("≥", ">=")):
            return bucket_value >= float(text.lstrip("≥>="))
        if text.endswith("+"):
            return bucket_value >= float(text.rstrip("+"))
        if text.startswith(("≤", "<=")):
            return bucket_value <= float(text.lstrip("≤<="))
        if "-" in text:
            low, high = text.split("-", 1)
            return float(low) <= bucket_value <= float(high)
        return round(float(text)) == round(bucket_value)
    except (TypeError, ValueError):
        return False


def align_bucket_to_market_rows(bucket: Optional[int], rows: Sequence[Mapping[str, Any]]) -> Optional[int]:
    if bucket is None:
        return None
    matches: list[tuple[int, Mapping[str, Any]]] = []
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        if strike is None:
            continue
        strike_bucket = int(round(strike))
        labels = [label for label in bucket_label_values(row) if label]
        if labels:
            if any(bucket_label_matches(label, bucket) for label in labels):
                matches.append((strike_bucket, row))
        elif strike_bucket == bucket:
            matches.append((strike_bucket, row))
    if not matches:
        return bucket
    exact = [strike for strike, _row in matches if strike == bucket]
    if exact:
        return exact[0]
    lower_or_equal = [strike for strike, _row in matches if strike <= bucket]
    if lower_or_equal:
        return max(lower_or_equal)
    return matches[0][0]


def display_bucket(bucket: Any, unit: str, rows: Sequence[Mapping[str, Any]] = ()) -> str:
    bucket_value = safe_float(bucket)
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        if strike is None or bucket_value is None or int(round(strike)) != int(round(bucket_value)):
            continue
        for label in bucket_label_values(row):
            text = str(label or "").strip()
            if text and bucket_label_matches(text, bucket_value):
                lower_text = text.lower()
                if any(token in lower_text for token in ("°", "f", "c", "-", "≥", ">=", "≤", "<=", "+", "higher", "above")):
                    return text
                return f"{text}{unit}"
    if bucket_value is None:
        return f"?{unit}"
    return f"{bucket_value:g}{unit}"


def market_edge_pp(row: Mapping[str, Any], side: str) -> Optional[float]:
    edge = safe_float(row.get("edge_pct"))
    if edge is None:
        our_prob = safe_float(row.get("our_prob"))
        market_prob = yes_price(row)
        if our_prob is not None and market_prob is not None:
            edge = (our_prob - market_prob) * 100.0
    if edge is None:
        return None
    if abs(edge) <= 1.0:
        edge *= 100.0
    if side == "NO" and edge > 0:
        edge = -edge
    return round(edge, 3)


def latest_market_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_strike: dict[float, Mapping[str, Any]] = {}
    for row in rows:
        strike = safe_float(row.get("strike_c"))
        price = yes_price(row)
        if strike is None or price is None:
            continue
        previous = by_strike.get(strike)
        if previous is None or row_time(row) >= row_time(previous):
            by_strike[strike] = row
    return list(by_strike.values())
