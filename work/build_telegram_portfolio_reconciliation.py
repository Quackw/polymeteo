#!/usr/bin/env python3
"""Reconcile Telegram paper entries with proven TP exits and Polymarket settlement."""
from __future__ import annotations

import argparse
import csv
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
PNL_JSON = OUT / "weather_telegram_paper_pnl.json"
CACHE_JSON = OUT / "polymarket_event_resolution_cache.json"
REPORT_JSON = OUT / "weather_telegram_portfolio_reconciliation.json"
REPORT_CSV = OUT / "weather_telegram_portfolio_reconciliation.csv"
REPORT_MD = OUT / "weather_telegram_portfolio_reconciliation.md"
DEFAULT_MIN_ORDER_SIZE = 5.0
EXIT_HAIRCUT = 0.005
WEATHER_TAKER_FEE_RATE = 0.05


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def fetch_event(slug: str) -> dict[str, Any]:
    url = "https://gamma-api.polymarket.com/events?" + urllib.parse.urlencode({"slug": slug})
    request = urllib.request.Request(url, headers={"User-Agent": "polymeteo-settlement-reconciliation/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"fetch_status": "error", "error": str(exc), "checked_at_utc": now_utc()}
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return {"fetch_status": "not_found", "checked_at_utc": now_utc()}
    return {"fetch_status": "ok", "checked_at_utc": now_utc(), "event": payload[0]}


def load_cache(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def token_resolution(event_record: dict[str, Any], token_id: str) -> dict[str, Any]:
    event = event_record.get("event") if isinstance(event_record, dict) else None
    if not isinstance(event, dict):
        return {"resolution_status": "event_unavailable"}
    for market in event.get("markets") or []:
        if not isinstance(market, dict):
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
            "market_title": market.get("groupItemTitle") or market.get("question"),
            "market_closed": bool(market.get("closed")),
            "closed_time": market.get("closedTime"),
        }
    return {"resolution_status": "token_not_found"}


def reconcile_row(row: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
    slug = event_slug(str(row.get("event_url") or ""))
    resolution = token_resolution(cache.get(slug, {}), str(row.get("token_id") or ""))
    shares = fnum(row.get("signal_fill_shares"))
    cost = fnum(row.get("signal_fill_cost_usd"))
    entry_price = fnum(row.get("signal_fill_avg_price")) or fnum(row.get("entry_price_used"))
    entry_filled = row.get("signal_fill_fully_filled") is True
    min_order_met = shares is not None and shares + 1e-9 >= DEFAULT_MIN_ORDER_SIZE
    executable_entry = entry_filled and min_order_met and cost not in (None, 0)
    pnl_before_fees = None
    pnl = None
    result = "entry_not_executable"
    price_used = None
    evidence = "signal_entry"
    entry_fee = taker_fee(shares, entry_price) if executable_entry else 0.0
    exit_fee = 0.0
    effective_resolution_status = resolution.get("resolution_status")
    effective_closed_time = resolution.get("closed_time")

    if row.get("status") == "closed_take_profit_depth_proven" and executable_entry:
        pnl_before_fees = fnum(row.get("pnl_per_1usd"))
        price_used = fnum(row.get("exit_price_after_haircut"))
        exit_fee = taker_fee(shares, fnum(row.get("exit_fill_avg_price")) or price_used)
        pnl = None if pnl_before_fees is None else pnl_before_fees - entry_fee - exit_fee
        result = "realized_tp_win" if pnl is not None and pnl > 0 else "realized_tp_nonpositive"
        evidence = "entry_fill+historical_full_bid_depth"
        effective_resolution_status = "closed_take_profit"
        effective_closed_time = first_present(
            row, "exit_book_captured_at_utc", "tp25_exit_at_utc", "tp_25_exit_at_utc", "exit_at_utc"
        )
    elif executable_entry and resolution.get("resolution_status") == "resolved":
        price_used = fnum(resolution.get("settlement_price"))
        pnl_before_fees = None if price_used is None else shares * price_used - cost
        pnl = None if pnl_before_fees is None else pnl_before_fees - entry_fee
        result = "settlement_win" if pnl is not None and pnl > 0 else "settlement_loss"
        evidence = "entry_fill+polymarket_resolution"
    elif executable_entry and fnum(row.get("current_bid")) is not None:
        price_used = max(0.0, (fnum(row.get("current_bid")) or 0.0) - EXIT_HAIRCUT)
        pnl_before_fees = shares * price_used - cost
        exit_fee = taker_fee(shares, fnum(row.get("current_bid")))
        pnl = pnl_before_fees - entry_fee - exit_fee
        result = "open_mark_profit" if pnl > 0 else "open_mark_loss"
        evidence = "entry_fill+current_bid_mark_no_depth_proof"
    elif executable_entry:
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
        "executable_entry": executable_entry,
        "source_status": row.get("status"),
        "resolution_status": effective_resolution_status,
        "settlement_price": resolution.get("settlement_price"),
        "closed_time": effective_closed_time,
        "result": result,
        "price_used": price_used,
        "pnl_before_fees_usd": pnl_before_fees,
        "entry_taker_fee_usd": entry_fee,
        "exit_taker_fee_usd": exit_fee,
        "total_taker_fees_usd": entry_fee + exit_fee,
        "pnl_usd": pnl,
        "evidence": evidence,
    }


def first_present(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if row.get(key) not in (None, ""):
            return row[key]
    return None


def row_needs_settlement(row: dict[str, Any]) -> bool:
    shares = fnum(row.get("signal_fill_shares"))
    return (
        row.get("status") != "closed_take_profit_depth_proven"
        and row.get("signal_fill_fully_filled") is True
        and shares is not None
        and shares + 1e-9 >= DEFAULT_MIN_ORDER_SIZE
    )


def event_needs_open_refresh(event_record: dict[str, Any], rows: list[dict[str, Any]]) -> bool:
    for row in rows:
        if not row_needs_settlement(row):
            continue
        resolution = token_resolution(event_record, str(row.get("token_id") or ""))
        if resolution.get("resolution_status") != "resolved":
            return True
    return False


def build_report(
    pnl_path: Path,
    cache_path: Path,
    refresh: bool,
    refresh_open: bool = False,
) -> dict[str, Any]:
    payload = json.loads(pnl_path.read_text(encoding="utf-8"))
    source_rows = payload.get("rows") if isinstance(payload, dict) else []
    source_rows = source_rows if isinstance(source_rows, list) else []
    cache = load_cache(cache_path)
    rows_by_slug: dict[str, list[dict[str, Any]]] = {}
    for row in source_rows:
        if not isinstance(row, dict):
            continue
        slug = event_slug(str(row.get("event_url") or ""))
        if slug:
            rows_by_slug.setdefault(slug, []).append(row)
    slugs = sorted(rows_by_slug)
    for slug in slugs:
        cached = cache.get(slug)
        missing = not isinstance(cached, dict) or cached.get("fetch_status") != "ok"
        open_refresh = refresh_open and isinstance(cached, dict) and event_needs_open_refresh(
            cached, rows_by_slug[slug]
        )
        if refresh or missing or open_refresh:
            cache[slug] = fetch_event(slug)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [reconcile_row(row, cache) for row in source_rows if isinstance(row, dict)]
    counted = [row for row in rows if row.get("pnl_usd") is not None]
    realized = [row for row in counted if str(row.get("result", "")).startswith(("realized_", "settlement_"))]
    marked = [row for row in counted if str(row.get("result", "")).startswith("open_mark_")]
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "signals": len(rows),
        "unique_events": len(slugs),
        "executable_entries": sum(bool(row.get("executable_entry")) for row in rows),
        "entry_not_executable": sum(row.get("result") == "entry_not_executable" for row in rows),
        "resolved_or_tp_counted": len(realized),
        "realized_wins": sum((row.get("pnl_usd") or 0) > 0 for row in realized),
        "realized_losses": sum((row.get("pnl_usd") or 0) < 0 for row in realized),
        "realized_pnl_before_fees_usd": round(sum(row.get("pnl_before_fees_usd") or 0 for row in realized), 6),
        "realized_taker_fees_usd": round(sum(row.get("total_taker_fees_usd") or 0 for row in realized), 6),
        "realized_pnl_usd": round(sum(row.get("pnl_usd") or 0 for row in realized), 6),
        "open_marked": len(marked),
        "open_mark_pnl_usd": round(sum(row.get("pnl_usd") or 0 for row in marked), 6),
        "open_unpriced": sum(row.get("result") == "open_unpriced" for row in rows),
        "partial_total_pnl_usd": round(sum(row.get("pnl_usd") or 0 for row in counted), 6),
        "policy": "paper only; executable entry required; proven TP exit preferred; otherwise official settlement; 0.5c exit haircut; 5% weather taker fee curve on immediate fills",
    }
    return {"summary": summary, "rows": rows}


def write_report(payload: dict[str, Any]) -> None:
    REPORT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = payload.get("rows") or []
    fields = list(rows[0]) if rows else ["alert_key", "result"]
    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = payload["summary"]
    lines = [
        "# Telegram Portfolio Reconciliation",
        "",
        f"- signals: `{summary['signals']}`",
        f"- executable entries: `{summary['executable_entries']}`",
        f"- realized/settled counted: `{summary['resolved_or_tp_counted']}`",
        f"- wins/losses: `{summary['realized_wins']}/{summary['realized_losses']}`",
        f"- realized PnL: `{summary['realized_pnl_usd']}`",
        f"- open marked PnL: `{summary['open_mark_pnl_usd']}`",
        f"- open unpriced: `{summary['open_unpriced']}`",
        "",
        "| City | Date | Side | Bucket | Entry | Result | Settlement/exit | PnL | Evidence |",
        "|---|---|---|---:|---:|---|---:|---:|---|",
    ]
    for row in sorted(rows, key=lambda item: (str(item.get("market_date")), str(item.get("city")))):
        pnl = row.get("pnl_usd")
        lines.append(
            f"| {row.get('city')} | {row.get('market_date')} | {row.get('side')} | {row.get('bucket')} | "
            f"{row.get('entry_price')} | `{row.get('result')}` | {row.get('price_used')} | "
            f"{'' if pnl is None else round(float(pnl), 6)} | {row.get('evidence')} |"
        )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pnl-json", type=Path, default=PNL_JSON)
    parser.add_argument("--cache-json", type=Path, default=CACHE_JSON)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--refresh-open", action="store_true")
    args = parser.parse_args()
    payload = build_report(args.pnl_json, args.cache_json, args.refresh, args.refresh_open)
    write_report(payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
