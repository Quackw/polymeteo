#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from weather_csv_io import read_csv_snapshot, write_csv_atomic


ROOT = Path(__file__).resolve().parents[1]
PM_CANDIDATES = [
    Path("/opt/polymeteo_executor"),
    Path("/Users/mac/Projects/polymeteo"),
    ROOT.parent / "polymeteo",
]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

for path in PM_CANDIDATES:
    if path.exists() and str(path) not in sys.path:
        sys.path.insert(0, str(path))
        break

from scripts.quant_intel.liquidity_market_quotes import fetch_live_market_quote  # noqa: E402
from scripts.quant_intel.liquidity_universe import CITY_SLUGS  # noqa: E402


PROFIT_OPS_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
MONEY_HUNT_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
SOURCE_REVIEW_CSV = OUT / "weather_source_review_paper_candidates.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
REPORT_CSV = OUT / f"weather_execution_proof_capture_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_execution_proof_capture_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_execution_proof_capture_{RUN_DATE}.md"
LOCK_PATH = OUT / "weather_execution_proof_capture.lock"

MAX_ROWS_PER_CYCLE = 24
MAX_PRICE_DRIFT = 0.0025
MAX_CHEAP_RELATIVE_ASK_MULTIPLIER = 2.0
CHEAP_PRICE_FOR_RELATIVE_DRIFT = 0.01
MIN_NOTIONAL_USD = 1.0
MAX_EXISTING_CAPTURE_AGE_MIN = 3.0
MAX_DIRECT_SOURCE_LAG_PRICE = 0.45
MAX_LOCK_AGE_SEC = 240

FIELDS = [
    "captured_at_utc",
    "rank",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price",
    "price_cents",
    "target_strike",
    "city_slug",
    "token_id",
    "quote_status",
    "quote_error",
    "best_ask",
    "book_depth_usd",
    "event_url",
    "capture_status",
    "can_fill_1usd",
    "reason",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def acquire_lock() -> int | None:
    try:
        fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age_sec = datetime.now().timestamp() - LOCK_PATH.stat().st_mtime
        except FileNotFoundError:
            return acquire_lock()
        if age_sec > MAX_LOCK_AGE_SEC:
            try:
                LOCK_PATH.unlink()
            except FileNotFoundError:
                pass
            return acquire_lock()
        return None
    os.write(fd, f"{os.getpid()} {now_utc()}\n".encode("utf-8"))
    return fd


def release_lock(fd: int | None) -> None:
    if fd is None:
        return
    try:
        os.close(fd)
    finally:
        try:
            LOCK_PATH.unlink()
        except FileNotFoundError:
            pass


def read_csv(path: Path) -> list[dict[str, str]]:
    return read_csv_snapshot(path)


def read_all_existing_captures() -> list[dict[str, str]]:
    return read_csv(REPORT_CSV)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv_atomic(path, rows, fieldnames=FIELDS)


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def fmt_num(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.6f}".rstrip("0").rstrip(".")


def parse_target_strike(bucket: Any) -> float | None:
    text = str(bucket or "").replace("−", "-")
    numbers = [fnum(item) for item in re.findall(r"-?\d+(?:\.\d+)?", text)]
    numbers = [item for item in numbers if item is not None]
    if not numbers:
        return None
    if len(numbers) >= 2 and "-" in text:
        return min(numbers[0], numbers[1])
    return numbers[0]


def exact_bucket_number(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text or text.startswith(("≤", "<=", "≥", ">=")) or "-" in text:
        return None
    return fnum(text)


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        station = row.get("station", "").strip().upper()
        date = row.get("date", "").strip()
        if station and date:
            out[(station, date)] = row
    return out


def pult_latest_bucket(pult: dict[str, str] | None) -> float | None:
    if not pult:
        return None
    for field in ("source_lag_official_bucket", "current_bucket", "observed_market"):
        value = fnum(pult.get(field))
        if value is not None:
            return value
    return None


def pult_direct_source_lag_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for pult in read_csv(PULT_CSV):
        status = str(pult.get("preprint_status", ""))
        source_lag = str(pult.get("source_lag_override_status", ""))
        if status != "source_lag_opportunity" and source_lag in {"", "none"}:
            continue
        if pult.get("market_timing_status") != "open_window":
            continue
        if pult.get("official_source_status") != "confirmed":
            continue

        official_bucket = fmt_num(pult_latest_bucket(pult))
        if not official_bucket:
            continue

        price = ""
        price_fields = (
            ("current_bucket", "current_yes"),
            ("next_bucket", "next_yes_price"),
            ("next_bucket", "next_yes"),
            ("market_receiver_bucket", "market_receiver_yes"),
        )
        for bucket_field, price_field in price_fields:
            if fmt_num(pult.get(bucket_field)) == official_bucket:
                price = fmt_num(pult.get(price_field))
                if price:
                    break
        if not price:
            continue
        price_num = fnum(price)
        if price_num is None or price_num > MAX_DIRECT_SOURCE_LAG_PRICE:
            continue

        rows.append(
            {
                "rank": "0",
                "lane": "source_lag_wu_shift",
                "hunt_status": "WATCH_FAST",
                "city": pult.get("city", ""),
                "station": pult.get("station", ""),
                "date": pult.get("date", ""),
                "side": "BUY YES",
                "bucket": official_bucket,
                "price": price,
                "price_cents": f"{price_num * 100:.3f}".rstrip("0").rstrip(".") + "c",
                "event_url": pult.get("event_url", ""),
            }
        )
    return rows


def exact_yes_finality_blocked(row: dict[str, Any], pult: dict[str, str] | None) -> bool:
    if "BUY YES" not in str(row.get("side", "")).upper():
        return False
    target = exact_bucket_number(row.get("bucket"))
    if target is None:
        return False
    latest = pult_latest_bucket(pult)
    if latest is not None and latest > target:
        return True
    timing = (pult or {}).get("market_timing_status", "")
    core = (pult or {}).get("weather_core_direction", "")
    remaining = fnum((pult or {}).get("remaining_gain_market"))
    forecast_gap = fnum((pult or {}).get("forecast_above_current"))
    receiver = fnum((pult or {}).get("market_receiver_bucket"))
    if receiver is not None and receiver > target:
        return True
    return bool(
        latest is not None
        and latest >= target
        and timing == "open_window"
        and (core == "heating_active" or (remaining is not None and remaining > 0.3) or (forecast_gap is not None and forecast_gap > 0.3))
    )


def side_is_no(side: Any) -> bool:
    text = str(side or "").upper()
    return "NO" in text and "YES" not in text


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def capture_is_fresh(row: dict[str, Any]) -> bool:
    captured_at = parse_dt(row.get("captured_at_utc"))
    if captured_at is None:
        return False
    age_min = (datetime.now(timezone.utc) - captured_at).total_seconds() / 60.0
    return age_min <= MAX_EXISTING_CAPTURE_AGE_MIN


def capture_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def capture_status(
    *,
    token_id: str,
    best_ask: float | None,
    depth: float | None,
    entry_price: float | None,
    quote_status: str,
    quote_error: str,
) -> tuple[str, str, str]:
    if quote_status != "ok":
        return "fetch_error", "no", quote_error or "quote_not_ok"
    if not token_id:
        return "missing_token", "no", "нет token id"
    if best_ask is None:
        return "missing_best_ask", "no", "нет best ask"
    if depth is None:
        return "missing_depth", "no", "нет глубины стакана"
    if depth < MIN_NOTIONAL_USD:
        return "insufficient_depth", "no", f"глубина меньше ${MIN_NOTIONAL_USD:g}"
    if entry_price is not None:
        absolute_drift = best_ask > entry_price + MAX_PRICE_DRIFT
        cheap_relative_drift = (
            entry_price <= CHEAP_PRICE_FOR_RELATIVE_DRIFT
            and best_ask > entry_price * MAX_CHEAP_RELATIVE_ASK_MULTIPLIER
        )
        if absolute_drift or cheap_relative_drift:
            return "ask_moved", "no", "цена уже уехала от цены сигнала"
    return "execution_proof_present", "yes", "есть token, best ask и глубина минимум $1"


async def capture_one(row: dict[str, str]) -> dict[str, Any]:
    captured_at = now_utc()
    station = str(row.get("station", "")).strip().upper()
    city_slug = CITY_SLUGS.get(station, "")
    target_strike = parse_target_strike(row.get("bucket", ""))
    entry_price = fnum(row.get("price"))

    base = {
        "captured_at_utc": captured_at,
        "rank": row.get("rank", ""),
        "city": row.get("city", ""),
        "station": station,
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price": row.get("price", ""),
        "price_cents": row.get("price_cents", ""),
        "target_strike": fmt_num(target_strike),
        "city_slug": city_slug,
        "token_id": "",
        "quote_status": "",
        "quote_error": "",
        "best_ask": "",
        "book_depth_usd": "",
        "event_url": row.get("event_url", ""),
        "capture_status": "",
        "can_fill_1usd": "no",
        "reason": "",
    }
    if not station:
        return {**base, "capture_status": "missing_station", "reason": "нет station"}
    if not city_slug:
        return {**base, "capture_status": "missing_city_slug", "reason": "город не найден в WU/Polymarket реестре"}
    if target_strike is None:
        return {**base, "capture_status": "bad_bucket", "reason": "не смог прочитать bucket"}
    if not row.get("date"):
        return {**base, "capture_status": "missing_date", "reason": "нет даты рынка"}

    try:
        quote = await fetch_live_market_quote(
            icao=station,
            city_slug=city_slug,
            target_local_date=row.get("date"),
            target_strike=target_strike,
            market_kind="tmax",
        )
    except Exception as exc:
        return {
            **base,
            "quote_status": "exception",
            "quote_error": type(exc).__name__,
            "capture_status": "fetch_error",
            "reason": str(exc)[:220],
        }

    is_no = side_is_no(row.get("side", ""))
    token_id = quote.no_token_id if is_no else quote.yes_token_id
    best_ask = quote.best_no_ask if is_no else quote.best_yes_ask
    depth = quote.no_pool_size if is_no else quote.pool_size
    if best_ask is None:
        best_ask = quote.no_price if is_no else quote.yes_price

    status, can_fill, reason = capture_status(
        token_id=token_id or "",
        best_ask=best_ask,
        depth=depth,
        entry_price=entry_price,
        quote_status=quote.status,
        quote_error=quote.error or "",
    )

    return {
        **base,
        "token_id": token_id or "",
        "quote_status": quote.status,
        "quote_error": quote.error or "",
        "best_ask": fmt_num(best_ask),
        "book_depth_usd": fmt_num(depth),
        "event_url": quote.event_url or row.get("event_url", ""),
        "capture_status": status,
        "can_fill_1usd": can_fill,
        "reason": reason,
    }


def target_rows(existing: dict[tuple[str, str, str, str], dict[str, str]]) -> list[dict[str, str]]:
    rows = []
    pending: set[tuple[str, str, str, str]] = set()
    pults = pult_index()
    for row in pult_direct_source_lag_rows():
        pult = pults.get((row.get("station", "").strip().upper(), row.get("date", "").strip()))
        if exact_yes_finality_blocked(row, pult):
            continue
        key = capture_key(row)
        if (key in existing and capture_is_fresh(existing[key])) or key in pending:
            continue
        pending.add(key)
        rows.append(row)
    for row in read_csv(MONEY_HUNT_CSV):
        if row.get("hunt_status") not in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
            continue
        pult = pults.get((row.get("station", "").strip().upper(), row.get("date", "").strip()))
        if exact_yes_finality_blocked(row, pult):
            continue
        key = capture_key(row)
        if (key in existing and capture_is_fresh(existing[key])) or key in pending:
            continue
        pending.add(key)
        rows.append(row)
    for row in read_csv(SOURCE_REVIEW_CSV):
        if row.get("outcome_status") != "open_source_review":
            continue
        if row.get("paper_decision") not in {"paper_trade_candidate_after_review", "review_then_possible_paper"}:
            continue

        yes_row = {
            "rank": row.get("rank", ""),
            "city": row.get("city", ""),
            "station": row.get("station", ""),
            "date": row.get("date", ""),
            "side": "BUY YES",
            "bucket": row.get("next_bucket", ""),
            "price": row.get("next_yes_price", ""),
            "price_cents": row.get("next_yes_cents", ""),
            "event_url": row.get("event_url", ""),
        }
        yes_key = capture_key(yes_row)
        if not (yes_key in existing and capture_is_fresh(existing[yes_key])) and yes_key not in pending:
            pending.add(yes_key)
            rows.append(yes_row)

        current_no = fnum(row.get("current_no_price"))
        pair_cost = fnum(row.get("paired_cost"))
        if current_no is not None and current_no <= 0.20 and pair_cost is not None and pair_cost <= 0.35:
            no_row = {
                "rank": row.get("rank", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": "BUY NO",
                "bucket": row.get("current_bucket", ""),
                "price": row.get("current_no_price", ""),
                "price_cents": row.get("current_no_cents", ""),
                "event_url": row.get("event_url", ""),
            }
            no_key = capture_key(no_row)
            if not (no_key in existing and capture_is_fresh(existing[no_key])) and no_key not in pending:
                pending.add(no_key)
                rows.append(no_row)
    for row in read_csv(PROFIT_OPS_CSV):
        if row.get("execution_proof") not in {"missing_fill_depth", "stale_orderbook_proof"}:
            continue
        if row.get("verdict") not in {"PAPER_MATH_ONLY", "PAPER_REVIEW"}:
            continue
        pult = pults.get((row.get("station", "").strip().upper(), row.get("date", "").strip()))
        if exact_yes_finality_blocked(row, pult):
            continue
        key = capture_key(row)
        if (key in existing and capture_is_fresh(existing[key])) or key in pending:
            continue
        pending.add(key)
        rows.append(row)
    return sorted(rows, key=capture_priority)[:MAX_ROWS_PER_CYCLE]


def capture_priority(row: dict[str, str]) -> tuple[int, float, int]:
    lane = row.get("lane", "")
    execution = row.get("execution_proof", "")
    price = fnum(row.get("price"))
    if lane in {"source_lag_wu_shift", "upper_bucket_fade_no"}:
        lane_priority = 0
    elif row.get("hunt_status") in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
        lane_priority = 1
    elif row.get("paper_decision") in {"paper_trade_candidate_after_review", "review_then_possible_paper"}:
        lane_priority = 2
    else:
        lane_priority = 3
    if execution == "stale_orderbook_proof":
        lane_priority = min(lane_priority, 1)
    safe_price = price if price is not None else 9.0
    try:
        rank = int(str(row.get("rank") or "999"))
    except ValueError:
        rank = 999
    return (lane_priority, safe_price, rank)


async def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    existing_rows = read_all_existing_captures()
    merged: dict[tuple[str, str, str, str], dict[str, Any]] = {
        capture_key(row): dict(row) for row in existing_rows if capture_key(row) != ("", "", "", "")
    }
    rows = target_rows(merged)
    captured = list(merged.values())
    for row in rows:
        proof = await capture_one(row)
        merged[capture_key(proof)] = proof
    captured = sorted(
        merged.values(),
        key=lambda row: (
            str(row.get("captured_at_utc", "")),
            int(str(row.get("rank") or "999") if str(row.get("rank") or "").isdigit() else 999),
        ),
    )
    by_status: dict[str, int] = {}
    for row in captured:
        key = str(row.get("capture_status", ""))
        by_status[key] = by_status.get(key, 0) + 1
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "source": str(PROFIT_OPS_CSV),
        "target_rows": len(rows),
        "existing_rows_preserved": len(existing_rows),
        "captured_rows": len(captured),
        "execution_proof_present": by_status.get("execution_proof_present", 0),
        "can_fill_1usd": sum(1 for row in captured if row.get("can_fill_1usd") == "yes"),
        "by_capture_status": by_status,
        "policy": "read-only order book capture; no orders are sent",
    }
    return captured, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Execution Proof Capture - {RUN_DATE}",
        "",
        "Автоматический снимок стакана для сигналов. Это не торговля: ордера не отправляются.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- проверено сигналов: `{summary['captured_rows']}`",
        f"- доказано стаканом: `{summary['execution_proof_present']}`",
        f"- можно было набрать $1: `{summary['can_fill_1usd']}`",
        f"- статусы: `{summary['by_capture_status']}`",
        "",
        "## Снимки",
        "",
        "| Город | Side | Bucket | Цена сигнала | Best ask | Глубина | Статус |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in rows[:30]:
        lines.append(
            "| {city} | {side} | {bucket} | {price} | {ask} | {depth} | `{status}` |".format(
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                price=row.get("price_cents", ""),
                ask=row.get("best_ask", ""),
                depth=row.get("book_depth_usd", ""),
                status=row.get("capture_status", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- `execution_proof_present` означает: был token, best ask и глубина минимум $1.",
            "- `ask_moved` означает: рынок уже убежал от цены сигнала.",
            "- всё остальное остаётся уроком или paper math, не деньгами.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    lock_fd = acquire_lock()
    if lock_fd is None:
        print(json.dumps({"status": "skipped", "reason": "execution_proof_capture already running"}, ensure_ascii=False))
        return
    try:
        rows, summary = asyncio.run(build_rows())
        write_csv(REPORT_CSV, rows)
        REPORT_JSON.write_text(
            json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        write_md(rows, summary)
        print(REPORT_MD)
        print(REPORT_CSV)
        print(REPORT_JSON)
    finally:
        release_lock(lock_fd)


if __name__ == "__main__":
    main()
