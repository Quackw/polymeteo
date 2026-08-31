#!/usr/bin/env python3
"""Read-only paper closeout with executable entry and exit-depth proof."""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
JOURNAL = OUT / "weather_telegram_signal_proof.jsonl"
OUTCOME_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
STATE_JSON = OUT / "weather_telegram_paper_closeout_state.json"
BID_JOURNAL = OUT / "weather_telegram_bid_history.jsonl"
PROCESS_LOCK = OUT / ".weather_telegram_paper_closeout.lock"
FORENSICS_JSON = OUT / "weather_telegram_exit_depth_forensics.json"
REPORT_CSV = OUT / "weather_telegram_paper_pnl.csv"
REPORT_JSON = OUT / "weather_telegram_paper_pnl.json"
REPORT_MD = OUT / "weather_telegram_paper_pnl.md"
TAKE_PROFIT_BID = float(os.environ.get("WEATHER_TELEGRAM_PAPER_TAKE_PROFIT_BID", "0.95"))
EXIT_HAIRCUT = float(os.environ.get("WEATHER_TELEGRAM_PAPER_EXIT_HAIRCUT", "0.005"))
DEFAULT_MIN_ORDER_SIZE = float(os.environ.get("WEATHER_TELEGRAM_MIN_ORDER_SIZE", "5.0"))

FIELDS = [
    "alert_key", "message_id", "sent_at_utc", "city", "station", "market_date", "side", "bucket",
    "strategy_mode", "entry_ask", "signal_book_best_ask", "signal_book_best_bid", "signal_book_age_min",
    "signal_fill_avg_price", "signal_fill_cost_usd", "signal_fill_shares", "signal_fill_fully_filled",
    "entry_price_used", "entry_depth_usd", "token_id", "herbie_available", "herbie_status",
    "herbie_side_probability", "herbie_edge_vs_entry", "herbie_forecast_tmax_c",
    "herbie_ensemble_spread_c", "herbie_calibration_sample_size", "ifs_available", "ifs_status",
    "ifs_forecast_tmax_c", "ifs_nearest_bucket_c", "ifs_bucket_relation", "aifs_available", "aifs_status",
    "aifs_forecast_tmax_c", "aifs_nearest_bucket_c", "aifs_bucket_relation", "current_bid", "max_bid_seen",
    "exit_book_captured_at_utc", "exit_book_best_bid", "exit_book_bid_depth_usd", "exit_order_min_size",
    "exit_min_order_met", "exit_fill_avg_price", "exit_fill_fully_filled", "exit_depth_proven",
    "exit_book_hash", "status", "exit_reason", "exit_price_after_haircut", "outcome_status", "pnl_per_1usd",
    "return_pct", "proof_quality", "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def append_jsonl(path: Path, value: Any) -> None:
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        os.write(descriptor, data)
    finally:
        os.close(descriptor)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def outcome_index(path: Path) -> dict[tuple[str, str, str, str], dict[str, str]]:
    return {
        (
            row.get("station", "").strip().upper(),
            row.get("date", "").strip(),
            row.get("side", "").strip().upper(),
            row.get("bucket", "").strip(),
        ): row
        for row in read_csv(path)
    }


def proven_deliveries(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    deliveries = {}
    for row in records:
        key = str(row.get("alert_key") or "")
        if (
            row.get("event") == "telegram_sent"
            and row.get("telegram_ok") is True
            and key
            and fnum(row.get("entry_ask")) not in (None, 0)
            and row.get("token_id")
        ):
            deliveries.setdefault(key, row)
    return deliveries


def normalized_levels(payload: dict[str, Any], name: str, *, reverse: bool = False) -> list[dict[str, float]]:
    levels = []
    for item in payload.get(name) if isinstance(payload.get(name), list) else []:
        if not isinstance(item, dict):
            continue
        price, size = fnum(item.get("price")), fnum(item.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append({"price": price, "size": size})
    return sorted(levels, key=lambda level: level["price"], reverse=reverse)


def simulate_sell(bids: list[dict[str, float]], shares: float) -> dict[str, Any]:
    remaining = max(0.0, shares)
    proceeds = 0.0
    levels_used = 0
    for level in bids:
        if remaining <= 1e-12:
            break
        used = min(remaining, level["size"])
        proceeds += used * level["price"]
        remaining -= used
        levels_used += 1
    sold = shares - remaining
    return {
        "requested_shares": round(shares, 8),
        "shares_sold": round(sold, 8),
        "unfilled_shares": round(remaining, 8),
        "fully_filled": remaining <= 1e-9,
        "avg_price": round(proceeds / sold, 8) if sold > 0 else None,
        "proceeds_usd": round(proceeds, 8),
        "levels_used": levels_used,
    }


def fetch_book(token_id: str, timeout: float = 10.0) -> tuple[dict[str, Any], str]:
    url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token_id, safe="")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoPaperCloseout/2.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        if not isinstance(payload, dict):
            raise ValueError("book response is not an object")
        bids = normalized_levels(payload, "bids", reverse=True)
        book_hash = hashlib.sha256(json.dumps(bids, sort_keys=True).encode()).hexdigest()
        return {
            "captured_at_utc": now_utc(),
            "best_bid": bids[0]["price"] if bids else None,
            "bid_depth_usd": round(sum(level["price"] * level["size"] for level in bids), 6),
            "bids_top": bids[:10],
            "order_min_size": fnum(payload.get("min_order_size")) or DEFAULT_MIN_ORDER_SIZE,
            "book_timestamp": payload.get("timestamp"),
            "book_hash": book_hash,
        }, ""
    except Exception as exc:
        return {}, f"{type(exc).__name__}: {exc}"


def entry_execution(entry: dict[str, Any]) -> dict[str, Any]:
    fill = entry.get("signal_book_simulated_fill") if isinstance(entry.get("signal_book_simulated_fill"), dict) else {}
    fill_price = fnum(fill.get("avg_price"))
    entry_price = fill_price if fill.get("fully_filled") is True and fill_price not in (None, 0) else fnum(entry.get("entry_ask"))
    cost = fnum(fill.get("filled_usd")) or fnum(fill.get("cost_usd"))
    if cost in (None, 0) and fill.get("fully_filled") is True:
        cost = fnum(fill.get("budget_usd")) or 1.0
    shares = fnum(fill.get("shares"))
    if shares in (None, 0) and entry_price not in (None, 0):
        shares = (cost or 1.0) / entry_price
    return {
        "fill": fill,
        "price": entry_price,
        "cost_usd": cost or 1.0,
        "shares": shares,
        "fully_filled": fill.get("fully_filled") is True and fill_price not in (None, 0),
    }


def current_depth_proof(entry: dict[str, Any], book: dict[str, Any]) -> dict[str, Any] | None:
    execution = entry_execution(entry)
    shares = fnum(execution.get("shares"))
    min_order_size = fnum(book.get("order_min_size")) or DEFAULT_MIN_ORDER_SIZE
    if (
        not execution.get("fully_filled")
        or shares is None
        or shares + 1e-9 < min_order_size
        or fnum(book.get("best_bid")) is None
        or fnum(book.get("best_bid")) < TAKE_PROFIT_BID
    ):
        return None
    exit_fill = simulate_sell(book.get("bids_top") if isinstance(book.get("bids_top"), list) else [], shares)
    if not exit_fill.get("fully_filled"):
        return None
    return {
        "source": "live_read_only_clob",
        "captured_at_utc": book.get("captured_at_utc"),
        "book_timestamp": book.get("book_timestamp"),
        "book_hash": book.get("book_hash"),
        "best_bid": book.get("best_bid"),
        "bid_depth_usd": book.get("bid_depth_usd"),
        "bids_top": book.get("bids_top"),
        "order_min_size": min_order_size,
        "entry_cost_usd": execution.get("cost_usd"),
        "entry_price": execution.get("price"),
        "entry_shares": shares,
        "exit_fill": exit_fill,
    }


def forensic_proof_index(path: Path) -> dict[str, dict[str, Any]]:
    payload = read_json(path)
    result = {}
    for row in payload.get("rows") if isinstance(payload.get("rows"), list) else []:
        if not isinstance(row, dict) or row.get("depth_proven") is not True:
            continue
        key = str(row.get("alert_key") or "")
        if not key:
            continue
        result[key] = {
            "source": "historical_ladder_book_forensics",
            "captured_at_utc": row.get("depth_proof_at_utc") or row.get("tp_touch_at_utc"),
            "book_hash": row.get("exit_book_hash"),
            "best_bid": row.get("depth_proof_best_bid") or row.get("tp_best_bid"),
            "bid_depth_usd": row.get("exit_bid_depth_usd"),
            "order_min_size": row.get("order_min_size"),
            "entry_cost_usd": 1.0,
            "entry_price": row.get("entry_price_used"),
            "entry_shares": row.get("shares_1usd"),
            "exit_fill": {
                "fully_filled": True,
                "avg_price": row.get("exit_avg_price"),
                "requested_shares": row.get("shares_1usd"),
            },
        }
    return result


def classify_trade(entry: dict[str, Any], outcome: dict[str, Any], current_bid: float | None, max_bid: float | None, proof: dict[str, Any] | None) -> dict[str, Any]:
    execution = entry_execution(entry)
    entry_price = fnum(execution.get("price"))
    outcome_status = str(outcome.get("outcome_status") or "")
    exit_price = None
    reason = ""
    status = "open_no_bid" if current_bid is None else "open_marked"
    if outcome_status == "provisional_win":
        exit_price, reason, status = 1.0, "official_or_irreversible_win", "settled_win"
    elif outcome_status.startswith("provisional_loss"):
        exit_price, reason, status = 0.0, "official_or_irreversible_loss", "settled_loss"
    elif proof:
        proof_fill = proof.get("exit_fill") if isinstance(proof.get("exit_fill"), dict) else {}
        exit_price = fnum(proof_fill.get("avg_price"))
        reason, status = "take_profit_full_bid_depth", "closed_take_profit_depth_proven"
    elif max_bid is not None and max_bid >= TAKE_PROFIT_BID:
        reason, status = "take_profit_price_touched_without_depth_proof", "tp_touched_depth_unproven"
    conservative = None if exit_price is None else max(0.0, exit_price - (EXIT_HAIRCUT if 0 < exit_price < 1 else 0))
    pnl = None if entry_price in (None, 0) or conservative is None else conservative / entry_price - 1
    return {
        "status": status,
        "exit_reason": reason,
        "exit_price_after_haircut": conservative,
        "outcome_status": outcome_status,
        "pnl_per_1usd": pnl,
        "return_pct": None if pnl is None else pnl * 100,
    }


def build(records: list[dict[str, Any]], outcomes: dict[tuple[str, str, str, str], dict[str, Any]], state: dict[str, Any], fetch_books: bool = True, historical_proofs: dict[str, dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    deliveries = proven_deliveries(records)
    history = state.get("max_bid_seen") if isinstance(state.get("max_bid_seen"), dict) else {}
    saved_proofs = state.get("take_profit_exit_proof") if isinstance(state.get("take_profit_exit_proof"), dict) else {}
    saved_proofs.update(historical_proofs or {})
    errors = {}
    rows = []
    for key, entry in deliveries.items():
        token = str(entry.get("token_id") or "")
        existing_proof = saved_proofs.get(key) if isinstance(saved_proofs.get(key), dict) else None
        market_date = str(entry.get("market_date") or "")
        historical_market = bool(market_date and market_date < datetime.now(timezone.utc).date().isoformat())
        if fetch_books and existing_proof is None and not historical_market:
            book, error = fetch_book(token)
        elif not fetch_books:
            book, error = {}, "book_fetch_disabled"
        else:
            book, error = {}, ""
        if error:
            errors[key] = error
        bid = fnum(book.get("best_bid"))
        bid_candidates = [value for value in (fnum(history.get(key)), bid) if value is not None]
        max_bid = max(bid_candidates) if bid_candidates else None
        if max_bid is not None:
            history[key] = max_bid
        proof = existing_proof
        if proof is None:
            proof = current_depth_proof(entry, book)
            if proof:
                saved_proofs[key] = proof
        outcome_key = (
            str(entry.get("station") or "").upper(),
            str(entry.get("market_date") or ""),
            str(entry.get("side") or "").upper(),
            str(entry.get("bucket") or ""),
        )
        result = classify_trade(entry, outcomes.get(outcome_key, {}), bid, max_bid, proof)
        execution = entry_execution(entry)
        fill = execution["fill"]
        proof_fill = proof.get("exit_fill") if isinstance(proof, dict) and isinstance(proof.get("exit_fill"), dict) else {}
        min_order = fnum((proof or book).get("order_min_size")) if isinstance(proof or book, dict) else None
        shares = fnum(execution.get("shares"))
        min_order_met = shares is not None and min_order is not None and shares + 1e-9 >= min_order
        row = {
            "alert_key": key, "message_id": entry.get("telegram_message_id"), "sent_at_utc": entry.get("captured_at_utc"),
            "city": entry.get("city"), "station": entry.get("station"), "market_date": entry.get("market_date"),
            "side": entry.get("side"), "bucket": entry.get("bucket"), "strategy_mode": entry.get("strategy_mode", "unclassified"),
            "entry_ask": entry.get("entry_ask"), "signal_book_best_ask": entry.get("signal_book_best_ask"),
            "signal_book_best_bid": entry.get("signal_book_best_bid"), "signal_book_age_min": entry.get("signal_book_age_min"),
            "signal_fill_avg_price": fill.get("avg_price"), "signal_fill_cost_usd": execution.get("cost_usd"),
            "signal_fill_shares": shares, "signal_fill_fully_filled": execution.get("fully_filled"),
            "entry_price_used": execution.get("price"), "token_id": token, "entry_depth_usd": entry.get("book_depth_usd"),
            "herbie_available": entry.get("herbie_available", False), "herbie_status": entry.get("herbie_status", "missing"),
            "herbie_side_probability": entry.get("herbie_side_probability"), "herbie_edge_vs_entry": entry.get("herbie_edge_vs_entry"),
            "herbie_forecast_tmax_c": entry.get("herbie_forecast_tmax_c"), "herbie_ensemble_spread_c": entry.get("herbie_ensemble_spread_c"),
            "herbie_calibration_sample_size": entry.get("herbie_calibration_sample_size"), "ifs_available": entry.get("ifs_available", False),
            "ifs_status": entry.get("ifs_status", "missing"), "ifs_forecast_tmax_c": entry.get("ifs_forecast_tmax_c"),
            "ifs_nearest_bucket_c": entry.get("ifs_nearest_bucket_c"), "ifs_bucket_relation": entry.get("ifs_bucket_relation"),
            "aifs_available": entry.get("aifs_available", False), "aifs_status": entry.get("aifs_status", "missing"),
            "aifs_forecast_tmax_c": entry.get("aifs_forecast_tmax_c"), "aifs_nearest_bucket_c": entry.get("aifs_nearest_bucket_c"),
            "aifs_bucket_relation": entry.get("aifs_bucket_relation"), "current_bid": bid, "max_bid_seen": max_bid,
            "exit_book_captured_at_utc": (proof or book).get("captured_at_utc"), "exit_book_best_bid": (proof or book).get("best_bid"),
            "exit_book_bid_depth_usd": (proof or book).get("bid_depth_usd"), "exit_order_min_size": min_order,
            "exit_min_order_met": min_order_met, "exit_fill_avg_price": proof_fill.get("avg_price"),
            "exit_fill_fully_filled": proof_fill.get("fully_filled"), "exit_depth_proven": bool(proof),
            "exit_book_hash": (proof or book).get("book_hash"), "exit_bids_top": book.get("bids_top"),
            **result,
            "proof_quality": "telegram+entry_fill+token+exit_depth" if proof else ("telegram+entry_fill+token+bid" if execution.get("fully_filled") and bid is not None else "telegram+entry+token"),
            "event_url": entry.get("event_url", ""),
        }
        rows.append(row)
    rows.sort(key=lambda item: (str(item.get("status")), str(item.get("sent_at_utc"))))
    state.update({
        "schema_version": 2,
        "updated_at_utc": now_utc(),
        "max_bid_seen": history,
        "take_profit_exit_proof": saved_proofs,
    })
    closed = [row for row in rows if str(row["status"]).startswith(("closed", "settled"))]

    def cohort(items: list[dict[str, Any]]) -> dict[str, Any]:
        cohort_closed = [item for item in items if str(item["status"]).startswith(("closed", "settled"))]
        return {
            "trades": len(items),
            "closed": len(cohort_closed),
            "realized_pnl_per_1usd": round(sum(fnum(item.get("pnl_per_1usd")) or 0 for item in cohort_closed), 6),
        }

    summary = {
        "schema_version": 6,
        "generated_at_utc": now_utc(),
        "policy": "paper only; read-only CLOB; entry fill + minimum order + full bid-depth exit required for TP PnL",
        "proven_trades": len(rows),
        "closed": len(closed),
        "open": sum(str(row["status"]).startswith("open") for row in rows),
        "tp_touched_depth_unproven": sum(row["status"] == "tp_touched_depth_unproven" for row in rows),
        "depth_proven_tp": sum(row["status"] == "closed_take_profit_depth_proven" for row in rows),
        "realized_pnl_per_1usd": round(sum(fnum(row.get("pnl_per_1usd")) or 0 for row in closed), 6),
        "cohorts": {
            "with_herbie": cohort([row for row in rows if row.get("herbie_available")]),
            "without_herbie": cohort([row for row in rows if not row.get("herbie_available")]),
            "herbie_supports": cohort([row for row in rows if row.get("herbie_status") == "supports"]),
            "herbie_against": cohort([row for row in rows if row.get("herbie_status") == "against"]),
            "with_ifs": cohort([row for row in rows if row.get("ifs_available")]),
            "without_ifs": cohort([row for row in rows if not row.get("ifs_available")]),
            "ifs_supports": cohort([row for row in rows if row.get("ifs_status") == "supports"]),
            "ifs_against": cohort([row for row in rows if row.get("ifs_status") == "against"]),
            "with_aifs": cohort([row for row in rows if row.get("aifs_available")]),
            "without_aifs": cohort([row for row in rows if not row.get("aifs_available")]),
            "aifs_supports": cohort([row for row in rows if row.get("aifs_status") == "supports"]),
            "aifs_against": cohort([row for row in rows if row.get("aifs_status") == "against"]),
            "forecast_early": cohort([row for row in rows if row.get("strategy_mode") == "forecast_early"]),
            "pre_hit": cohort([row for row in rows if row.get("strategy_mode") == "pre_hit"]),
            "confirmed_lag": cohort([row for row in rows if row.get("strategy_mode") == "confirmed_lag"]),
            "unclassified": cohort([row for row in rows if row.get("strategy_mode") == "unclassified"]),
        },
        "book_errors": errors,
    }
    return rows, summary


def write_reports(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in FIELDS} for row in rows)
    write_json(REPORT_JSON, {"summary": summary, "rows": rows})
    lines = [
        "# Telegram Paper PnL",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- proven trades: `{summary['proven_trades']}`",
        f"- open: `{summary['open']}`",
        f"- depth-proven TP closes: `{summary['depth_proven_tp']}`",
        f"- TP touches without depth proof: `{summary['tp_touched_depth_unproven']}`",
        f"- strict realized paper PnL per $1 entries: `{summary['realized_pnl_per_1usd']}`",
        f"- cohorts: `{summary['cohorts']}`",
        "",
        "A take-profit is realized only when the entry fill, minimum order size and full bid-ladder sell are proven.",
        "",
        "| City | Mode | Side | Bucket | Entry fill | Exit fill | Depth | Status | PnL/$1 |",
        "|---|---|---|---:|---:|---:|---|---|---:|",
    ]
    for row in rows:
        pnl = row.get("pnl_per_1usd")
        lines.append(
            f"| {row['city']} | `{row['strategy_mode']}` | {row['side']} | {row['bucket']} | "
            f"{row.get('entry_price_used') or ''} | {row.get('exit_fill_avg_price') or ''} | "
            f"{'yes' if row.get('exit_depth_proven') else 'no'} | `{row['status']}` | "
            f"{'' if pnl is None else round(float(pnl), 6)} |"
        )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def capture_bid_history(rows: list[dict[str, Any]], state: dict[str, Any]) -> int:
    previous = state.get("last_bid_signature") if isinstance(state.get("last_bid_signature"), dict) else {}
    written = 0
    for row in rows:
        key = str(row.get("alert_key") or "")
        bid = fnum(row.get("current_bid"))
        if not key or bid is None:
            continue
        signature = json.dumps(
            [bid, row.get("exit_fill_avg_price"), row.get("exit_depth_proven")],
            separators=(",", ":"),
        )
        if previous.get(key) == signature:
            continue
        append_jsonl(
            BID_JOURNAL,
            {
                "schema_version": 2,
                "captured_at_utc": now_utc(),
                "alert_key": key,
                "bid": bid,
                "bid_depth_usd": row.get("exit_book_bid_depth_usd"),
                "bids_top": row.get("exit_bids_top"),
                "entry_price": row.get("entry_price_used"),
                "entry_shares": row.get("signal_fill_shares"),
                "order_min_size": row.get("exit_order_min_size"),
                "min_order_met": row.get("exit_min_order_met"),
                "exit_fill_avg_price": row.get("exit_fill_avg_price"),
                "exit_fill_fully_filled": row.get("exit_fill_fully_filled"),
                "exit_depth_proven": row.get("exit_depth_proven"),
                "exit_book_hash": row.get("exit_book_hash"),
                "station": row.get("station"),
                "market_date": row.get("market_date"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "source": "read_only_clob",
            },
        )
        previous[key] = signature
        written += 1
    state["last_bid_signature"] = previous
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-fetch", action="store_true")
    args = parser.parse_args()
    PROCESS_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with PROCESS_LOCK.open("a+", encoding="utf-8") as lock_handle:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "skipped", "reason": "closeout_already_running"}, sort_keys=True))
            return 0
        state = read_json(STATE_JSON)
        rows, summary = build(
            read_jsonl(JOURNAL),
            outcome_index(OUTCOME_CSV),
            state,
            not args.no_fetch,
            forensic_proof_index(FORENSICS_JSON),
        )
        summary["bid_snapshots_written"] = capture_bid_history(rows, state)
        write_json(STATE_JSON, state)
        write_reports(rows, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
