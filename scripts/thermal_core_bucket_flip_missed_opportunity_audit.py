#!/usr/bin/env python3
"""Explain Bucket Flip paper entries, misses, and promotion blockers.

Read-only: no orders and no live flags. This report turns the Bucket Flip
history into an operator-facing map: what worked, what missed because it was
below the tradable floor, what is still pending, and what should remain shadow.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_bucket_flip_reporting import city_key, counter_dict, region_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PLANS_JSONL = data_file("thermal_core_bucket_flip_strategy_plans.jsonl")
MISSED_JSONL = data_file("thermal_core_bucket_flip_missed_entry_journal.jsonl")
EXIT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_missed_opportunity_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_missed_opportunity_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_missed_opportunity_audit.csv"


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


def read_jsonl(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def row_identity(row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("strategy") or ""),
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("side") or "").upper(),
        str(row.get("bucket_c") or ""),
    )


def exit_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def index_exit_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    indexed: dict[str, Mapping[str, Any]] = {}
    fallback: dict[tuple[str, str, str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = str(row.get("plan_key") or "")
        if key:
            indexed[key] = row
        fallback[row_identity(row)] = row
    for row in rows:
        key = str(row.get("plan_key") or "")
        if not key:
            indexed["|".join(row_identity(row))] = fallback[row_identity(row)]
    return indexed


def exit_for_plan(plan: Mapping[str, Any], indexed: Mapping[str, Mapping[str, Any]]) -> Mapping[str, Any]:
    key = str(plan.get("plan_key") or "")
    if key and key in indexed:
        return indexed[key]
    return indexed.get("|".join(row_identity(plan)), {})


def classify_plan(plan: Mapping[str, Any], exit_row: Mapping[str, Any]) -> tuple[str, str]:
    status = str(exit_row.get("exit_status") or exit_row.get("status") or "pending")
    pnl = safe_float(exit_row.get("paper_pnl_usd"))
    if status == "pending":
        return "keep_collecting_closeout", "paper plan is still pending; do not judge or promote yet"
    if status == "target_hit" or (pnl is not None and pnl > 0):
        return "possible_shadow_edge", "closed positive; needs more closed samples before promotion"
    if status == "stop_hit" or (pnl is not None and pnl <= 0):
        return "shadow_loss_or_flat", "closed loss/flat; keep shadow and inspect regime"
    return "needs_closeout_review", "closeout status is not decisive"


def classify_missed(row: Mapping[str, Any]) -> tuple[str, str]:
    reason = str(row.get("missed_reason") or "")
    if "entry_price_below_min" in reason:
        return "below_min_tick_learn_only", "market already moved below tradable floor; improve earlier detection, not live looseness"
    return "missed_reason_review", reason or "missed entry needs manual review"


def plan_rows(plans: Sequence[Mapping[str, Any]], exits: Mapping[str, Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for plan in plans:
        exit_row = exit_for_plan(plan, exits)
        recommendation, reason = classify_plan(plan, exit_row)
        icao = str(plan.get("icao") or "").upper()
        output.append(
            {
                "row_type": "paper_plan",
                "recommendation": recommendation,
                "recommendation_reason": reason,
                "strategy": plan.get("strategy"),
                "region": plan.get("region") or region_for_icao(icao),
                "city": plan.get("city"),
                "icao": icao,
                "local_date": plan.get("local_date"),
                "side": plan.get("side"),
                "bucket_c": plan.get("bucket_c"),
                "entry_price": plan.get("entry_price"),
                "target_exit_price": plan.get("target_exit_price"),
                "stop_price": plan.get("stop_price"),
                "exit_status": exit_row.get("exit_status") or exit_row.get("status") or "pending",
                "current_price": exit_row.get("current_price"),
                "paper_pnl_usd": exit_row.get("paper_pnl_usd"),
                "source_key": plan.get("plan_key"),
            }
        )
    return output


def missed_rows(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        recommendation, reason = classify_missed(row)
        icao = str(row.get("icao") or "").upper()
        output.append(
            {
                "row_type": "missed_entry",
                "recommendation": recommendation,
                "recommendation_reason": reason,
                "strategy": row.get("strategy"),
                "region": row.get("region") or region_for_icao(icao),
                "city": row.get("city"),
                "icao": icao,
                "local_date": row.get("local_date"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "entry_price": row.get("entry_price"),
                "target_exit_price": None,
                "stop_price": None,
                "exit_status": "missed",
                "current_price": None,
                "paper_pnl_usd": None,
                "source_key": row.get("missed_entry_key"),
            }
        )
    return output


def city_summaries(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[city_key(row)].append(row)
    output: list[Dict[str, Any]] = []
    for key, items in grouped.items():
        recs = Counter(str(row.get("recommendation") or "unknown") for row in items)
        pending = recs.get("keep_collecting_closeout", 0)
        losses = recs.get("shadow_loss_or_flat", 0)
        below_min = recs.get("below_min_tick_learn_only", 0)
        positives = recs.get("possible_shadow_edge", 0)
        if positives and not losses:
            action = "watch_for_promotion_after_more_closeouts"
        elif pending:
            action = "wait_for_pending_closeout"
        elif below_min:
            action = "improve_earlier_detection"
        elif losses:
            action = "keep_shadow_or_retire_regime"
        else:
            action = "collect_more"
        first = items[0]
        output.append(
            {
                "city_key": key,
                "city": first.get("city"),
                "icao": first.get("icao"),
                "region": first.get("region"),
                "rows": len(items),
                "paper_plans": sum(1 for row in items if row.get("row_type") == "paper_plan"),
                "missed_entries": sum(1 for row in items if row.get("row_type") == "missed_entry"),
                "by_recommendation": dict(recs),
                "recommended_action": action,
            }
        )
    output.sort(key=lambda row: (-int(row.get("rows") or 0), str(row.get("city_key") or "")))
    return output


def summarize(rows: Sequence[Mapping[str, Any]], cities: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    recs = Counter(str(row.get("recommendation") or "unknown") for row in rows)
    return {
        "rows": len(rows),
        "paper_plans": sum(1 for row in rows if row.get("row_type") == "paper_plan"),
        "missed_entries": sum(1 for row in rows if row.get("row_type") == "missed_entry"),
        "pending_plans": recs.get("keep_collecting_closeout", 0),
        "positive_closed": recs.get("possible_shadow_edge", 0),
        "loss_or_flat_closed": recs.get("shadow_loss_or_flat", 0),
        "below_min_tick": recs.get("below_min_tick_learn_only", 0),
        "by_recommendation": dict(recs),
        "by_strategy": counter_dict(rows, "strategy"),
        "by_region": counter_dict(rows, "region"),
        "city_actions": counter_dict(cities, "recommended_action"),
    }


def build_payload(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    missed_jsonl: Path = MISSED_JSONL,
    exit_json: Path = EXIT_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    plans = read_jsonl(plans_jsonl)
    missed = read_jsonl(missed_jsonl)
    exit_payload = read_json(exit_json, {})
    exits = index_exit_rows(exit_rows(exit_payload if isinstance(exit_payload, Mapping) else {}))
    rows = plan_rows(plans, exits) + missed_rows(missed)
    rows.sort(
        key=lambda row: (
            str(row.get("region") or ""),
            str(row.get("city") or ""),
            str(row.get("row_type") or ""),
            str(row.get("strategy") or ""),
        )
    )
    cities = city_summaries(rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_bucket_flip_missed_opportunity_audit",
        "read_only": True,
        "source_paths": {
            "plans_jsonl": str(plans_jsonl),
            "missed_entry_journal_jsonl": str(missed_jsonl),
            "exit_monitor": str(exit_json),
        },
        "summary": summarize(rows, cities),
        "city_summaries": cities,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip Missed Opportunity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only operator audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Paper plans: **{summary.get('paper_plans')}**",
        f"- Missed entries: **{summary.get('missed_entries')}**",
        f"- Pending plans: **{summary.get('pending_plans')}**",
        f"- Positive closed: **{summary.get('positive_closed')}**",
        f"- Loss/flat closed: **{summary.get('loss_or_flat_closed')}**",
        f"- Below min tick: **{summary.get('below_min_tick')}**",
        f"- By recommendation: `{summary.get('by_recommendation')}`",
        f"- City actions: `{summary.get('city_actions')}`",
        "",
        "## City Map",
        "",
        "| Action | City | Rows | Plans | Missed | Recommendation mix |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("city_summaries") or []:
        lines.append(
            f"| {row.get('recommended_action')} | {row.get('city')}/{row.get('icao')} | {row.get('rows')} | "
            f"{row.get('paper_plans')} | {row.get('missed_entries')} | `{row.get('by_recommendation')}` |"
        )
    lines.extend(
        [
            "",
            "## Detail Rows",
            "",
            "| Type | Recommendation | Strategy | Region | City | Side | Bucket | Entry | Exit | PnL | Reason |",
            "|---|---|---|---|---|---|---:|---:|---|---:|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('row_type')} | {row.get('recommendation')} | {row.get('strategy')} | {row.get('region')} | "
            f"{row.get('city')}/{row.get('icao')} | {row.get('side')} | {row.get('bucket_c')} | "
            f"{row.get('entry_price')} | {row.get('exit_status')} | {row.get('paper_pnl_usd')} | "
            f"{row.get('recommendation_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Operator Rule",
            "",
            "- `below_min_tick_learn_only` means the market was already below the executable floor; fix earlier detection/history, not live gates.",
            "- `keep_collecting_closeout` means the case is still evidence, not a decision.",
            "- `shadow_loss_or_flat` means no live promotion until the regime is separated or retired.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "row_type",
        "recommendation",
        "recommendation_reason",
        "strategy",
        "region",
        "city",
        "icao",
        "local_date",
        "side",
        "bucket_c",
        "entry_price",
        "target_exit_price",
        "stop_price",
        "exit_status",
        "current_price",
        "paper_pnl_usd",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_bucket_flip_missed_opportunity_audit(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    missed_jsonl: Path = MISSED_JSONL,
    exit_json: Path = EXIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(plans_jsonl=plans_jsonl, missed_jsonl=missed_jsonl, exit_json=exit_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_bucket_flip_missed_opportunity_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_bucket_flip_missed_opportunity_audit "
        f"rows={summary.get('rows')} "
        f"pending={summary.get('pending_plans')} "
        f"below_min={summary.get('below_min_tick')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
