#!/usr/bin/env python3
"""Output helpers for the weather-brain go/no-go control board.

This module intentionally contains only rendering and file-writing code. It
does not compute verdicts, counters, gate state, or Telegram eligibility.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


CSV_FIELDS = ["check", "current", "threshold", "status", "note"]


def _summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = _summary(payload)
    lines = [
        "# Weather Brain Go / No-Go Control Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only control board**. This does not enable live, place orders, or change limits.",
        "",
        f"- Stage: **{s.get('stage')}**",
        f"- Verdict: **{s.get('go_no_go_verdict')}**",
        f"- Next action: **{s.get('next_action')}**",
        f"- Money lane strategies: `{s.get('money_lane_strategies')}`",
        f"- Supported counter scope: `{s.get('supported_counter_scope')}`",
        f"- Counter reconciliation: **{s.get('counter_reconciliation_status')}** — {s.get('counter_reconciliation_interpretation')}",
        f"- Strict lane empty reason: **{s.get('strict_lane_empty_reason')}**",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}** `{s.get('strict_candidate_icaos')}`",
        f"- Strict effective flow: **{s.get('strict_effective_flow_status')}** `{s.get('strict_effective_flow_blocker_classes')}`",
        f"- Strict active effective blockers: `{s.get('strict_active_effective_flow_icaos')}` `{s.get('strict_active_effective_flow_blocker_classes')}`",
        f"- Strict flow repair worklist: `{s.get('strict_flow_repair_worklist')}`",
        f"- Strict-review backlog closed/pending: **{s.get('strict_review_backlog_closed_rows')} / {s.get('strict_review_backlog_pending_rows')}**",
        f"- Strict-review next unlocks: `{s.get('strict_review_next_unlocks')}`",
        f"- Soft-supported closed/pending: **{s.get('soft_supported_closed_rows')} / {s.get('soft_supported_pending_truth_rows')}**",
        f"- Missed-opportunity diagnostics: `{s.get('missed_opportunity_by_lane')}` `{s.get('missed_opportunity_by_status')}`",
        f"- Missed-opportunity current/historical lineage gaps: **{s.get('missed_opportunity_current_unjoinable_rows')} / {s.get('missed_opportunity_historical_unrecoverable_rows')}**",
        f"- Missed-opportunity next action: **{s.get('missed_opportunity_next_action')}**",
        f"- Soft rows to validation/edge/promotion: **{s.get('soft_rows_to_10')} / {s.get('soft_rows_to_25')} / {s.get('soft_rows_to_40')}**",
        f"- Soft promotion target: **{s.get('soft_promotion_target')}**; TG/live: **{not s.get('soft_promotion_not_tg_live')}**",
        f"- Money-lane supported closed rows: **{s.get('supported_closed_rows')}**",
        f"- Money-lane supported PnL: **{s.get('supported_pnl_usd')}**",
        f"- Money-lane supported win rate: **{s.get('supported_win_rate')}**",
        f"- Research supported rows: **{s.get('research_supported_rows')}**",
        f"- Research supported closed strategy counts: `{s.get('research_supported_closed_strategy_counts')}`",
        f"- Research supported closed details: `{s.get('research_supported_closed_details')}`",
        f"- Active P0/P1: `{s.get('active_p0_icaos')}` / `{s.get('active_p1_icaos')}`",
        f"- Timing-suppressed P1: `{s.get('timing_suppressed_p1_icaos')}`",
        f"- Background quality repairs: `{s.get('background_quality_repair_icaos')}`",
        "",
        "| Check | Current | Threshold | Status | Note |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {check} | `{current}` | `{threshold}` | `{status}` | {note} |".format(
                check=row.get("check"),
                current=row.get("current"),
                threshold=row.get("threshold"),
                status=row.get("status"),
                note=row.get("note"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    csv_fields: Sequence[str] = CSV_FIELDS,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))
