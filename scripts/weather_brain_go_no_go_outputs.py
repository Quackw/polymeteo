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


def _format_research_supported_closed_details(
    details: Sequence[Mapping[str, Any]],
) -> list[str]:
    lines: list[str] = []
    for row in details:
        icao = str(row.get("icao") or "").strip() or "unknown"
        strategy = str(row.get("strategy") or "").strip() or "unknown"
        local_date = str(row.get("local_date") or "").strip() or "unknown"
        side = str(row.get("side") or "").strip() or "unknown"
        outcome = str(row.get("paper_outcome") or "").strip() or "unknown"
        pnl = row.get("paper_pnl_usd")
        lines.append(
            f"- `{icao}` `{strategy}` `{local_date}` side=`{side}` outcome=`{outcome}` pnl=`{pnl}` "
            f"scope=`{row.get('scope_reason')}`"
        )
    return lines


def _format_strict_review_unlocks(unlocks: Sequence[Mapping[str, Any]]) -> list[str]:
    lines: list[str] = []
    for row in unlocks:
        lines.append(
            f"- `{row.get('class')}` decision=`{row.get('decision')}` "
            f"closed=`{row.get('closed_rows')}` pending=`{row.get('pending_rows')}` "
            f"wins/losses=`{row.get('wins')}/{row.get('losses')}` pnl=`{row.get('pnl_usd')}` "
            f"rows_to_10/25/40=`{row.get('rows_to_10')}/{row.get('rows_to_25')}/{row.get('rows_to_40')}` "
            f"icaos=`{row.get('icaos')}`"
        )
        lines.append(f"  next=`{row.get('next_action')}`")
    return lines


def _watchlist_lines(watchlist: Sequence[Mapping[str, Any]]) -> list[str]:
    lines: list[str] = ["## Current Money-Lane Watchlist", ""]
    for row in watchlist:
        icao = str(row.get("icao") or "").strip()
        strategy = str(row.get("strategy") or "").strip()
        local_date = str(row.get("local_date") or "").strip()
        lines.append(
            f"- `{icao}` `{strategy}` `{local_date}` — permission=`{row.get('paper_permission')}` "
            f"effective=`{row.get('effective_flow_blocker_class')}` diagnostic=`{row.get('diagnostic_blocker_class')}` "
            f"subclass=`{row.get('diagnostic_blocker_subclass')}` timing=`{row.get('paper_timing_label')}`"
        )
        lines.append(
            f"  brain=`{row.get('current_brain_verdict')}` source_trust=`{row.get('current_source_trust')}` "
            f"source_diag=`{row.get('source_diagnostic_class')}` source_repair=`{row.get('source_repair_class')}`"
        )
        lines.append(
            f"  source_runtime=`{row.get('source_runtime_flow_block_type')}` scope=`{row.get('source_runtime_alert_scope')}` "
            f"resolution=`{row.get('source_runtime_resolution_class')}` "
            f"priority=`{row.get('source_runtime_replay_priority')}` action=`{row.get('source_runtime_recommended_action')}`"
        )
        if row.get("source_first_strategy_without_bucket"):
            lines.append(
                f"  source_first_strategy_without_bucket=`{row.get('source_first_strategy_without_bucket')}` "
                f"next=`{row.get('source_first_strategy_without_bucket_next_action')}` "
                f"gate=`{row.get('weather_brain_gate')}` missing_class=`{row.get('strategy_bucket_missing_class')}` "
                f"link_status=`{row.get('preflip_bucket_link_status')}`"
            )
        lines.append(
            f"  price_diag=`{row.get('price_context_diagnostic_class')}` price_repair=`{row.get('price_context_repair_class')}` "
            f"bucket_delta=`{row.get('price_context_bucket_delta')}` primary_delta=`{row.get('price_context_primary_bucket_delta')}`"
        )
        lines.append(
            f"  telegram_state=`{row.get('telegram_row_state')}` telegram_blockers=`{row.get('telegram_blockers')}` "
            f"fragile_weather=`{row.get('telegram_fragile_weather_context')}` "
            f"fallback_surface=`{row.get('telegram_fallback_probability_surface')}` "
            f"preflip_model_quality_only=`{row.get('preflip_model_quality_only')}` "
            f"telegram_preflip_model_quality_only=`{row.get('telegram_preflip_model_quality_only')}` "
            f"telegram_model_quality_only_upstream=`{row.get('telegram_model_quality_only_upstream')}` "
            f"telegram_model_quality_only_override_reason=`{row.get('telegram_model_quality_only_override_reason')}` "
            f"model_quality_only=`{row.get('telegram_model_quality_only')}`"
        )
        lines.append(
            f"  control_focus=`{row.get('control_primary_blocker_class')}` "
            f"control_next=`{row.get('control_primary_next_action')}` "
            f"secondary=`{row.get('control_secondary_blockers')}`"
        )
        if row.get("post_timing_deferred_repair_class"):
            lines.append(
                f"  deferred_repair=`{row.get('post_timing_deferred_repair_class')}` "
                f"deferred_next=`{row.get('post_timing_deferred_repair_next_action')}`"
            )
        lines.append(
            f"  next_repair=`{row.get('timing_allowed_next_repair') or row.get('telegram_primary_next_action')}`"
        )
    lines.append("")
    return lines


def _strict_active_detail_lines(details: Sequence[Mapping[str, Any]]) -> list[str]:
    lines: list[str] = ["## Strict Active Flow Details", ""]
    for row in details:
        lines.append(
            f"- `{row.get('icao')}` `{row.get('strategy')}` `{row.get('local_date')}` "
            f"class=`{row.get('effective_flow_blocker_class')}` refined=`{row.get('refined_repair_class')}` "
            f"source_diag=`{row.get('source_diagnostic_class')}` source_repair=`{row.get('source_repair_class')}`"
        )
        lines.append(
            f"  price_diag=`{row.get('price_context_diagnostic_class')}` price_repair=`{row.get('price_context_repair_class')}` "
            f"market_status=`{row.get('price_context_market_status')}` next_bucket=`{row.get('preflip_candidate_next_bucket')}` "
            f"primary_bucket=`{row.get('preflip_primary_bucket')}`"
        )
        lines.append(
            f"  timing_failure=`{row.get('timing_allowed_failure_class')}` timing_repair=`{row.get('timing_allowed_core_repair_class')}` "
            f"next_repair=`{row.get('timing_allowed_next_repair')}`"
        )
    lines.append("")
    return lines


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = _summary(payload)
    watchlist = [
        row
        for row in (s.get("current_money_lane_watchlist") or [])
        if isinstance(row, Mapping)
    ]
    strict_active_details = [
        row
        for row in (s.get("strict_active_effective_flow_details") or [])
        if isinstance(row, Mapping)
    ]
    research_supported_closed_details = [
        row
        for row in (s.get("research_supported_closed_details") or [])
        if isinstance(row, Mapping)
    ]
    strict_review_next_unlocks = [
        row
        for row in (s.get("strict_review_next_unlocks") or [])
        if isinstance(row, Mapping)
    ]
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
        f"- Counter reconciliation primary outside source: **{s.get('counter_reconciliation_primary_reason')}** "
        f"`{s.get('counter_reconciliation_primary_count')}`",
        f"- Counter reconciliation outside sources: `{s.get('counter_reconciliation_outside_sources')}`",
        f"- Counter reconciliation next action: **{s.get('counter_reconciliation', {}).get('next_action') if isinstance(s.get('counter_reconciliation'), Mapping) else None}**",
        f"- Strict lane empty reason: **{s.get('strict_lane_empty_reason')}**",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}** `{s.get('strict_candidate_icaos')}`",
        f"- Strict effective flow: **{s.get('strict_effective_flow_status')}** `{s.get('strict_effective_flow_blocker_classes')}`",
        f"- Strict active effective blockers: `{s.get('strict_active_effective_flow_icaos')}` `{s.get('strict_active_effective_flow_blocker_classes')}`",
        f"- Strict active repair classes: `{s.get('strict_active_effective_flow_repair_classes')}`",
        f"- Strict-review backlog closed by class: `{s.get('strict_review_backlog_closed_by_class')}`",
        f"- Strict-review backlog class decisions: `{s.get('strict_review_backlog_class_decisions')}`",
        f"- Strict-review backlog loss details: `{s.get('strict_review_backlog_loss_details')}`",
        f"- Current money-lane watch ICAOs: `{s.get('current_money_lane_watch_icaos')}`",
        f"- Current money-lane watch focus: `{s.get('current_money_lane_watch_focus')}`",
        f"- Current money-lane current-detail counts: `{s.get('current_money_lane_watch_current_detail_counts')}`",
        f"- Current money-lane model-quality-only upstream ICAOs: `{s.get('current_money_lane_watch_model_quality_only_upstream_current_icaos')}`",
        f"- Current money-lane model-quality-only ICAOs (all control classes): `{s.get('current_money_lane_watch_model_quality_only_current_icaos')}`",
        f"- Current money-lane model-quality-only current-primary counts: `{s.get('current_money_lane_watch_model_quality_only_current_primary_counts')}`",
        f"- Current money-lane model-quality-only current-detail counts: `{s.get('current_money_lane_watch_model_quality_only_current_detail_counts')}`",
        f"- Current money-lane model-quality-only suppressed ICAOs: `{s.get('current_money_lane_watch_model_quality_only_suppressed_current_icaos')}`",
        f"- Current money-lane model-quality-only suppressed override reasons: `{s.get('current_money_lane_watch_model_quality_only_suppressed_override_reason_counts')}`",
        f"- Current money-lane source-first strategy-without-bucket ICAOs: `{s.get('current_money_lane_watch_source_first_strategy_without_bucket_icaos')}`",
        f"- Current money-lane source-first strategy-without-bucket primary counts: `{s.get('current_money_lane_watch_source_first_strategy_without_bucket_primary_counts')}`",
        f"- Current money-lane model-quality-only suppressed post-timing ICAOs: `{s.get('current_money_lane_watch_model_quality_only_suppressed_post_timing_icaos')}`",
        f"- Current money-lane watch post-timing primary counts: `{s.get('current_money_lane_watch_post_timing_primary_counts')}`",
        f"- Current money-lane watch post-timing repair ICAOs: `{s.get('current_money_lane_watch_post_timing_repair_icaos')}`",
        f"- Current money-lane strategy-not-selected deferred repair ICAOs: `{s.get('current_money_lane_watch_strategy_not_selected_deferred_repair_icaos')}`",
        f"- Current money-lane strategy-not-selected deferred repair counts: `{s.get('current_money_lane_watch_strategy_not_selected_deferred_repair_counts')}`",
        f"- Current money-lane model-quality-only ICAOs: `{s.get('current_money_lane_watch_model_quality_only_icaos')}`",
        f"- Current money-lane model-quality-only post-timing counts: `{s.get('current_money_lane_watch_model_quality_only_post_timing_primary_counts')}`",
        f"- Current money-lane model-quality-only suppressed post-timing counts: `{s.get('current_money_lane_watch_model_quality_only_suppressed_post_timing_primary_counts')}`",
        f"- Current money-lane pure timing-wait ICAOs: `{s.get('current_money_lane_watch_pure_timing_wait_icaos')}`",
        f"- Current money-lane watch zero reason: **{s.get('current_money_lane_watch_zero_reason')}** `{s.get('current_money_lane_watch_zero_upstream_icaos')}`",
        f"- Current money-lane watch zero next action: **{s.get('current_money_lane_watch_zero_next_action')}**",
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
        f"- Money-lane excluded supported closed rows: **{s.get('money_lane_excluded_supported_closed_rows')}**",
        f"- Money-lane excluded strategies: `{s.get('money_lane_excluded_strategies')}`",
        f"- Research supported closed strategy counts: `{s.get('research_supported_closed_strategy_counts')}`",
        f"- Research supported closed details: `{s.get('research_supported_closed_details')}`",
        f"- Active P0/P1: `{s.get('active_p0_icaos')}` / `{s.get('active_p1_icaos')}`",
        f"- Active P0 lanes: `{s.get('active_p0_by_diagnostic_lane')}`",
        f"- Active P0 top repairs: `{s.get('active_p0_top_repairs')}`",
        f"- Timing-suppressed P1: `{s.get('timing_suppressed_p1_icaos')}`",
        f"- Background quality repairs: `{s.get('background_quality_repair_icaos')}`",
        "",
        "| Check | Current | Threshold | Status | Note |",
        "|---|---|---|---|---|",
    ]
    if research_supported_closed_details and s.get("supported_closed_rows") in (0, 0.0):
        lines.extend(
            [
                "",
                "## Closeout Outside Money Lane",
                "",
                "Closeout evidence exists, but these rows are excluded from the accepted money-lane counter.",
                "",
            ]
        )
        lines.extend(_format_research_supported_closed_details(research_supported_closed_details))
        lines.append("")
    if (
        strict_review_next_unlocks
        and s.get("supported_closed_rows") in (0, 0.0)
        and s.get("counter_reconciliation_primary_reason") == "strict_review_backlog_closed"
    ):
        lines.extend(
            [
                "",
                "## Strict-Review Closeout Outside Money Lane",
                "",
                "Closed strict-review evidence exists, but it is not accepted money-lane permission yet.",
                "",
            ]
        )
        lines.extend(_format_strict_review_unlocks(strict_review_next_unlocks))
        lines.append("")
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
    lines.append("")
    if watchlist:
        lines.extend(_watchlist_lines(watchlist))
    if strict_active_details:
        lines.extend(_strict_active_detail_lines(strict_active_details))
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
