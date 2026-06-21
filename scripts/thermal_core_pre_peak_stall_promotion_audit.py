#!/usr/bin/env python3
"""Audit whether pre-peak stall upper-NO has enough proof for live review.

Read-only: this never places orders and never changes live flags.  It only
turns shadow paper closeouts into an operator verdict.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_pre_peak_stall_promotion_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_pre_peak_stall_promotion_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_pre_peak_stall_promotion_audit.csv"

TARGET_LABEL = "pre_peak_stall_upper_NO"
MIN_CLOSED_FOR_LIVE_REVIEW = 8
MIN_WIN_RATE_FOR_LIVE_REVIEW = 0.65
MIN_CITIES_FOR_LIVE_REVIEW = 3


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


def target_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        label = str(row.get("label") or row.get("thermal_core_label") or "")
        side = str(row.get("side") or "").upper()
        if label == TARGET_LABEL and side == "NO":
            output.append(dict(row))
    return output


def classify(rows: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    closed = sum(1 for row in rows if row.get("status") in {"win", "loss"})
    wins = sum(1 for row in rows if row.get("status") == "win")
    losses = sum(1 for row in rows if row.get("status") == "loss")
    cities = {str(row.get("source_icao") or row.get("icao") or "").upper() for row in rows if row.get("source_icao") or row.get("icao")}
    win_rate = wins / closed if closed else None
    if closed < MIN_CLOSED_FOR_LIVE_REVIEW:
        return "collect_more", f"closed sample too small: {closed}<{MIN_CLOSED_FOR_LIVE_REVIEW}"
    if len(cities) < MIN_CITIES_FOR_LIVE_REVIEW:
        return "collect_more", f"city coverage too narrow: {len(cities)}<{MIN_CITIES_FOR_LIVE_REVIEW}"
    if win_rate is None or win_rate < MIN_WIN_RATE_FOR_LIVE_REVIEW:
        return "keep_shadow", f"win rate too low: {0.0 if win_rate is None else win_rate:.3f}<{MIN_WIN_RATE_FOR_LIVE_REVIEW:.3f}"
    if losses >= wins:
        return "keep_shadow", f"losses not dominated: {losses} losses vs {wins} wins"
    return "eligible_for_operator_live_review", "sample and win rate support a manual promotion discussion"


def build_payload(*, input_json: Path = INPUT_JSON, generated_at_utc: Optional[str] = None) -> dict[str, Any]:
    source = read_json(input_json, {})
    rows = target_rows(source if isinstance(source, Mapping) else {})
    status_counts = Counter(str(row.get("status") or "unknown") for row in rows)
    outcome_counts = Counter(str(row.get("outcome") or "unknown") for row in rows)
    city_counts = Counter(str(row.get("source_icao") or row.get("icao") or "unknown").upper() for row in rows)
    closed = int(status_counts.get("win", 0) + status_counts.get("loss", 0))
    wins = int(status_counts.get("win", 0))
    losses = int(status_counts.get("loss", 0))
    pending = len(rows) - closed
    win_rate = round(wins / closed, 4) if closed else None
    paper_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in rows), 4)
    verdict, reason = classify(rows)
    summary = {
        "target_label": TARGET_LABEL,
        "rows": len(rows),
        "closed": closed,
        "wins": wins,
        "losses": losses,
        "pending": pending,
        "win_rate": win_rate,
        "paper_pnl_usd": paper_pnl,
        "city_count": len([city for city in city_counts if city != "UNKNOWN"]),
        "by_status": dict(status_counts),
        "by_outcome": dict(outcome_counts),
        "by_city": dict(city_counts),
        "promotion_verdict": verdict,
        "promotion_reason": reason,
        "promotion_scope": "operator_review_not_live_enablement",
        "manual_review_only": verdict == "eligible_for_operator_live_review",
        "auto_live_allowed_by_this_report": False,
        "live_enablement_changed": False,
        "orders_placed": False,
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_pre_peak_stall_promotion_audit_read_only",
        "read_only": True,
        "policy": {
            "min_closed_for_live_review": MIN_CLOSED_FOR_LIVE_REVIEW,
            "min_win_rate_for_live_review": MIN_WIN_RATE_FOR_LIVE_REVIEW,
            "min_cities_for_live_review": MIN_CITIES_FOR_LIVE_REVIEW,
            "live_flags_changed": False,
            "orders_placed": False,
            "auto_live_allowed_by_this_report": False,
            "operator_review_is_not_live_enablement": True,
        },
        "source_paths": {"thermal_core_paper_order_closeout": str(input_json)},
        "summary": summary,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Pre-Peak Stall Promotion Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only promotion audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Class: **{summary.get('target_label')}**",
        f"- Closed W/L/P: **{summary.get('wins')}/{summary.get('losses')}/{summary.get('pending')}**",
        f"- Win rate: **{'n/a' if summary.get('win_rate') is None else round(float(summary.get('win_rate')) * 100, 1)}%**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- Cities: **{summary.get('city_count')}**",
        f"- Verdict: **{summary.get('promotion_verdict')}**",
        f"- Scope: **{summary.get('promotion_scope')}**",
        f"- Reason: {summary.get('promotion_reason')}",
        "- Auto-live allowed by this report: **false**",
        "",
        "## Rows",
        "",
        "| Status | Outcome | City | Bucket | Price | PnL | Basis |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        lines.append("| - | - | - | - | - | - | No pre-peak stall paper orders yet |")
    for row in rows[:80]:
        lines.append(
            f"| {row.get('status')} | {row.get('outcome')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('price')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('resolution_basis')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "status",
        "outcome",
        "icao",
        "city",
        "local_date",
        "label",
        "side",
        "bucket_c",
        "market_unit",
        "price",
        "paper_stake_usd",
        "paper_pnl_usd",
        "resolution_basis",
        "actual_market_bucket",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_pre_peak_stall_promotion_audit(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(input_json=input_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_pre_peak_stall_promotion_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_pre_peak_stall_promotion_audit "
        f"rows={summary.get('rows')} "
        f"closed={summary.get('closed')} "
        f"verdict={summary.get('promotion_verdict')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
