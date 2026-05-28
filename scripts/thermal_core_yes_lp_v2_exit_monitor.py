#!/usr/bin/env python3
"""Close out isolated YES-LP v2 shadow-lab plans.

This is a paper-only monitor for the v2 ledger.  It shares the proven
target/stop/timeout mechanics with the legacy YES-LP exit monitor, but keeps
reports, quote snapshots, and statistics separate.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_yes_lp_exit_monitor import (  # noqa: E402
    CONNECTION_QUOTE_CACHE_JSON,
    CORRIDOR_JSON,
    TOPOLOGY_JSON,
    build_payload as build_legacy_exit_payload,
    read_jsonl,
    safe_float,
    write_json,
)


REPORT_DIR = BASE_DIR / "reports" / "analysis"
V2_PLANS_JSONL = data_file("thermal_core_yes_lp_v2_shadow_lab_plans.jsonl")
V2_QUOTE_SNAPSHOTS_JSONL = data_file("thermal_core_yes_lp_v2_quote_snapshots.jsonl")
OUTPUT_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_exit_monitor.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_yes_lp_v2_exit_monitor.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_yes_lp_v2_exit_monitor.csv"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def enrich_rows_with_v2_plan_fields(
    rows: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    by_key = {str(plan.get("plan_key") or ""): plan for plan in plans}
    output: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        plan = by_key.get(str(row.get("plan_key") or ""), {})
        item.update(
            {
                "v2_shadow_lab": plan.get("v2_shadow_lab", True),
                "source_plan_key": plan.get("source_plan_key"),
                "source_base_plan_key": plan.get("source_base_plan_key"),
                "source_yes_lp_permission": plan.get("source_yes_lp_permission"),
                "source_yes_lp_reason": plan.get("source_yes_lp_reason"),
                "source_evidence_lane": plan.get("source_evidence_lane"),
                "research_band_verdict": plan.get("research_band_verdict"),
                "research_band_reason": plan.get("research_band_reason"),
                "research_band_closed": plan.get("research_band_closed"),
                "research_band_win_rate_closed": plan.get("research_band_win_rate_closed"),
                "research_band_paper_pnl_usd": plan.get("research_band_paper_pnl_usd"),
                "research_band_median_return_pct": plan.get("research_band_median_return_pct"),
                "real_polymarket_order_sent": plan.get("real_polymarket_order_sent", False),
                "live_flags_changed": plan.get("live_flags_changed", False),
            }
        )
        output.append(item)
    return output


def v2_summary(rows: Sequence[Mapping[str, Any]], base_summary: Mapping[str, Any]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    winners = [
        row
        for row in closed
        if safe_float(row.get("paper_pnl_usd"), 0.0) is not None and (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0
    ]
    losers = [
        row
        for row in closed
        if safe_float(row.get("paper_pnl_usd"), 0.0) is not None and (safe_float(row.get("paper_pnl_usd")) or 0.0) <= 0
    ]
    summary = dict(base_summary)
    summary.update(
        {
            "v2_shadow_lab": True,
            "legacy_yes_lp_ledger_touched": False,
            "orders_placed": False,
            "live_flags_changed": False,
            "closed": len(closed),
            "pending": len(rows) - len(closed),
            "wins": len(winners),
            "losses_or_flat": len(losers),
            "win_rate_closed": round(len(winners) / len(closed), 4) if closed else None,
            "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4),
            "by_research_band_verdict": dict(
                Counter(str(row.get("research_band_verdict") or "unknown") for row in rows)
            ),
            "by_source_yes_lp_permission": dict(
                Counter(str(row.get("source_yes_lp_permission") or "unknown") for row in rows)
            ),
        }
    )
    return summary


def build_payload(
    *,
    plans_jsonl: Path = V2_PLANS_JSONL,
    quote_snapshots_jsonl: Path = V2_QUOTE_SNAPSHOTS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    generated_at_utc: str | None = None,
    append_quote_snapshots_enabled: bool = True,
) -> dict[str, Any]:
    plans = read_jsonl(plans_jsonl)
    base = build_legacy_exit_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=quote_snapshots_jsonl,
        corridor_json=corridor_json,
        connection_quote_cache_json=connection_quote_cache_json,
        topology_json=topology_json,
        generated_at_utc=generated_at_utc,
        append_quote_snapshots_enabled=append_quote_snapshots_enabled and bool(plans),
    )
    rows = enrich_rows_with_v2_plan_fields(base.get("rows") or [], plans)
    summary = v2_summary(rows, base.get("summary") if isinstance(base.get("summary"), Mapping) else {})
    source_paths = dict(base.get("source_paths") if isinstance(base.get("source_paths"), Mapping) else {})
    source_paths.update(
        {
            "v2_plans_jsonl": str(plans_jsonl),
            "v2_quote_snapshots_jsonl": str(quote_snapshots_jsonl),
            "legacy_yes_lp_plans_jsonl": None,
        }
    )
    return {
        **base,
        "mode": "thermal_core_yes_lp_v2_exit_monitor",
        "paper_only": True,
        "read_only": True,
        "source_paths": source_paths,
        "summary": summary,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP v2 Exit Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **isolated paper-only v2 exit monitor**. No orders, no live flags, no legacy YES-LP ledger writes.",
        "",
        "## Summary",
        "",
        f"- Plans: **{summary.get('plans')}**",
        f"- Closed / pending: **{summary.get('closed')} / {summary.get('pending')}**",
        f"- Wins / losses-or-flat: **{summary.get('wins')} / {summary.get('losses_or_flat')}**",
        f"- Closed win rate: **{summary.get('win_rate_closed')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- By exit status: `{summary.get('by_exit_status')}`",
        f"- By research band: `{summary.get('by_research_band_verdict')}`",
        f"- By source permission: `{summary.get('by_source_yes_lp_permission')}`",
        f"- Quote matches: current={summary.get('current_corridor_matches')} snapshot={summary.get('quote_snapshot_matches')} missing={summary.get('missing_quote_rows')}",
        "",
        "| Status | Strategy | Band | City | Bucket | Entry | Current | Target | Stop | PnL | Source permission | Reason |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('exit_status')} | {row.get('strategy')} | {row.get('research_band_verdict')} | "
            f"{row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('entry_price')} | {row.get('current_yes_price')} | {row.get('target_exit_price')} | "
            f"{row.get('stop_price')} | {row.get('paper_pnl_usd')} | {row.get('source_yes_lp_permission')} | "
            f"{row.get('exit_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "exit_status",
            "strategy",
            "promotion_class",
            "entry_policy",
            "evidence_lane",
            "research_band_verdict",
            "research_band_closed",
            "research_band_win_rate_closed",
            "research_band_paper_pnl_usd",
            "research_band_median_return_pct",
            "source_yes_lp_permission",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "market_unit",
            "entry_price",
            "current_yes_price",
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "paper_pnl_usd",
            "paper_return_pct",
            "exit_reason",
            "quote_found",
            "quote_match_source",
            "source_plan_key",
            "plan_key",
        ],
    )


def run_thermal_core_yes_lp_v2_exit_monitor(
    *,
    plans_jsonl: Path = V2_PLANS_JSONL,
    quote_snapshots_jsonl: Path = V2_QUOTE_SNAPSHOTS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=quote_snapshots_jsonl,
        corridor_json=corridor_json,
        connection_quote_cache_json=connection_quote_cache_json,
        topology_json=topology_json,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_v2_exit_monitor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_v2_exit_monitor "
        f"plans={summary.get('plans')} "
        f"closed={summary.get('closed')} "
        f"pending={summary.get('pending')} "
        f"wins={summary.get('wins')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
