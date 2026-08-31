#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

WATCH_CSV = OUT / f"weather_watch_lesson_scorecard_{RUN_DATE}.csv"
PROFIT_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
SNAPSHOT_CSV = OUT / f"weather_execution_snapshot_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_execution_timing_proof_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_execution_timing_proof_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_execution_timing_proof_board_{RUN_DATE}.md"

FIELDS = [
    "priority",
    "timing_status",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "lane",
    "watch_lesson_status",
    "signal_price_cents",
    "captured_at_utc",
    "best_ask_cents",
    "book_depth_usd",
    "can_fill_1usd",
    "quote_age_min",
    "fact_age_min",
    "weather_core",
    "weather_alignment",
    "outcome_status",
    "latest_bucket",
    "why",
    "next_action",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing"):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.3f}".rstrip("0").rstrip(".") + "c"


def normalized_price(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price:.8f}".rstrip("0").rstrip(".")


def trade_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def price_key(row: dict[str, Any]) -> tuple[str, str, str, str, str]:
    price = row.get("entry_price") or row.get("price")
    return (*trade_key(row), normalized_price(price))


def read_latest_index(pattern: str, key_fn) -> dict[Any, dict[str, str]]:
    out: dict[Any, dict[str, str]] = {}
    seen_at: dict[Any, str] = {}
    for path in sorted(OUT.glob(pattern), key=lambda item: item.stat().st_mtime):
        for row in read_csv(path):
            key = key_fn(row)
            if key in {("", ""), ("", "", "", ""), ("", "", "", "", "")}:
                continue
            stamp = str(
                row.get("generated_at_utc")
                or row.get("captured_at_utc")
                or row.get("updated_at_utc")
                or row.get("first_seen_utc")
                or ""
            )
            if stamp and seen_at.get(key, "") and stamp < seen_at[key]:
                continue
            out[key] = row
            if stamp:
                seen_at[key] = stamp
    return out


def capture_indexes() -> tuple[dict[tuple[str, str, str, str, str], dict[str, str]], dict[tuple[str, str, str, str], dict[str, str]]]:
    by_price: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    by_trade: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for path in sorted(OUT.glob("weather_execution_proof_capture_*.csv"), key=lambda item: item.stat().st_mtime):
        for row in read_csv(path):
            pkey = price_key(row)
            tkey = trade_key(row)
            if pkey != ("", "", "", "", ""):
                by_price[pkey] = row
            if tkey != ("", "", "", ""):
                by_trade[tkey] = row
    for path in sorted(OUT.glob("weather_execution_snapshot_*.csv"), key=lambda item: item.stat().st_mtime):
        for raw in read_csv(path):
            row = dict(raw)
            if not row.get("captured_at_utc"):
                row["captured_at_utc"] = row.get("generated_at_utc", "")
            pkey = price_key(row)
            tkey = trade_key(row)
            if pkey != ("", "", "", "", ""):
                by_price[pkey] = row
            if tkey != ("", "", "", ""):
                by_trade[tkey] = row
    return by_price, by_trade


def match_capture(row: dict[str, str], by_price: dict, by_trade: dict) -> dict[str, str]:
    return by_price.get(price_key(row)) or by_trade.get(trade_key(row), {})


def parse_quote_age(text: str) -> float | None:
    match = re.search(r"quote age\s+(-?\d+(?:\.\d+)?)m", text or "")
    return fnum(match.group(1)) if match else None


def source_indexes() -> tuple[dict[tuple[str, str, str, str], dict[str, str]], dict[tuple[str, str, str, str], dict[str, str]], dict[tuple[str, str], dict[str, str]]]:
    profit = read_latest_index("weather_profit_ops_board_*.csv", trade_key)
    money = read_latest_index("weather_money_hunt_board_*.csv", trade_key)
    pult = read_latest_index("weather_live_preprint_pult_*.csv", lambda row: (row.get("station", "").strip().upper(), row.get("date", "").strip()))
    return profit, money, pult


def latest_snapshot_rows() -> list[dict[str, str]]:
    latest_by_signal: dict[str, dict[str, str]] = {}
    latest_stamp: dict[str, str] = {}
    for row in read_csv(SNAPSHOT_CSV):
        key = row.get("signal_key", "")
        if not key:
            continue
        stamp = str(row.get("generated_at_utc") or row.get("captured_at_utc") or "")
        if key in latest_stamp and stamp and stamp < latest_stamp[key]:
            continue
        latest_by_signal[key] = row
        if stamp:
            latest_stamp[key] = stamp
    return list(latest_by_signal.values())


def classify_snapshot(row: dict[str, str], money: dict[str, str], pult: dict[str, str]) -> tuple[int, str, str, str]:
    capture_status = row.get("capture_status", "")
    can_fill = row.get("can_fill_1usd", "")
    stage = row.get("snapshot_stage", "")
    age = row.get("snapshot_age_sec", "")
    if capture_status == "execution_proof_present" and can_fill == "yes":
        return (
            1,
            "PROVABLE_SNAPSHOT_OPEN",
            f"первичный execution_snapshot есть: stage={stage}, age={age}s, $1 depth ok",
            "держать до исхода; после закрытия сравнить win/loss и reprice-time",
        )
    if capture_status == "ask_moved":
        return (
            2,
            "PRICE_MOVED_BEFORE_PROOF",
            "snapshot снят, но best ask уже ушёл от цены сигнала",
            "оставить как missed edge, не считать сделкой",
        )
    if capture_status in {"fetch_error", "missing_token", "missing_best_ask", "missing_depth"}:
        return (
            3,
            "SNAPSHOT_NO_ORDERBOOK_PROOF",
            f"snapshot был, но стакан не доказан: {capture_status or 'unknown'}",
            "переснять на следующей стадии или отбраковать",
        )
    return (
        3,
        "SNAPSHOT_REVIEW",
        f"snapshot требует разбора: {capture_status or 'unknown'}",
        "сравнить stage/price/book с движением рынка",
    )


def classify(row: dict[str, str], capture: dict[str, str], profit: dict[str, str], money: dict[str, str], pult: dict[str, str]) -> tuple[int, str, str, str]:
    lesson = row.get("lesson", "")
    reason = profit.get("reason", "") or money.get("reason", "")
    text = " ".join([lesson, reason, profit.get("market", ""), profit.get("source", "")]).lower()
    capture_status = capture.get("capture_status", "")
    can_fill = capture.get("can_fill_1usd", "")
    quote_age = fnum(money.get("quote_age_min")) or parse_quote_age(profit.get("source", ""))
    fact_age = fnum(money.get("fact_age_min")) or fnum(pult.get("observed_age_minutes_corrected"))
    outcome = row.get("outcome_status", "")

    if "stale signal/orderbook" in text or "локальный день уже завершён" in text:
        return (
            4,
            "LATE_AFTER_FACT",
            "идея могла быть верной по исходу, но доказательство пришло после факта/старым стаканом",
            "не считать сделкой; искать более ранний снимок до печати/рыночного lock",
        )
    if capture_status in {"ask_moved", "stale_orderbook_proof"} or "цена уже уехала" in text:
        return (
            2,
            "PRICE_MOVED_BEFORE_PROOF",
            "сигнал был, но стакан зафиксирован уже после движения цены",
            "снимать стакан в том же 15-30 сек цикле, где появился сигнал",
        )
    if not capture:
        return (
            3,
            "NO_ORDERBOOK_PROOF",
            "нет снимка стакана под этот сигнал",
            "добавить немедленный capture при появлении сигнала",
        )
    if can_fill != "yes":
        return (
            3,
            "NO_FILL_PROOF",
            f"стакан есть, но $1 fill не доказан: {capture_status or 'unknown'}",
            "не считать входом; переснимать стакан или отбраковать",
        )
    if "рынок не live" in text:
        return (
            3,
            "WATCH_ONLY_NOT_LIVE",
            "стакан есть, но сам сигнал был не live/небоевой",
            "оставить как обучение, деньги не трогать",
        )
    if "нет сильного pre-print" in text:
        return (
            3,
            "ORDERBOOK_OK_WEATHER_WEAK",
            "стакан был, но погодное ядро не доказало ранний edge",
            "усилить pre-print/weather timing, не считать деньгами",
        )
    if quote_age is not None and quote_age <= 1 and fact_age is not None and fact_age <= 10 and can_fill == "yes":
        status = "PROVABLE_ORDERBOOK_AT_SIGNAL"
        if outcome == "provisional_win":
            status = "PROVABLE_WIN_CANDIDATE"
        return (
            1,
            status,
            "цена, стакан и погода были свежими в момент сигнала",
            "проверить market-reprice time; если цена улетела позже, это кандидат в настоящий edge",
        )
    return (
        3,
        "NEEDS_TIMING_REVIEW",
        "часть доказательств есть, но не хватает свежести/порядка событий",
        "сравнить signal_time, capture_time, weather_print_time и reprice_time",
    )


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_capture_price, by_capture_trade = capture_indexes()
    profit_by_key, money_by_key, pult_by_key = source_indexes()
    rows: list[dict[str, Any]] = []
    seen_trades: set[tuple[str, str, str, str]] = set()

    for row in read_csv(WATCH_CSV):
        seen_trades.add(trade_key(row))
        capture = match_capture(row, by_capture_price, by_capture_trade)
        profit = profit_by_key.get(trade_key(row), {})
        money = money_by_key.get(trade_key(row), {})
        pult = pult_by_key.get((row.get("station", "").strip().upper(), row.get("date", "").strip()), {})
        priority, status, why, action = classify(row, capture, profit, money, pult)
        quote_age = fnum(money.get("quote_age_min")) or parse_quote_age(profit.get("source", ""))
        fact_age = fnum(money.get("fact_age_min")) or fnum(pult.get("observed_age_minutes_corrected"))
        rows.append(
            {
                "priority": priority,
                "timing_status": status,
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": row.get("side", ""),
                "bucket": row.get("bucket", ""),
                "lane": row.get("lane", ""),
                "watch_lesson_status": row.get("watch_lesson_status", ""),
                "signal_price_cents": row.get("entry_price_cents", ""),
                "captured_at_utc": capture.get("captured_at_utc", ""),
                "best_ask_cents": cents(capture.get("best_ask")),
                "book_depth_usd": capture.get("book_depth_usd", ""),
                "can_fill_1usd": capture.get("can_fill_1usd", ""),
                "quote_age_min": "" if quote_age is None else quote_age,
                "fact_age_min": "" if fact_age is None else fact_age,
                "weather_core": money.get("weather_core") or pult.get("weather_core_direction", ""),
                "weather_alignment": money.get("weather_alignment") or pult.get("weather_alignment", ""),
                "outcome_status": row.get("outcome_status", ""),
                "latest_bucket": row.get("latest_bucket", ""),
                "why": why,
                "next_action": action,
                "event_url": row.get("event_url", ""),
            }
        )

    for snap in latest_snapshot_rows():
        tkey = trade_key(snap)
        if tkey in seen_trades:
            continue
        money = money_by_key.get(tkey, {})
        pult = pult_by_key.get((snap.get("station", "").strip().upper(), snap.get("date", "").strip()), {})
        priority, status, why, action = classify_snapshot(snap, money, pult)
        quote_age = fnum(money.get("quote_age_min"))
        fact_age = fnum(money.get("fact_age_min")) or fnum(pult.get("observed_age_minutes_corrected"))
        rows.append(
            {
                "priority": priority,
                "timing_status": status,
                "city": snap.get("city", ""),
                "station": snap.get("station", ""),
                "date": snap.get("date", ""),
                "side": snap.get("side", ""),
                "bucket": snap.get("bucket", ""),
                "lane": snap.get("hunt_type", "") or snap.get("source_board", ""),
                "watch_lesson_status": snap.get("snapshot_stage", ""),
                "signal_price_cents": snap.get("price_cents", ""),
                "captured_at_utc": snap.get("generated_at_utc", ""),
                "best_ask_cents": snap.get("best_ask_cents", "") or cents(snap.get("best_ask")),
                "book_depth_usd": snap.get("book_depth_usd", ""),
                "can_fill_1usd": snap.get("can_fill_1usd", ""),
                "quote_age_min": "" if quote_age is None else quote_age,
                "fact_age_min": "" if fact_age is None else fact_age,
                "weather_core": money.get("weather_core") or pult.get("weather_core_direction", ""),
                "weather_alignment": money.get("weather_alignment") or pult.get("weather_alignment", ""),
                "outcome_status": "open_snapshot",
                "latest_bucket": "",
                "why": why,
                "next_action": action,
                "event_url": snap.get("event_url", ""),
            }
        )

    rows.sort(key=lambda item: (int(item.get("priority") or 9), item.get("timing_status", ""), item.get("city", "")))
    counts = Counter(str(row.get("timing_status", "")) for row in rows)
    provable = sum(1 for row in rows if str(row.get("timing_status", "")).startswith("PROVABLE"))
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "counts": dict(counts),
        "provable_candidates": provable,
        "real_money": "OFF",
        "rule": "Timing proof separates real-time executable evidence from late correct lessons. It never enables orders.",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Execution Timing Proof Board - {RUN_DATE}",
        "",
        "Эта доска отвечает на вопрос: могли ли мы доказать вход в момент сигнала, или это поздний красивый урок.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- rows: `{summary['rows']}`",
        f"- counts: `{summary['counts']}`",
        f"- provable candidates: `{summary['provable_candidates']}`",
        "- real money: `OFF`",
        "",
        "| P | Timing | City | Side | Bucket | Signal | Ask | Depth | Quote age | Fact age | Watch | Why |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows[:40]:
        lines.append(
            "| {p} | `{status}` | {city} | {side} | {bucket} | {signal} | {ask} | {depth} | {qage} | {fage} | `{watch}` | {why} |".format(
                p=row.get("priority", ""),
                status=row.get("timing_status", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                signal=row.get("signal_price_cents", ""),
                ask=row.get("best_ask_cents", ""),
                depth=row.get("book_depth_usd", ""),
                qage=row.get("quote_age_min", ""),
                fage=row.get("fact_age_min", ""),
                watch=row.get("watch_lesson_status", ""),
                why=row.get("why", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Статусы",
            "",
            "- `PROVABLE_*`: есть свежий стакан и свежий контекст; дальше проверяем reprice-time.",
            "- `LATE_AFTER_FACT`: исход верный, но доказательство позднее/старое.",
            "- `PRICE_MOVED_BEFORE_PROOF`: цену увидели, но стакан сняли уже после движения.",
            "- `ORDERBOOK_OK_WEATHER_WEAK`: стакан был, но погода не дала сильный ранний edge.",
            "- `WATCH_ONLY_NOT_LIVE`: учебный WATCH, не сделка.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
