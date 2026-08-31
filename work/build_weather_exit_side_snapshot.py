#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build_weather_execution_proof_capture import capture_one, fnum


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

REPORT_CSV = OUT / f"weather_exit_side_snapshot_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_exit_side_snapshot_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_exit_side_snapshot_{RUN_DATE}.md"

DEFAULT_MAX_CAPTURE_PER_RUN = 12
MIN_EXIT_NOTIONAL_USD = 1.0
MAX_STAGE_LATE_SEC = 900
EXIT_STAGES = [
    ("exit_plus_1m", 60),
    ("exit_plus_5m", 300),
    ("exit_plus_15m", 900),
    ("exit_plus_30m", 1800),
    ("exit_plus_60m", 3600),
]

FIELDS = [
    "generated_at_utc",
    "entry_time_utc",
    "exit_stage",
    "exit_age_sec",
    "entry_signal_key",
    "exit_signal_key",
    "source_entry_board",
    "lane",
    "city",
    "station",
    "date",
    "entry_side",
    "exit_side",
    "side",
    "bucket",
    "entry_price",
    "entry_price_cents",
    "price",
    "price_cents",
    "target_strike",
    "city_slug",
    "token_id",
    "quote_status",
    "quote_error",
    "exit_best_ask",
    "exit_best_ask_cents",
    "best_ask",
    "best_ask_cents",
    "exit_depth_usd",
    "book_depth_usd",
    "synthetic_exit_bid",
    "synthetic_exit_bid_cents",
    "can_exit_1usd",
    "can_fill_1usd",
    "exit_capture_status",
    "capture_status",
    "exit_reason",
    "reason",
    "event_url",
]


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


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


def fmt_num(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.8f}".rstrip("0").rstrip(".")


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.4f}".rstrip("0").rstrip(".") + "c"


def opposite_side(side: Any) -> str:
    text = str(side or "").upper()
    return "BUY NO" if "YES" in text else "BUY YES"


def entry_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def key_text(key: tuple[str, str, str, str]) -> str:
    return "|".join(key)


def read_entry_candidates() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    paths = list(OUT.glob(f"weather_execution_timing_proof_board_{RUN_DATE}.csv"))
    paths += list(OUT.glob(f"weather_execution_proof_capture_{RUN_DATE}.csv"))
    paths += list(OUT.glob(f"weather_execution_snapshot_{RUN_DATE}.csv"))

    for path in sorted(paths):
        for row in read_csv(path):
            station = str(row.get("station", "")).strip().upper()
            date = str(row.get("date", "")).strip()
            side = str(row.get("side", "")).strip().upper()
            bucket = str(row.get("bucket", "")).strip()
            if not station or not date or not side or not bucket:
                continue
            can_fill = row.get("can_fill_1usd") == "yes"
            proof_ok = row.get("execution_proof") in {"fill_depth_ok", "execution_proof_present"}
            capture_ok = row.get("capture_status") == "execution_proof_present"
            if not (can_fill or proof_ok or capture_ok):
                continue
            entry_time = row.get("captured_at_utc") or row.get("entry_time_utc") or row.get("generated_at_utc")
            entry_dt = parse_dt(entry_time)
            if entry_dt is None:
                continue
            entry_price = (
                fnum(row.get("execution_price"))
                or fnum(row.get("best_ask"))
                or fnum(row.get("entry_price"))
                or fnum(row.get("price"))
            )
            if entry_price is None or entry_price <= 0 or entry_price >= 1:
                continue
            rows.append(
                {
                    "source_entry_board": path.stem,
                    "entry_time_utc": entry_dt.isoformat(),
                    "entry_dt": entry_dt,
                    "lane": row.get("lane") or row.get("hunt_type") or row.get("source_board") or "",
                    "city": row.get("city", ""),
                    "station": station,
                    "date": date,
                    "side": side,
                    "bucket": bucket,
                    "entry_price": fmt_num(entry_price),
                    "entry_price_cents": cents(entry_price),
                    "event_url": row.get("event_url", ""),
                }
            )

    dedup: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = entry_key(row)
        old = dedup.get(key)
        if old is None or row["entry_dt"] < old["entry_dt"]:
            dedup[key] = row
    return sorted(dedup.values(), key=lambda row: row["entry_dt"])


def existing_stage_keys(rows: list[dict[str, str]]) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for row in rows:
        entry = row.get("entry_signal_key", "")
        stage = row.get("exit_stage", "")
        if entry and stage:
            out.add((entry, stage))
    return out


def stage_due_sec(stage: Any) -> int | None:
    stage_text = str(stage or "")
    for name, due_sec in EXIT_STAGES:
        if name == stage_text:
            return due_sec
    return None


def row_is_too_late(row: dict[str, Any]) -> bool:
    age = fnum(row.get("exit_age_sec"))
    due = stage_due_sec(row.get("exit_stage"))
    if age is None or due is None:
        return False
    return age > due + MAX_STAGE_LATE_SEC


def due_exit_captures(
    entries: list[dict[str, Any]],
    existing: list[dict[str, str]],
    *,
    at: datetime,
    max_capture: int,
) -> list[tuple[dict[str, Any], str, int]]:
    done = existing_stage_keys(existing)
    due: list[tuple[dict[str, Any], str, int]] = []
    for entry in entries:
        key = key_text(entry_key(entry))
        age_sec = max(0, int((at - entry["entry_dt"]).total_seconds()))
        for stage, due_sec in EXIT_STAGES:
            if age_sec < due_sec:
                continue
            if age_sec > due_sec + MAX_STAGE_LATE_SEC:
                continue
            if (key, stage) in done:
                continue
            due.append((entry, stage, age_sec))
            break
        if len(due) >= max_capture:
            break
    return due


async def build_rows(max_capture: int = DEFAULT_MAX_CAPTURE_PER_RUN) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    generated = now_dt()
    raw_existing = read_csv(REPORT_CSV)
    existing = [row for row in raw_existing if not row_is_too_late(row)]
    entries = read_entry_candidates()
    due = due_exit_captures(entries, existing, at=generated, max_capture=max_capture)
    rows: list[dict[str, Any]] = list(existing)

    for entry, stage, age_sec in due:
        exit_side = opposite_side(entry["side"])
        probe = {
            "city": entry.get("city", ""),
            "station": entry.get("station", ""),
            "date": entry.get("date", ""),
            "side": exit_side,
            "bucket": entry.get("bucket", ""),
            "price": "",
            "price_cents": "",
            "event_url": entry.get("event_url", ""),
        }
        quote = await capture_one(probe)
        exit_ask = fnum(quote.get("best_ask"))
        exit_depth = fnum(quote.get("book_depth_usd"))
        synthetic_bid = None if exit_ask is None else max(0.0, 1.0 - exit_ask)
        can_exit = (
            quote.get("can_fill_1usd") == "yes"
            and exit_depth is not None
            and exit_depth >= MIN_EXIT_NOTIONAL_USD
            and synthetic_bid is not None
            and synthetic_bid > 0
        )
        entry_signal_key = key_text(entry_key(entry))
        exit_signal_key = "|".join([entry["station"], entry["date"], exit_side, entry["bucket"]])
        status = "exit_side_bid_present" if can_exit else quote.get("capture_status", "")
        reason = (
            "opposite ask captured; synthetic exit bid = 1 - opposite ask"
            if can_exit
            else quote.get("reason", "")
        )
        record = {
            "generated_at_utc": generated.isoformat(),
            "entry_time_utc": entry.get("entry_time_utc", ""),
            "exit_stage": stage,
            "exit_age_sec": age_sec,
            "entry_signal_key": entry_signal_key,
            "exit_signal_key": exit_signal_key,
            "source_entry_board": entry.get("source_entry_board", ""),
            "lane": entry.get("lane", ""),
            "city": entry.get("city", ""),
            "station": entry.get("station", ""),
            "date": entry.get("date", ""),
            "entry_side": entry.get("side", ""),
            "exit_side": exit_side,
            "side": exit_side,
            "bucket": entry.get("bucket", ""),
            "entry_price": entry.get("entry_price", ""),
            "entry_price_cents": entry.get("entry_price_cents", ""),
            "price": "",
            "price_cents": "",
            "target_strike": quote.get("target_strike", ""),
            "city_slug": quote.get("city_slug", ""),
            "token_id": quote.get("token_id", ""),
            "quote_status": quote.get("quote_status", ""),
            "quote_error": quote.get("quote_error", ""),
            "exit_best_ask": quote.get("best_ask", ""),
            "exit_best_ask_cents": cents(exit_ask),
            "best_ask": quote.get("best_ask", ""),
            "best_ask_cents": cents(exit_ask),
            "exit_depth_usd": quote.get("book_depth_usd", ""),
            "book_depth_usd": quote.get("book_depth_usd", ""),
            "synthetic_exit_bid": fmt_num(synthetic_bid),
            "synthetic_exit_bid_cents": cents(synthetic_bid),
            "can_exit_1usd": "yes" if can_exit else "no",
            "can_fill_1usd": "yes" if can_exit else "no",
            "exit_capture_status": status,
            "capture_status": status,
            "exit_reason": reason,
            "reason": reason,
            "event_url": quote.get("event_url", "") or entry.get("event_url", ""),
        }
        rows.append(record)

    rows.sort(
        key=lambda row: (
            str(row.get("entry_time_utc", "")),
            str(row.get("entry_signal_key", "")),
            int(fnum(row.get("exit_age_sec")) or 0),
        )
    )
    status_counts = Counter(row.get("exit_capture_status", "") for row in rows)
    stage_counts = Counter(row.get("exit_stage", "") for row in rows)
    summary = {
        "schema_version": 1,
        "generated_at_utc": generated.isoformat(),
        "run_date": RUN_DATE,
        "entry_candidates": len(entries),
        "late_snapshots_dropped": len(raw_existing) - len(existing),
        "new_exit_snapshots": len(due),
        "total_exit_snapshots": len(rows),
        "tracked_entries": len({row.get("entry_signal_key", "") for row in rows if row.get("entry_signal_key")}),
        "can_exit_1usd": sum(1 for row in rows if row.get("can_exit_1usd") == "yes"),
        "by_exit_capture_status": dict(status_counts),
        "by_exit_stage": dict(stage_counts),
        "max_capture_per_run": max_capture,
        "policy": "read-only exit-side orderbook capture; no orders are sent",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Exit-Side Snapshot - {RUN_DATE}",
        "",
        "Read-only снимки выхода после paper/proof входов. Ордера не отправляются.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- entry candidates: `{summary['entry_candidates']}`",
        f"- late snapshots dropped: `{summary['late_snapshots_dropped']}`",
        f"- new exit snapshots this run: `{summary['new_exit_snapshots']}`",
        f"- tracked entries: `{summary['tracked_entries']}`",
        f"- total exit snapshots: `{summary['total_exit_snapshots']}`",
        f"- can exit $1 snapshots: `{summary['can_exit_1usd']}`",
        f"- statuses: `{summary['by_exit_capture_status']}`",
        f"- stages: `{summary['by_exit_stage']}`",
        "- real money: `OFF`",
        "",
        "| Stage | Age | City | Entry | Exit | Bucket | Entry | Exit ask | Synthetic bid | Depth | Status |",
        "|---|---:|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows[-60:]:
        lines.append(
            "| {stage} | {age} | {city} | {entry_side} | {exit_side} | {bucket} | {entry} | {ask} | {bid} | {depth} | `{status}` |".format(
                stage=row.get("exit_stage", ""),
                age=row.get("exit_age_sec", ""),
                city=row.get("city", ""),
                entry_side=row.get("entry_side", ""),
                exit_side=row.get("exit_side", ""),
                bucket=row.get("bucket", ""),
                entry=row.get("entry_price_cents", ""),
                ask=row.get("exit_best_ask_cents", ""),
                bid=row.get("synthetic_exit_bid_cents", ""),
                depth=row.get("exit_depth_usd", ""),
                status=row.get("exit_capture_status", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Как читать",
            "",
            "- `synthetic_exit_bid = 1 - opposite ask`: это реалистичная оценка выхода, не last price.",
            "- `can_exit_1usd=yes` только если противоположная сторона имеет минимум $1 глубины.",
            f"- поздние снимки старше окна `{MAX_STAGE_LATE_SEC}` секунд после нужной стадии отбрасываются.",
            "- Эти строки питает Profit Protection simulation; основную стратегию они не меняют.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture exit-side orderbook snapshots after paper/proof entries.")
    parser.add_argument("--max-capture", type=int, default=DEFAULT_MAX_CAPTURE_PER_RUN)
    args = parser.parse_args()
    rows, summary = asyncio.run(build_rows(max_capture=max(1, args.max_capture)))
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
