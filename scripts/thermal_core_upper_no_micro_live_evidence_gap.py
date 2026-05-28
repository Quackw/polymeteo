#!/usr/bin/env python3
"""Explain the remaining evidence gap before upper-NO manual micro-live review.

Read-only. This report separates raw 8/8-looking rows from the stricter
ecological cap evidence used for manual real-money readiness.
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
from scripts.thermal_core_upper_no_shadow_integrity_audit import (  # noqa: E402
    CURRENT_MICRO_LIVE_CAP,
    EXIT_MONITOR_JSON,
    build_payload as build_integrity_payload,
    cap_rows,
    issue_rows,
    payload_rows,
    row_id,
    row_pnl,
    row_price,
    safe_float,
    strict_rows,
)

ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
REVIEW_PACKAGE_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_review_package.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_evidence_gap.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_evidence_gap.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_evidence_gap.csv"

MIN_STRICT_CAP_CLOSED = 8
STRATEGY = "upper_bucket_NO_lag_early"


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


def row_summary(row: Mapping[str, Any], *, status: str, reason: str) -> Dict[str, Any]:
    return {
        "status": status,
        "reason": reason,
        "order_key": row_id(row),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "label": row.get("thermal_core_label"),
        "side": row.get("side"),
        "entry_price": row_price(row),
        "exit_status": row.get("exit_status"),
        "is_closed": bool(row.get("is_closed")),
        "paper_pnl_usd": row_pnl(row),
        "quote_snapshot_age_min": safe_float(row.get("quote_snapshot_age_min")),
        "deadline_utc": row.get("deadline_utc"),
        "exit_timestamp_utc": row.get("exit_timestamp_utc"),
    }


def issue_map(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    output: dict[str, list[str]] = {}
    for issue in issue_rows(rows):
        output[str(issue.get("order_key") or "")] = [str(code) for code in issue.get("issues") or []]
    return output


def classify_cap_rows(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    cap_source_rows = cap_rows(rows, CURRENT_MICRO_LIVE_CAP)
    strict_fresh_rows = cap_rows(strict_rows(rows, require_fresh=True), CURRENT_MICRO_LIVE_CAP)
    strict_ids = {row_id(row) for row in strict_fresh_rows}
    issues_by_id = issue_map(rows)

    clean_closed = [row for row in strict_fresh_rows if row.get("is_closed")]
    clean_wins = [row for row in clean_closed if row_pnl(row) > 0]
    clean_losses = [row for row in clean_closed if row_pnl(row) <= 0]
    clean_pending = [row for row in strict_fresh_rows if not row.get("is_closed")]

    excluded_rows: list[Dict[str, Any]] = []
    pending_rows: list[Dict[str, Any]] = []
    for row in cap_source_rows:
        key = row_id(row)
        if key in strict_ids:
            if not row.get("is_closed"):
                pending_rows.append(row_summary(row, status="pending_strict_cap", reason="waiting_for_clean_closeout"))
            continue
        reason = ",".join(issues_by_id.get(key) or ["not_in_strict_fresh_subset"])
        excluded_rows.append(row_summary(row, status="excluded_from_strict_cap", reason=reason))

    excluded_reason_counts = Counter(str(row.get("reason") or "unknown") for row in excluded_rows)
    return {
        "cap_source_rows": cap_source_rows,
        "strict_fresh_rows": strict_fresh_rows,
        "clean_closed": clean_closed,
        "clean_wins": clean_wins,
        "clean_losses": clean_losses,
        "clean_pending": clean_pending,
        "pending_rows": pending_rows,
        "excluded_rows": excluded_rows,
        "excluded_reason_counts": dict(sorted(excluded_reason_counts.items())),
    }


def build_payload(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    review_package_json: Path = REVIEW_PACKAGE_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_monitor_json, {})
    review_payload = read_json(review_package_json, {})
    rows = [
        row
        for row in payload_rows(exit_payload if isinstance(exit_payload, Mapping) else {})
        if str(row.get("strategy") or "") == STRATEGY
    ]
    integrity_payload = build_integrity_payload(exit_monitor_json=exit_monitor_json, generated_at_utc=generated)
    classified = classify_cap_rows(rows)

    clean_closed = classified["clean_closed"]
    clean_losses = classified["clean_losses"]
    needed_clean_closes = max(0, MIN_STRICT_CAP_CLOSED - len(clean_closed))
    hard_blockers = review_payload.get("hard_blockers") if isinstance(review_payload.get("hard_blockers"), list) else []
    non_evidence_blockers = [
        str(blocker)
        for blocker in hard_blockers
        if not str(blocker).startswith("ecological_cap0.08_closed_sample_too_small:")
    ]
    status = (
        "ready_manual_only"
        if needed_clean_closes == 0 and not clean_losses and not non_evidence_blockers
        else "needs_more_evidence_or_gate_repair"
    )

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_micro_live_evidence_gap",
        "read_only": True,
        "real_money_enabled": False,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "strategy": STRATEGY,
        "status": status,
        "target": {
            "strict_cap": CURRENT_MICRO_LIVE_CAP,
            "min_clean_closed": MIN_STRICT_CAP_CLOSED,
            "allowed_review_status": "ready_manual_only",
        },
        "gap_summary": {
            "clean_strict_cap_closed": len(clean_closed),
            "clean_strict_cap_wins": len(classified["clean_wins"]),
            "clean_strict_cap_losses_or_flat": len(clean_losses),
            "clean_strict_cap_pending": len(classified["clean_pending"]),
            "needed_clean_closes": needed_clean_closes,
            "raw_cap_rows": len(classified["cap_source_rows"]),
            "raw_cap_closed": len([row for row in classified["cap_source_rows"] if row.get("is_closed")]),
            "excluded_cap_rows": len(classified["excluded_rows"]),
            "excluded_reason_counts": classified["excluded_reason_counts"],
            "review_package_verdict": review_payload.get("review_verdict"),
            "non_evidence_blockers": non_evidence_blockers,
        },
        "integrity_cap_0_08_ecological_strict_fresh": integrity_payload.get(
            "cap_0_08_ecological_strict_fresh_summary"
        ),
        "pending_strict_cap_rows": classified["pending_rows"][:30],
        "excluded_cap_rows": classified["excluded_rows"][:30],
        "next_actions": [
            "Collect more post_peak_upper_NO cap<=0.08 rows until clean strict cap closed reaches 8.",
            "Do not count stop_hit_positive_pnl rows as clean evidence; treat them as exit-classification artifacts.",
            "Repair current actionable gate blockers separately before manual $1 review.",
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    gap = payload.get("gap_summary") if isinstance(payload.get("gap_summary"), Mapping) else {}
    target = payload.get("target") if isinstance(payload.get("target"), Mapping) else {}
    lines = [
        "# Upper-NO Micro-Live Evidence Gap",
        "",
        "Read-only. No orders, no live flags.",
        "",
        f"- Status: **{payload.get('status')}**",
        f"- Strict cap target: **{target.get('strict_cap')}**",
        f"- Clean strict closed: **{gap.get('clean_strict_cap_closed')} / {target.get('min_clean_closed')}**",
        f"- Wins/losses/pending: **{gap.get('clean_strict_cap_wins')} / "
        f"{gap.get('clean_strict_cap_losses_or_flat')} / {gap.get('clean_strict_cap_pending')}**",
        f"- Needed clean closes: **{gap.get('needed_clean_closes')}**",
        f"- Raw cap closed: **{gap.get('raw_cap_closed')}**",
        f"- Excluded cap rows: **{gap.get('excluded_cap_rows')}** `{gap.get('excluded_reason_counts')}`",
        f"- Review package verdict: **{gap.get('review_package_verdict')}**",
        f"- Non-evidence blockers: `{gap.get('non_evidence_blockers')}`",
        "",
        "## Pending Strict Cap Rows",
        "",
        "| icao | label | entry | status | pnl | reason |",
        "| --- | --- | ---: | --- | ---: | --- |",
    ]
    pending_rows = payload.get("pending_strict_cap_rows") if isinstance(payload.get("pending_strict_cap_rows"), list) else []
    if pending_rows:
        for row in pending_rows:
            lines.append(
                f"| {row.get('icao')} | {row.get('label')} | {row.get('entry_price')} | "
                f"{row.get('exit_status')} | {row.get('paper_pnl_usd')} | {row.get('reason')} |"
            )
    else:
        lines.append("| - | - | - | - | - | none |")
    lines.extend(
        [
            "",
            "## Excluded Cap Rows",
            "",
            "| icao | label | entry | status | pnl | reason |",
            "| --- | --- | ---: | --- | ---: | --- |",
        ]
    )
    excluded_rows = payload.get("excluded_cap_rows") if isinstance(payload.get("excluded_cap_rows"), list) else []
    if excluded_rows:
        for row in excluded_rows:
            lines.append(
                f"| {row.get('icao')} | {row.get('label')} | {row.get('entry_price')} | "
                f"{row.get('exit_status')} | {row.get('paper_pnl_usd')} | {row.get('reason')} |"
            )
    else:
        lines.append("| - | - | - | - | - | none |")
    lines.extend(["", "## Next Actions", ""])
    for item in payload.get("next_actions", []):
        lines.append(f"- {item}")
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "status",
        "reason",
        "order_key",
        "icao",
        "city",
        "local_date",
        "label",
        "side",
        "entry_price",
        "exit_status",
        "is_closed",
        "paper_pnl_usd",
        "quote_snapshot_age_min",
        "deadline_utc",
        "exit_timestamp_utc",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_upper_no_micro_live_evidence_gap(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    review_package_json: Path = REVIEW_PACKAGE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_monitor_json=exit_monitor_json, review_package_json=review_package_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    rows: list[Mapping[str, Any]] = []
    pending = payload.get("pending_strict_cap_rows")
    excluded = payload.get("excluded_cap_rows")
    if isinstance(pending, list):
        rows.extend(row for row in pending if isinstance(row, Mapping))
    if isinstance(excluded, list):
        rows.extend(row for row in excluded if isinstance(row, Mapping))
    write_csv(output_csv, rows)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_micro_live_evidence_gap()
    gap = payload.get("gap_summary") if isinstance(payload.get("gap_summary"), Mapping) else {}
    target = payload.get("target") if isinstance(payload.get("target"), Mapping) else {}
    print(
        "thermal_core_upper_no_micro_live_evidence_gap "
        f"status={payload.get('status')} "
        f"clean_closed={gap.get('clean_strict_cap_closed')}/{target.get('min_clean_closed')} "
        f"needed={gap.get('needed_clean_closes')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
