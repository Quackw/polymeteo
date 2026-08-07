#!/usr/bin/env python3
"""Track Wunderground-only market lag in an isolated paper ledger."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb


OUT = ROOT / "outputs"
STAKE_USD = 1.0
MAX_ENTRY_PRICE = 0.70
MAX_SPREAD = 0.10
ENTRY_WINDOW_MINUTES = 35
TP_RETURN = 0.25
WU_OVERRIDE = "wu_official_fallback"
LANE_INVALIDATED_NO = "invalidated_lower_no"
# Retained only to recognize and exclude the short-lived experimental cases.
LANE_REACHED_EXACT_YES = "reached_exact_yes"
LANE_REACHED_UPPER_YES = "reached_upper_tail_yes"
LANE_REACHED_US_RANGE_YES = "reached_us_range_yes"
FACT_LANES = (LANE_INVALIDATED_NO, LANE_REACHED_UPPER_YES, LANE_REACHED_US_RANGE_YES)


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


def read_jsonl(path: Path, max_bytes: int = 96 * 1024 * 1024) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        if path.stat().st_size > max_bytes:
            handle.seek(path.stat().st_size - max_bytes)
            handle.readline()
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def bucket_bounds(label: Any) -> tuple[float | None, float | None]:
    """Return inclusive lower/upper bounds for exact, range and tail labels."""
    text = str(label or "").strip().replace("°F", "").replace("°C", "")
    range_match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(-?\d+(?:\.\d+)?)\s*",
        text,
        flags=re.IGNORECASE,
    )
    if range_match:
        first, second = float(range_match.group(1)), float(range_match.group(2))
        return min(first, second), max(first, second)
    numbers = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if not numbers:
        return None, None
    lowered = text.lower()
    if text.startswith(("≤", "<=", "<")) or "or below" in lowered or "or lower" in lowered:
        return None, numbers[0]
    if text.startswith(("≥", ">=", ">")) or "or higher" in lowered or "or above" in lowered:
        return numbers[0], None
    return numbers[0], numbers[0]


def market_bucket_bounds(row: dict[str, Any]) -> tuple[float | None, float | None]:
    """Return native resolution bounds, including US two-degree ranges."""
    label = row.get("bucket_label")
    lower, upper = bucket_bounds(label)
    if lower is None or upper is None or lower != upper:
        return lower, upper
    if str(row.get("market_unit") or "").upper() != "F":
        return lower, upper
    slug = str(row.get("market_slug") or "").lower()
    match = re.search(r"-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)f(?:-|$)", slug)
    if not match:
        return lower, upper
    first, second = float(match.group(1)), float(match.group(2))
    return min(first, second), max(first, second)


def invalidated_by_wu(label: Any, wu_max: float) -> bool:
    _, upper = bucket_bounds(label)
    return upper is not None and upper < wu_max


def upper_tail_reached_by_wu(label: Any, wu_max: float) -> bool:
    lower, upper = bucket_bounds(label)
    return lower is not None and upper is None and wu_max >= lower


def lane_matches(row: dict[str, Any], fact: dict[str, Any], lane: str) -> bool:
    side = str(row.get("side") or "").upper()
    lower, upper = market_bucket_bounds(row)
    if lane == LANE_INVALIDATED_NO:
        return side == "NO" and upper is not None and upper < fact["wu_max_bucket"]
    if lane == LANE_REACHED_EXACT_YES:
        return (
            side == "YES"
            and lower is not None
            and upper is not None
            and lower == upper == fact["wu_max_bucket"]
        )
    if lane == LANE_REACHED_UPPER_YES:
        return side == "YES" and lower is not None and upper is None and fact["wu_max_bucket"] >= lower
    if lane == LANE_REACHED_US_RANGE_YES:
        return (
            side == "YES"
            and str(row.get("market_unit") or "").upper() == "F"
            and lower is not None and upper is not None and lower < upper
            and lower <= fact["wu_max_bucket"] <= upper
        )
    return False


def wu_fact(row: dict[str, Any], date: str) -> tuple[dict[str, Any] | None, str]:
    if str(row.get("date") or "") != date:
        return None, "different_market_date"
    if row.get("source_lag_override_status") != WU_OVERRIDE:
        return None, "not_wunderground"
    if row.get("official_source_status") != "confirmed":
        return None, "wu_not_confirmed"
    if row.get("market_timing_status") != "open_window":
        return None, "market_not_open"
    maximum = fnum(row.get("source_lag_official_bucket"))
    seen = parse_time(row.get("generated_at_utc"))
    if maximum is None or seen is None:
        return None, "wu_max_or_timestamp_missing"
    return {
        "station": str(row.get("station") or ""),
        "city": row.get("city"),
        "date": date,
        "wu_max_bucket": maximum,
        "wu_seen_at_utc": seen.isoformat(),
        "market_unit": row.get("market_unit"),
        "event_url": row.get("event_url"),
    }, "wu_fact_ready"


def first_entry(
    fact: dict[str, Any], books: list[dict[str, Any]], stake: float, lane: str = LANE_INVALIDATED_NO
) -> tuple[dict[str, Any] | None, str]:
    seen = parse_time(fact["wu_seen_at_utc"])
    deadline = seen + timedelta(minutes=ENTRY_WINDOW_MINUTES) if seen else None
    snapshots: dict[str, list[dict[str, Any]]] = {}
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or seen is None or deadline is None or captured < seen or captured > deadline:
            continue
        if str(row.get("icao") or "") != fact["station"] or str(row.get("local_date") or "") != fact["date"]:
            continue
        if not lane_matches(row, fact, lane):
            continue
        snapshots.setdefault(captured.isoformat(), []).append(row)
    for captured in sorted(snapshots):
        eligible = []
        for row in snapshots[captured]:
            if row.get("fetch_status") != "ok":
                continue
            fill = arb.buy_fill(row, stake)
            price = fnum(fill.get("avg_price"))
            bid = fnum(row.get("best_bid"))
            ask = fnum(row.get("best_ask"))
            if not fill.get("fully_filled") or price is None or bid is None or ask is None:
                continue
            if price <= 0 or price > MAX_ENTRY_PRICE or ask - bid > MAX_SPREAD:
                continue
            eligible.append((price, row, fill))
        if eligible:
            _, row, fill = min(eligible, key=lambda item: item[0])
            return {"row": row, "fill": fill}, f"first_executable_{lane}"
    return None, f"no_executable_{lane}"


def select_relevant_books(
    paths: list[Path], pult_rows: list[dict[str, Any]], state: dict[str, Any], date: str
) -> list[dict[str, Any]]:
    """Read large book journals without retaining unrelated cities or tokens."""
    facts = {}
    for row in pult_rows:
        fact, _ = wu_fact(row, date)
        if fact is not None:
            facts[fact["station"]] = fact
    token_ids = {
        str(case.get("token_id") or "")
        for case in (state.get("cases") or {}).values()
        if isinstance(case, dict) and str(case.get("date") or "") == date and case.get("token_id")
    }
    # First pass discovers only tokens whose outcome is already guaranteed by the WU fact.
    for path in paths:
        for row in read_jsonl(path) or []:
            fact = facts.get(str(row.get("icao") or ""))
            if fact is None or str(row.get("local_date") or "") != date:
                continue
            captured, seen = parse_time(row.get("captured_at_utc")), parse_time(fact.get("wu_seen_at_utc"))
            if captured is None or seen is None or captured < seen or captured > seen + timedelta(minutes=ENTRY_WINDOW_MINUTES):
                continue
            if any(lane_matches(row, fact, lane) for lane in FACT_LANES):
                token = str(row.get("token_id") or "")
                if token:
                    token_ids.add(token)
    if not token_ids:
        return []
    # Second pass keeps complete post-fact histories only for discovered tokens.
    rows = []
    for path in paths:
        for row in read_jsonl(path) or []:
            if str(row.get("token_id") or "") in token_ids and str(row.get("local_date") or "") == date:
                rows.append(row)
    return rows


def update_case(case: dict[str, Any], books: list[dict[str, Any]], stake: float) -> None:
    shares = fnum((case.get("entry_fill") or {}).get("shares"))
    opened = parse_time(case.get("opened_at_utc"))
    if shares is None or opened is None:
        return
    entry_cash = fnum(case.get("entry_total_cash_usd")) or stake
    for row in books:
        if str(row.get("token_id") or "") != str(case.get("token_id") or ""):
            continue
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < opened:
            continue
        fill = arb.sell_fill(row, shares)
        if not fill.get("fully_filled"):
            continue
        price = fnum(fill.get("avg_price")) or 0.0
        fee = arb.taker_fee(shares, price)
        pnl = float(fill["proceeds_usd"]) - fee - entry_cash
        case["latest_executable_pnl_usd"] = round(pnl, 6)
        case["max_executable_pnl_usd"] = round(max(fnum(case.get("max_executable_pnl_usd")) or pnl, pnl), 6)
        case["last_book_at_utc"] = row.get("captured_at_utc")
        if case.get("status") == "open" and pnl >= stake * TP_RETURN:
            case.update({
                "status": "closed_tp25_depth_proven",
                "tp25_exit_at_utc": row.get("captured_at_utc"),
                "tp25_exit_fill": fill,
                "tp25_exit_fee_usd": round(fee, 8),
                "realized_pnl_usd": round(pnl, 6),
            })


def build(
    pult_rows: list[dict[str, Any]], books: list[dict[str, Any]], state: dict[str, Any], date: str, stake: float
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    cases = state.get("cases") if isinstance(state.get("cases"), dict) else {}
    screening: dict[str, int] = {}
    opened = 0
    for row in pult_rows:
        fact, reason = wu_fact(row, date)
        screening[reason] = screening.get(reason, 0) + 1
        if fact is None:
            continue
        for lane in FACT_LANES:
            key = f"{fact['station']}|{date}|WU_MAX|{fact['wu_max_bucket']:g}|{lane}"
            if key in cases:
                continue
            entry, entry_reason = first_entry(fact, books, stake, lane)
            screening[entry_reason] = screening.get(entry_reason, 0) + 1
            if entry is None:
                continue
            entry_row, fill = entry["row"], entry["fill"]
            shares, price = float(fill["shares"]), float(fill["avg_price"])
            fee = arb.taker_fee(shares, price)
            cases[key] = {
                "schema_version": "wu_only_lag_shadow_v2",
                "candidate_key": key,
                "strategy_id": "b06_wu_only_lag",
                "strategy_lane": lane,
                **fact,
                "side": str(entry_row.get("side") or "").upper(),
                "guaranteed_bucket": entry_row.get("bucket_label"),
                "token_id": str(entry_row.get("token_id") or ""),
                "opened_at_utc": entry_row.get("captured_at_utc"),
                "entry_fill": fill,
                "entry_taker_fee_usd": round(fee, 8),
                "entry_total_cash_usd": round(stake + fee, 8),
                "entry_best_bid": entry_row.get("best_bid"),
                "entry_best_ask": entry_row.get("best_ask"),
                "entry_spread": entry_row.get("spread"),
                "entry_book_hash": entry_row.get("book_hash"),
                "status": "open",
                "paper_only": True,
                "telegram_sent": False,
                "order_sent": False,
                "decision_inputs": ["Wunderground daily maximum", "Polymarket order book"],
                "ignored_decision_inputs": ["Herbie", "IFS", "AIFS", "METAR", "NOAA", "other weather sources"],
                "model_disagreement_can_block": False,
            }
            opened += 1
    by_token: dict[str, list[dict[str, Any]]] = {}
    for row in books:
        by_token.setdefault(str(row.get("token_id") or ""), []).append(row)
    for case in cases.values():
        update_case(case, by_token.get(str(case.get("token_id") or ""), []), stake)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    current = sorted(
        (case for case in cases.values() if str(case.get("date") or "") == date),
        key=lambda case: str(case.get("opened_at_utc") or ""),
    )
    closed = [case for case in cases.values() if case.get("status") == "closed_tp25_depth_proven"]
    summary = {
        "generated_at_utc": now,
        "date": date,
        "daily_cases": len(current),
        "all_cases": len(cases),
        "opened_this_run": opened,
        "open": sum(case.get("status") == "open" for case in cases.values()),
        "closed_tp25_depth_proven": len(closed),
        "realized_pnl_usd": round(sum(fnum(case.get("realized_pnl_usd")) or 0 for case in closed), 6),
        "stake_usd_per_case": stake,
        "screening": screening,
        "policy": "WU-only fact lag: NO below reached maximum plus YES on reached upper-tail; paper/shadow only",
        "telegram_permission": False,
        "order_permission": False,
    }
    new_state = {"schema_version": "wu_only_lag_shadow_state_v2", "updated_at_utc": now, "cases": cases}
    return new_state, current, summary


def write(outputs: Path, date: str, state: dict[str, Any], rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    atomic_json(outputs / "wu_only_lag_shadow_state.json", state)
    atomic_json(outputs / f"wu_only_lag_shadow_{date}.json", {"summary": summary, "rows": rows})
    lines = [
        "# B06-WU Only Lag", "", f"- date: `{date}`", f"- daily/all cases: `{len(rows)}/{summary['all_cases']}`",
        f"- open/TP25 closed: `{summary['open']}/{summary['closed_tp25_depth_proven']}`",
        f"- realized PnL: `${summary['realized_pnl_usd']}` on `${summary['stake_usd_per_case']}` per case", "",
        "Decision inputs: Wunderground daily maximum and executable Polymarket book only.",
        "Lanes: NO on an impossible lower bucket; YES on an already reached upper-tail bucket.",
        "Exact intraday YES is excluded because a higher maximum can still occur.",
        "No model or secondary weather source can nominate, block or redirect this strategy.", "", "## Screening", "",
    ]
    lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(summary["screening"].items()))
    (outputs / f"wu_only_lag_shadow_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--stake-usd", type=float, default=STAKE_USD)
    args = parser.parse_args()
    market_date = datetime.fromisoformat(args.date).date()
    pult = read_csv(args.outputs / f"weather_live_preprint_pult_{args.date}.csv")
    state_before = read_json(args.outputs / "wu_only_lag_shadow_state.json")
    book_paths = [
        args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl"
        for day in (market_date - timedelta(days=1), market_date)
    ]
    books = select_relevant_books(book_paths, pult, state_before, args.date)
    state, rows, summary = build(
        pult, books, state_before, args.date, args.stake_usd
    )
    write(args.outputs, args.date, state, rows, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
