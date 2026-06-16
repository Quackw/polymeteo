"""Output helpers for weather-brain source reliability drilldown.

These helpers format already-built payloads for operator reports only. They do
not read inputs, change source policy, alter paper permissions, or touch
Telegram/live behavior.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


CSV_FIELDS = [
    "icao",
    "city",
    "source_name",
    "operational_status",
    "telegram_candidate_risk",
    "root_cause",
    "repair_queue",
    "replay_priority",
    "current_flow_block_type",
    "current_flow_interpretation",
    "current_lane_exposure_state",
    "source_alert_scope",
    "active_lane_exposure",
    "paper_row_count",
    "strict_signal_row_count",
    "paper_permissions_seen",
    "paper_timing_labels_seen",
    "city_timing_status",
    "city_timing_recommended_action",
    "city_timing_blocks_active_exposure",
    "strict_blockers_seen",
    "telegram_row_state",
    "telegram_blockers_seen",
    "recommended_action",
    "next_action",
    "reliability_score",
    "effective_grade",
    "conflict_class",
    "freshest_age_min",
    "fastest_source",
    "metar_age_min",
    "wu_age_min",
    "pws_age_min",
    "wu_metar_delta_c",
    "pws_metar_delta_c",
    "source_consistency_score",
    "observation_trust_score",
    "metar_observed_temp_c",
    "wu_observed_temp_c",
    "pws_observed_temp_c",
    "day_max_c",
    "actual_bucket_unit",
    "actual_bucket_c",
    "observed_source_split_class",
    "observed_source_split_tags",
    "observed_source_split_summary",
    "observed_source_split_sample_count",
    "observed_source_split_min_samples",
    "observed_source_split_rows_to_resolution",
    "observed_source_split_sample_state",
    "observed_source_split_decision",
    "observed_source_preferred_source",
    "observed_source_deweight_candidates",
    "observed_source_split_operator_decision",
    "observed_source_split_durable_sample_count",
    "observed_source_split_durable_min_samples",
    "observed_source_split_durable_rows_to_resolution",
    "observed_source_split_journal_state",
    "observed_source_truth_exact_counts",
    "observed_source_truth_closest_counts",
    "observed_source_avg_abs_error_c",
    "observed_source_durable_decision",
    "observed_source_durable_preferred_source",
    "observed_source_durable_deweight_candidates",
    "observed_source_durable_operator_decision",
    "observed_source_recent_split_decisions",
    "suggested_source_repair_step",
    "pws_support_rate",
    "pws_metar_divergence_rate",
    "nearby_support_rate",
    "source_reliability_score",
    "source_reliability_sample_size",
    "source_truth_scored_rows",
    "source_truth_usable_hit_rate",
    "settlement_status",
    "tg_row_state",
    "data_gap_type",
    "promotion_safety_state",
    "source_flags",
    "source_issues",
    "runtime_cycle_status",
    "runtime_updated_this_cycle",
    "preview_verdict",
    "preview_blocking_gates",
    "preview_blocking_reason",
    "preview_policy_class",
    "next_preview_policy_step",
    "policy_artifact_state",
    "policy_artifact_gaps",
    "thermal_issues",
    "nowcast_repair_class",
    "nowcast_repair_tags",
    "next_nowcast_repair_step",
    "post_peak_closeout_repair_class",
    "post_peak_closeout_repair_tags",
    "next_post_peak_closeout_repair_step",
    "taf_conflict_repair_class",
    "taf_conflict_repair_tags",
    "next_taf_conflict_repair_step",
    "resolution_class",
    "next_evidence_gate",
    "auto_unblock_allowed",
    "safe_policy_effect",
    "minimum_evidence_target",
    "replay_evidence_state",
    "replay_series_rows",
    "replay_closed_rows",
    "replay_truth_hit_rows",
    "replay_exact_rows",
    "replay_miss_rows",
    "replay_closed_dates",
    "replay_current_local_date",
    "replay_current_status",
    "replay_current_timing_class",
    "replay_current_head_visibility",
    "replay_current_truth_verdict",
    "replay_current_truth_bucket",
    "replay_current_bucket_error",
    "replay_current_primary_path",
    "replay_current_heating_path",
    "replay_current_latest_primary_bucket",
    "replay_current_next_action",
    "replay_promotion_hint",
    "unblock_conditions",
    "candidate_safety_rule",
]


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
        f"- Background runtime/source repairs: `{summary.get('background_runtime_source_repair_icaos')}`",
        f"- Runtime/source repairs still active: `{summary.get('runtime_repair_active_icaos')}`",
        f"- Runtime/source repairs on hold: `{summary.get('runtime_repair_hold_icaos')}`",
        f"- Runtime/source repairs sampling: `{summary.get('runtime_repair_sampling_icaos')}`",
        f"- Runtime/source repairs ready to clear/watch: `{summary.get('runtime_repair_ready_to_clear_icaos')}`",
        f"- Runtime/source repairs still visible in watch scope: `{summary.get('runtime_repair_watch_scope_icaos')}`",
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


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    csv_fields: Sequence[str],
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_fields), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])
