#!/usr/bin/env python3
"""Summarize the causal Adjacent Exclusion Pair paper cohort."""

from __future__ import annotations

import argparse
import json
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
CANONICAL_ARBITER = re.compile(r"weather_strategy_arbiter_\d{4}-\d{2}-\d{2}\.json")


def read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def build(out: Path) -> dict[str, Any]:
    cases: dict[str, dict[str, Any]] = {}
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        if not CANONICAL_ARBITER.fullmatch(path.name):
            continue
        for row in read(path).get("rows", []):
            if (
                isinstance(row, dict)
                and row.get("mode") == "ADJACENT_EXCLUSION_PAIR"
                and row.get("shadow_permission") == "SHADOW_PAPER_ONLY"
                and row.get("signal_key")
            ):
                cases[str(row["signal_key"])] = row

    rows = sorted(cases.values(), key=lambda row: str(row.get("opened_at_utc")))
    rows = apply_settlements(rows, out)
    invalid_pre_entry_closes = []
    closed = []
    for row in rows:
        if row.get("status") not in {"paper_tp_closed", "settled_win", "settled_loss"}:
            continue
        opened = parse_time(row.get("opened_at_utc"))
        closed_at = parse_time(row.get("tp_25_first_hit_at_utc") or row.get("settled_at_utc"))
        if opened and closed_at and closed_at < opened:
            invalid_pre_entry_closes.append(row)
        else:
            closed.append(row)
    realized = [float(row.get("paper_realized_pnl_usd") or 0) for row in closed]
    open_rows = [row for row in rows if row not in closed and row not in invalid_pre_entry_closes]
    open_marks = [
        float(row["latest_executable_pnl_usd"])
        for row in open_rows if row.get("latest_executable_pnl_usd") is not None
    ]
    open_entry_cash = sum(float(row.get("entry_cost_usd") or 10) for row in open_rows)
    durations = []
    for row in closed:
        if row.get("status") != "paper_tp_closed":
            continue
        opened = parse_time(row.get("opened_at_utc"))
        closed_at = parse_time(row.get("tp_25_first_hit_at_utc"))
        if opened and closed_at:
            durations.append((closed_at - opened).total_seconds() / 60)
    total = round(sum(realized), 6)
    best_winner = max([value for value in realized if value > 0], default=0.0)
    without_best = round(total - best_winner, 6)
    marked_total = round(total + sum(open_marks), 6)
    conservative_total = round(total - open_entry_cash, 6)
    conservative_without_best = round(conservative_total - best_winner, 6)
    capped_realized = [
        min(float(row.get("paper_realized_pnl_usd") or 0), float(row.get("entry_cost_usd") or 10) * 0.25)
        for row in closed
    ]
    capped_conservative = round(sum(capped_realized) - open_entry_cash, 6)
    capped_best = max([value for value in capped_realized if value > 0], default=0.0)
    capped_conservative_without_best = round(capped_conservative - capped_best, 6)
    days = {str(row.get("date")) for row in rows if row.get("date")}
    cities = {str(row.get("station") or row.get("city")) for row in rows}
    ready = (
        len(rows) >= 10 and len(days) >= 5 and len(cities) >= 5
        and capped_conservative > 0 and capped_conservative_without_best > 0
        and not invalid_pre_entry_closes
    )
    return {
        "schema_version": 2,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "strategy": "ADJACENT_EXCLUSION_PAIR",
        "cases": len(rows),
        "closed": len(closed),
        "invalid_pre_entry_closes": len(invalid_pre_entry_closes),
        "open": len(open_rows),
        "open_with_executable_mark": len(open_marks),
        "open_entry_cash_usd": round(open_entry_cash, 6),
        "winning_closes": sum(value > 0 for value in realized),
        "losing_closes": sum(value <= 0 for value in realized),
        "independent_days": len(days),
        "cities": len(cities),
        "realized_net_pnl_usd": total,
        "realized_net_pnl_without_best_usd": without_best,
        "marked_pnl_usd": marked_total,
        "conservative_all_open_lose_usd": conservative_total,
        "conservative_without_best_usd": conservative_without_best,
        "tp25_capped_conservative_usd": capped_conservative,
        "tp25_capped_conservative_without_best_usd": capped_conservative_without_best,
        "median_minutes_to_tp": round(median(durations), 2) if durations else None,
        "ready_for_live_review": ready,
        "remaining": {
            "cases": max(0, 10 - len(rows)),
            "days": max(0, 5 - len(days)),
            "cities": max(0, 5 - len(cities)),
        },
        "rows": rows,
        "policy": "paper cohort only; executable books and fees required; no Telegram or orders",
    }


def write(report: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "adjacent_exclusion_pair_scorecard.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# Adjacent Exclusion Pair Scorecard", "",
        f"- cases: `{report['cases']}`",
        f"- closed: `{report['closed']}`",
        f"- invalid pre-entry closes excluded: `{report['invalid_pre_entry_closes']}`",
        f"- independent days: `{report['independent_days']}`",
        f"- cities: `{report['cities']}`",
        f"- realized net PnL: `${report['realized_net_pnl_usd']}`",
        f"- net PnL without best: `${report['realized_net_pnl_without_best_usd']}`",
        f"- marked PnL including available open marks: `${report['marked_pnl_usd']}`",
        f"- conservative all-open-lose PnL: `${report['conservative_all_open_lose_usd']}`",
        f"- TP25-capped conservative PnL: `${report['tp25_capped_conservative_usd']}`",
        f"- TP25-capped conservative without best: `${report['tp25_capped_conservative_without_best_usd']}`",
        f"- ready for live review: `{report['ready_for_live_review']}`", "",
        "| Date | City | Current excluded | Next YES | Unit cost | Net PnL | Status |", "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in report["rows"]:
        lines.append(
            f"| {row.get('date')} | {row.get('city')} | {row.get('excluded_bucket_c')} | {row.get('target_bucket_c')} | "
            f"{(row.get('entry_pair_10usd') or {}).get('unit_cost')} | {row.get('paper_realized_pnl_usd')} | {row.get('status')} |"
        )
    lines += ["", "Paper/shadow only. No Telegram messages or orders.", ""]
    (out / "adjacent_exclusion_pair_scorecard.md").write_text("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    report = build(args.outputs)
    write(report, args.outputs)
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
