#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

CASE_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
HARVEST_CSV = OUT / f"weather_paper_harvest_board_{RUN_DATE}.csv"
SCOUT_CSV = OUT / f"weather_scout_scorecard_{RUN_DATE}.csv"
MISSED_CSV = OUT / f"weather_missed_edge_board_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_strategy_scorecard_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_strategy_scorecard_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_strategy_scorecard_{RUN_DATE}.md"


STRATEGIES = [
    "cheap_yes_bottom",
    "preprint_yes",
    "source_lag",
    "dying_level_no",
    "upper_bucket_fade_no",
    "source_review",
    "other_watch",
]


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
    if value in (None, "", "None"):
        return None
    text = str(value).strip().replace(",", ".").replace("c", "").replace("%", "")
    try:
        return float(text)
    except ValueError:
        return None


def row_text(row: dict[str, str]) -> str:
    return " ".join(str(value or "") for value in row.values()).lower()


def strategy_for(row: dict[str, str]) -> str:
    text = row_text(row)
    lane = str(row.get("lane", "") or row.get("source", "") or row.get("source_board", "")).lower()
    side = str(row.get("side", "") or "").upper()
    price = fnum(row.get("entry_price") or row.get("price") or row.get("signal_price"))

    if "upper_bucket_fade_no" in text or "upper bucket fade" in text or "умирающего" in text:
        return "upper_bucket_fade_no"
    if "dying" in text and "no" in text:
        return "dying_level_no"
    if "source_lag" in text or "wu_shift" in text or "source-lag" in text:
        return "source_lag"
    if "source_review" in lane or "source-review" in text:
        return "source_review"
    if "preprint" in text or "pre-print" in text or "edge_acceleration" in text:
        return "preprint_yes"
    if side == "BUY YES" and price is not None and price <= 0.01:
        return "cheap_yes_bottom"
    if side == "BUY NO" and ("old bucket" in text or "dead" in text or "dying" in text):
        return "dying_level_no"
    return "other_watch"


def status_for(row: dict[str, str]) -> str:
    text = row_text(row)
    status = " ".join(
        str(row.get(key, "") or "")
        for key in (
            "outcome_status",
            "paper_status",
            "triage_status",
            "status",
            "result",
            "verdict",
            "execution_proof",
            "miss_type",
        )
    ).lower()
    normalized = (
        status.replace("-", "_")
        .replace("/", "_")
        .replace(",", " ")
        .replace(";", " ")
        .replace(":", " ")
    )
    tokens = {token.strip() for token in normalized.split() if token.strip()}
    if tokens & {"win", "won", "closed_win", "proof_win"}:
        return "win"
    if tokens & {"loss", "lost", "closed_loss", "proof_loss"}:
        return "loss"
    if "reject_price_moved" in status or "price_moved" in status or "ask_moved" in status:
        return "price_moved"
    if "miss" in status or "missed" in status or "late" in text:
        return "missed"
    if "open" in status or "watch" in status:
        return "open"
    return "review"


def proof_flag(row: dict[str, str]) -> bool:
    text = row_text(row)
    return any(token in text for token in ("fill_depth_ok", "execution_proof_only", "стакан снят", "book depth"))


def pnl_value(row: dict[str, str]) -> float:
    for field in ("pnl_per_1usd", "paper_pnl_per_1usd", "pnl_usd", "realistic_pnl_per_1usd"):
        value = fnum(row.get(field))
        if value is not None:
            return value
    return 0.0


def load_rows() -> list[dict[str, str]]:
    tagged: list[dict[str, str]] = []
    for source_name, path in [
        ("case_tracker", CASE_CSV),
        ("paper_harvest", HARVEST_CSV),
        ("scout_scorecard", SCOUT_CSV),
        ("missed_edge", MISSED_CSV),
    ]:
        for row in read_csv(path):
            item = dict(row)
            item["_scorecard_source"] = source_name
            tagged.append(item)
    return tagged


def build_rows(input_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {
        strategy: {
            "strategy": strategy,
            "total": 0,
            "open": 0,
            "win": 0,
            "loss": 0,
            "price_moved": 0,
            "missed": 0,
            "review": 0,
            "with_execution_proof": 0,
            "paper_pnl_per_1usd_sum": 0.0,
            "examples": [],
        }
        for strategy in STRATEGIES
    }

    seen: set[tuple[str, str, str, str, str, str]] = set()
    for row in input_rows:
        identity = (
            row.get("station", ""),
            row.get("date", ""),
            row.get("side", ""),
            row.get("bucket", ""),
            row.get("price", row.get("entry_price", "")),
            row.get("_scorecard_source", ""),
        )
        if identity in seen:
            continue
        seen.add(identity)

        strategy = strategy_for(row)
        status = status_for(row)
        bucket = buckets[strategy]
        bucket["total"] += 1
        bucket[status] = bucket.get(status, 0) + 1
        if proof_flag(row):
            bucket["with_execution_proof"] += 1
        bucket["paper_pnl_per_1usd_sum"] += pnl_value(row)
        if len(bucket["examples"]) < 4:
            city = row.get("city", "") or row.get("station", "")
            side = row.get("side", "")
            target = row.get("bucket", "")
            price = row.get("price_cents") or row.get("price") or row.get("entry_price", "")
            bucket["examples"].append(f"{city} {side} {target} {price}".strip())

    out: list[dict[str, Any]] = []
    for strategy in STRATEGIES:
        row = dict(buckets[strategy])
        row["paper_pnl_per_1usd_sum"] = round(float(row["paper_pnl_per_1usd_sum"]), 4)
        row["examples"] = "; ".join(row["examples"])
        if row["total"] == 0:
            row["note"] = "нет кейсов сегодня"
        elif row["win"] or row["loss"]:
            row["note"] = "есть закрытые исходы, смотреть качество proof"
        elif row["price_moved"] or row["missed"]:
            row["note"] = "видим edge поздно, ускорять стакан/погоду"
        else:
            row["note"] = "открытые paper/watch, ждём исход"
        out.append(row)
    return out


def write_md(rows: list[dict[str, Any]]) -> None:
    lines = [
        f"# Weather Strategy Scorecard - {RUN_DATE}",
        "",
        f"- generated UTC: `{now_utc()}`",
        "",
        "## Summary",
        "",
        "| Стратегия | Всего | Open | Win | Loss | Price moved | Missed | Proof | PnL/$1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| `{row['strategy']}` | {row['total']} | {row['open']} | {row['win']} | "
            f"{row['loss']} | {row['price_moved']} | {row['missed']} | "
            f"{row['with_execution_proof']} | {row['paper_pnl_per_1usd_sum']} |"
        )
    lines.extend(["", "## Notes", ""])
    for row in rows:
        if row["total"]:
            lines.append(f"- `{row['strategy']}`: {row['note']}. {row['examples']}")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    input_rows = load_rows()
    rows = build_rows(input_rows)
    fields = [
        "strategy",
        "total",
        "open",
        "win",
        "loss",
        "price_moved",
        "missed",
        "review",
        "with_execution_proof",
        "paper_pnl_per_1usd_sum",
        "examples",
        "note",
    ]
    write_csv(REPORT_CSV, rows, fields)
    REPORT_JSON.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_date": RUN_DATE,
                "generated_at_utc": now_utc(),
                "input_rows": len(input_rows),
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    write_md(rows)
    print(json.dumps({"status": "ok", "input_rows": len(input_rows), "strategies": len(rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
