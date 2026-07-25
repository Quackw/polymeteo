#!/usr/bin/env python3
"""Causal, paper-only replay of compact portfolio execution.

This program deliberately replays *execution*, not the old candidate selector.
It consumes order intents and immutable order-book snapshots in capture-time order.
No quote captured after a decision may establish that decision; no settlement is
used until its own published close time.  This makes it suitable for checking
whether a claimed paper result could have been executed without future data.
"""
from __future__ import annotations

import argparse
import heapq
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_one_active_degree_city_shadow import number, parse_time
from work.run_next_degree_limit_entry_shadow import buy_fill, sell_fill


ACTIVE = {"resting", "fallback_waiting_fresh_book", "filled"}
TERMINAL = {"closed_tp25", "closed_official", "expired_not_proven_filled", "rejected"}


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def iter_jsonl(path: Path) -> Iterator[tuple[datetime, int, dict[str, Any]]]:
    """Yield committed JSONL records and reject a stream that goes backwards."""
    previous: datetime | None = None
    with path.open(encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            row = json.loads(raw)
            if not isinstance(row, dict):
                continue
            captured = parse_time(row.get("captured_at_utc"))
            if captured is None:
                continue
            if previous is not None and captured < previous:
                raise ValueError(f"book time moves backwards: {path}:{line_no}")
            previous = captured
            yield captured, line_no, row


def merged_books(paths: list[Path], tokens: set[str]) -> Iterator[tuple[datetime, dict[str, Any]]]:
    """K-way merge without loading historical books into memory."""
    streams = [iter_jsonl(path) for path in paths]
    heap: list[tuple[datetime, int, int, dict[str, Any]]] = []
    for stream_index, stream in enumerate(streams):
        try:
            captured, line_no, row = next(stream)
        except StopIteration:
            continue
        heapq.heappush(heap, (captured, stream_index, line_no, row))
    while heap:
        captured, stream_index, _line_no, row = heapq.heappop(heap)
        try:
            next_captured, next_line, next_row = next(streams[stream_index])
            heapq.heappush(heap, (next_captured, stream_index, next_line, next_row))
        except StopIteration:
            pass
        if str(row.get("token_id") or "") in tokens:
            yield captured, row


def settlement_rows(path: Path | None) -> list[tuple[datetime, str, float]]:
    """Extract only dated official token outcomes from the existing cache format."""
    if path is None or not path.exists():
        return []
    payload = read_json(path)
    rows: list[tuple[datetime, str, float]] = []
    for cached in payload.values() if isinstance(payload, dict) else []:
        if not isinstance(cached, dict):
            continue
        event = cached.get("event")
        if not isinstance(event, dict):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict) or not market.get("closed") or market.get("umaResolutionStatus") != "resolved":
                continue
            closed = parse_time(market.get("closedTime") or event.get("closedTime"))
            if closed is None:
                continue
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                values = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            for token, value in zip(tokens, values):
                payout = number(value)
                if payout in {0.0, 1.0}:
                    rows.append((closed, str(token), float(payout)))
    return sorted(rows)


def city_date(order: dict[str, Any]) -> tuple[str, str]:
    return str(order.get("city") or ""), str(order.get("market_date") or order.get("date") or "")


def normalize_intent(raw: dict[str, Any], ordinal: int) -> tuple[dict[str, Any] | None, str | None]:
    order = dict(raw)
    placed = parse_time(order.get("placed_at_utc"))
    book_time = parse_time(order.get("book_captured_at_utc"))
    if placed is None:
        return None, "missing_decision_time"
    if book_time is not None and book_time > placed:
        return None, "future_book_at_entry"
    if number(order.get("book_age_seconds")) is not None and float(order["book_age_seconds"]) < 0:
        return None, "negative_book_age"
    token = str(order.get("token_id") or "")
    if not token:
        return None, "missing_token"
    order["replay_key"] = str(order.get("order_key") or f"intent-{ordinal}")
    order["status"] = "resting"
    order["placed_at_utc"] = iso(placed)
    order["requested_shares"] = float(number(order.get("requested_shares")) or 0.0)
    order["stake_usd"] = float(number(order.get("stake_usd")) or 0.0)
    order["limit_price"] = number(order.get("limit_price"))
    if order["requested_shares"] <= 0 or order["stake_usd"] <= 0 or order["limit_price"] is None:
        return None, "invalid_order_size_or_price"
    expires = parse_time(order.get("expires_at_utc")) or placed
    order["expires_at_utc"] = iso(expires)
    return order, None


def may_fill(order: dict[str, Any], captured: datetime, row: dict[str, Any]) -> bool:
    """Apply only a later visible ask and full displayed depth to a limit order."""
    placed = parse_time(order["placed_at_utc"])
    expires = parse_time(order["expires_at_utc"])
    if placed is None or expires is None or captured <= placed or captured > expires:
        return False
    available = 0.0
    for level in row.get("asks_top") if isinstance(row.get("asks_top"), list) else []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and price <= float(order["limit_price"]) and size > 0:
            available += size
    if available + 1e-9 < float(order["requested_shares"]):
        return False
    order.update({
        "status": "filled", "filled_at_utc": iso(captured), "fill_price": order["limit_price"],
        "entry_cash_usd": float(order.get("entry_cash_usd") or order["stake_usd"]),
        "fill_proof": "later_visible_ask_at_or_below_limit_with_full_depth",
        "fill_book_hash": row.get("book_hash"),
    })
    return True


def apply_exit(order: dict[str, Any], captured: datetime, row: dict[str, Any]) -> None:
    if order.get("status") != "filled":
        return
    filled_at = parse_time(order.get("filled_at_utc"))
    if filled_at is None or captured <= filled_at:
        return
    exit_fill = sell_fill(row, float(order["requested_shares"]))
    if not exit_fill["fully_filled"]:
        return
    pnl = float(exit_fill["net_proceeds_usd"]) - float(order["entry_cash_usd"])
    if pnl + 1e-9 >= float(order["stake_usd"]) * 0.25:
        order.update({"status": "closed_tp25", "closed_at_utc": iso(captured), "realized_pnl_usd": round(pnl, 8), "exit_fill": exit_fill})


def replay(intents: list[dict[str, Any]], book_paths: list[Path], settlements: Path | None) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    active_cities: set[tuple[str, str]] = set()
    for ordinal, raw in enumerate(sorted(intents, key=lambda item: str(item.get("placed_at_utc") or ""))):
        order, reason = normalize_intent(raw, ordinal)
        if order is None:
            rejected.append({"order_key": str(raw.get("order_key") or ordinal), "reason": str(reason)})
            continue
        key = city_date(order)
        if key in active_cities:
            rejected.append({"order_key": order["replay_key"], "reason": "overlapping_city_date"})
            continue
        active_cities.add(key)
        accepted.append(order)

    token_orders: dict[str, list[dict[str, Any]]] = {}
    for order in accepted:
        token_orders.setdefault(str(order["token_id"]), []).append(order)
    for captured, row in merged_books(book_paths, set(token_orders)):
        for order in token_orders[str(row.get("token_id"))]:
            may_fill(order, captured, row)
            apply_exit(order, captured, row)

    # Settlement can only close an order after its official close timestamp.
    for closed_at, token, value in settlement_rows(settlements):
        for order in token_orders.get(token, []):
            filled_at = parse_time(order.get("filled_at_utc"))
            if order.get("status") == "filled" and filled_at is not None and closed_at >= filled_at:
                payout = float(order["requested_shares"]) * value
                order.update({"status": "closed_official", "closed_at_utc": iso(closed_at), "official_settlement_value": value, "realized_pnl_usd": round(payout - float(order["entry_cash_usd"]), 8)})

    for order in accepted:
        if order.get("status") == "resting":
            order["status"] = "expired_not_proven_filled"
    closed = [order for order in accepted if order.get("status") in {"closed_tp25", "closed_official"}]
    return {
        "schema_version": "compact_portfolio_causal_replay_v1",
        "paper_only": True,
        "orders_sent": False,
        "telegram_sent": False,
        "accepted_intents": len(accepted),
        "rejected_intents": rejected,
        "status_counts": dict(sorted(Counter(str(order.get("status")) for order in accepted).items())),
        "closed_pnl_usd": round(sum(float(order.get("realized_pnl_usd") or 0.0) for order in closed), 8),
        "orders": accepted,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Honest causal replay of compact paper execution")
    parser.add_argument("--intents", type=Path, required=True, help="state/report JSON with an orders list")
    parser.add_argument("--books", type=Path, nargs="+", required=True, help="immutable JSONL book files")
    parser.add_argument("--settlements", type=Path, help="official Polymarket event-resolution cache")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    source = read_json(args.intents)
    intents = source.get("orders") if isinstance(source, dict) else source
    if not isinstance(intents, list):
        raise SystemExit("--intents must contain a JSON array or an object with orders")
    result = replay(intents, args.books, args.settlements)
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
