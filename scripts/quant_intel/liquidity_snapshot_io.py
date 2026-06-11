from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

from scripts.quant_intel.liquidity_event_matching import normalize_market_kind
from scripts.quant_intel.liquidity_universe import LiveMarketQuote


def price_to_cents(value: Any, *, safe_float: Callable[[Any], Optional[float]]) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    cents = number * 100.0 if 0.0 <= number <= 1.0 else number
    return round(cents, 2)


def build_market_snapshot_rows(
    contexts: Sequence[Mapping[str, Any]],
    quotes: Sequence[LiveMarketQuote],
    *,
    timestamp_utc: Optional[str] = None,
    utc_now_iso: Callable[[], str],
    quote_cache_key: Callable[[str, Any, Any, Any], str],
    safe_float: Callable[[Any], Optional[float]],
) -> list[Dict[str, Any]]:
    """Build exact-schema JSONL rows for Polymarket orderbook time-series storage."""
    timestamp = timestamp_utc or utc_now_iso()
    quotes_by_key = {
        quote_cache_key(quote.icao, quote.target_strike, quote.target_local_date, quote.market_kind): quote
        for quote in quotes
    }
    rows: list[Dict[str, Any]] = []
    for context in contexts:
        icao = str(context.get("icao") or "").upper()
        market_kind = normalize_market_kind(context.get("market_kind"))
        local_date = str(context.get("target_local_date") or "")
        target_strike = safe_float(context.get("target_strike"))
        quote = quotes_by_key.get(quote_cache_key(icao, target_strike, local_date, market_kind))
        yes_source = getattr(quote, "best_yes_ask", None) if quote else None
        if yes_source is None and quote:
            yes_source = getattr(quote, "yes_price", None)
        no_source = getattr(quote, "best_no_ask", None) if quote else None
        if no_source is None and quote:
            no_source = getattr(quote, "no_price", None)
        pool_source = getattr(quote, "display_pool_size", None) if quote else None

        rows.append(
            {
                "timestamp": timestamp,
                "market_kind": market_kind,
                "icao": icao,
                "local_date": local_date,
                "current_temp": safe_float(context.get("current_temp")),
                "expected_peak": safe_float(context.get("expected_peak")),
                "wind_speed_knots": safe_float(context.get("wind_speed_knots")),
                "cloud_cover_category": context.get("cloud_cover_category"),
                "target_strike": target_strike,
                "yes_price": price_to_cents(yes_source, safe_float=safe_float),
                "no_price": price_to_cents(no_source, safe_float=safe_float),
                "pool_size": safe_float(pool_source),
            }
        )
    return rows


def append_market_snapshot_rows_sync(rows: Sequence[Mapping[str, Any]], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(rows)


async def append_market_snapshot_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    target_path: Path,
    log_background_error: Callable[[str], None],
) -> int:
    if not rows:
        return 0
    try:
        return await asyncio.to_thread(append_market_snapshot_rows_sync, rows, target_path)
    except Exception as exc:
        log_background_error(f"snapshot_write_failed: {exc}")
        return 0


async def write_market_snapshot_from_quotes(
    contexts: Sequence[Mapping[str, Any]],
    quotes: Sequence[LiveMarketQuote],
    *,
    target_path: Path,
    utc_now_iso: Callable[[], str],
    quote_cache_key: Callable[[str, Any, Any, Any], str],
    safe_float: Callable[[Any], Optional[float]],
    log_background_error: Callable[[str], None],
) -> int:
    try:
        rows = build_market_snapshot_rows(
            contexts,
            quotes,
            utc_now_iso=utc_now_iso,
            quote_cache_key=quote_cache_key,
            safe_float=safe_float,
        )
        return await append_market_snapshot_rows(
            rows,
            target_path=target_path,
            log_background_error=log_background_error,
        )
    except Exception as exc:
        log_background_error(f"snapshot_build_failed: {exc}")
        return 0
