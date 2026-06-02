#!/usr/bin/env python3
"""Audit why strategy exit/closeout evidence is not moving.

Read-only. This report separates fixable quote-continuity problems from old
plans that need historical quote backfill, and from strategies that simply do
not have enough closed evidence yet.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
YES_LP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"
BUCKET_FLIP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
PRINTED_EARLY_EXIT_JSON = ANALYSIS_DIR / "thermal_core_printed_bucket_early_exit_monitor.json"
UPPER_NO_EARLY_EXIT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.csv"

FRESH_PLAN_MAX_AGE_HOURS = 36
MIN_CLOSED_FOR_SIGNAL = 8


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


def report_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_date(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def is_missing_quote(row: Mapping[str, Any]) -> bool:
    return str(row.get("exit_status") or "") in {"pending_quote_missing", "pending_timeout_quote_missing"}


def is_closed(row: Mapping[str, Any]) -> bool:
    return bool(row.get("is_closed")) or str(row.get("exit_status") or "") in {"target_hit", "stop_hit", "timeout"}


def row_strategy(row: Mapping[str, Any], fallback: str) -> str:
    return str(row.get("strategy") or row.get("promotion_class") or row.get("thermal_core_label") or fallback)


def row_age_class(row: Mapping[str, Any], generated_dt: datetime) -> str:
    local_day = parse_date(row.get("local_date"))
    if local_day is not None and local_day < generated_dt.date():
        return "legacy"
    created = parse_dt(row.get("timestamp_utc"))
    if created is None:
        return "unknown_age"
    age = generated_dt - created
    return "fresh" if age <= timedelta(hours=FRESH_PLAN_MAX_AGE_HOURS) else "legacy"


def audit_group(
    *,
    report_name: str,
    rows: Sequence[Mapping[str, Any]],
    generated_dt: datetime,
    strategy_fallback: str,
) -> list[Dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row_strategy(row, strategy_fallback)].append(row)
    output: list[Dict[str, Any]] = []
    for strategy, items in sorted(grouped.items()):
        closed = [row for row in items if is_closed(row)]
        missing = [row for row in items if is_missing_quote(row)]
        fresh_missing = [row for row in missing if row_age_class(row, generated_dt) == "fresh"]
        legacy_missing = [row for row in missing if row_age_class(row, generated_dt) == "legacy"]
        pending = [row for row in items if not is_closed(row)]
        wins = [row for row in closed if safe_float(row.get("paper_pnl_usd")) > 0]
        losses = [row for row in closed if safe_float(row.get("paper_pnl_usd")) <= 0]
        if fresh_missing:
            bridge_action = "repair_live_quote_capture"
            bridge_reason = "fresh plans are missing quote sequences"
        elif legacy_missing:
            bridge_action = "historical_quote_backfill_or_quarantine"
            bridge_reason = "old plans predate reliable quote journal; do not use as live proof"
        elif len(closed) < MIN_CLOSED_FOR_SIGNAL:
            bridge_action = "collect_more_closed_exits"
            bridge_reason = f"closed sample too small: {len(closed)}<{MIN_CLOSED_FOR_SIGNAL}"
        elif losses and len(wins) <= len(losses):
            bridge_action = "tighten_or_keep_research"
            bridge_reason = "closed sample does not dominate losses"
        else:
            bridge_action = "ready_for_strategy_filter_review"
            bridge_reason = "quote bridge is not the main blocker"
        output.append(
            {
                "report": report_name,
                "strategy": strategy,
                "rows": len(items),
                "closed": len(closed),
                "pending": len(pending),
                "wins": len(wins),
                "losses_or_flat": len(losses),
                "missing_quote_rows": len(missing),
                "fresh_missing_quote_rows": len(fresh_missing),
                "legacy_missing_quote_rows": len(legacy_missing),
                "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
                "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd")) for row in closed), 4),
                "bridge_action": bridge_action,
                "bridge_reason": bridge_reason,
            }
        )
    return output


def build_payload(
    *,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    bucket_flip_exit_json: Path = BUCKET_FLIP_EXIT_JSON,
    printed_early_exit_json: Path = PRINTED_EARLY_EXIT_JSON,
    upper_no_early_exit_json: Path = UPPER_NO_EARLY_EXIT_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_dt(generated) or datetime.now(timezone.utc)
    sources = [
        ("yes_lp_exit_monitor", yes_lp_exit_json, "yes_lp"),
        ("bucket_flip_exit_monitor", bucket_flip_exit_json, "bucket_flip"),
        ("printed_bucket_early_exit_monitor", printed_early_exit_json, "printed_bucket_market_lag_early"),
        ("upper_no_early_exit_monitor", upper_no_early_exit_json, "upper_bucket_NO_lag_early"),
    ]
    rows: list[Dict[str, Any]] = []
    for report_name, path, fallback in sources:
        payload = read_json(path, {})
        rows.extend(
            audit_group(
                report_name=report_name,
                rows=report_rows(payload),
                generated_dt=generated_dt,
                strategy_fallback=fallback,
            )
        )
    actions = Counter(str(row.get("bridge_action")) for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_quote_exit_bridge_audit",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "policy": {
            "fresh_plan_max_age_hours": FRESH_PLAN_MAX_AGE_HOURS,
            "min_closed_for_signal": MIN_CLOSED_FOR_SIGNAL,
        },
        "source_paths": {
            "yes_lp_exit_monitor": str(yes_lp_exit_json),
            "bucket_flip_exit_monitor": str(bucket_flip_exit_json),
            "printed_bucket_early_exit_monitor": str(printed_early_exit_json),
            "upper_no_early_exit_monitor": str(upper_no_early_exit_json),
        },
        "summary": {
            "strategies_checked": len(rows),
            "by_bridge_action": dict(actions),
            "fresh_missing_quote_rows": sum(int(row.get("fresh_missing_quote_rows") or 0) for row in rows),
            "legacy_missing_quote_rows": sum(int(row.get("legacy_missing_quote_rows") or 0) for row in rows),
            "ready_for_strategy_filter_review": [
                row.get("strategy") for row in rows if row.get("bridge_action") == "ready_for_strategy_filter_review"
            ],
            "repair_live_quote_capture": [
                row.get("strategy") for row in rows if row.get("bridge_action") == "repair_live_quote_capture"
            ],
            "historical_backfill_needed": [
                row.get("strategy") for row in rows if row.get("bridge_action") == "historical_quote_backfill_or_quarantine"
            ],
        },
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Quote Exit Bridge Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit of quote/exit/closeout continuity. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Strategies checked: **{summary.get('strategies_checked')}**",
        f"- Actions: `{summary.get('by_bridge_action')}`",
        f"- Fresh missing quote rows: **{summary.get('fresh_missing_quote_rows')}**",
        f"- Legacy missing quote rows: **{summary.get('legacy_missing_quote_rows')}**",
        f"- Ready for filter review: `{summary.get('ready_for_strategy_filter_review')}`",
        f"- Historical backfill needed: `{summary.get('historical_backfill_needed')}`",
        "",
        "| Report | Strategy | Rows | Closed | Pending | W/L | Missing fresh/legacy | PnL | Action | Reason |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('report')} | {row.get('strategy')} | {row.get('rows')} | {row.get('closed')} | "
            f"{row.get('pending')} | {row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{row.get('fresh_missing_quote_rows')}/{row.get('legacy_missing_quote_rows')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('bridge_action')} | {row.get('bridge_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "report",
    "strategy",
    "rows",
    "closed",
    "pending",
    "wins",
    "losses_or_flat",
    "missing_quote_rows",
    "fresh_missing_quote_rows",
    "legacy_missing_quote_rows",
    "win_rate_closed",
    "paper_pnl_usd",
    "bridge_action",
    "bridge_reason",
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


def run_thermal_core_quote_exit_bridge_audit(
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
    payload = run_thermal_core_quote_exit_bridge_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_quote_exit_bridge_audit "
        f"actions={summary.get('by_bridge_action')} "
        f"fresh_missing={summary.get('fresh_missing_quote_rows')} "
        f"legacy_missing={summary.get('legacy_missing_quote_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
