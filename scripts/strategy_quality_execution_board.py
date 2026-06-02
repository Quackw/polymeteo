#!/usr/bin/env python3
"""Concrete execution board for strategy-quality work.

Read-only. Converts quote/exit bridge audit and strategy registry into a
prioritized queue: which strategies need live quote capture, which need
historical quarantine, and which are ready for filter review.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BRIDGE_JSON = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.json"
REGISTRY_JSON = ANALYSIS_DIR / "strategy_registry_status.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_quality_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_quality_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_quality_execution_board.csv"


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


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def safe_int(value: Any) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def registry_by_family(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        family = str(row.get("family") or row.get("strategy") or "")
        if family:
            out[family] = row
    return out


def normalize_family(strategy: str) -> str:
    if "printed_bucket" in strategy or "bucket_flip" in strategy or "neighbor_bucket" in strategy:
        return "yes_lag"
    if "yes_lp" in strategy or "ladder_hot" in strategy:
        return "yes_ladder"
    if "upper" in strategy:
        return "upper_no"
    return strategy


def action_for(row: Mapping[str, Any]) -> tuple[str, str]:
    bridge = str(row.get("bridge_action") or "")
    if bridge == "repair_live_quote_capture":
        return "repair_live_quote_capture", "ensure fresh quote sequences are written for every open plan"
    if bridge == "historical_quote_backfill_or_quarantine":
        return "quarantine_legacy_or_backfill", "do not use legacy missing-quote plans as money proof"
    if bridge == "ready_for_strategy_filter_review":
        return "strategy_filter_review", "evaluate city/hour/bucket filters for promotion"
    if bridge == "collect_more_closed_exits":
        return "collect_closed_exits", "keep paper/live rehearsal until closed sample is large enough"
    return "research_only", str(row.get("bridge_reason") or "keep in research")


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    registry = registry_by_family(read_json(REGISTRY_JSON))
    out_rows = []
    for row in rows(read_json(BRIDGE_JSON)):
        action, detail = action_for(row)
        family = normalize_family(str(row.get("strategy") or ""))
        reg = registry.get(family, {})
        out_rows.append(
            {
                "action": action,
                "action_detail": detail,
                "strategy": row.get("strategy"),
                "family": family,
                "registry_status": reg.get("status"),
                "promotion_verdict": reg.get("promotion_verdict"),
                "rows": row.get("rows"),
                "closed": row.get("closed"),
                "pending": row.get("pending"),
                "wins": row.get("wins"),
                "losses_or_flat": row.get("losses_or_flat"),
                "missing_quote_rows": row.get("missing_quote_rows"),
                "fresh_missing_quote_rows": row.get("fresh_missing_quote_rows"),
                "legacy_missing_quote_rows": row.get("legacy_missing_quote_rows"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "win_rate_closed": row.get("win_rate_closed"),
                "bridge_reason": row.get("bridge_reason"),
                "money_allowed_by_this_report": False,
            }
        )
    order = {
        "repair_live_quote_capture": 0,
        "strategy_filter_review": 1,
        "collect_closed_exits": 2,
        "quarantine_legacy_or_backfill": 3,
        "research_only": 4,
    }
    out_rows.sort(
        key=lambda row: (
            order.get(str(row.get("action")), 9),
            -safe_int(row.get("fresh_missing_quote_rows")),
            -safe_int(row.get("closed")),
            str(row.get("strategy") or ""),
        )
    )
    by_action = Counter(str(row.get("action")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_quality_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_action": dict(by_action),
            "fresh_missing_quote_rows": sum(safe_int(row.get("fresh_missing_quote_rows")) for row in out_rows),
            "legacy_missing_quote_rows": sum(safe_int(row.get("legacy_missing_quote_rows")) for row in out_rows),
            "top_repairs": [
                {
                    "strategy": row.get("strategy"),
                    "action": row.get("action"),
                    "fresh_missing": row.get("fresh_missing_quote_rows"),
                    "closed": row.get("closed"),
                    "pnl": row.get("paper_pnl_usd"),
                }
                for row in out_rows[:6]
            ],
        },
        "rows": out_rows,
        "source_paths": {"bridge_json": str(BRIDGE_JSON), "registry_json": str(REGISTRY_JSON)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Quality Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By action: `{s.get('by_action')}`",
        f"- Fresh missing quote rows: **{s.get('fresh_missing_quote_rows')}**",
        f"- Legacy missing quote rows: **{s.get('legacy_missing_quote_rows')}**",
        "",
        "| Action | Strategy | Family | Status | Closed | Pending | Fresh missing | Legacy missing | PnL | Detail |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {action} | {strategy} | {family} | {status} | {closed} | {pending} | {fresh} | {legacy} | {pnl} | {detail} |".format(
                    action=row.get("action"),
                    strategy=row.get("strategy"),
                    family=row.get("family"),
                    status=row.get("registry_status") or "—",
                    closed=row.get("closed"),
                    pending=row.get("pending"),
                    fresh=row.get("fresh_missing_quote_rows"),
                    legacy=row.get("legacy_missing_quote_rows"),
                    pnl=row.get("paper_pnl_usd"),
                    detail=row.get("action_detail"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "action",
    "strategy",
    "family",
    "registry_status",
    "closed",
    "pending",
    "wins",
    "losses_or_flat",
    "fresh_missing_quote_rows",
    "legacy_missing_quote_rows",
    "paper_pnl_usd",
    "action_detail",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_strategy_quality_execution_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_strategy_quality_execution_board()
    s = payload["summary"]
    print(
        "strategy_quality_execution_board "
        f"rows={s['rows']} fresh_missing={s['fresh_missing_quote_rows']} legacy_missing={s['legacy_missing_quote_rows']}"
    )


if __name__ == "__main__":
    main()
