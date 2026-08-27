#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

CASE_TRACKER_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
PAPER_JOURNAL_CSV = OUT / f"weather_decision_paper_journal_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
COUNTABLE_REALISM_LANES = {
    "manual_money_hunt",
    "fast_watch_money_hunt",
    "source_lag_wu_shift",
}

REPORT_CSV = OUT / f"weather_paper_realism_audit_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_paper_realism_audit_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_paper_realism_audit_{RUN_DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fnum(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except ValueError:
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.4f}".rstrip("0").rstrip(".") + "c"


def row_key(row: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        row.get("station", "").strip(),
        row.get("date", "").strip(),
        row.get("side", "").replace("BUY ", "").replace(" watch", "").strip(),
        str(row.get("bucket") or row.get("contract") or "").strip(),
    )


def journal_index(rows: list[dict[str, str]]) -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in rows:
        key = row_key(row)
        if key[0] and key[1] and key[3]:
            out[key] = row
    return out


def capture_key(row: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        row.get("station", "").strip().upper(),
        row.get("date", "").strip(),
        row.get("side", "").strip().upper(),
        str(row.get("bucket") or row.get("contract") or "").strip(),
    )


def capture_index() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    paths = sorted(OUT.glob("weather_execution_proof_capture_*.csv"), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            key = capture_key(row)
            if key != ("", "", "", ""):
                out[key] = row
    return out


def pult_key(row: dict[str, str]) -> tuple[str, str]:
    return (row.get("station", "").strip(), row.get("date", "").strip())


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        key = pult_key(row)
        if key != ("", ""):
            out[key] = row
    return out


def bucket_kind(raw: Any) -> str:
    text = str(raw or "").strip().replace(" ", "")
    if not text:
        return "unknown"
    low = text.lower()
    if text.startswith(("≤", "<=")) or "orbelow" in low:
        return "lte"
    if text.startswith(("≥", ">=")) or "orhigher" in low:
        return "gte"
    nums = re.findall(r"-?\d+(?:\.\d+)?", text)
    if "-" in text and len(nums) >= 2:
        return "range"
    return "exact"


def market_is_live(pult: dict[str, str]) -> bool:
    timing = pult.get("market_timing_status", "")
    if timing in {"after_market_end", "after_local_day_end", "closed", "historical_or_closed"}:
        return False
    minutes_left = fnum(pult.get("minutes_to_local_day_end"))
    if minutes_left is not None and minutes_left <= 0:
        return False
    return timing == "open_window"


def premature_win(row: dict[str, str], pult: dict[str, str]) -> bool:
    if row.get("outcome_status") != "provisional_win" or not market_is_live(pult):
        return False
    side = str(row.get("side", "")).upper()
    kind = bucket_kind(row.get("bucket", ""))
    return ("BUY YES" in side and kind in {"lte", "exact", "range"}) or ("BUY NO" in side and kind == "gte")


def execution_evidence(row: dict[str, str], journal_row: dict[str, str] | None) -> tuple[bool, str]:
    if row.get("execution_proof") == "fill_depth_ok":
        return True, "есть снимок стакана/fill_depth_ok"
    if not journal_row:
        return False, "нет строки в paper-журнале входа"
    if journal_row.get("real_order_sent") == "yes":
        return True, "есть отметка real_order_sent=yes"
    # If later we add orderbook depth/fill snapshots, this gate can become positive.
    return False, "real_order_sent=no; нет доказательства fill/depth"


def realism_block_reason(row: dict[str, str]) -> str:
    lane = str(row.get("lane", ""))
    if lane not in COUNTABLE_REALISM_LANES:
        return f"lane {lane or 'missing'} is review-only, not realistic PnL"
    return ""


def captured_execution_price(row: dict[str, str], capture_row: dict[str, str] | None) -> tuple[float | None, str, str]:
    captured = fnum((capture_row or {}).get("best_ask"))
    if captured is not None:
        return captured, cents(captured), "captured_best_ask"
    signal = fnum(row.get("entry_price"))
    return signal, row.get("entry_price_cents", ""), "signal_price"


def win_pnl(price: float | None) -> float | None:
    if price is None or price <= 0:
        return None
    return round((1.0 / price) - 1.0, 4)


def classify(
    row: dict[str, str],
    journal_row: dict[str, str] | None,
    capture_row: dict[str, str] | None,
    pult: dict[str, str],
) -> tuple[str, str, float | None, float | None, str, str]:
    outcome = row.get("outcome_status", "")
    fill_ok, fill_reason = execution_evidence(row, journal_row)
    execution_price, execution_price_cents, price_basis = captured_execution_price(row, capture_row)

    if row.get("verdict") == "WATCH_NO_MONEY":
        return "watch_only_no_trade", "не сделка, только наблюдение", None, execution_price, execution_price_cents, price_basis
    blocked = realism_block_reason(row)
    if blocked:
        return "review_only_no_pnl", blocked, None, execution_price, execution_price_cents, price_basis
    if premature_win(row, pult):
        return (
            "open_wait_outcome",
            "safety: локальный день ещё открыт, прибыль не считаем",
            None,
            execution_price,
            execution_price_cents,
            price_basis,
        )
    if outcome in {"open_not_printed", "open_inside_range", "target_printed_day_still_alive"}:
        return "open_wait_outcome", "исход ещё не закрыт, прибыль не считаем", None, execution_price, execution_price_cents, price_basis
    if outcome.startswith("provisional_loss"):
        if fill_ok:
            return "realistic_loss_evidence", "есть доказанный стакан и доказанный минус", -1.0, execution_price, execution_price_cents, price_basis
        return (
            "paper_loss_model_lesson",
            "это полезный урок модели, но не реальный финансовый PnL",
            None,
            execution_price,
            execution_price_cents,
            price_basis,
        )
    if outcome == "provisional_win":
        if fill_ok:
            return (
                "realistic_win_evidence",
                "есть исход и доказательство исполнения; PnL считаем по снятому стакану",
                win_pnl(execution_price),
                execution_price,
                execution_price_cents,
                price_basis,
            )
        return "paper_math_win_only", f"выигрыш по погоде есть, но исполнение не доказано: {fill_reason}", None, execution_price, execution_price_cents, price_basis
    return "manual_review", "нужен ручной разбор", None, execution_price, execution_price_cents, price_basis


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    case_rows = read_csv(CASE_TRACKER_CSV)
    journals = journal_index(read_csv(PAPER_JOURNAL_CSV))
    captures = capture_index()
    pults = pult_index()
    rows: list[dict[str, Any]] = []
    for row in case_rows:
        jrow = journals.get(row_key(row))
        crow = captures.get(capture_key(row))
        pult = pults.get(pult_key(row), {})
        status, reason, realistic_pnl, execution_price, execution_price_cents, price_basis = classify(row, jrow, crow, pult)
        paper_pnl = fnum(row.get("paper_pnl_per_1usd"))
        rows.append(
            {
                "rank": row.get("rank"),
                "lane": row.get("lane", ""),
                "city": row.get("city"),
                "station": row.get("station"),
                "date": row.get("date"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "entry_price": row.get("entry_price"),
                "entry_price_cents": row.get("entry_price_cents"),
                "execution_price": "" if execution_price is None else execution_price,
                "execution_price_cents": execution_price_cents,
                "price_basis": price_basis,
                "outcome_status": row.get("outcome_status"),
                "execution_proof": row.get("execution_proof", ""),
                "paper_pnl_per_1usd": "" if paper_pnl is None else paper_pnl,
                "realism_status": status,
                "realistic_pnl_per_1usd": "" if realistic_pnl is None else realistic_pnl,
                "realism_reason": reason,
                "journal_real_order_sent": (jrow or {}).get("real_order_sent", ""),
                "journal_status": (jrow or {}).get("status", ""),
                "event_url": row.get("event_url", ""),
            }
        )
    counts = Counter(row["realism_status"] for row in rows)
    paper_sum = sum(fnum(row["paper_pnl_per_1usd"]) or 0 for row in rows if row.get("paper_pnl_per_1usd") != "")
    realistic_sum = sum(fnum(row["realistic_pnl_per_1usd"]) or 0 for row in rows if row.get("realistic_pnl_per_1usd") != "")
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "total_cases": len(rows),
        "by_realism_status": dict(counts),
        "paper_pnl_per_1usd_sum": round(paper_sum, 4),
        "realistic_pnl_per_1usd_sum": round(realistic_sum, 4),
        "visible_paper_math_policy": "do_not_display_as_profit",
        "money_allowed": False,
        "main_read": "paper PnL is not real PnL until fill/depth evidence exists",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Paper Realism Audit - {RUN_DATE}",
        "",
        "Эта доска отделяет бумажную математику от того, что можно считать похожим на реальную сделку.",
        "",
        "## Коротко",
        "",
        f"- всего кейсов: `{summary['total_cases']}`",
        f"- реалистичный PnL на $1: `{summary['realistic_pnl_per_1usd_sum']}`",
        "- реалистичный PnL считает и доказанные плюсы, и доказанные минусы",
        "- цена для реалистичного PnL: `captured best ask`, если стакан был снят",
        "- бумажная математика: `скрыта, пока нет fill/depth`",
        "- real money: `OFF`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in sorted(summary["by_realism_status"].items()):
        lines.append(f"- `{status}`: `{count}`")
    lines.extend(
        [
            "",
            "## Разбор",
            "",
            "| # | City | Bucket | Signal | Exec | Realistic PnL/$1 | Status | Why |",
            "|---:|---|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in rows:
        lines.append(
            "| {rank} | {city} | {bucket} | {signal} | {exec_price} | {realistic} | `{status}` | {reason} |".format(
                rank=row["rank"],
                city=row["city"],
                bucket=row["bucket"],
                signal=row["entry_price_cents"] or row["entry_price"],
                exec_price=row["execution_price_cents"] or row["execution_price"],
                realistic=row["realistic_pnl_per_1usd"],
                status=row["realism_status"],
                reason=row["realism_reason"],
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "Красивая бумажная прибыль не переводится в деньги, пока нет доказательства: сигнал до движения, реальная цена, доступный размер, и закрытый исход.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    fields = [
        "rank",
        "lane",
        "city",
        "station",
        "date",
        "side",
        "bucket",
        "entry_price",
        "entry_price_cents",
        "execution_price",
        "execution_price_cents",
        "price_basis",
        "outcome_status",
        "execution_proof",
        "paper_pnl_per_1usd",
        "realism_status",
        "realistic_pnl_per_1usd",
        "realism_reason",
        "journal_real_order_sent",
        "journal_status",
        "event_url",
    ]
    write_csv(REPORT_CSV, rows, fields)
    REPORT_JSON.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(rows, summary)
    print(REPORT_MD)


if __name__ == "__main__":
    main()
