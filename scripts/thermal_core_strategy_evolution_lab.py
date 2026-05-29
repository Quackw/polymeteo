#!/usr/bin/env python3
"""Recommend next strategy mutations from bridge and scoreboard evidence.

Read-only. This is not a promotion switch. It says which strategy branches
deserve v2 shadow work, which need historical backfill, and which should stay
research-only.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BRIDGE_JSON = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.json"
BUCKET_FLIP_SCOREBOARD_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.json"
YES_SUBTYPE_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_subtype_audit.json"
PATTERN_INVENTORY_JSON = ANALYSIS_DIR / "thermal_core_pattern_inventory_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_strategy_evolution_lab.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_strategy_evolution_lab.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_strategy_evolution_lab.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Any, key: str = "rows") -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get(key), list):
        return [row for row in payload[key] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def bridge_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return rows(payload)


def bucket_family_rows(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    family_rows = payload.get("family_rows") if isinstance(payload.get("family_rows"), list) else []
    output: dict[str, Mapping[str, Any]] = {}
    for row in family_rows:
        if isinstance(row, Mapping) and row.get("name"):
            output[str(row["name"])] = row
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    perf = summary.get("performance_by_strategy_family") if isinstance(summary.get("performance_by_strategy_family"), Mapping) else {}
    for name, row in perf.items():
        if isinstance(row, Mapping):
            output.setdefault(str(name), row)
    return output


def candidate_from_bridge(row: Mapping[str, Any]) -> Dict[str, Any]:
    strategy = str(row.get("strategy") or "unknown")
    action = str(row.get("bridge_action") or "")
    if action == "historical_quote_backfill_or_quarantine":
        mutation = "v2_restart_with_clean_quote_journal"
        priority = 70 if str(row.get("report")) == "yes_lp_exit_monitor" else 60
        reason = "legacy plans cannot prove exit path; restart branch with clean snapshots"
        live_policy = "paper_only"
    elif action == "ready_for_strategy_filter_review":
        mutation = "filter_review"
        priority = 85
        reason = "quote bridge is healthy; inspect filters and city slices"
        live_policy = "shadow_only"
    elif action == "collect_more_closed_exits":
        mutation = "collect_more"
        priority = 50
        reason = "not enough closed exits for a decision"
        live_policy = "paper_only"
    else:
        mutation = "repair_or_hold"
        priority = 40
        reason = str(row.get("bridge_reason") or "needs repair")
        live_policy = "paper_only"
    return {
        "strategy": strategy,
        "source_report": row.get("report"),
        "mutation": mutation,
        "priority": priority,
        "closed": row.get("closed"),
        "wins": row.get("wins"),
        "losses_or_flat": row.get("losses_or_flat"),
        "pending": row.get("pending"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "live_policy": live_policy,
        "reason": reason,
        "next_action": next_action(strategy, mutation),
    }


def next_action(strategy: str, mutation: str) -> str:
    if mutation == "v2_restart_with_clean_quote_journal":
        return f"start {strategy} v2 shadow entries only from fresh hub snapshots"
    if mutation == "filter_review":
        return f"slice {strategy} by city/time/price and keep only positive filters"
    if mutation == "collect_more":
        return f"collect more closed {strategy} paper exits before judging"
    return f"keep {strategy} out of live until bridge repair is done"


def bucket_score_adjustment(candidate: Dict[str, Any], family_rows: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    strategy = str(candidate.get("strategy") or "")
    family = family_rows.get(strategy)
    if not family:
        return candidate
    pnl = safe_float(family.get("paper_pnl_usd"))
    win_rate = safe_float(family.get("win_rate_closed"), -1.0)
    closed = int(safe_float(family.get("closed"), 0.0))
    candidate = dict(candidate)
    candidate["scoreboard_closed"] = closed
    candidate["scoreboard_win_rate_closed"] = win_rate if win_rate >= 0 else None
    candidate["scoreboard_paper_pnl_usd"] = pnl
    if pnl <= 0 and closed >= 20:
        candidate["mutation"] = "tighten_filters_before_more_entries"
        candidate["priority"] = min(int(candidate.get("priority") or 0), 55)
        candidate["live_policy"] = "research_only"
        candidate["reason"] = "scoreboard is not positive enough for expansion"
        candidate["next_action"] = f"quarantine weak {strategy} slices and search city/time filters"
    elif pnl > 0 and win_rate >= 0.55 and closed >= 20:
        candidate["priority"] = max(int(candidate.get("priority") or 0), 90)
        candidate["reason"] = "scoreboard supports focused filter review"
    return candidate


def build_payload(
    *,
    bridge_json: Path = BRIDGE_JSON,
    bucket_flip_scoreboard_json: Path = BUCKET_FLIP_SCOREBOARD_JSON,
    yes_subtype_json: Path = YES_SUBTYPE_JSON,
    pattern_inventory_json: Path = PATTERN_INVENTORY_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    bridge = read_json(bridge_json, {})
    bucket = read_json(bucket_flip_scoreboard_json, {})
    _yes = read_json(yes_subtype_json, {})
    _patterns = read_json(pattern_inventory_json, {})
    family_rows = bucket_family_rows(bucket if isinstance(bucket, Mapping) else {})
    evolution_rows = [
        bucket_score_adjustment(candidate_from_bridge(row), family_rows)
        for row in bridge_rows(bridge if isinstance(bridge, Mapping) else {})
    ]
    evolution_rows.sort(key=lambda row: (-int(row.get("priority") or 0), str(row.get("strategy") or "")))
    mutations = Counter(str(row.get("mutation")) for row in evolution_rows)
    policies = Counter(str(row.get("live_policy")) for row in evolution_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_strategy_evolution_lab",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "quote_exit_bridge_audit": str(bridge_json),
            "bucket_flip_scoreboard": str(bucket_flip_scoreboard_json),
            "yes_subtype_audit": str(yes_subtype_json),
            "pattern_inventory": str(pattern_inventory_json),
        },
        "summary": {
            "strategies": len(evolution_rows),
            "by_mutation": dict(mutations),
            "by_live_policy": dict(policies),
            "top_v2_restarts": [
                row.get("strategy")
                for row in evolution_rows
                if row.get("mutation") == "v2_restart_with_clean_quote_journal"
            ][:10],
            "top_filter_reviews": [
                row.get("strategy") for row in evolution_rows if row.get("mutation") == "filter_review"
            ][:10],
            "research_only": [
                row.get("strategy") for row in evolution_rows if row.get("live_policy") == "research_only"
            ][:10],
        },
        "rows": evolution_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Strategy Evolution Lab",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only mutation plan. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Strategies: **{summary.get('strategies')}**",
        f"- Mutations: `{summary.get('by_mutation')}`",
        f"- Live policy: `{summary.get('by_live_policy')}`",
        f"- V2 restarts: `{summary.get('top_v2_restarts')}`",
        f"- Filter reviews: `{summary.get('top_filter_reviews')}`",
        "",
        "| Priority | Strategy | Mutation | Policy | Closed | W/L | PnL | Reason | Next action |",
        "|---:|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('priority')} | {row.get('strategy')} | {row.get('mutation')} | "
            f"{row.get('live_policy')} | {row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('reason')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "priority",
    "strategy",
    "source_report",
    "mutation",
    "live_policy",
    "closed",
    "wins",
    "losses_or_flat",
    "pending",
    "paper_pnl_usd",
    "scoreboard_closed",
    "scoreboard_win_rate_closed",
    "scoreboard_paper_pnl_usd",
    "reason",
    "next_action",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_strategy_evolution_lab(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_strategy_evolution_lab()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_strategy_evolution_lab "
        f"mutations={summary.get('by_mutation')} "
        f"v2={summary.get('top_v2_restarts')} "
        f"filter={summary.get('top_filter_reviews')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
