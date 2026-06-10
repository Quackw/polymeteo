from __future__ import annotations

"""Polymarket event parsing helpers for the Paris Tmin shadow archive."""

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from legacy.paris_tmin_market.io_format import _json_list, _safe_float
from legacy.paris_tmin_market.paths import POLYMARKET_EVENT_PATH
from legacy.paris_tmin_market.tmin_model import tmin_bucket_sort_key


def load_polymarket_tmin_event(path: Path = POLYMARKET_EVENT_PATH) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {"ok": False, "error": "event_file_missing", "market_rows": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "market_rows": []}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "event_payload_not_object", "market_rows": []}

    market_rows = []
    for market in payload.get("markets") or []:
        if not isinstance(market, dict):
            continue
        label = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        yes_price = _yes_price_from_market(market)
        market_rows.append(
            {
                "event_slug": payload.get("slug") or "",
                "market_slug": market.get("slug") or "",
                "bucket": label,
                "yes_price": yes_price,
                "best_bid": _safe_float(market.get("bestBid")),
                "best_ask": _safe_float(market.get("bestAsk")),
                "last_trade_price": _safe_float(market.get("lastTradePrice")),
                "volume": _safe_float(market.get("volume") or market.get("volumeNum")),
                "liquidity": _safe_float(market.get("liquidity") or market.get("liquidityNum")),
                "active": market.get("active"),
                "closed": market.get("closed"),
                "uma_resolution_status": market.get("umaResolutionStatus") or "",
                "uma_resolution_statuses": market.get("umaResolutionStatuses") or "",
                "resolution_source": market.get("resolutionSource") or payload.get("resolutionSource") or "",
                "game_start_time": market.get("gameStartTime") or "",
                "updated_at": market.get("updatedAt") or "",
            }
        )

    market_rows.sort(key=lambda row: tmin_bucket_sort_key(str(row.get("bucket") or "")))
    return {
        "ok": bool(market_rows),
        "error": "" if market_rows else "markets_not_found",
        "event_slug": payload.get("slug") or "",
        "title": payload.get("title") or "",
        "event_date": payload.get("eventDate") or "",
        "resolution_source": payload.get("resolutionSource") or "",
        "liquidity": _safe_float(payload.get("liquidity") or payload.get("liquidityNum")),
        "volume": _safe_float(payload.get("volume") or payload.get("volumeNum")),
        "updated_at": payload.get("updatedAt") or "",
        "context_description": ((payload.get("eventMetadata") or {}).get("context_description") or ""),
        "market_rows": market_rows,
    }


def normalize_tmin_market_label(value: Any) -> str:
    text = str(value or "").strip()
    low = text.lower().replace("°c", "").replace("degrees celsius", "")
    match = re.search(r"-?\d+", low)
    if not match:
        return text
    number = match.group(0)
    if "or below" in low or "or lower" in low or "below" in low:
        return f"≤{number}"
    if "or higher" in low or "or above" in low or "higher" in low:
        return f"≥{number}"
    return number


def _yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = _json_list(market.get("outcomes"))
    prices = _json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))


def _market_row_for_bucket(market_rows: Sequence[Dict[str, Any]], bucket: str) -> Dict[str, Any]:
    for row in market_rows:
        if str(row.get("bucket") or "") == bucket:
            return dict(row)
    return {}
