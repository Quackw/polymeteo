#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import argparse
import fcntl
import json
import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build_weather_execution_proof_capture import capture_one, fnum
from weather_csv_io import read_csv_snapshot, write_csv_atomic


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
PAPER_CSV = OUT / f"weather_paper_harvest_board_{RUN_DATE}.csv"
PEAK_SHIFT_CSV = OUT / f"weather_peak_shift_detector_{RUN_DATE}.csv"
WU_WATCH_CSV = OUT / f"weather_peak_shift_wu_watch_{RUN_DATE}.csv"
EARLY_PRICE_GAP_CSV = OUT / f"weather_early_price_gap_watch_{RUN_DATE}.csv"
REPORT_CSV = OUT / f"weather_execution_snapshot_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_execution_snapshot_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_execution_snapshot_{RUN_DATE}.md"
REPORT_LOCK = OUT / ".weather_execution_snapshot.lock"

DEFAULT_MAX_CAPTURE_PER_RUN = 10
STAGES = [
    ("first", 0),
    ("plus_15s", 15),
    ("plus_30s", 30),
    ("plus_60s", 60),
]

FIELDS = [
    "generated_at_utc",
    "first_seen_utc",
    "snapshot_stage",
    "snapshot_age_sec",
    "signal_key",
    "source_board",
    "rank",
    "hunt_type",
    "hunt_status",
    "paper_status",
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
    "best_ask_cents",
    "book_depth_usd",
    "event_url",
    "capture_status",
    "can_fill_1usd",
    "reason",
    "signal_reason",
]


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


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


def read_csv(path: Path) -> list[dict[str, str]]:
    return read_csv_snapshot(path)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv_atomic(path, rows, fieldnames=FIELDS)


def write_text_atomic(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


@contextmanager
def report_update_lock():
    REPORT_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_LOCK.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def normalized_counter(rows: list[dict[str, Any]], field: str) -> Counter[str]:
    return Counter(str(row.get(field) or "missing") for row in rows)


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.3f}".rstrip("0").rstrip(".") + "c"


def normalize_price(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price:.8f}".rstrip("0").rstrip(".")


def signal_key(row: dict[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
            normalize_price(row.get("price")),
            str(row.get("hunt_type") or row.get("source_board") or "").strip(),
        ]
    )


def money_rows() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in read_csv(MONEY_CSV):
        if row.get("hunt_status") not in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
            continue
        if not row.get("station") or not row.get("date") or not row.get("bucket"):
            continue
        out.append({**row, "source_board": "money_hunt"})
    return out


def paper_rows() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in read_csv(PAPER_CSV):
        if row.get("paper_status") not in {"scout_open", "paper_watch_fast"}:
            continue
        if row.get("execution_proof") != "fill_depth_ok":
            continue
        if not row.get("station") or not row.get("date") or not row.get("bucket"):
            continue
        out.append(
            {
                "rank": row.get("priority", ""),
                "hunt_type": row.get("source_board", "paper_harvest"),
                "hunt_status": "WATCH_FAST",
                "paper_status": row.get("paper_status", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": row.get("side", ""),
                "bucket": row.get("bucket", ""),
                "price": row.get("price", ""),
                "price_cents": row.get("price_cents", ""),
                "event_url": row.get("event_url", ""),
                "reason": row.get("reason", ""),
                "source_board": "paper_harvest",
            }
        )
    return out


def peak_shift_rows() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in read_csv(WU_WATCH_CSV):
        if row.get("wu_watch_status") != "official_shift_early_gap":
            continue
        bucket = row.get("wu_bucket", "")
        price = row.get("wu_receiver_yes_price", "")
        if not row.get("station") or not row.get("date") or not bucket:
            continue
        out.append(
            {
                "rank": "0",
                "hunt_type": "wu_official_receiver_yes",
                "hunt_status": "WATCH_FAST",
                "paper_status": row.get("wu_watch_status", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": "BUY YES",
                "bucket": bucket,
                "price": price,
                "price_cents": cents(price),
                "event_url": row.get("event_url", ""),
                "reason": row.get("reason", ""),
                "source_board": "peak_shift_wu_watch",
            }
        )

    peak_statuses = {
        "paper_candidate_receiver_yes",
        "market_not_caught_up",
    }
    for row in read_csv(PEAK_SHIFT_CSV):
        if row.get("peak_shift_status") not in peak_statuses:
            continue
        bucket = row.get("weather_receiver_bucket", "")
        price = row.get("receiver_yes_price", "")
        if not row.get("station") or not row.get("date") or not bucket:
            continue
        out.append(
            {
                "rank": "0",
                "hunt_type": "peak_shift_receiver_yes",
                "hunt_status": "WATCH_FAST",
                "paper_status": row.get("peak_shift_status", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": "BUY YES",
                "bucket": bucket,
                "price": price,
                "price_cents": cents(price),
                "event_url": row.get("event_url", ""),
                "reason": row.get("reason", ""),
                "source_board": "peak_shift_detector",
            }
        )

    for row in read_csv(EARLY_PRICE_GAP_CSV):
        if not str(row.get("status", "")).startswith("early_"):
            continue
        side = row.get("side", "BUY YES") or "BUY YES"
        bucket = row.get("contract", "") or row.get("bucket", "")
        price = row.get("price", "") or row.get("receiver_yes_price", "")
        if not row.get("station") or not row.get("date") or not bucket:
            continue
        out.append(
            {
                "rank": "0",
                "hunt_type": "early_price_gap_receiver_yes",
                "hunt_status": "WATCH_FAST",
                "paper_status": row.get("status", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": side,
                "bucket": bucket,
                "price": price,
                "price_cents": cents(price),
                "event_url": row.get("event_url", ""),
                "reason": row.get("reason", ""),
                "source_board": "early_price_gap_watch",
            }
        )
    return out


def candidate_rows(*, source: str = "all") -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    if source == "money":
        raw_rows = money_rows()
    elif source == "paper":
        raw_rows = paper_rows()
    elif source == "peak_shift":
        raw_rows = peak_shift_rows()
    else:
        raw_rows = peak_shift_rows() + money_rows() + paper_rows()
    for row in raw_rows:
        key = signal_key(row)
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)
    rows.sort(
        key=lambda row: (
            0 if row.get("hunt_status") == "MANUAL_$1_REVIEW" else 1,
            fnum(row.get("price")) if fnum(row.get("price")) is not None else 9.0,
            str(row.get("city", "")),
        )
    )
    return rows


def existing_by_signal(rows: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        key = row.get("signal_key", "")
        if not key:
            continue
        out.setdefault(key, []).append(row)
    return out


def next_stage(existing: list[dict[str, str]], at: datetime) -> tuple[str, str, int] | None:
    first_seen = parse_dt(existing[0].get("first_seen_utc")) if existing else None
    if first_seen is None:
        first_seen = at
    age_sec = max(0, int((at - first_seen).total_seconds()))
    done = {row.get("snapshot_stage", "") for row in existing}
    for stage, due_sec in STAGES:
        if stage not in done and age_sec >= due_sec:
            return first_seen.isoformat(), stage, age_sec
    return None


async def build_rows(*, source: str = "all", max_capture: int = DEFAULT_MAX_CAPTURE_PER_RUN) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    generated = now_dt()
    existing = read_csv(REPORT_CSV)
    by_signal = existing_by_signal(existing)
    rows = list(existing)
    due: list[tuple[dict[str, str], str, str, int]] = []

    candidates = candidate_rows(source=source)
    for row in candidates:
        key = signal_key(row)
        stage = next_stage(by_signal.get(key, []), generated)
        if stage is None:
            continue
        first_seen, stage_name, age_sec = stage
        due.append((row, first_seen, stage_name, age_sec))
        if len(due) >= max_capture:
            break

    for signal, first_seen, stage_name, age_sec in due:
        proof = await capture_one(signal)
        best_ask = proof.get("best_ask", "")
        record = {
            "generated_at_utc": generated.isoformat(),
            "first_seen_utc": first_seen,
            "snapshot_stage": stage_name,
            "snapshot_age_sec": age_sec,
            "signal_key": signal_key(signal),
            "source_board": signal.get("source_board", ""),
            "rank": signal.get("rank", ""),
            "hunt_type": signal.get("hunt_type", ""),
            "hunt_status": signal.get("hunt_status", ""),
            "paper_status": signal.get("paper_status", ""),
            "city": signal.get("city", ""),
            "station": str(signal.get("station", "")).strip().upper(),
            "date": signal.get("date", ""),
            "side": signal.get("side", ""),
            "bucket": signal.get("bucket", ""),
            "price": signal.get("price", ""),
            "price_cents": signal.get("price_cents", "") or cents(signal.get("price")),
            "target_strike": proof.get("target_strike", ""),
            "city_slug": proof.get("city_slug", ""),
            "token_id": proof.get("token_id", ""),
            "quote_status": proof.get("quote_status", ""),
            "quote_error": proof.get("quote_error", ""),
            "best_ask": best_ask,
            "best_ask_cents": cents(best_ask),
            "book_depth_usd": proof.get("book_depth_usd", ""),
            "event_url": proof.get("event_url", "") or signal.get("event_url", ""),
            "capture_status": proof.get("capture_status", ""),
            "can_fill_1usd": proof.get("can_fill_1usd", ""),
            "reason": proof.get("reason", ""),
            "signal_reason": signal.get("reason", ""),
        }
        rows.append(record)
        by_signal.setdefault(record["signal_key"], []).append(record)

    rows.sort(
        key=lambda row: (
            str(row.get("first_seen_utc", "")),
            str(row.get("signal_key", "")),
            int(fnum(row.get("snapshot_age_sec")) or 0),
        )
    )
    counts = normalized_counter(rows, "capture_status")
    stages = normalized_counter(rows, "snapshot_stage")
    summary = {
        "schema_version": 1,
        "generated_at_utc": generated.isoformat(),
        "run_date": RUN_DATE,
        "candidate_signals": len(candidates),
        "new_snapshots": len(due),
        "total_snapshots": len(rows),
        "signals_tracked": len(existing_by_signal(rows)),
        "execution_proof_present": counts.get("execution_proof_present", 0),
        "can_fill_1usd": sum(1 for row in rows if row.get("can_fill_1usd") == "yes"),
        "by_capture_status": dict(counts),
        "by_stage": dict(stages),
        "source_filter": source,
        "max_capture_per_run": max_capture,
        "policy": "read-only first executable snapshot; no orders are sent",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Execution Snapshot - {RUN_DATE}",
        "",
        "Немедленный read-only снимок стакана при появлении сильного SCOUT/WATCH.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- candidate signals: `{summary['candidate_signals']}`",
        f"- new snapshots this run: `{summary['new_snapshots']}`",
        f"- signals tracked: `{summary['signals_tracked']}`",
        f"- total snapshots: `{summary['total_snapshots']}`",
        f"- can fill $1 snapshots: `{summary['can_fill_1usd']}`",
        f"- statuses: `{summary['by_capture_status']}`",
        f"- stages: `{summary['by_stage']}`",
        "- real money: `OFF`",
        "",
        "| Stage | Age | City | Side | Bucket | Signal | Ask | Depth | Status |",
        "|---|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for row in rows[-40:]:
        lines.append(
            "| {stage} | {age} | {city} | {side} | {bucket} | {signal} | {ask} | {depth} | `{status}` |".format(
                stage=row.get("snapshot_stage", ""),
                age=row.get("snapshot_age_sec", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                signal=row.get("price_cents", ""),
                ask=row.get("best_ask_cents", ""),
                depth=row.get("book_depth_usd", ""),
                status=row.get("capture_status", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Как читать",
            "",
            "- `first` доказывает, что стакан был снят сразу после появления сигнала.",
            "- `plus_15s/30s/60s` показывают, убежала цена или окно ещё было живым.",
            "- Только свежий `execution_proof_present` с `$1` глубиной может помогать timing-board.",
        ]
    )
    write_text_atomic(REPORT_MD, "\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture immediate read-only execution snapshots.")
    parser.add_argument("--source", choices=["all", "money", "paper", "peak_shift"], default="all")
    parser.add_argument("--max-capture", type=int, default=DEFAULT_MAX_CAPTURE_PER_RUN)
    args = parser.parse_args()
    with report_update_lock():
        rows, summary = asyncio.run(build_rows(source=args.source, max_capture=max(1, args.max_capture)))
        write_csv(REPORT_CSV, rows)
        write_text_atomic(
            REPORT_JSON,
            json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
        write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
