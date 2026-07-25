#!/usr/bin/env python3
"""Apply proven Polymarket settlement to paper pair rows."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


CACHE_NAME = "pair_market_settlement_cache.json"
LEGACY_CACHE_NAMES = ("polymarket_event_resolution_cache.json",)


def read_cache(out: Path) -> dict[str, Any]:
    """Read one settlement view while retaining legacy runtime compatibility.

    The pair refresher writes ``pair_market_settlement_cache.json``.  Older
    paper executors wrote/read ``polymarket_event_resolution_cache.json``.
    Load the legacy file first, then let the canonical pair cache override it.
    """
    merged: dict[str, Any] = {}
    for name in (*LEGACY_CACHE_NAMES, CACHE_NAME):
        path = out / name
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            for slug, record in payload.items():
                previous = merged.get(slug)
                if (
                    isinstance(previous, dict)
                    and previous.get("resolution_status") == "resolved"
                    and isinstance(record, dict)
                    and record.get("resolution_status") != "resolved"
                ):
                    continue
                merged[str(slug)] = record
    return merged


def token_settlements(out: Path) -> dict[str, tuple[float, str | None]]:
    """Return proven token payouts from canonical and legacy cache schemas."""
    result: dict[str, tuple[float, str | None]] = {}
    for cached in read_cache(out).values():
        if not isinstance(cached, dict):
            continue
        if cached.get("resolution_status") == "resolved":
            closed_at = cached.get("closed_time")
            if closed_at:
                for token, value in (cached.get("token_settlements") or {}).items():
                    try:
                        payout = float(value)
                    except (TypeError, ValueError):
                        continue
                    if payout in {0.0, 1.0}:
                        result[str(token)] = (payout, str(closed_at))
        event = cached.get("event")
        if not isinstance(event, dict):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                continue
            if not market.get("closed") or str(market.get("umaResolutionStatus") or "").lower() != "resolved":
                continue
            closed_at = market.get("closedTime") or event.get("closedTime")
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                prices = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            if not closed_at or len(tokens) != len(prices):
                continue
            for token, value in zip(tokens, prices):
                try:
                    payout = float(value)
                except (TypeError, ValueError):
                    continue
                if payout in {0.0, 1.0}:
                    result[str(token)] = (payout, str(closed_at))
    return result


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
