#!/usr/bin/env python3
"""Track causal source-lag paper trades with executable entry and exit depth."""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
MAX_ENTRY = 0.45
MAX_SPREAD = 0.08
MAX_ENTRY_DELAY_MINUTES = 35
TP_RETURN = 0.25
TRUSTED_OVERRIDES = {"hko_official_live_override", "source_lag_override", "wu_official_fallback"}
FIELDS = [
    "candidate_key", "strategy_family", "admission_lane", "opened_at_utc", "official_seen_at_utc",
    "station", "city", "date", "side", "bucket", "token_id", "official_bucket",
    "invalidated_market_bucket", "source_override", "entry_fill", "entry_bid", "entry_spread",
    "entry_bid_depth_usd", "status", "latest_bid", "max_bid", "latest_liquidation_pnl_usd",
    "tp_25_hit", "tp_25_exit_at_utc", "realized_pnl_usd", "event_url",
]


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", errors="replace", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(path: Path, max_bytes: int = 64 * 1024 * 1024) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        if path.stat().st_size > max_bytes:
            handle.seek(path.stat().st_size - max_bytes)
            handle.readline()
        for line in handle:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def sell_fill(bids: Any, shares: float) -> tuple[bool, float, float | None]:
    remaining = shares
    proceeds = 0.0
    for level in bids if isinstance(bids, list) else []:
        price, size = fnum(level.get("price")), fnum(level.get("size"))
        if price is None or size is None or price <= 0 or size <= 0:
            continue
        take = min(remaining, size)
        proceeds += take * price
        remaining -= take
        if remaining <= 1e-9:
            return True, round(proceeds, 8), round(proceeds / shares, 8)
    return False, round(proceeds, 8), None


def classify_signal(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    if row.get("preprint_status") != "source_lag_opportunity":
        return None, "not_source_lag_opportunity"
    if row.get("official_source_status") != "confirmed":
        return None, "official_source_not_confirmed"
    override = str(row.get("source_lag_override_status") or "")
    if override not in TRUSTED_OVERRIDES:
        return None, "no_timestamped_official_override"
    if row.get("market_timing_status") != "open_window":
        return None, "market_not_open"
    official, receiver = fnum(row.get("source_lag_official_bucket")), fnum(row.get("market_receiver_bucket"))
    if official is None or receiver is None:
        return None, "bucket_missing"
    if official <= receiver:
        return None, "market_forecast_not_lag"
    seen = row.get("generated_at_utc")
    if parse_time(seen) is None:
        return None, "official_seen_time_missing"
    return {
        "station": str(row.get("station") or ""), "city": row.get("city"), "date": str(row.get("date") or ""),
        "side": "NO", "bucket": str(int(round(receiver))), "official_bucket": int(round(official)),
        "invalidated_market_bucket": int(round(receiver)), "official_seen_at_utc": seen,
        "source_override": override, "event_url": row.get("event_url"),
    }, "eligible_invalidated_receiver_no"


def find_entry(signal: dict[str, Any], books: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    seen = parse_time(signal["official_seen_at_utc"])
    matches = []
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if not captured or not seen or captured < seen:
            continue
        if captured - seen > timedelta(minutes=MAX_ENTRY_DELAY_MINUTES):
            continue
        if str(row.get("icao")) != signal["station"] or str(row.get("local_date")) != signal["date"]:
            continue
        if str(row.get("side")) != signal["side"] or str(row.get("bucket_label")) != signal["bucket"]:
            continue
        matches.append(row)
    if not matches:
        return None, "causal_book_missing"
    row = min(matches, key=lambda value: str(value.get("captured_at_utc") or ""))
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    price, bid = fnum(fill.get("avg_price")), fnum(row.get("best_bid"))
    if row.get("fetch_status") != "ok" or not fill.get("fully_filled") or price is None:
        return None, "one_dollar_entry_not_fillable"
    if price > MAX_ENTRY:
        return None, "entry_above_45c"
    if bid is None or price - bid > MAX_SPREAD:
        return None, "spread_above_8c"
    return row, "entry_depth_proven"


def update_case(case: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    entry = float(case["entry_fill"])
    shares = 1.0 / entry
    latest = None
    for row in rows:
        if str(row.get("token_id")) != str(case.get("token_id")):
            continue
        if str(row.get("captured_at_utc") or "") < str(case.get("opened_at_utc") or ""):
            continue
        latest = row
        bid = fnum(row.get("best_bid"))
        if bid is not None:
            case["latest_bid"] = bid
            case["max_bid"] = max(fnum(case.get("max_bid")) or 0.0, bid)
        full, proceeds, average = sell_fill(row.get("bids_top"), shares)
        if full:
            case["latest_liquidation_pnl_usd"] = round(proceeds - 1.0, 6)
            if not case.get("tp_25_hit") and proceeds >= 1.0 + TP_RETURN:
                case["tp_25_hit"] = True
                case["tp_25_exit_at_utc"] = row.get("captured_at_utc")
                case["realized_pnl_usd"] = round(proceeds - 1.0, 6)
                case["exit_average_bid"] = average
                case["status"] = "closed_tp_25_depth_proven"
    if latest is not None:
        case["last_book_at_utc"] = latest.get("captured_at_utc")


def build(pult_rows: list[dict[str, Any]], books: list[dict[str, Any]], state: dict[str, Any], date: str):
    cases = state.get("cases") if isinstance(state.get("cases"), dict) else {}
    screened = Counter()
    opened = 0
    for row in pult_rows:
        if str(row.get("date")) != date:
            continue
        signal, reason = classify_signal(row)
        screened[reason] += 1
        if signal is None:
            continue
        entry, entry_reason = find_entry(signal, books)
        screened[entry_reason] += 1
        if entry is None:
            continue
        token = str(entry.get("token_id") or "")
        key = "|".join((signal["station"], signal["date"], signal["side"], signal["bucket"], token))
        if key not in cases:
            fill = entry["fill_1usd"]
            price = float(fill["avg_price"])
            bid = float(entry["best_bid"])
            cases[key] = {
                "schema_version": "source_lag_causal_v1", "candidate_key": key,
                "strategy_family": "source_lag_receiver", "admission_lane": "invalidated_receiver_no",
                **signal, "token_id": token, "opened_at_utc": entry.get("captured_at_utc"),
                "entry_fill": price, "entry_bid": bid, "entry_spread": round(price - bid, 8),
                "entry_bid_depth_usd": fnum(entry.get("bid_depth_usd")), "status": "open",
                "latest_bid": bid, "max_bid": bid, "tp_25_hit": False,
            }
            opened += 1
    by_token: dict[str, list[dict[str, Any]]] = {}
    for row in books:
        by_token.setdefault(str(row.get("token_id") or ""), []).append(row)
    for case in cases.values():
        update_case(case, by_token.get(str(case.get("token_id") or ""), []))
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    current = sorted((case for case in cases.values() if str(case.get("date")) == date), key=lambda x: str(x.get("opened_at_utc")))
    closed = [case for case in cases.values() if case.get("status") == "closed_tp_25_depth_proven"]
    summary = {
        "generated_at_utc": now, "date": date, "screened": sum(screened.values()),
        "screen_reasons": dict(screened), "opened_this_run": opened, "daily_cases": len(current),
        "all_cases": len(cases), "open": sum(case.get("status") == "open" for case in cases.values()),
        "closed_tp_25_depth_proven": len(closed),
        "realized_pnl_usd": round(sum(fnum(case.get("realized_pnl_usd")) or 0 for case in closed), 6),
        "policy": "paper-only; official bucket must invalidate market receiver; executable $1 entry; depth-proven TP",
    }
    return {"schema_version": "source_lag_causal_state_v1", "updated_at_utc": now, "cases": cases}, current, summary


def write(out: Path, date: str, state: dict[str, Any], current: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    atomic_json(out / "source_lag_causal_state.json", state)
    atomic_json(out / f"weather_source_lag_causal_{date}.json", {"summary": summary, "rows": current})
    all_cases = sorted(state["cases"].values(), key=lambda x: str(x.get("opened_at_utc")))
    for path, rows in ((out / f"weather_source_lag_causal_{date}.csv", current), (out / "weather_source_lag_causal_pnl.csv", all_cases)):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows({field: row.get(field, "") for field in FIELDS} for row in rows)
    lines = [
        "# Causal Source-Lag Journal", "", f"- date: `{date}`", f"- daily/all cases: `{len(current)}/{summary['all_cases']}`",
        f"- depth-proven TP closes: `{summary['closed_tp_25_depth_proven']}`",
        f"- realized PnL on $1 entries: `${summary['realized_pnl_usd']}`", "",
        "A case is admitted only when a timestamped official maximum is already above the market receiver, so the old receiver is physically invalidated.",
        "Official-bucket-below-market cases are forecasts, not source lag, and are rejected.", "", "## Screening", "",
    ]
    lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(summary["screen_reasons"].items()))
    (out / f"weather_source_lag_causal_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    market_date = datetime.fromisoformat(args.date).date()
    pult = read_csv(args.outputs / f"weather_live_preprint_pult_{args.date}.csv")
    books = []
    for day in (market_date - timedelta(days=1), market_date):
        books.extend(read_jsonl(args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl") or [])
    state, current, summary = build(pult, books, read_json(args.outputs / "source_lag_causal_state.json"), args.date)
    write(args.outputs, args.date, state, current, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
