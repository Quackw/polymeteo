"""Output renderers for the strict paper signal board.

These helpers are formatting-only. They do not select candidates, change gates,
send Telegram messages, place orders, or mutate runtime state.
"""

from __future__ import annotations

from typing import Any, Mapping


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
