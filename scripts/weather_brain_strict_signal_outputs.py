"""Output renderers for the strict paper signal board.

These helpers are formatting-only. They do not select candidates, change gates,
send Telegram messages, place orders, or mutate runtime state.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


CSV_FIELDS = [
    "strict_paper_signal_candidate",
    "telegram_policy",
    "signal_signature",
    "blockers",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_decision",
    "strategy_decision_reason",
    "strategy_score",
    "side",
    "strategy_bucket",
    "entry_price",
    "entry_price_effective",
    "entry_price_raw",
    "entry_price_defaulted",
    "entry_price_source",
    "price_diagnostic_class",
    "price_context_diagnostic_class",
    "price_context_repair_class",
    "price_context_candidate_bucket",
    "price_context_primary_bucket",
    "price_context_candidate_bucket_source",
    "price_context_candidate_bucket_link_status",
    "price_context_strategy_alignment_bucket",
    "price_context_bucket_delta",
    "price_context_primary_bucket_delta",
    "price_context_entry_timing_state",
    "price_context_market_status",
    "price_context_candidate_market_status",
    "price_context_strategy_market_status",
    "price_context_quote_gap_type",
    "price_context_missing_quote_bucket",
    "price_context_quoted_candidate_bucket",
    "price_context_candidate_quote_available",
    "price_context_strategy_quote_missing",
    "price_required_for_strict_watch",
    "source_diagnostic_class",
    "source_repair_class",
    "weather_brain_gate",
    "brain_verdict",
    "current_brain_verdict",
    "current_source_trust",
    "decision_snapshot_mismatch",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "paper_permission",
    "base_paper_permission",
    "paper_soft_reason",
    "paper_timing_label",
    "city_timing_status",
    "city_timing_local_date",
    "city_timing_recommended_action",
    "city_timing_tg_allowed",
    "local_hour_at_signal",
    "max_tg_watch_local_hour",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
    "diagnostic_blocker_reason_group",
    "effective_flow_blocker_class",
    "effective_flow_blocker_subclass",
    "effective_next_action",
    "underlying_repair_class",
    "timing_allowed_failure_class",
    "timing_allowed_next_repair",
    "timing_allowed_core_repair_class",
    "timing_allowed_core_confirmation_gap",
    "timing_allowed_core_repair_next_action",
    "timing_masked_repair_class",
    "timing_masked_repair_gap",
    "timing_masked_repair_next_action",
    "strict_review_backlog_class",
    "strict_review_backlog_candidate",
    "strict_review_backlog_class_decision",
    "strict_review_backlog_class_next_action",
    "promotion_target",
    "promotion_next_action",
    "telegram_row_state",
    "telegram_primary_next_action",
    "telegram_blockers",
    "telegram_fragile_weather_context",
    "telegram_fallback_probability_surface",
    "telegram_model_quality_only_upstream",
    "telegram_model_quality_only_override_reason",
    "telegram_model_quality_only",
    "telegram_preflip_model_quality_only",
]


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Paper Signal Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only operator-watch candidate board**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Telegram policy: **{s.get('telegram_policy')}**",
        f"- Auto-send allowed by this board: **{s.get('telegram_auto_send_allowed_by_this_board')}**",
        f"- Candidate ICAOs: `{s.get('candidate_icaos')}`",
        f"- Blockers: `{s.get('by_blocker')}`",
        f"- Diagnostic blocker classes: `{s.get('by_diagnostic_blocker_class')}`",
        f"- Underlying repair classes: `{s.get('by_underlying_repair_class')}`",
        f"- Effective flow blocker classes: `{s.get('by_effective_flow_blocker_class')}`",
        f"- Strict flow repair worklist: `{s.get('strict_flow_repair_worklist')}`",
        f"- Timing masked repair classes: `{s.get('timing_masked_repair_class_counts')}`",
        f"- Timing masked repair ICAOs: `{s.get('timing_masked_repair_icaos_by_class')}`",
        f"- Timing masked repair details: `{s.get('timing_masked_repair_details')}`",
        f"- Telegram model-quality-only upstream/current rows: **{s.get('telegram_model_quality_only_upstream_rows')} / {s.get('telegram_model_quality_only_rows')}**",
        f"- Telegram model-quality-only suppressed ICAOs: `{s.get('telegram_model_quality_only_suppressed_icaos')}`",
        f"- Telegram model-quality-only override reasons: `{s.get('telegram_model_quality_only_override_reason_counts')}`",
        f"- Telegram model-quality-only suppressed details: `{s.get('telegram_model_quality_only_suppressed_details')}`",
        f"- Paper permissions: `{s.get('by_paper_permission')}`",
        f"- Passed rows / passed non-strict: **{s.get('passed_rows')} / {s.get('passed_non_strict_rows')}**",
        f"- Passed non-strict by permission: `{s.get('passed_non_strict_by_permission')}`",
        f"- Passed non-strict blockers: `{s.get('passed_non_strict_by_blocker')}`",
        f"- Strict-review backlog rows: **{s.get('strict_review_backlog_rows')}**",
        f"- Strict-review backlog closed/pending: **{s.get('strict_review_backlog_closed_rows')} / {s.get('strict_review_backlog_pending_rows')}**",
        f"- Strict-review backlog PnL / win rate: **{s.get('strict_review_backlog_pnl_usd')} / {s.get('strict_review_backlog_win_rate')}**",
        f"- Strict-review backlog classes: `{s.get('by_strict_review_backlog_class')}`",
        f"- Strict-review backlog closed by class: `{s.get('strict_review_backlog_closed_by_class')}`",
        f"- Strict-review backlog class decisions: `{s.get('strict_review_backlog_class_decisions')}`",
        f"- Strict-review backlog loss details: `{s.get('strict_review_backlog_loss_details')}`",
        f"- Strict-review backlog ICAOs: `{s.get('strict_review_backlog_icaos')}`",
        f"- Top city/reason groups: `{s.get('top_city_reason_groups')}`",
        f"- Price diagnostics: `{s.get('by_price_diagnostic_class')}`",
        f"- Required price diagnostics: `{s.get('by_required_price_diagnostic_class')}`",
        f"- Required price context diagnostics: `{s.get('by_required_price_context_diagnostic_class')}`",
        f"- Required price context repair classes: `{s.get('by_required_price_context_repair_class')}`",
        f"- Price default bottleneck status: **{s.get('price_default_bottleneck_status')}**",
        f"- Defaulted price rows / gate-relevant: **{s.get('price_defaulted_rows')} / {s.get('price_defaulted_gate_relevant_rows')}**",
        f"- Defaulted price context: `{s.get('by_defaulted_price_context')}`",
        f"- Defaulted price repair context: `{s.get('by_defaulted_price_repair_context')}`",
        f"- Source diagnostics: `{s.get('by_source_diagnostic_class')}`",
        f"- Source repair classes: `{s.get('by_source_repair_class')}`",
        f"- Price blocker ICAOs: `{s.get('price_blocker_icaos')}`",
        "",
        "| Candidate | ICAO | Strategy | Side | Bucket | Price | Gate | Blockers |",
        "|---|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if not row.get("strict_paper_signal_candidate"):
            continue
        lines.append(
            "| {candidate} | `{icao}` | {strategy} | {side} | {bucket} | {price} | {gate} | `{blockers}` |".format(
                candidate=row.get("strict_paper_signal_candidate"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                price=row.get("entry_price"),
                gate=row.get("weather_brain_gate"),
                blockers=row.get("blockers"),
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
        writer = csv.DictWriter(handle, fieldnames=list(csv_fields), extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))
