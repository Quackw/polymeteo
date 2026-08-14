#!/usr/bin/env python3
"""Prospective, conservative limit-entry shadow for next-degree candidates."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_next_degree_selector_shadow import (
    RESEARCH_THRESHOLD,
    causal_threshold_selection,
)
from work.build_one_active_degree_city_shadow import number, parse_time

OUT = ROOT / "outputs"
BOOK_DIR_NAME = "temperature_ladder_books"
SOURCE_NAME = "next_degree_selector_shadow.json"
STATE_NAME = "next_degree_limit_entry_shadow_state.json"
REPORT_NAME = "next_degree_limit_entry_shadow.json"
STAKE_USD = 1.0
SCORE_THRESHOLD = RESEARCH_THRESHOLD
POLICY_VERSION = "mature_transition_v1_score70"
ORDER_TTL_SECONDS = 120
MAX_BOOK_AGE_SECONDS = 90
MAX_CANDIDATE_AGE_SECONDS = 10 * 60
TAIL_BOOTSTRAP_BYTES = 32 * 1024 * 1024
PAGE_CACHE_RELEASE_BYTES = 8 * 1024 * 1024
TAKER_FEE_RATE = 0.05
POLICIES = ("immediate_market", "join_bid", "improve_one_tick", "midpoint", "hybrid_limit_then_market")
HYBRID_MAX_SLIPPAGE = 0.25


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def floor_tick(value: float, tick: float) -> float:
    return round(math.floor((value + 1e-12) / tick) * tick, 8)


def limit_price(policy: str, best_bid: float, best_ask: float, tick: float) -> float | None:
    if not (0 < best_bid < best_ask <= 1 and tick > 0):
        return None
    ceiling = floor_tick(best_ask - tick, tick)
    if ceiling <= 0:
        return None
    if policy == "join_bid":
        value = floor_tick(best_bid, tick)
    elif policy == "improve_one_tick":
        value = floor_tick(best_bid + tick, tick)
    elif policy == "midpoint":
        value = floor_tick((best_bid + best_ask) / 2.0, tick)
    else:
        raise ValueError(f"unknown policy: {policy}")
    return round(min(max(value, floor_tick(best_bid, tick)), ceiling), 8)


def normalized_book(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "captured_at_utc": row.get("captured_at_utc"),
        "token_id": str(row.get("token_id") or ""),
        "best_ask": number(row.get("best_ask")),
        "best_bid": number(row.get("best_bid")),
        "asks_top": row.get("asks_top") if isinstance(row.get("asks_top"), list) else [],
        "bids_top": row.get("bids_top") if isinstance(row.get("bids_top"), list) else [],
        "min_tick": number(row.get("min_tick")) or 0.001,
        "order_min_size": number(row.get("order_min_size")) or 5.0,
        "book_hash": row.get("book_hash"),
        # Identity fields are evidence only; they allow the executor to retain
        # the adjacent ladder from the same immutable capture cycle.
        "icao": row.get("icao"), "city": row.get("city"),
        "local_date": row.get("local_date"), "event_slug": row.get("event_slug"),
        "condition_id": row.get("condition_id"), "bucket_label": row.get("bucket_label"),
        "bucket_c": row.get("bucket_c"), "side": row.get("side"),
        "market_unit": row.get("market_unit"),
    }


def executable_ask_shares(row: dict[str, Any], price_limit: float) -> float:
    shares = 0.0
    for level in row.get("asks_top") if isinstance(row.get("asks_top"), list) else []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and price <= price_limit + 1e-12 and size > 0:
            shares += size
    return shares


def buy_fill(row: dict[str, Any], dollars: float) -> dict[str, Any]:
    remaining, shares, cost = dollars, 0.0, 0.0
    levels = []
    for level in row.get("asks_top") if isinstance(row.get("asks_top"), list) else []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append((price, size))
    for price, size in sorted(levels):
        used = min(remaining, price * size)
        shares += used / price
        cost += used
        remaining -= used
        if remaining <= 1e-9:
            break
    average = cost / shares if shares else None
    fee = shares * TAKER_FEE_RATE * average * (1.0 - average) if remaining <= 1e-9 and average is not None else None
    return {
        "fully_filled": remaining <= 1e-9,
        "shares": round(shares, 8),
        "avg_price": round(average, 8) if average is not None else None,
        "cost_usd": round(cost, 8),
        "entry_fee_usd": round(fee, 8) if fee is not None else None,
        "total_cash_usd": round(cost + fee, 8) if fee is not None else None,
    }


def sell_fill(row: dict[str, Any], shares: float) -> dict[str, Any]:
    remaining, proceeds = shares, 0.0
    levels = []
    for level in row.get("bids_top") if isinstance(row.get("bids_top"), list) else []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append((price, size))
    for price, size in sorted(levels, reverse=True):
        used = min(remaining, size)
        proceeds += used * price
        remaining -= used
        if remaining <= 1e-9:
            break
    sold = shares - remaining
    avg = proceeds / sold if sold else None
    fee = shares * TAKER_FEE_RATE * avg * (1.0 - avg) if remaining <= 1e-9 and avg is not None else None
    return {
        "fully_filled": remaining <= 1e-9,
        "gross_proceeds_usd": round(proceeds, 8),
        "avg_price": round(avg, 8) if avg is not None else None,
        "exit_fee_usd": round(fee, 8) if fee is not None else None,
        "net_proceeds_usd": round(proceeds - fee, 8) if fee is not None else None,
    }


def update_order(order: dict[str, Any], row: dict[str, Any]) -> None:
    captured = parse_time(row.get("captured_at_utc"))
    placed = parse_time(order.get("placed_at_utc"))
    expires = parse_time(order.get("expires_at_utc"))
    if captured is None or placed is None or captured <= placed:
        return
    if order.get("status") in {"resting", "fallback_waiting_fresh_book"}:
        available = executable_ask_shares(row, float(order["limit_price"]))
        order["max_observed_fillable_shares"] = round(max(number(order.get("max_observed_fillable_shares")) or 0.0, available), 8)
        if order.get("status") == "resting" and expires is not None and captured <= expires and available + 1e-9 >= float(order["requested_shares"]):
            order.update({
                "status": "filled",
                "filled_at_utc": captured.isoformat(),
                "fill_price": order["limit_price"],
                "fill_proof": "later_visible_ask_at_or_below_limit_with_full_depth",
                "fill_book_hash": row.get("book_hash"),
            })
        elif order.get("policy") == "hybrid_limit_then_market" and expires is not None and captured > expires:
            fallback = buy_fill(row, float(order["stake_usd"]))
            cap = float(order["best_ask_at_placement"]) * (1.0 + HYBRID_MAX_SLIPPAGE)
            if fallback["fully_filled"] and float(fallback["avg_price"]) <= cap + 1e-12:
                order.update({
                    "status": "filled",
                    "filled_at_utc": captured.isoformat(),
                    "fill_price": fallback["avg_price"],
                    "requested_shares": fallback["shares"],
                    "entry_cash_usd": fallback["total_cash_usd"],
                    "entry_fee_usd": fallback["entry_fee_usd"],
                    "fill_proof": "full_market_fallback_after_limit_expiry_with_slippage_cap",
                    "fill_book_hash": row.get("book_hash"),
                    "max_observed_fillable_shares": max(
                        number(order.get("max_observed_fillable_shares")) or 0.0,
                        float(fallback["shares"]),
                    ),
                })
            elif fallback["fully_filled"]:
                order.update({
                    "status": "fallback_rejected_slippage",
                    "fallback_observed_at_utc": captured.isoformat(),
                    "fallback_avg_price": fallback["avg_price"],
                    "fallback_price_cap": round(cap, 8),
                })
    if order.get("status") == "filled":
        fill = sell_fill(row, float(order["requested_shares"]))
        if fill["fully_filled"]:
            pnl = round(float(fill["net_proceeds_usd"]) - float(order.get("entry_cash_usd") or order["stake_usd"]), 8)
            order["latest_executable_pnl_usd"] = pnl
            prior = number(order.get("max_executable_pnl_usd"))
            if prior is None or pnl > prior:
                order["max_executable_pnl_usd"] = pnl
                order["max_executable_at_utc"] = captured.isoformat()
            if pnl + 1e-9 >= float(order["stake_usd"]) * 0.25:
                order.update({
                    "status": "closed_tp25",
                    "closed_at_utc": captured.isoformat(),
                    "realized_pnl_usd": pnl,
                    "exit_fill": fill,
                })


def expire_orders(orders: list[dict[str, Any]], generated: datetime) -> None:
    for order in orders:
        expires = parse_time(order.get("expires_at_utc"))
        if order.get("status") == "resting" and expires is not None and generated > expires:
            order["status"] = "fallback_waiting_fresh_book" if order.get("policy") == "hybrid_limit_then_market" else "expired_not_proven_filled"
            order["expired_at_utc"] = expires.isoformat()


def read_appended(path: Path, offset: int, bootstrap_bytes: int = TAIL_BOOTSTRAP_BYTES) -> tuple[list[dict[str, Any]], int]:
    size = path.stat().st_size
    offset_is_cursor = 0 <= offset <= size
    start = offset if offset_is_cursor else max(0, size - bootstrap_bytes)
    skip_partial_prefix = not offset_is_cursor and start > 0
    if offset == 0 and size > bootstrap_bytes:
        start = size - bootstrap_bytes
        skip_partial_prefix = start > 0
    with path.open("rb") as handle:
        handle.seek(start)
        if skip_partial_prefix:
            handle.readline()
        rows = []
        while True:
            line_start = handle.tell()
            line = handle.readline()
            if not line:
                return rows, line_start
            if not line.endswith(b"\n"):
                return rows, line_start
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(row, dict):
                rows.append(row)


def scan_appended(
    path: Path,
    offset: int,
    visit: Any,
    bootstrap_bytes: int = TAIL_BOOTSTRAP_BYTES,
) -> int:
    """Stream complete JSONL rows and return the next durable byte offset.

    Weather ladder rows contain large evidence payloads.  Accumulating an
    hour of them in a Python list can exceed the observer cgroup even when the
    caller ultimately keeps only a handful of token books.  This scanner keeps
    at most one raw row alive and lets the caller project it immediately.
    """

    size = path.stat().st_size
    offset_is_cursor = 0 <= offset <= size
    start = offset if offset_is_cursor else max(0, size - bootstrap_bytes)
    skip_partial_prefix = not offset_is_cursor and start > 0
    if offset == 0 and size > bootstrap_bytes:
        start = size - bootstrap_bytes
        skip_partial_prefix = start > 0
    with path.open("rb") as handle:
        handle.seek(start)
        if skip_partial_prefix:
            handle.readline()
        cache_release_start = handle.tell()

        def release_consumed_cache(end: int) -> None:
            nonlocal cache_release_start
            if end <= cache_release_start:
                return
            advise = getattr(os, "posix_fadvise", None)
            dontneed = getattr(os, "POSIX_FADV_DONTNEED", None)
            if advise is not None and dontneed is not None:
                try:
                    advise(
                        handle.fileno(),
                        cache_release_start,
                        end - cache_release_start,
                        dontneed,
                    )
                except OSError:
                    pass
            cache_release_start = end

        while True:
            line_start = handle.tell()
            line = handle.readline()
            if not line or not line.endswith(b"\n"):
                release_consumed_cache(line_start)
                return line_start
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(row, dict):
                visit(row)
            current = handle.tell()
            if current - cache_release_start >= PAGE_CACHE_RELEASE_BYTES:
                release_consumed_cache(current)


def candidate_rows(selector: dict[str, Any], generated: datetime) -> list[dict[str, Any]]:
    scored = selector.get("scored_rows") if isinstance(selector.get("scored_rows"), list) else []
    accepted, _ = causal_threshold_selection(scored, SCORE_THRESHOLD)
    result = []
    for row in accepted:
        opened = parse_time(row.get("opened_at_utc"))
        if row.get("status") != "open" or opened is None or not row.get("token_id"):
            continue
        if 0 <= (generated - opened).total_seconds() <= MAX_CANDIDATE_AGE_SECONDS:
            result.append(row)
    return result


def place_orders(candidate: dict[str, Any], book: dict[str, Any], generated: datetime) -> list[dict[str, Any]]:
    captured = parse_time(book.get("captured_at_utc"))
    bid, ask = number(book.get("best_bid")), number(book.get("best_ask"))
    tick = number(book.get("min_tick")) or 0.001
    age_seconds = (generated - captured).total_seconds() if captured is not None else None
    # A book captured after the decision is future information.  It must never
    # establish the entry price, even when it is only a few seconds newer.
    if (
        captured is None
        or bid is None
        or ask is None
        or age_seconds is None
        or not 0.0 <= age_seconds <= MAX_BOOK_AGE_SECONDS
    ):
        return []
    result = []
    immediate = buy_fill(book, STAKE_USD)
    if immediate["fully_filled"]:
        result.append({
            "order_key": f"{candidate.get('candidate_key')}|{POLICY_VERSION}|immediate_market|{generated.isoformat()}",
            "candidate_key": candidate.get("candidate_key"), "city": candidate.get("city"),
            "station": candidate.get("station"), "market_date": candidate.get("date"),
            "target_bucket": candidate.get("target_bucket"), "token_id": str(candidate.get("token_id")),
            "selector_score": candidate.get("selector_score"), "policy": "immediate_market",
            "policy_version": POLICY_VERSION, "status": "filled",
            "placed_at_utc": generated.isoformat(), "expires_at_utc": generated.isoformat(),
            "filled_at_utc": generated.isoformat(), "book_captured_at_utc": captured.isoformat(),
            "book_age_seconds": round(age_seconds, 3),
            "best_bid_at_placement": bid, "best_ask_at_placement": ask,
            "limit_price": immediate["avg_price"], "fill_price": immediate["avg_price"],
            "tick": tick, "stake_usd": STAKE_USD, "entry_cash_usd": immediate["total_cash_usd"],
            "entry_fee_usd": immediate["entry_fee_usd"], "requested_shares": immediate["shares"],
            "order_min_size": number(book.get("order_min_size")) or 5.0,
            "post_only_valid_at_placement": False, "fill_proof": "immediate_full_ask_depth_baseline",
            "fill_book_hash": book.get("book_hash"), "max_observed_fillable_shares": immediate["shares"],
            "paper_only": True, "order_sent": False,
        })
    for policy in ("join_bid", "improve_one_tick", "midpoint", "hybrid_limit_then_market"):
        price_policy = "improve_one_tick" if policy == "hybrid_limit_then_market" else policy
        price = limit_price(price_policy, bid, ask, tick)
        if price is None or price >= ask:
            continue
        shares = STAKE_USD / price
        min_size = number(book.get("order_min_size")) or 5.0
        status = "resting" if shares + 1e-9 >= min_size else "blocked_min_order_size"
        result.append({
            "order_key": f"{candidate.get('candidate_key')}|{POLICY_VERSION}|{policy}|{generated.isoformat()}",
            "candidate_key": candidate.get("candidate_key"),
            "city": candidate.get("city"),
            "station": candidate.get("station"),
            "market_date": candidate.get("date"),
            "target_bucket": candidate.get("target_bucket"),
            "token_id": str(candidate.get("token_id")),
            "selector_score": candidate.get("selector_score"),
            "policy": policy,
            "policy_version": POLICY_VERSION,
            "status": status,
            "placed_at_utc": generated.isoformat(),
            "expires_at_utc": (generated + timedelta(seconds=ORDER_TTL_SECONDS)).isoformat(),
            "book_captured_at_utc": captured.isoformat(),
            "book_age_seconds": round(age_seconds, 3),
            "best_bid_at_placement": bid,
            "best_ask_at_placement": ask,
            "limit_price": price,
            "tick": tick,
            "stake_usd": STAKE_USD,
            "entry_cash_usd": STAKE_USD,
            "requested_shares": round(shares, 8),
            "order_min_size": min_size,
            "post_only_valid_at_placement": price < ask,
            "max_observed_fillable_shares": 0.0,
            "paper_only": True,
            "order_sent": False,
        })
    return result


def metrics(orders: list[dict[str, Any]]) -> dict[str, Any]:
    realized = [number(row.get("realized_pnl_usd")) or 0.0 for row in orders if row.get("status") == "closed_tp25"]
    filled = [row for row in orders if row.get("filled_at_utc")]
    return {
        "orders": len(orders),
        "resting": sum(row.get("status") == "resting" for row in orders),
        "filled_or_closed": len(filled),
        "expired_not_proven_filled": sum(row.get("status") == "expired_not_proven_filled" for row in orders),
        "blocked_min_order_size": sum(row.get("status") == "blocked_min_order_size" for row in orders),
        "fallback_waiting": sum(row.get("status") == "fallback_waiting_fresh_book" for row in orders),
        "fallback_rejected_slippage": sum(row.get("status") == "fallback_rejected_slippage" for row in orders),
        "tp25_closed": len(realized),
        "realized_pnl_usd": round(sum(realized), 6),
        "fill_rate": round(len(filled) / len(orders), 4) if orders else None,
    }


def build_report(state: dict[str, Any], generated: datetime) -> dict[str, Any]:
    all_orders = state.get("orders") if isinstance(state.get("orders"), list) else []
    orders = [row for row in all_orders if row.get("policy_version") == POLICY_VERSION]
    legacy_orders = [row for row in all_orders if row.get("policy_version") != POLICY_VERSION]
    by_policy = {policy: metrics([row for row in orders if row.get("policy") == policy]) for policy in POLICIES}
    return {
        "schema_version": "next_degree_limit_entry_shadow_v2",
        "generated_at_utc": generated.isoformat(),
        "started_at_utc": state.get("started_at_utc"),
        "name_ru": "Лимитный вход после подтверждённого прогрева",
        "policy_version": POLICY_VERSION,
        "rules": {
            "selector_score_min": SCORE_THRESHOLD,
            "stake_usd": STAKE_USD,
            "order_ttl_seconds": ORDER_TTL_SECONDS,
            "max_book_age_seconds": MAX_BOOK_AGE_SECONDS,
            "fill_proof": "последующий ask не выше лимита и видимого объёма хватает на всю заявку",
            "partial_fill_policy": "частичное касание не считается сделкой",
            "miss_protection": "немедленный рыночный контроль плюс гибрид: лимит, затем рынок при полном объёме и росте цены не более 25%",
            "exit": "первый полностью исполнимый bid с чистым PnL не ниже +25%",
        },
        "overall": metrics(orders),
        "legacy_orders_excluded": len(legacy_orders),
        "legacy_summary": metrics(legacy_orders),
        "legacy_order_keys": [str(row.get("order_key") or "") for row in legacy_orders],
        "by_policy": by_policy,
        "orders": orders,
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def run(outputs: Path, generated: datetime) -> dict[str, Any]:
    selector_path = outputs / SOURCE_NAME
    if not selector_path.exists():
        raise SystemExit(f"missing selector: {selector_path}")
    selector = json.loads(selector_path.read_text(encoding="utf-8"))
    state_path = outputs / STATE_NAME
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {"schema_version": "next_degree_limit_entry_shadow_state_v2", "started_at_utc": generated.isoformat(), "cursors": {}, "latest_books": {}, "orders": []}
    state["schema_version"] = "next_degree_limit_entry_shadow_state_v2"
    orders = state.setdefault("orders", [])
    candidates = candidate_rows(selector, generated)
    relevant = {str(row.get("token_id")) for row in candidates}
    relevant.update(str(row.get("token_id")) for row in orders if row.get("status") in {"resting", "filled"})

    book_dir = outputs / BOOK_DIR_NAME
    dates = {generated.date(), (generated - timedelta(days=1)).date()}
    orders_by_token: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        orders_by_token.setdefault(str(order.get("token_id") or ""), []).append(order)
    book_paths: list[Path] = []
    for day in sorted(dates):
        path = book_dir / f"books_{day.isoformat()}.jsonl"
        if not path.exists():
            continue
        book_paths.append(path)
        key = str(path)
        offset = int(state.setdefault("cursors", {}).get(key, 0) or 0)
        def retain_relevant(row: dict[str, Any]) -> None:
            token = str(row.get("token_id") or "")
            if token in relevant:
                clean = normalized_book(row)
                state.setdefault("latest_books", {})[token] = clean
                for order in orders_by_token.get(token, []):
                    update_order(order, clean)
        state["cursors"][key] = scan_appended(path, offset, retain_relevant)

    missing = relevant.difference(state.get("latest_books", {}))
    if missing:
        # A token may become relevant just after the shared file cursor passed its latest row.
        # Bootstrap only then; normal cycles continue reading appended bytes only.
        for path in book_paths:
            def retain_missing(row: dict[str, Any]) -> None:
                token = str(row.get("token_id") or "")
                if token in missing:
                    clean = normalized_book(row)
                    state.setdefault("latest_books", {})[token] = clean
                    for order in orders_by_token.get(token, []):
                        update_order(order, clean)
            scan_appended(path, 0, retain_missing)
    expire_orders(orders, generated)

    existing_candidates = {
        str(row.get("candidate_key"))
        for row in orders
        if row.get("policy_version") == POLICY_VERSION
    }
    for candidate in candidates:
        key = str(candidate.get("candidate_key"))
        if key in existing_candidates:
            continue
        book = state.get("latest_books", {}).get(str(candidate.get("token_id")))
        if isinstance(book, dict):
            created = place_orders(candidate, book, generated)
            orders.extend(created)
            if created:
                existing_candidates.add(key)

    state["updated_at_utc"] = generated.isoformat()
    report = build_report(state, generated)
    atomic_json(state_path, state)
    atomic_json(outputs / REPORT_NAME, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else utc_now()
    if generated is None:
        raise SystemExit("invalid --now")
    report = run(args.outputs, generated)
    print(json.dumps({"overall": report["overall"], "by_policy": report["by_policy"]}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
