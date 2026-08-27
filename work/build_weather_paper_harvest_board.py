#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


FIELDS = [
    "priority",
    "paper_status",
    "source_board",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price",
    "price_cents",
    "latest_bucket",
    "outcome_status",
    "execution_proof",
    "reason",
    "action",
    "event_url",
]

SCOUT_JOURNAL_CSV = OUT / "weather_scout_signal_journal.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def suffix_date(path: Path | None) -> str:
    if not path:
        return datetime.now().astimezone().date().isoformat()
    stem = path.stem
    parts = stem.split("_")
    if len(parts) >= 3 and len(parts[-1]) == 10:
        return parts[-1]
    return datetime.now().astimezone().date().isoformat()


def read_csv(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.exists():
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


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.4f}".rstrip("0").rstrip(".") + "c"


def normalized_price(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price:.8f}".rstrip("0").rstrip(".")


def trade_key(row: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
        normalized_price(row.get("price")),
    )


def capture_index() -> dict[tuple[str, str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    paths = sorted(OUT.glob("weather_execution_proof_capture_*.csv"), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            key = trade_key(row)
            if key != ("", "", "", "", ""):
                out[key] = row
    return out


def profit_index() -> dict[tuple[str, str, str, str, str], dict[str, str]]:
    path = latest_file("weather_profit_ops_board_*.csv")
    return {trade_key(row): row for row in read_csv(path) if trade_key(row) != ("", "", "", "", "")}


def proof_label(capture: dict[str, str] | None) -> str:
    if not capture:
        return ""
    status = capture.get("capture_status", "")
    if status == "execution_proof_present" and capture.get("can_fill_1usd") == "yes":
        return "fill_depth_ok"
    return status


def attach_capture(rows: list[dict[str, Any]]) -> None:
    captures = capture_index()
    for row in rows:
        capture = captures.get(trade_key(row))
        label = proof_label(capture)
        if not label:
            continue
        row["execution_proof"] = label
        if label == "fill_depth_ok":
            row["action"] = "вести paper с доказанным стаканом; денег без go/no-go нет"
        else:
            reason = capture.get("reason", "") if capture else ""
            if reason and reason not in str(row.get("reason", "")):
                row["reason"] = f"{row.get('reason', '')}; {reason}".strip("; ")


def apply_profit_gate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    profits = profit_index()
    out: list[dict[str, Any]] = []
    for row in rows:
        profit = profits.get(trade_key(row))
        if not profit:
            out.append(row)
            continue

        verdict = profit.get("verdict", "")
        proof = profit.get("execution_proof", "")
        if row.get("source_board") == "money_hunt_lesson":
            if proof:
                row["execution_proof"] = proof
            if profit.get("reason"):
                row["reason"] = profit["reason"]
            if profit.get("action_now"):
                row["action"] = "оставить как lesson-only; " + profit["action_now"]
            out.append(row)
            continue
        if verdict in {"WATCH_NO_MONEY", "FIX_FIRST"} or proof.startswith("blocked_by"):
            continue

        if proof:
            row["execution_proof"] = proof
        if profit.get("action_now"):
            row["action"] = profit["action_now"]
        if profit.get("reason"):
            row["reason"] = profit["reason"]
        if verdict == "EXECUTION_PROOF_ONLY" and proof == "fill_depth_ok":
            row["action"] = "вести paper с доказанным стаканом; денег без go/no-go нет"
        out.append(row)
    return out


def add_row(rows: list[dict[str, Any]], seen: set[tuple[str, str, str, str, str]], row: dict[str, Any]) -> None:
    key = trade_key(row)
    if key == ("", "", "", "", "") or key in seen:
        return
    seen.add(key)
    rows.append(row)


def from_money(row: dict[str, str]) -> dict[str, Any] | None:
    status = row.get("hunt_status", "")
    hunt_type = row.get("hunt_type", "")
    if hunt_type == "source_mismatch_leader_survives" and status == "WATCH_FAST":
        priority = 4
        paper_status = "lesson_watch_only"
        source_board = "money_hunt_lesson"
        outcome_status = "watch_only"
        action = "вести как урок source-mismatch; не считать сделкой/PnL"
    elif status == "MANUAL_$1_REVIEW":
        priority = 1
        paper_status = "paper_now_manual_review"
        source_board = "money_hunt"
        outcome_status = "open"
        action = "сразу вести paper; деньги только после ручного go/no-go"
    elif status == "WATCH_FAST":
        priority = 2
        paper_status = "paper_watch_fast"
        source_board = "money_hunt"
        outcome_status = "open"
        action = "вести paper/watch и закрыть исход позже"
    else:
        return None
    return {
        "priority": priority,
        "paper_status": paper_status,
        "source_board": source_board,
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price": row.get("price", ""),
        "price_cents": row.get("price_cents") or cents(row.get("price")),
        "latest_bucket": row.get("current_bucket", ""),
        "outcome_status": outcome_status,
        "execution_proof": row.get("execution_proof", ""),
        "reason": row.get("reason", ""),
        "action": action,
        "event_url": row.get("event_url", ""),
    }


def from_case(row: dict[str, str]) -> dict[str, Any] | None:
    verdict = row.get("verdict", "")
    if verdict not in {"PAPER_REVIEW", "PAPER_ONLY", "PAPER_MATH_ONLY", "EXECUTION_PROOF_ONLY"}:
        return None
    outcome = row.get("outcome_status", "")
    if outcome.startswith("provisional_loss") or outcome == "provisional_win":
        return None
    proof = row.get("execution_proof", "")
    priority = 1 if proof == "fill_depth_ok" else 2
    if outcome == "target_printed_day_still_alive":
        priority = min(priority + 1, 3)
    return {
        "priority": priority,
        "paper_status": "paper_open_case",
        "source_board": "case_tracker",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price": row.get("entry_price", ""),
        "price_cents": row.get("entry_price_cents") or cents(row.get("entry_price")),
        "latest_bucket": row.get("latest_bucket", ""),
        "outcome_status": outcome,
        "execution_proof": proof,
        "reason": row.get("lesson", ""),
        "action": "вести до финального исхода",
        "event_url": row.get("event_url", ""),
    }


def from_scout(row: dict[str, str]) -> dict[str, Any] | None:
    side = row.get("side", "")
    if "BUY YES" not in side.upper() and "BUY NO" not in side.upper():
        return None
    status = row.get("scout_status", "")
    if status == "price_moved":
        paper_status = "scout_price_moved"
        priority = 4
        action = "закрыть как урок: цена/стакан ушли"
    elif status in {"win", "loss"}:
        paper_status = f"scout_{status}"
        priority = 3
        action = "занести в статистику SCOUT; не считать READY"
    else:
        paper_status = "scout_open"
        priority = 2
        action = "вести как SCOUT paper до исхода"
    return {
        "priority": priority,
        "paper_status": paper_status,
        "source_board": "scout_factory",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": side,
        "bucket": row.get("bucket", ""),
        "price": row.get("entry_price", ""),
        "price_cents": row.get("entry_price_cents") or cents(row.get("entry_price")),
        "latest_bucket": row.get("latest_bucket", ""),
        "outcome_status": row.get("scout_status") or "open",
        "execution_proof": "fill_depth_ok" if row.get("book_depth_usd") else "",
        "reason": (
            f"SCOUT factory: {row.get('hunt_type', '')}; "
            f"{row.get('weather_alignment', '')}; {row.get('weather_core', '')}; "
            f"lesson={row.get('lesson', '')}"
        ).strip("; "),
        "action": action,
        "event_url": row.get("event_url", ""),
    }


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    money_path = latest_file("weather_money_hunt_board_*.csv")
    case_path = latest_file("weather_case_outcome_tracker_*.csv")
    run_date = suffix_date(money_path or case_path)
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str, str]] = set()

    for row in read_csv(money_path):
        item = from_money(row)
        if item:
            add_row(rows, seen, item)

    for row in read_csv(case_path):
        item = from_case(row)
        if item:
            add_row(rows, seen, item)

    for row in read_csv(SCOUT_JOURNAL_CSV):
        item = from_scout(row)
        if item:
            add_row(rows, seen, item)

    attach_capture(rows)
    rows = apply_profit_gate(rows)
    rows.sort(key=lambda row: (int(row.get("priority") or 9), row.get("city", ""), row.get("bucket", "")))
    counts = Counter(row["paper_status"] for row in rows)
    proof_count = sum(1 for row in rows if row.get("execution_proof") == "fill_depth_ok")
    summary = {
        "generated_at_utc": now_utc(),
        "run_date": run_date,
        "paper_deals_open": len(rows),
        "by_status": dict(counts),
        "with_execution_proof": proof_count,
        "real_money": "OFF",
        "rule": "paper harvest only; no orders without Tony manual confirmation",
        "source_files": {
            "money_hunt": str(money_path) if money_path else "",
            "case_tracker": str(case_path) if case_path else "",
        },
    }
    return rows, summary, run_date


def write_md(path: Path, rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Paper Harvest - {summary['run_date']}",
        "",
        "Это доска добычи бумажных сделок. Реальные деньги выключены.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- открытых paper-сделок: `{summary['paper_deals_open']}`",
        f"- со стаканом/fill proof: `{summary['with_execution_proof']}`",
        f"- статусы: `{summary['by_status']}`",
        "- real money: `OFF`",
        "",
        "| # | Status | City | Side | Bucket | Price | Latest | Outcome | Proof | Action |",
        "|---:|---|---|---|---:|---:|---:|---|---|---|",
    ]
    for idx, row in enumerate(rows, 1):
        lines.append(
            "| {idx} | `{status}` | {city} | {side} | {bucket} | {price} | {latest} | `{outcome}` | {proof} | {action} |".format(
                idx=idx,
                status=row.get("paper_status", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                price=row.get("price_cents") or row.get("price", ""),
                latest=row.get("latest_bucket", ""),
                outcome=row.get("outcome_status", ""),
                proof=row.get("execution_proof", ""),
                action=row.get("action", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "Эти строки можно вести как paper. Деньги не включаются автоматически.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary, run_date = build_rows()
    out_csv = OUT / f"weather_paper_harvest_board_{run_date}.csv"
    out_json = OUT / f"weather_paper_harvest_board_{run_date}.json"
    out_md = OUT / f"weather_paper_harvest_board_{run_date}.md"
    write_csv(out_csv, rows)
    write_json(out_json, {"summary": summary, "rows": rows})
    write_md(out_md, rows, summary)
    print(out_md)
    print(out_csv)
    print(out_json)


if __name__ == "__main__":
    main()
