#!/usr/bin/env python3
"""Track the prospective Fact Confirmed Pair paper cohort."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pair_settlement import apply_settlements


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TARGET_CASES = 15
TARGET_DAYS = 5
TARGET_CITIES = 5
CANONICAL = re.compile(r"weather_strategy_arbiter_\d{4}-\d{2}-\d{2}\.json")


def read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def build(out: Path) -> dict[str, Any]:
    cases: dict[str, dict[str, Any]] = {}
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        if not CANONICAL.fullmatch(path.name):
            continue
        for row in read(path).get("rows", []):
            if (
                isinstance(row, dict)
                and row.get("mode") == "FACT_CONFIRMED_PAIR"
                and row.get("shadow_permission") == "SHADOW_PAPER_ONLY"
                and row.get("signal_key")
            ):
                cases[str(row["signal_key"])] = row

    rows = sorted(cases.values(), key=lambda row: str(row.get("opened_at_utc")))
    rows = apply_settlements(rows, out)
    closed = [row for row in rows if row.get("status") in {"paper_tp_closed", "settled_win", "settled_loss"}]
    pnl = [float(row.get("paper_realized_pnl_usd") or 0) for row in closed]
    durations = []
    for row in closed:
        if row.get("status") != "paper_tp_closed":
            continue
        opened = parse_time(row.get("opened_at_utc"))
        closed_at = parse_time(row.get("tp_25_first_hit_at_utc"))
        if opened and closed_at:
            durations.append((closed_at - opened).total_seconds() / 60)
    days = {str(row.get("date")) for row in rows if row.get("date")}
    cities = {str(row.get("station") or row.get("city")) for row in rows}
    total = round(sum(pnl), 6)
    without_best = round(total - max(pnl), 6) if pnl else 0.0
    ready = (
        len(rows) >= TARGET_CASES and len(days) >= TARGET_DAYS and len(cities) >= TARGET_CITIES
        and total > 0 and without_best > 0
    )
    return {
        "schema_version": "fact_confirmed_pair_scorecard_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "strategy": "FACT_CONFIRMED_PAIR",
        "progress": f"{len(rows)}/{TARGET_CASES}",
        "cases": len(rows), "closed": len(closed), "open": len(rows) - len(closed),
        "wins": sum(value > 0 for value in pnl), "losses": sum(value <= 0 for value in pnl),
        "independent_days": len(days), "cities": len(cities),
        "realized_net_pnl_usd": total,
        "realized_net_pnl_without_best_usd": without_best,
        "median_minutes_to_tp": round(median(durations), 2) if durations else None,
        "ready_for_live_review": ready,
        "remaining": {
            "cases": max(0, TARGET_CASES - len(rows)),
            "days": max(0, TARGET_DAYS - len(days)),
            "cities": max(0, TARGET_CITIES - len(cities)),
        },
        "next_action": "Keep collecting prospective cases; review only after 15 cases across 5 days and 5 cities.",
        "rows": rows,
        "policy": "prospective paper only; synchronized executable pair; fees and depth; no Telegram or orders",
    }


def write(report: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "FACT_CONFIRMED_PAIR_SCORECARD.json"
    incoming = json_path.with_name(json_path.name + ".incoming")
    incoming.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(incoming, json_path)
    lines = [
        "# Fact Confirmed Pair: Prospective Scorecard", "",
        f"## Progress: {report['progress']}", "",
        f"- closed: `{report['closed']}` | open: `{report['open']}`",
        f"- days: `{report['independent_days']}/5` | cities: `{report['cities']}/5`",
        f"- proven PnL: `${report['realized_net_pnl_usd']}`",
        f"- PnL without best: `${report['realized_net_pnl_without_best_usd']}`",
        f"- ready for live review: `{report['ready_for_live_review']}`", "",
        "This is the strategy to remember: NO current bucket + YES next bucket after fact confirmation, remaining heat, and Herbie support.", "",
        "| Opened UTC | City | Pair | Cost | PnL | Status |", "|---|---|---|---:|---:|---|",
    ]
    for row in report["rows"]:
        pair = row.get("entry_pair_10usd") or {}
        lines.append(
            f"| {row.get('opened_at_utc')} | {row.get('city')} | NO {row.get('excluded_bucket_c')} + YES {row.get('target_bucket_c')} | "
            f"{pair.get('unit_cost')} | {row.get('paper_realized_pnl_usd')} | {row.get('status')} |"
        )
    (out / "FACT_CONFIRMED_PAIR_SCORECARD.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    report = build(args.outputs)
    write(report, args.outputs)
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
