#!/usr/bin/env python3
"""Execute the compact one-city portfolio through a paper-only order lifecycle."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_one_active_degree_city_shadow import parse_time
from work.run_next_degree_limit_entry_shadow import (
    atomic_json,
    expire_orders,
    normalized_book,
    place_orders,
    read_appended,
    update_order,
)
from work.decision_weather_passport import build_passport


OUT = ROOT / "outputs"
SOURCE_NAME = "COMPACT_STRATEGY_PORTFOLIO_SHADOW.json"
STATE_NAME = "compact_portfolio_execution_shadow_state.json"
REPORT_NAME = "COMPACT_PORTFOLIO_EXECUTION_SHADOW.json"
CLOSEOUT_REPORT_NAME = "COMPACT_PORTFOLIO_CLOSEOUT_REPORT.json"
BOOK_DIR_NAME = "temperature_ladder_books"
MAX_CANDIDATE_AGE_SECONDS = 10 * 60
SETTLEMENT_CACHE_NAME = "polymarket_event_resolution_cache.json"
NEIGHBOR_CAPTURE_WINDOW_SECONDS = 12
NEIGHBOR_CAPTURE_TAIL_BYTES = 512 * 1024


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def active_candidates(payload: dict[str, Any], generated: datetime) -> list[dict[str, Any]]:
    result = []
    for source in payload.get("selected", []):
        if not isinstance(source, dict) or source.get("closed") is True:
            continue
        opened = parse_time(source.get("opened_at_utc"))
        token = str(source.get("token_id") or "")
        if opened is None or not token:
            continue
        age = (generated - opened).total_seconds()
        if not 0 <= age <= MAX_CANDIDATE_AGE_SECONDS:
            continue
        result.append({
            "candidate_key": str(source.get("candidate_id")),
            "trace_id": str(source.get("candidate_id")),
            "strategy_id": source.get("strategy_id"),
            "city": source.get("city"), "station": source.get("station"),
            "date": source.get("date"), "target_bucket": source.get("bucket"),
            "side": source.get("side"), "token_id": token,
            "selector_score": source.get("selector_score"),
            "source_role_contract": source.get("source_role_contract"),
        })
    return result


def hybrid_order(
    candidate: dict[str, Any], book: dict[str, Any], generated: datetime, outputs: Path,
    book_paths: list[Path] | None = None,
) -> dict[str, Any] | None:
    policies = place_orders(candidate, book, generated)
    hybrid = next((row for row in policies if row.get("policy") == "hybrid_limit_then_market"), None)
    if hybrid is None:
        return None
    baseline = next((row for row in policies if row.get("policy") == "immediate_market"), None)
    hybrid.update({
        "trace_id": candidate.get("trace_id"),
        "strategy_id": candidate.get("strategy_id"),
        "source_role_contract": candidate.get("source_role_contract"),
        "decision_to_order_chain_complete": True,
        "telegram_sent": False,
        "real_order_sent": False,
        "immediate_market_baseline": {
            "fully_filled": baseline is not None,
            "avg_price": baseline.get("fill_price") if baseline else None,
            "entry_cash_usd": baseline.get("entry_cash_usd") if baseline else None,
        },
        # Evidence only.  It has no effect on candidate selection or execution.
        "decision_weather_passport": build_passport(
            outputs, candidate, book, generated.isoformat(),
            neighbor_ladder(book_paths or [], book),
        ),
    })
    return hybrid


def execution_metrics(orders: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [
        row for row in orders
        if row.get("status") in {"closed_tp25", "closed_official"}
    ]
    return {
        "order_intents": len(orders),
        "resting": sum(row.get("status") == "resting" for row in orders),
        "filled": sum(bool(row.get("filled_at_utc")) for row in orders),
        "closed": len(closed),
        "closed_tp25": sum(row.get("status") == "closed_tp25" for row in closed),
        "closed_official": sum(row.get("status") == "closed_official" for row in closed),
        "expired_without_fill": sum(row.get("status") == "expired_not_proven_filled" for row in orders),
        "fallback_waiting": sum(row.get("status") == "fallback_waiting_fresh_book" for row in orders),
        "fallback_rejected_slippage": sum(row.get("status") == "fallback_rejected_slippage" for row in orders),
        "realized_pnl_usd": round(sum(float(row.get("realized_pnl_usd") or 0.0) for row in closed), 6),
    }


def official_closeout_report(orders: list[dict[str, Any]], generated: datetime) -> dict[str, Any]:
    """Render only officially settled compact-paper results.

    This is deliberately separate from the live order state: a market graph,
    a provisional temperature, or a TP exit never masquerades as an official
    result.  Missing entry evidence stays visible instead of being inferred.
    """
    rows: list[dict[str, Any]] = []
    for order in orders:
        if order.get("status") != "closed_official" or order.get("official_settlement_confirmed") is not True:
            continue
        passport = order.get("decision_weather_passport") if isinstance(order.get("decision_weather_passport"), dict) else {}
        ladder = passport.get("adjacent_ladder") if isinstance(passport.get("adjacent_ladder"), dict) else {}
        pnl = float(order.get("realized_pnl_usd") or 0.0)
        rows.append({
            "order_key": order.get("order_key"), "city": order.get("city"), "station": order.get("station"),
            "market_date": order.get("market_date") or order.get("date"), "bucket": order.get("target_bucket"),
            "side": order.get("side"), "token_id": order.get("token_id"),
            "filled_at_utc": order.get("filled_at_utc"), "closed_at_utc": order.get("closed_at_utc"),
            "entry_cash_usd": order.get("entry_cash_usd"), "requested_shares": order.get("requested_shares"),
            "official_settlement_value": order.get("official_settlement_value"), "realized_pnl_usd": round(pnl, 8),
            "result": "win" if pnl > 0 else "loss" if pnl < 0 else "flat",
            "weather_evidence_status": passport.get("weather_evidence_status"),
            "adjacent_ladder_status": ladder.get("status", "not_recorded"),
            "adjacent_ladder_rows": len(ladder.get("buckets") or []) if isinstance(ladder.get("buckets"), list) else 0,
        })
    rows.sort(key=lambda row: (str(row.get("closed_at_utc") or ""), str(row.get("order_key") or "")))
    return {
        "schema_version": "compact_portfolio_official_closeout_report_v1",
        "generated_at_utc": generated.isoformat(),
        "paper_only": True,
        "official_results_only": True,
        "note_ru": "В отчёте только исходы, подтверждённые официальным закрытием рынка; быстрые выходы учитываются отдельно.",
        "summary": {
            "officially_closed": len(rows),
            "wins": sum(row["result"] == "win" for row in rows),
            "losses": sum(row["result"] == "loss" for row in rows),
            "net_pnl_usd": round(sum(float(row["realized_pnl_usd"]) for row in rows), 8),
            "with_adjacent_ladder": sum(row["adjacent_ladder_status"] == "captured" for row in rows),
        },
        "closeouts": rows,
    }


def official_settlements(outputs: Path) -> dict[str, tuple[float, str | None]]:
    path = outputs / SETTLEMENT_CACHE_NAME
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    result: dict[str, tuple[float, str | None]] = {}
    for cached in payload.values() if isinstance(payload, dict) else []:
        if not isinstance(cached, dict):
            continue
        if cached.get("resolution_status") == "resolved":
            closed_at = cached.get("closed_time")
            if closed_at:
                for token, value in (cached.get("token_settlements") or {}).items():
                    try:
                        result[str(token)] = (float(value), str(closed_at))
                    except (TypeError, ValueError):
                        continue
        event = cached.get("event")
        if not isinstance(event, dict):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                continue
            if not market.get("closed") or market.get("umaResolutionStatus") != "resolved":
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


def close_officially_settled_orders(
    orders: list[dict[str, Any]],
    settlements: dict[str, tuple[float, str | None]],
) -> None:
    for order in orders:
        if order.get("status") != "filled":
            continue
        settlement = settlements.get(str(order.get("token_id") or ""))
        if settlement is None:
            continue
        final_value, closed_at = settlement
        shares = float(order.get("requested_shares") or 0.0)
        entry_cash = float(order.get("entry_cash_usd") or order.get("stake_usd") or 0.0)
        order.update({
            "status": "closed_official",
            "closed_at_utc": closed_at,
            "official_settlement_value": final_value,
            "official_settlement_confirmed": True,
            "realized_pnl_usd": round(shares * final_value - entry_cash, 8),
        })


def city_has_active_exposure(orders: list[dict[str, Any]], city: object) -> bool:
    return any(
        row.get("city") == city
        and row.get("status") in {"resting", "fallback_waiting_fresh_book", "filled"}
        for row in orders
    )


def neighbor_ladder(paths: list[Path], anchor: dict[str, Any]) -> list[dict[str, Any]]:
    """Read only the recent tail and retain peers from the same book cycle.

    The resulting rows are audit evidence only. Missing peers remain explicit
    rather than being reconstructed from later prices.
    """
    captured = parse_time(anchor.get("captured_at_utc"))
    station = str(anchor.get("icao") or "").upper()
    local_date = str(anchor.get("local_date") or "")
    condition_id = str(anchor.get("condition_id") or "")
    event_slug = str(anchor.get("event_slug") or "")
    if captured is None or not station or not local_date or not (condition_id or event_slug):
        return []
    rows: list[dict[str, Any]] = []
    for path in paths:
        if not path.exists():
            continue
        start = max(0, path.stat().st_size - NEIGHBOR_CAPTURE_TAIL_BYTES)
        batch, _ = read_appended(path, start)
        for raw in batch:
            row_time = parse_time(raw.get("captured_at_utc"))
            if row_time is None or abs((row_time - captured).total_seconds()) > NEIGHBOR_CAPTURE_WINDOW_SECONDS:
                continue
            if str(raw.get("icao") or "").upper() != station or str(raw.get("local_date") or "") != local_date:
                continue
            same_event = (
                condition_id and str(raw.get("condition_id") or "") == condition_id
            ) or (event_slug and str(raw.get("event_slug") or "") == event_slug)
            if not same_event:
                continue
            clean = normalized_book(raw)
            rows.append({
                "bucket_label": clean.get("bucket_label"), "bucket_c": clean.get("bucket_c"),
                "side": clean.get("side"), "native_unit": clean.get("market_unit"),
                "bid": clean.get("best_bid"), "ask": clean.get("best_ask"),
                "bid_depth": sum(float(level.get("size") or 0) for level in clean.get("bids_top") or []),
                "ask_depth": sum(float(level.get("size") or 0) for level in clean.get("asks_top") or []),
                "captured_at_utc": clean.get("captured_at_utc"), "token_id": clean.get("token_id"),
            })
    return sorted(rows, key=lambda row: (str(row.get("bucket_label") or ""), str(row.get("side") or ""), str(row.get("token_id") or "")))


def run(outputs: Path, generated: datetime) -> dict[str, Any]:
    source_path = outputs / SOURCE_NAME
    if not source_path.exists():
        raise SystemExit(f"missing selector: {source_path}")
    selector = json.loads(source_path.read_text(encoding="utf-8"))
    candidates = active_candidates(selector, generated)

    state_path = outputs / STATE_NAME
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {
            "schema_version": "compact_portfolio_execution_shadow_state_v1",
            "started_at_utc": generated.isoformat(), "cursors": {}, "latest_books": {}, "orders": [],
        }
    orders = state.setdefault("orders", [])
    relevant = {str(row["token_id"]) for row in candidates}
    relevant.update(str(row.get("token_id")) for row in orders if row.get("status") in {"resting", "fallback_waiting_fresh_book", "filled"})

    paths = []
    appended = []
    for day in sorted({generated.date(), (generated - timedelta(days=1)).date()}):
        path = outputs / BOOK_DIR_NAME / f"books_{day.isoformat()}.jsonl"
        if not path.exists():
            continue
        paths.append(path)
        if not relevant:
            state.setdefault("cursors", {})[str(path)] = path.stat().st_size
            continue
        offset = int(state.setdefault("cursors", {}).get(str(path), 0) or 0)
        rows, new_offset = read_appended(path, offset)
        state["cursors"][str(path)] = new_offset
        for row in rows:
            token = str(row.get("token_id") or "")
            if token in relevant:
                clean = normalized_book(row)
                state.setdefault("latest_books", {})[token] = clean
                appended.append(clean)

    missing = relevant.difference(state.get("latest_books", {}))
    for path in paths:
        if not missing:
            break
        rows, _ = read_appended(path, 0)
        for row in rows:
            token = str(row.get("token_id") or "")
            if token in missing:
                clean = normalized_book(row)
                state.setdefault("latest_books", {})[token] = clean
                appended.append(clean)

    appended.sort(key=lambda row: parse_time(row.get("captured_at_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    by_token: dict[str, list[dict[str, Any]]] = {}
    for row in appended:
        by_token.setdefault(str(row.get("token_id")), []).append(row)
    for order in orders:
        for row in by_token.get(str(order.get("token_id")), []):
            update_order(order, row)
    expire_orders(orders, generated)
    close_officially_settled_orders(orders, official_settlements(outputs))

    existing = {str(row.get("candidate_key")) for row in orders}
    for candidate in candidates:
        if candidate["candidate_key"] in existing:
            continue
        if city_has_active_exposure(orders, candidate.get("city")):
            continue
        book = state.get("latest_books", {}).get(candidate["token_id"])
        if not isinstance(book, dict):
            continue
        order = hybrid_order(candidate, book, generated, outputs, paths)
        if order is not None:
            orders.append(order)
            existing.add(candidate["candidate_key"])

    state["updated_at_utc"] = generated.isoformat()
    report = {
        "schema_version": "compact_portfolio_execution_shadow_v1",
        "generated_at_utc": generated.isoformat(),
        "name_ru": "Исполнение одной лучшей бумажной сделки на город",
        "policy": "short limit first; after 120 seconds controlled market fallback capped at 25%; exit only on full executable bid at +25%",
        "summary": execution_metrics(orders),
        "orders": orders,
        "paper_only": True, "telegram_permission": False, "order_permission": False, "live_permission": False,
    }
    atomic_json(state_path, state)
    atomic_json(outputs / REPORT_NAME, report)
    atomic_json(outputs / CLOSEOUT_REPORT_NAME, official_closeout_report(orders, generated))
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
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
