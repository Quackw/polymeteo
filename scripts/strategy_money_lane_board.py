#!/usr/bin/env python3
"""Split strategies into money, paper, and quarantine lanes.

Read-only. This board does not delete strategies and does not change live/risk
state. It separates profitable strategy shapes from toxic/research shapes so
money review can focus on what works while weak strategies keep learning in a
quarantine/research lane.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PNL_JSON = ANALYSIS_DIR / "paper_pnl_attribution_board.json"
INVENTORY_JSON = ANALYSIS_DIR / "strategy_inventory_quality_board.json"
TASK_JSON = ANALYSIS_DIR / "strategy_task_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "strategy_money_lane_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_money_lane_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_money_lane_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any], key: str = "rows") -> list[Mapping[str, Any]]:
    value = payload.get(key)
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def inventory_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("strategy") or ""): row for row in rows(payload) if row.get("strategy")}


def task_counts(payload: Mapping[str, Any]) -> dict[str, Counter[str]]:
    out: dict[str, Counter[str]] = {}
    for row in rows(payload):
        strategy = str(row.get("strategy") or "")
        task = str(row.get("task") or "")
        if strategy and task:
            out.setdefault(strategy, Counter())[task] += 1
    return out


def pnl_group_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("strategy_groups")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def lane_for(
    pnl: Mapping[str, Any],
    inventory: Mapping[str, Any],
    tasks: Counter[str],
) -> tuple[str, str, list[str]]:
    closed = safe_int(pnl.get("closed"))
    pnl_usd = safe_float(pnl.get("paper_pnl_usd"), 0.0) or 0.0
    win_rate = safe_float(pnl.get("win_rate"), 0.0) or 0.0
    roi = safe_float(pnl.get("roi_on_stake"), 0.0) or 0.0
    quality_status = str(inventory.get("strategy_quality_status") or "")
    blockers = [str(item) for item in inventory.get("blockers") or []]

    if closed >= 20 and pnl_usd > 0 and win_rate >= 0.55 and roi > 0:
        if quality_status in {"manual_micro_candidate", "manual_review_with_blockers", "paper_rehearsal", "watch_learning"}:
            return (
                "money_candidate_lane",
                "profitable in paper; keep only strict forward-clean/current-entry gates for money review",
                blockers,
            )
        return (
            "protective_paper_lane",
            "profitable but not connected enough to current strategy/core pipeline",
            blockers + ["needs_core_strategy_connection"],
        )
    if closed >= 5 and (pnl_usd < 0 or win_rate < 0.35):
        return (
            "quarantine_research_lane",
            "negative or weak win-rate; keep learning but block from money review",
            blockers + ["negative_paper_pnl_or_low_win_rate"],
        )
    if closed < 20:
        return (
            "paper_learning_lane",
            "not enough closed samples; continue simulation and closeout",
            blockers + ["needs_more_closed_samples"],
        )
    if tasks.get("repair_quote_exit_or_source") or "fresh_quote_capture_gap" in blockers:
        return (
            "repair_lane",
            "strategy has data/quote/source repair work before money classification",
            blockers,
        )
    return (
        "protective_paper_lane",
        "mixed results; keep in paper until segment filters isolate profitable shape",
        blockers,
    )


def build_payload(
    *,
    pnl_json: Path = PNL_JSON,
    inventory_json: Path = INVENTORY_JSON,
    task_json: Path = TASK_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    pnl_payload = read_json(pnl_json)
    inventory_payload = read_json(inventory_json)
    task_payload = read_json(task_json)
    inv = inventory_by_strategy(inventory_payload)
    tasks = task_counts(task_payload)

    out_rows: list[dict[str, Any]] = []
    for pnl in pnl_group_rows(pnl_payload):
        strategy = str(pnl.get("name") or "")
        if not strategy:
            continue
        inv_row = inv.get(strategy, {})
        lane, reason, blockers = lane_for(pnl, inv_row, tasks.get(strategy, Counter()))
        out_rows.append(
            {
                "lane": lane,
                "strategy": strategy,
                "reason": reason,
                "closed": pnl.get("closed"),
                "wins": pnl.get("wins"),
                "losses": pnl.get("losses"),
                "win_rate": pnl.get("win_rate"),
                "paper_pnl_usd": pnl.get("paper_pnl_usd"),
                "roi_on_stake": pnl.get("roi_on_stake"),
                "avg_entry_price": pnl.get("avg_entry_price"),
                "pnl_verdict": pnl.get("verdict"),
                "strategy_quality_status": inv_row.get("strategy_quality_status"),
                "strategy_score": inv_row.get("strategy_score"),
                "task_counts": dict(tasks.get(strategy, Counter())),
                "blockers": list(dict.fromkeys(blockers))[:12],
                "money_allowed_by_this_report": False,
                "real_orders_sent": 0,
                "live_flags_changed": False,
            }
        )

    order = {
        "money_candidate_lane": 0,
        "protective_paper_lane": 1,
        "paper_learning_lane": 2,
        "repair_lane": 3,
        "quarantine_research_lane": 4,
    }
    out_rows.sort(
        key=lambda row: (
            order.get(str(row.get("lane")), 9),
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            str(row.get("strategy") or ""),
        )
    )
    by_lane = Counter(str(row.get("lane")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_strategy_money_lane_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "strategies": len(out_rows),
            "by_lane": dict(by_lane),
            "money_candidate_strategies": [row["strategy"] for row in out_rows if row.get("lane") == "money_candidate_lane"],
            "quarantine_research_strategies": [row["strategy"] for row in out_rows if row.get("lane") == "quarantine_research_lane"],
            "top_money_candidates": [
                {
                    "strategy": row.get("strategy"),
                    "pnl": row.get("paper_pnl_usd"),
                    "win_rate": row.get("win_rate"),
                    "reason": row.get("reason"),
                }
                for row in out_rows
                if row.get("lane") == "money_candidate_lane"
            ][:8],
            "top_quarantine": [
                {
                    "strategy": row.get("strategy"),
                    "pnl": row.get("paper_pnl_usd"),
                    "win_rate": row.get("win_rate"),
                    "reason": row.get("reason"),
                }
                for row in out_rows
                if row.get("lane") == "quarantine_research_lane"
            ][:8],
        },
        "rows": out_rows,
        "source_paths": {
            "pnl_json": str(pnl_json),
            "inventory_json": str(inventory_json),
            "task_json": str(task_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Money Lane Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only lane split**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Strategies: **{summary.get('strategies')}**",
        f"- By lane: `{summary.get('by_lane')}`",
        f"- Money candidates: `{summary.get('money_candidate_strategies')}`",
        f"- Quarantine/research: `{summary.get('quarantine_research_strategies')}`",
        "",
        "| Lane | Strategy | Closed | W/L | Win rate | PnL | ROI | Reason |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        win_rate = row.get("win_rate")
        lines.append(
            f"| {row.get('lane')} | `{row.get('strategy')}` | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses')} | "
            f"{'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | "
            f"{row.get('paper_pnl_usd')} | {row.get('roi_on_stake')} | {row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "lane",
    "strategy",
    "closed",
    "wins",
    "losses",
    "win_rate",
    "paper_pnl_usd",
    "roi_on_stake",
    "avg_entry_price",
    "pnl_verdict",
    "strategy_quality_status",
    "strategy_score",
    "reason",
    "blockers",
]


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_strategy_money_lane_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> None:
    payload = run_strategy_money_lane_board()
    summary = payload["summary"]
    print(
        "strategy_money_lane_board "
        f"strategies={summary['strategies']} "
        f"by_lane={summary['by_lane']} "
        f"money={summary['money_candidate_strategies']} "
        f"quarantine={summary['quarantine_research_strategies']}"
    )


if __name__ == "__main__":
    main()
