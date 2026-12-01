"""Causal accounting for Telegram paper entries and resolved markets."""

from __future__ import annotations

import json
from typing import Any, Mapping

DEFAULT_MIN_ORDER_SIZE = 5.0
WEATHER_TAKER_FEE_RATE = 0.05


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def event_slug(url: str) -> str:
    marker = "/event/"
    return url.split(marker, 1)[1].split("?", 1)[0].strip("/") if marker in url else ""


def taker_fee(shares: float | None, price: float | None) -> float:
    if shares is None or price is None or shares <= 0 or not 0 <= price <= 1:
        return 0.0
    return shares * WEATHER_TAKER_FEE_RATE * price * (1.0 - price)


def token_resolution(event_record: Mapping[str, Any], token_id: str) -> dict[str, Any]:
    event = event_record.get("event") if isinstance(event_record, Mapping) else None
    if not isinstance(event, Mapping):
        return {"resolution_status": "event_unavailable"}
    for market in event.get("markets") or []:
        if not isinstance(market, Mapping):
            continue
        tokens = [str(value) for value in json_list(market.get("clobTokenIds"))]
        if token_id not in tokens:
            continue
        prices = json_list(market.get("outcomePrices"))
        index = tokens.index(token_id)
        settlement = fnum(prices[index]) if index < len(prices) else None
        resolved = (
            market.get("closed") is True
            and str(market.get("umaResolutionStatus") or "").lower() == "resolved"
            and settlement in {0.0, 1.0}
        )
        return {
            "resolution_status": "resolved" if resolved else "open_or_unconfirmed",
            "settlement_price": settlement,
            "closed_time": market.get("closedTime"),
        }
    return {"resolution_status": "token_not_found"}


def reconcile_row(row: Mapping[str, Any], cache: Mapping[str, Any]) -> dict[str, Any]:
    slug = event_slug(str(row.get("event_url") or ""))
    resolution = token_resolution(cache.get(slug, {}), str(row.get("token_id") or ""))
    shares = fnum(row.get("signal_fill_shares"))
    cost = fnum(row.get("signal_fill_cost_usd"))
    entry_price = fnum(row.get("signal_fill_avg_price")) or fnum(row.get("entry_price_used"))
    entry_filled = row.get("signal_fill_fully_filled") is True
    min_order_met = shares is not None and shares + 1e-9 >= DEFAULT_MIN_ORDER_SIZE
    executable = entry_filled and min_order_met and cost not in (None, 0)
    entry_fee = taker_fee(shares, entry_price) if executable else 0.0
    result = "entry_not_executable"
    pnl_before_fees = None
    pnl = None
    exit_fee = 0.0
    evidence = "signal_entry"
    effective_status = resolution.get("resolution_status")
    closed_time = resolution.get("closed_time")

    if row.get("status") == "closed_take_profit_depth_proven" and executable:
        pnl_before_fees = fnum(row.get("pnl_per_1usd"))
        exit_price = fnum(row.get("exit_fill_avg_price")) or fnum(row.get("exit_price_after_haircut"))
        exit_fee = taker_fee(shares, exit_price)
        pnl = None if pnl_before_fees is None else pnl_before_fees - entry_fee - exit_fee
        result = "realized_tp_win" if pnl is not None and pnl > 0 else "realized_tp_nonpositive"
        evidence = "entry_fill+historical_full_bid_depth"
        effective_status = "closed_take_profit"
        closed_time = row.get("exit_book_captured_at_utc")
    elif executable and resolution.get("resolution_status") == "resolved":
        settlement = fnum(resolution.get("settlement_price"))
        pnl_before_fees = None if settlement is None else shares * settlement - cost
        pnl = None if pnl_before_fees is None else pnl_before_fees - entry_fee
        result = "settlement_win" if pnl is not None and pnl > 0 else "settlement_loss"
        evidence = "entry_fill+polymarket_resolution"
    elif executable:
        # A latest bid without a contemporaneous depth walk is not a close.
        result = "open_unpriced"
        evidence = "entry_fill_only"

    return {
        "alert_key": row.get("alert_key"),
        "city": row.get("city"),
        "station": row.get("station"),
        "market_date": row.get("market_date"),
        "sent_at_utc": row.get("sent_at_utc"),
        "side": row.get("side"),
        "bucket": row.get("bucket"),
        "event_slug": slug,
        "token_id": row.get("token_id"),
        "entry_price": entry_price,
        "entry_cost_usd": cost,
        "entry_shares": shares,
        "entry_filled": entry_filled,
        "min_order_met": min_order_met,
        "executable_entry": executable,
        "source_status": row.get("status"),
        "resolution_status": effective_status,
        "settlement_price": resolution.get("settlement_price"),
        "closed_time": closed_time,
        "result": result,
        "pnl_before_fees_usd": pnl_before_fees,
        "entry_taker_fee_usd": entry_fee,
        "exit_taker_fee_usd": exit_fee,
        "total_taker_fees_usd": entry_fee + exit_fee,
        "pnl_usd": pnl,
        "evidence": evidence,
    }


def build_reconciliation(
    paper_payload: Mapping[str, Any],
    cache: Mapping[str, Any],
) -> dict[str, Any]:
    source_rows = [row for row in paper_payload.get("rows") or [] if isinstance(row, Mapping)]
    rows = [reconcile_row(row, cache) for row in source_rows]
    closed = [
        row for row in rows
        if str(row.get("result") or "").startswith(("realized_", "settlement_"))
        and fnum(row.get("pnl_usd")) is not None
    ]
    pnls = [fnum(row.get("pnl_usd")) or 0.0 for row in closed]
    return {
        "schema_version": "telegram_paper_reconciliation_v2",
        "summary": {
            "signals": len(rows),
            "executable_entries": sum(row.get("executable_entry") is True for row in rows),
            "entry_not_executable": sum(row.get("result") == "entry_not_executable" for row in rows),
            "resolved_or_tp_counted": len(closed),
            "realized_wins": sum(value > 0 for value in pnls),
            "realized_losses": sum(value < 0 for value in pnls),
            "realized_pnl_usd": round(sum(pnls), 6),
            "open_unpriced": sum(row.get("result") == "open_unpriced" for row in rows),
            "all_observations_retained": True,
            "paper_only": True,
        },
        "rows": rows,
    }
