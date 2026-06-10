from __future__ import annotations

"""Market bucket selection and formatting helpers for Paris Tmin Telegram cards."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from legacy.paris_tmin_market.io_format import _safe_float
from legacy.paris_tmin_market.market_event import _yes_price_from_market
from legacy.paris_tmin_telegram.io_helpers import _load_csv_rows
from legacy.project_paris_tmin_market import normalize_tmin_market_label


def _top_market_buckets(event: Dict[str, Any]) -> List[Tuple[str, float]]:
    markets = event.get("markets") if isinstance(event.get("markets"), list) else []
    rows: List[Tuple[str, float]] = []
    for market in markets:
        price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if price is None or not bucket:
            continue
        rows.append((bucket, price))
    rows.sort(key=lambda item: item[1], reverse=True)
    return rows[:3]


def _format_top_market(rows: Sequence[Tuple[str, float]]) -> str:
    if not rows:
        return "  данных по рынку сейчас нет"
    return "\n".join(f"  {bucket}°C → {price * 100:.1f}%" for bucket, price in rows)


def _start_market_buckets(path: Path, target_date: str, limit: int = 3) -> List[Tuple[str, float]]:
    rows = _load_csv_rows(path)
    market_rows: List[Tuple[str, float]] = []
    for row in rows:
        if str(row.get("date") or "") != target_date:
            continue
        price = _safe_float(row.get("decision_yes_price") or row.get("night_start_yes_price"))
        bucket = str(row.get("bucket") or "").strip()
        if price is None or not bucket:
            continue
        market_rows.append((bucket, price))
    market_rows.sort(key=lambda item: item[1], reverse=True)
    return market_rows[:limit]


def _format_start_market_lines(rows: Sequence[Tuple[str, float]]) -> str:
    if not rows:
        return "  CLOB на старте: н/д"
    return "\n".join(f"  {_bucket_label(bucket)} → {price * 100:.1f}%" for bucket, price in rows)


def _final_market_bucket(event: Dict[str, Any], *, preferred_bucket: str = "") -> Tuple[str, Optional[float]]:
    markets = event.get("markets") if isinstance(event.get("markets"), list) else []
    all_rows: List[Tuple[str, float]] = []
    for market in markets:
        price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if price is None or not bucket:
            continue
        if preferred_bucket and bucket == preferred_bucket:
            return bucket, price
        all_rows.append((bucket, price))
    if not all_rows:
        return preferred_bucket, None
    all_rows.sort(key=lambda item: item[1], reverse=True)
    return all_rows[0]


def _format_final_market_line(bucket: str, price: Optional[float]) -> str:
    if not bucket or price is None:
        return "  постфактум: н/д"
    return f"  {_bucket_label(bucket)} → {price * 100:.1f}% ✅"


def _bucket_label(bucket: str) -> str:
    text = str(bucket or "").strip()
    if not text or text == "н/д":
        return "н/д"
    return f"{text}°C"
