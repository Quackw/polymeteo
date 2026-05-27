#!/usr/bin/env python3
"""Readiness audit for the post_peak_upper_NO strict branch.

Read-only. This report intentionally excludes neighboring Upper NO labels such
as pre_peak_stall_upper_NO so the branch can reason about one strategy class.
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
from scripts.thermal_core_upper_no_micro_live_review_package import (  # noqa: E402
    EXECUTOR_JSON,
    EXIT_JSON,
    LIVE_GAP_JSON,
    MAX_ENTRY_NO,
    MICRO_LIVE_ALLOWED_LABELS,
    MIN_ENTRY_NO,
    STRATEGY,
    current_row_gate_blockers,
    degraded_icaos,
    payload_rows,
    read_json,
    safe_float,
)
from scripts.thermal_core_upper_no_shadow_integrity_audit import (  # noqa: E402
    cap_rows,
    issue_rows,
    strict_rows,
    summarize,
    summarize_by_issue,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "post_peak_upper_NO_strict_readiness.json"
OUTPUT_MD = ANALYSIS_DIR / "post_peak_upper_NO_strict_readiness.md"
OUTPUT_CSV = ANALYSIS_DIR / "post_peak_upper_NO_strict_readiness.csv"

TARGET_LABEL = "post_peak_upper_NO"
MIN_STRICT_CAP_CLOSED = 8
MIN_STRICT_CAP_WIN_RATE = 0.80


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "corridor_gate",
        "icao",
        "city",
        "local_date",
        "label",
        "side",
        "bucket_c",
        "candidate_no_price",
        "actual_market_bucket",
        "fresh_age_min",
        "model_spread_c",
        "blockers",
        "review_decision",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["blockers"] = ",".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(output)


def city_blocklist_from(live_gap_payload: Mapping[str, Any]) -> set[str]:
    blocklist: set[str] = {"UUWW"}
    for row in payload_rows(live_gap_payload):
        if str(row.get("city_blocklisted") or "").lower() in {"1", "true", "yes"}:
            blocklist.add(str(row.get("icao") or "").upper())
    return {icao for icao in blocklist if icao}


def current_rows(executor_payload: Mapping[str, Any], live_gap_payload: Mapping[str, Any]) -> list[Dict[str, Any]]:
    degraded = degraded_icaos(live_gap_payload)
    city_blocklist = city_blocklist_from(live_gap_payload)
    rows: list[Dict[str, Any]] = []
    for source_row in payload_rows(executor_payload):
        label = str(source_row.get("thermal_core_label") or "")
        if label != TARGET_LABEL:
            continue
        row = {
            "icao": str(source_row.get("icao") or "").upper(),
            "city": source_row.get("city") or source_row.get("icao"),
            "local_date": source_row.get("local_date"),
            "label": label,
            "side": source_row.get("side"),
            "bucket_c": source_row.get("bucket_c"),
            "candidate_no_price": (
                source_row.get("candidate_side_price")
                or source_row.get("candidate_no_price")
                or source_row.get("price")
            ),
            "actual_market_bucket": source_row.get("actual_market_bucket"),
            "source_audit_status": source_row.get("source_audit_status"),
            "source_audit_grade": source_row.get("source_audit_grade"),
            "source_audit_issues": source_row.get("source_audit_issues"),
            "fresh_age_min": source_row.get("thermal_core_actual_temp_age_min"),
            "thermal_core_actual_temp_age_min": source_row.get("thermal_core_actual_temp_age_min"),
            "model_spread_c": source_row.get("model_spread_c"),
            "topology_status": source_row.get("topology_status"),
            "token_bridge_status": source_row.get("token_bridge_status"),
            "no_token_id": source_row.get("no_token_id"),
            "early_executor_decision": source_row.get("early_executor_decision"),
            "early_executor_blockers": list(source_row.get("early_executor_blockers") or []),
            "review_decision": "manual_review_only_not_live",
        }
        if str(source_row.get("early_executor_decision") or "") == "actionable_shadow":
            blockers = current_row_gate_blockers(row, degraded=degraded, city_blocklist=city_blocklist)
            row["corridor_gate"] = "pass_manual_review_only" if not blockers else "blocked"
            row["blockers"] = blockers
        else:
            row["corridor_gate"] = "blocked_before_corridor"
            row["blockers"] = list(row["early_executor_blockers"])
        rows.append(row)
    rows.sort(
        key=lambda row: (
            str(row.get("corridor_gate") or ""),
            safe_float(row.get("candidate_no_price"), 1.0),
            str(row.get("icao") or ""),
        )
    )
    return rows


def build_payload(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_json, {})
    executor_payload = read_json(executor_json, {})
    live_gap_payload = read_json(live_gap_json, {})

    all_exit_rows = payload_rows(exit_payload if isinstance(exit_payload, Mapping) else {})
    strategy_rows = [
        row
        for row in all_exit_rows
        if str(row.get("strategy") or "") == STRATEGY and str(row.get("thermal_core_label") or "") == TARGET_LABEL
    ]
    excluded_label_counts = Counter(
        str(row.get("thermal_core_label") or "unknown")
        for row in all_exit_rows
        if str(row.get("strategy") or "") == STRATEGY and str(row.get("thermal_core_label") or "") != TARGET_LABEL
    )
    issues = issue_rows(strategy_rows)
    strict_fresh_rows = strict_rows(strategy_rows, require_fresh=True)
    cap_strict_fresh_rows = cap_rows(strict_fresh_rows, MAX_ENTRY_NO)
    cap_summary = summarize(cap_strict_fresh_rows)
    cap_closed = int(cap_summary.get("closed") or 0)
    cap_losses = int(cap_summary.get("losses_or_flat") or 0)
    cap_win_rate = safe_float(cap_summary.get("win_rate_closed"))

    rows = current_rows(
        executor_payload if isinstance(executor_payload, Mapping) else {},
        live_gap_payload if isinstance(live_gap_payload, Mapping) else {},
    )
    allowed_rows = [row for row in rows if row.get("corridor_gate") == "pass_manual_review_only"]
    blocked_rows = [row for row in rows if row.get("corridor_gate") == "blocked"]
    blocked_before_rows = [row for row in rows if row.get("corridor_gate") == "blocked_before_corridor"]

    blockers: list[str] = []
    if MICRO_LIVE_ALLOWED_LABELS != {TARGET_LABEL}:
        blockers.append("micro_live_allowed_labels_not_branch_strict")
    if cap_closed < MIN_STRICT_CAP_CLOSED:
        blockers.append(f"cap0.08_strict_fresh_closed_sample_too_small:{cap_closed}<{MIN_STRICT_CAP_CLOSED}")
    if cap_win_rate < MIN_STRICT_CAP_WIN_RATE:
        blockers.append(f"cap0.08_strict_fresh_win_rate_too_low:{cap_win_rate:.3f}<{MIN_STRICT_CAP_WIN_RATE:.3f}")
    if cap_losses:
        blockers.append(f"cap0.08_strict_fresh_losses_present:{cap_losses}")
    for row in blocked_rows:
        blockers.append(f"current_candidate_blocked:{row.get('icao')}:" + "|".join(str(item) for item in row.get("blockers") or []))

    current_signal_status = (
        "clean_current_candidate"
        if allowed_rows
        else "waiting_for_clean_current_signal"
        if not blocked_rows
        else "current_candidate_blocked"
    )
    readiness_verdict = (
        "ready_for_manual_micro_live_review_not_auto_live"
        if not blockers and allowed_rows
        else "class_ready_waiting_for_clean_current_signal"
        if not blockers
        else "blocked_from_manual_micro_live_review"
    )

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "post_peak_upper_NO_strict_readiness",
        "read_only": True,
        "strategy": STRATEGY,
        "label": TARGET_LABEL,
        "allowed_labels": sorted(MICRO_LIVE_ALLOWED_LABELS),
        "neighbor_labels_excluded": dict(sorted(excluded_label_counts.items())),
        "micro_live_enabled": False,
        "real_money_enabled": False,
        "real_money_requires_explicit_confirmation": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "readiness_verdict": readiness_verdict,
        "current_signal_status": current_signal_status,
        "hard_blockers": blockers,
        "source_paths": {
            "upper_no_early_exit_monitor": str(exit_json),
            "upper_no_early_executor": str(executor_json),
            "live_gap_audit": str(live_gap_json),
        },
        "policy": {
            "allowed_label": TARGET_LABEL,
            "allowed_side": "NO",
            "entry_no_price_min": MIN_ENTRY_NO,
            "entry_no_price_max": MAX_ENTRY_NO,
            "min_cap0.08_strict_fresh_closed": MIN_STRICT_CAP_CLOSED,
            "min_cap0.08_strict_fresh_win_rate": MIN_STRICT_CAP_WIN_RATE,
            "manual_review_only": True,
            "auto_promotion_allowed": False,
        },
        "summary": {
            "raw_post_peak": summarize(strategy_rows),
            "strict_fresh_post_peak": summarize(strict_fresh_rows),
            "cap_0_08_strict_fresh_post_peak": cap_summary,
            "issue_summary": summarize_by_issue(issues),
            "current_rows": len(rows),
            "allowed_rows": len(allowed_rows),
            "blocked_rows": len(blocked_rows),
            "blocked_before_corridor_rows": len(blocked_before_rows),
        },
        "current_rows": rows,
        "allowed_rows": allowed_rows,
        "blocked_rows": blocked_rows,
        "blocked_before_corridor_rows": blocked_before_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    raw = summary.get("raw_post_peak") if isinstance(summary.get("raw_post_peak"), Mapping) else {}
    strict = summary.get("strict_fresh_post_peak") if isinstance(summary.get("strict_fresh_post_peak"), Mapping) else {}
    cap = (
        summary.get("cap_0_08_strict_fresh_post_peak")
        if isinstance(summary.get("cap_0_08_strict_fresh_post_peak"), Mapping)
        else {}
    )
    issues = summary.get("issue_summary") if isinstance(summary.get("issue_summary"), Mapping) else {}
    blockers = payload.get("hard_blockers") if isinstance(payload.get("hard_blockers"), list) else []

    def line(label: str, row: Mapping[str, Any]) -> str:
        return (
            f"| {label} | {row.get('rows')} | {row.get('wins')} | {row.get('losses_or_flat')} | "
            f"{row.get('pending')} | {row.get('win_rate_closed')} | {row.get('paper_pnl_usd')} |"
        )

    lines = [
        "# post_peak_upper_NO Strict Readiness",
        "",
        "Read-only branch report. Neighbor Upper NO labels are excluded.",
        "",
        "## Verdict",
        "",
        f"- Readiness verdict: **{payload.get('readiness_verdict')}**",
        f"- Current signal status: **{payload.get('current_signal_status')}**",
        f"- Allowed labels: `{payload.get('allowed_labels')}`",
        f"- Neighbor labels excluded: `{payload.get('neighbor_labels_excluded')}`",
        f"- Micro-live enabled: **{payload.get('micro_live_enabled')}**",
        f"- Real-money enabled: **{payload.get('real_money_enabled')}**",
        f"- Real orders sent: **{payload.get('real_polymarket_order_sent')}**",
        f"- Live flags changed: **{payload.get('live_flags_changed')}**",
        f"- Hard blockers: `{blockers}`",
        "",
        "## Scoreboards",
        "",
        "| subset | rows | wins | losses/flat | pending | win rate | paper pnl |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        line("raw post_peak_upper_NO", raw),
        line("strict fresh post_peak_upper_NO", strict),
        line("cap 0.08 strict fresh post_peak_upper_NO", cap),
        "",
        "## Issues",
        "",
    ]
    if issues:
        lines.extend(f"- {key}: {value}" for key, value in issues.items())
    else:
        lines.append("- no integrity issues detected")
    lines.extend(["", "## Current Rows", ""])
    rows = payload.get("current_rows") if isinstance(payload.get("current_rows"), list) else []
    if rows:
        lines.append("| gate | icao | city | price | blockers |")
        lines.append("| --- | --- | --- | ---: | --- |")
        for row in rows:
            lines.append(
                f"| {row.get('corridor_gate')} | {row.get('icao')} | {row.get('city')} | "
                f"{row.get('candidate_no_price')} | {', '.join(str(item) for item in row.get('blockers') or [])} |"
            )
    else:
        lines.append("- no current post_peak_upper_NO rows")
    return "\n".join(lines) + "\n"


def run_post_peak_upper_no_strict_readiness(
    *,
    exit_json: Path = EXIT_JSON,
    executor_json: Path = EXECUTOR_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_json=exit_json, executor_json=executor_json, live_gap_json=live_gap_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    rows = payload.get("current_rows")
    write_csv(output_csv, rows if isinstance(rows, list) else [])
    return payload


def main() -> int:
    payload = run_post_peak_upper_no_strict_readiness()
    cap = payload["summary"]["cap_0_08_strict_fresh_post_peak"]
    print(
        "post_peak_upper_NO_strict_readiness "
        f"verdict={payload['readiness_verdict']} "
        f"current={payload['current_signal_status']} "
        f"cap0.08_strict_fresh={cap['wins']}/{cap['losses_or_flat']} "
        f"allowed_rows={payload['summary']['allowed_rows']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
