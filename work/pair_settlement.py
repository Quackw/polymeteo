#!/usr/bin/env python3
"""Apply proven Polymarket settlement to paper pair rows."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


CACHE_NAME = "pair_market_settlement_cache.json"


def read_cache(out: Path) -> dict[str, Any]:
    path = out / CACHE_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def event_slug(url: Any) -> str:
    marker = "/event/"
    value = str(url or "")
    return value.split(marker, 1)[1].split("?", 1)[0].strip("/") if marker in value else ""


def apply_settlement(row: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
    if row.get("status") == "paper_tp_closed":
        return row
    record = cache.get(event_slug(row.get("event_url")))
    if not isinstance(record, dict) or record.get("resolution_status") != "resolved":
        return row
    token_prices = record.get("token_settlements")
    legs = row.get("legs")
    if not isinstance(token_prices, dict) or not isinstance(legs, list) or not legs:
        return row
    payouts = []
    for leg in legs:
        if not isinstance(leg, dict):
            return row
        token = str(leg.get("token_id") or "")
        if token not in token_prices:
            return row
        try:
            payouts.append(float(leg.get("shares") or 0) * float(token_prices[token]))
        except (TypeError, ValueError):
            return row
    try:
        pnl = sum(payouts) - float(row.get("entry_cost_usd") or 0)
    except (TypeError, ValueError):
        return row
    enriched = dict(row)
    enriched.update({
        "active": False,
        "status": "settled_win" if pnl > 0 else "settled_loss",
        "paper_realized_pnl_usd": round(pnl, 8),
        "settled_at_utc": record.get("closed_time") or record.get("checked_at_utc"),
        "settlement_evidence": "polymarket_resolved_token_outcomes",
        "settlement_token_prices": {str(key): value for key, value in token_prices.items()},
    })
    return enriched


def apply_settlements(rows: list[dict[str, Any]], out: Path) -> list[dict[str, Any]]:
    cache = read_cache(out)
    return [apply_settlement(row, cache) for row in rows]
