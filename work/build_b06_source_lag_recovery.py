#!/usr/bin/env python3
"""Build the B06 causal source-lag recovery shadow ledger."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb


OUT = ROOT / "outputs"
DEFAULT_STAKE_USD = 10.0
MAX_ENTRY_PRICE = 0.70
MAX_ENTRY_DELAY_MINUTES = 35
TP_RETURN = 0.25


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def candidates_from_arbiter(
    payload: dict[str, Any], overrides: dict[str, str], include_unreviewed: bool = False
) -> list[dict[str, Any]]:
    result = []
    for row in payload.get("rows", []):
        if not isinstance(row, dict) or row.get("mode") != "SOURCE_SETTLEMENT_OVERRIDE":
            continue
        signal_key = str(row.get("signal_key") or "")
        if not include_unreviewed and signal_key not in overrides:
            continue
        evidence = overrides.get(signal_key) or row.get("evidence_available_at_utc")
        eligible = row.get("first_strategy_eligible_at_utc") or row.get("opened_at_utc")
        if not parse_time(evidence) or not parse_time(eligible) or not row.get("token_id"):
            continue
        result.append({
            "signal_key": signal_key,
            "station": row.get("station"),
            "city": row.get("city"),
            "date": row.get("date"),
            "side": row.get("side"),
            "bucket": row.get("target_bucket_c"),
            "token_id": str(row.get("token_id")),
            "event_url": row.get("event_url"),
            "evidence_available_at_utc": evidence,
            "first_strategy_eligible_at_utc": eligible,
            "evidence_override_applied": signal_key in overrides,
            "source": row.get("source"),
        })
    return result


def candidates_from_b11(payload: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for row in payload.get("rows", []):
        if not isinstance(row, dict) or row.get("status") != "shadow_candidate_ready":
            continue
        if row.get("decision_permission") != "may_nominate_B06_shadow_only":
            continue
        if not parse_time(row.get("evidence_available_at_utc")) or not row.get("token_id"):
            continue
        result.append({
            "signal_key": row.get("signal_key"),
            "station": row.get("station"), "city": row.get("city"), "date": row.get("date"),
            "side": "YES", "bucket": row.get("bucket"), "token_id": str(row.get("token_id")),
            "event_url": row.get("event_url"),
            "evidence_available_at_utc": row.get("evidence_available_at_utc"),
            "first_strategy_eligible_at_utc": row.get("first_strategy_eligible_at_utc"),
            "evidence_override_applied": False,
            "source": row.get("source"),
        })
    return result


def causal_boundary(candidate: dict[str, Any]) -> datetime:
    evidence = parse_time(candidate.get("evidence_available_at_utc"))
    eligible = parse_time(candidate.get("first_strategy_eligible_at_utc"))
    if evidence is None or eligible is None:
        raise ValueError("B06 candidate requires evidence and eligibility timestamps")
    return max(evidence, eligible)


def relevant_books(path: Path, token_ids: set[str]) -> dict[str, list[dict[str, Any]]]:
    result = {token: [] for token in token_ids}
    if not token_ids:
        return result
    for row in read_jsonl(path) or []:
        token = str(row.get("token_id") or "")
        if token in result:
            result[token].append(row)
    for rows in result.values():
        rows.sort(key=lambda row: str(row.get("captured_at_utc") or ""))
    return result


def relevant_books_incremental(
    path: Path, token_ids: set[str], cache_path: Path
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Reuse previously matched rows and scan only bytes appended since the last run."""
    result = {token: [] for token in token_ids}
    if not token_ids or not path.exists():
        return result, {"scan_mode": "empty", "bytes_scanned": 0}
    cache = read_json(cache_path)
    cached_tokens = set(str(value) for value in cache.get("token_ids", []) if value)
    cached_rows = cache.get("rows") if isinstance(cache.get("rows"), dict) else {}
    same_file = cache.get("path") == str(path) and int(cache.get("inode") or -1) == path.stat().st_ino
    offset = int(cache.get("offset") or 0)
    can_resume = same_file and path.stat().st_size >= offset and token_ids.issubset(cached_tokens)
    if can_resume:
        for token in token_ids:
            result[token] = [row for row in cached_rows.get(token, []) if isinstance(row, dict)]
        start = offset
        mode = "incremental"
    else:
        start = 0
        mode = "full"
    with path.open("rb") as handle:
        handle.seek(start)
        scan_start = handle.tell()
        while True:
            line_start = handle.tell()
            raw = handle.readline()
            if not raw:
                break
            # The books journal can be appended concurrently. Keep an
            # unfinished final record for the next cycle instead of losing it.
            if not raw.endswith(b"\n"):
                handle.seek(line_start)
                break
            try:
                row = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            token = str(row.get("token_id") or "")
            if token in result:
                result[token].append(row)
        end = handle.tell()
    for rows in result.values():
        rows.sort(key=lambda row: str(row.get("captured_at_utc") or ""))
    atomic_json(
        cache_path,
        {
            "schema_version": "b06_relevant_books_cache_v1",
            "path": str(path),
            "inode": path.stat().st_ino,
            "offset": end,
            "token_ids": sorted(token_ids),
            "rows": result,
        },
    )
    return result, {"scan_mode": mode, "bytes_scanned": max(0, end - scan_start)}


def first_causal_entry(
    candidate: dict[str, Any], rows: list[dict[str, Any]], stake_usd: float = DEFAULT_STAKE_USD
) -> tuple[dict[str, Any] | None, str]:
    boundary = causal_boundary(candidate)
    deadline = boundary + timedelta(minutes=MAX_ENTRY_DELAY_MINUTES)
    saw_book = False
    for row in rows:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < boundary or captured > deadline:
            continue
        saw_book = True
        if row.get("fetch_status") != "ok":
            continue
        fill = arb.buy_fill(row, stake_usd)
        if not fill.get("fully_filled"):
            continue
        price = float(fill.get("avg_price") or 0)
        if price <= 0 or price > MAX_ENTRY_PRICE:
            return None, "first_complete_fill_above_price_cap"
        return {"row": row, "fill": fill}, "first_complete_fill_after_causal_boundary"
    return None, "no_complete_fill_after_boundary" if saw_book else "no_book_after_boundary"


def evaluate(candidate: dict[str, Any], rows: list[dict[str, Any]], stake_usd: float = DEFAULT_STAKE_USD) -> dict[str, Any]:
    boundary = causal_boundary(candidate)
    entry, entry_reason = first_causal_entry(candidate, rows, stake_usd)
    case = {
        "schema_version": "b06_source_lag_recovery_v1",
        **candidate,
        "causal_boundary_at_utc": boundary.isoformat(),
        "entry_reason": entry_reason,
        "status": "no_causal_entry",
        "paper_only": True,
        "telegram_sent": False,
        "order_sent": False,
    }
    if entry is None:
        return case

    entry_row, fill = entry["row"], entry["fill"]
    shares = float(fill["shares"])
    entry_price = float(fill["avg_price"])
    entry_fee = arb.taker_fee(shares, entry_price)
    entry_cash = stake_usd + entry_fee
    case.update({
        "opened_at_utc": entry_row.get("captured_at_utc"),
        "entry_fill": fill,
        "entry_taker_fee_usd": round(entry_fee, 8),
        "entry_total_cash_usd": round(entry_cash, 8),
        "entry_best_ask": entry_row.get("best_ask"),
        "entry_best_bid": entry_row.get("best_bid"),
        "entry_spread": entry_row.get("spread"),
        "entry_book_hash": entry_row.get("book_hash"),
        "status": "open_depth_proven",
    })

    best_pnl = None
    best_exit = None
    for row in rows:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < parse_time(case["opened_at_utc"]):
            continue
        exit_fill = arb.sell_fill(row, shares)
        if not exit_fill.get("fully_filled"):
            continue
        exit_price = float(exit_fill.get("avg_price") or 0)
        exit_fee = arb.taker_fee(shares, exit_price)
        pnl = float(exit_fill["proceeds_usd"]) - exit_fee - entry_cash
        if best_pnl is None or pnl > best_pnl:
            best_pnl, best_exit = pnl, (row, exit_fill, exit_fee)
        if case["status"] == "open_depth_proven" and pnl >= stake_usd * TP_RETURN:
            case.update({
                "status": "closed_tp25_depth_proven",
                "tp25_exit_at_utc": row.get("captured_at_utc"),
                "tp25_exit_fill": exit_fill,
                "tp25_exit_fee_usd": round(exit_fee, 8),
                "realized_pnl_usd": round(pnl, 6),
            })
    if best_exit is not None:
        row, fill_out, fee = best_exit
        case.update({
            "best_exit_at_utc": row.get("captured_at_utc"),
            "best_exit_fill": fill_out,
            "best_exit_fee_usd": round(fee, 8),
            "best_executable_pnl_usd": round(float(best_pnl), 6),
        })
    return case


def build(candidates: list[dict[str, Any]], books: dict[str, list[dict[str, Any]]], stake_usd: float) -> dict[str, Any]:
    rows = [evaluate(candidate, books.get(str(candidate["token_id"]), []), stake_usd) for candidate in candidates]
    closed = [row for row in rows if row.get("status") == "closed_tp25_depth_proven"]
    return {
        "summary": {
            "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "candidate_count": len(rows),
            "causal_entries": sum(row.get("status") != "no_causal_entry" for row in rows),
            "tp25_depth_proven": len(closed),
            "realized_pnl_usd": round(sum(float(row.get("realized_pnl_usd") or 0) for row in closed), 6),
            "stake_usd_per_case": stake_usd,
            "admission": "reviewed timestamped source corrections only",
            "policy": "entry begins at max(evidence_available, strategy_eligible); first complete fill only; fees and depth-proven exits",
        },
        "rows": rows,
    }


def review_queue(payload: dict[str, Any], reviewed_keys: set[str]) -> dict[str, Any]:
    rows = []
    for row in payload.get("rows", []):
        if not isinstance(row, dict) or row.get("mode") != "SOURCE_SETTLEMENT_OVERRIDE":
            continue
        key = str(row.get("signal_key") or "")
        if key in reviewed_keys:
            continue
        rows.append({
            "signal_key": key,
            "station": row.get("station"), "city": row.get("city"), "date": row.get("date"),
            "side": row.get("side"), "bucket": row.get("target_bucket_c"),
            "source": row.get("source"), "candidate_evidence_at_utc": row.get("evidence_available_at_utc"),
            "first_strategy_eligible_at_utc": row.get("first_strategy_eligible_at_utc") or row.get("opened_at_utc"),
            "review_status": "NEEDS_TIMESTAMPED_OFFICIAL_CORRECTION_REVIEW",
            "b06_pnl_permission": False, "telegram_permission": False, "order_permission": False,
        })
    return {
        "summary": {
            "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "unreviewed_count": len(rows),
            "policy": "diagnostic queue only; no B06 entry or PnL before reviewed official correction timestamp",
        },
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--overrides", type=Path, default=ROOT / "config" / "b06_evidence_overrides.json")
    parser.add_argument("--stake-usd", type=float, default=DEFAULT_STAKE_USD)
    parser.add_argument("--include-unreviewed", action="store_true", help="Diagnostic only; never use as B06 PnL")
    parser.add_argument("--queue-only", action="store_true", help="Refresh review queue without scanning book history")
    args = parser.parse_args()

    arbiter = read_json(args.outputs / f"weather_strategy_arbiter_{args.date}.json")
    overrides = read_json(args.overrides).get("evidence_available_at_utc", {})
    candidates = candidates_from_arbiter(
        arbiter,
        overrides if isinstance(overrides, dict) else {},
        include_unreviewed=args.include_unreviewed,
    )
    b11 = read_json(args.outputs / f"b11_provisional_official_floor_{args.date}.json")
    candidates.extend(candidates_from_b11(b11))
    atomic_json(
        args.outputs / f"b06_source_lag_review_queue_{args.date}.json",
        review_queue(arbiter, set(overrides) if isinstance(overrides, dict) else set()),
    )
    if args.queue_only:
        return 0
    book_path = args.outputs / "temperature_ladder_books" / f"books_{args.date}.jsonl"
    books, scan_stats = relevant_books_incremental(
        book_path,
        {str(candidate["token_id"]) for candidate in candidates},
        args.outputs / f"b06_relevant_books_cache_{args.date}.json",
    )
    payload = build(candidates, books, args.stake_usd)
    payload["summary"].update(scan_stats)
    atomic_json(args.outputs / f"b06_source_lag_recovery_{args.date}.json", payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
