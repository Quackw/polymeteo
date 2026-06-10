"""Output helpers for weather-brain source reliability drilldown.

These helpers format already-built payloads for operator reports only. They do
not read inputs, change source policy, alter paper permissions, or touch
Telegram/live behavior.
"""

from __future__ import annotations

from typing import Any, Mapping


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Source Reliability Drilldown Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no policy changes, no Telegram sends, no trading/live/risk changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By root cause: `{summary.get('by_root_cause')}`",
        f"- By nowcast repair class: `{summary.get('by_nowcast_repair_class')}`",
        f"- By post-peak closeout repair class: `{summary.get('by_post_peak_closeout_repair_class')}`",
        f"- By TAF conflict repair class: `{summary.get('by_taf_conflict_repair_class')}`",
        f"- By preview policy class: `{summary.get('by_preview_policy_class')}`",
        f"- By policy artifact state: `{summary.get('by_policy_artifact_state')}`",
        f"- By resolution class: `{summary.get('by_resolution_class')}`",
        f"- By current flow block type: `{summary.get('by_current_flow_block_type')}`",
        f"- By current lane exposure state: `{summary.get('by_current_lane_exposure_state')}`",
        f"- By source alert scope: `{summary.get('by_source_alert_scope')}`",
        f"- Source repair operator priority: `{summary.get('by_source_repair_operator_priority')}`",
        f"- Source repair priority queue: `{summary.get('source_repair_priority_queue')}`",
        f"- By observed source split: `{summary.get('by_observed_source_split_class')}`",
        f"- Source split journal samples: `{summary.get('source_split_journal_samples')}`",
        f"- Source split backfill added: `{summary.get('source_split_backfill_added')}`",
        f"- By durable source decision: `{summary.get('by_observed_source_durable_decision')}`",
        f"- Active lane source blockers: `{summary.get('active_lane_source_blocker_icaos')}`",
        f"- Active hard source repairs: `{summary.get('active_hard_source_repair_icaos')}`",
        f"- Background hard source repairs: `{summary.get('background_hard_source_repair_icaos')}`",
        f"- Source repairs waiting for timing/evidence: `{summary.get('source_repair_waiting_for_timing_or_evidence_icaos')}`",
        f"- Source watch/timing rows: `{summary.get('source_watch_or_timing_icaos')}`",
        f"- Source watch/timing by flow block: `{summary.get('source_watch_or_timing_by_flow_block')}`",
        f"- Observed source split repairs: `{summary.get('observed_source_split_repair_icaos')}`",
        f"- By replay evidence state: `{summary.get('by_replay_evidence_state')}`",
        f"- By replay operator state: `{summary.get('by_replay_operator_state')}`",
        f"- By replay promotion hint: `{summary.get('by_replay_promotion_hint')}`",
        f"- Nowcast vs observed replay: `{summary.get('nowcast_vs_observed_replay_icaos')}`",
        f"- TAF vs observed replay: `{summary.get('taf_vs_observed_replay_icaos')}`",
        f"- High TG risk: `{summary.get('high_tg_risk_icaos')}`",
        f"- Immediate next actions: `{summary.get('immediate_next_actions')}`",
        "",
        "| ICAO | Status | TG risk | Root cause | Queue | Flow block | Lane exposure | Alert scope | Priority | Resolution | Data gap | Safety state | Score | Settlement | Action |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---:|---|---|",
    ]
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    for row in rows:
        if isinstance(row, Mapping):
            lines.append(
                f"| `{row.get('icao')}` | {row.get('operational_status')} | {row.get('telegram_candidate_risk')} | "
                f"{row.get('root_cause')} | {row.get('repair_queue')} | {row.get('current_flow_block_type')} | "
                f"{row.get('current_lane_exposure_state')} | {row.get('source_alert_scope')} | {row.get('replay_priority')} | "
                f"{row.get('resolution_class')} | "
                f"{row.get('data_gap_type')} | {row.get('promotion_safety_state')} | "
                f"{row.get('reliability_score')} | {row.get('settlement_status')} | "
                f"{row.get('next_action')} |"
            )
    return "\n".join(lines).rstrip() + "\n"
