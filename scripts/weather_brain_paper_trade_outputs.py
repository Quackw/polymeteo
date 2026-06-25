"""Markdown renderers for the weather brain paper simulator.

These helpers are output-only. They do not compute paper permissions, modify
history, send Telegram messages, place orders, change live flags, or alter risk
limits.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


CSV_FIELDS = [
    "paper_permission",
    "base_paper_permission",
    "paper_soft_reason",
    "paper_trial_reason",
    "paper_observation_reason",
    "paper_timing_label",
    "preflip_bucket_used_for_link",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
    "diagnostic_blocker_reason_group",
    "operational_policy_reason",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "paper_case_duplicate_count",
    "paper_case_source_boards",
    "paper_case_permissions_seen",
    "paper_case_outcomes_seen",
    "icao",
    "city",
    "local_date",
    "strategy",
    "source_board",
    "strategy_decision",
    "strategy_decision_reason",
    "strategy_score",
    "side",
    "strategy_bucket",
    "entry_price",
    "entry_price_raw",
    "entry_price_defaulted",
    "entry_price_source",
    "weather_brain_gate",
    "brain_verdict",
    "current_brain_verdict",
    "current_source_trust",
    "decision_snapshot_mismatch",
    "current_decision_repair_cleared",
    "brain_primary_bucket",
    "gap_priority",
    "truth_bucket",
    "truth_audit_verdict",
    "alignment_reason",
    "paper_case_history_key",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "history_seen_count",
    "current_paper_permission",
    "current_paper_outcome",
    "paper_permissions_seen_history",
    "paper_outcomes_seen_history",
    "ever_strict_supported",
    "ever_soft_supported",
    "ever_trial_supported",
    "ever_simulated",
    "ever_closed",
    "historical_paper_outcome",
    "historical_paper_win",
    "historical_paper_pnl_usd",
    "historical_truth_bucket",
    "historical_closed_at_utc",
]


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Paper Trade Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only simulation gated by weather brain**. No real orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Raw rows before dedup: **{s.get('raw_rows_before_dedup')}**",
        f"- Duplicate paper cases / rows removed: **{s.get('duplicate_paper_cases')} / {s.get('duplicate_rows_removed')}**",
        f"- Rows with / without strategy bucket: **{s.get('paper_rows_with_strategy_bucket')} / {s.get('paper_rows_missing_strategy_bucket')}**",
        f"- Weather-supported paper rows: **{s.get('paper_supported_rows')}**",
        f"- Soft-supported paper rows: **{s.get('paper_soft_supported_rows')}**",
        f"- Trial-supported paper rows: **{s.get('paper_trial_supported_rows')}**",
        f"- Observation candidate rows: **{s.get('paper_observation_candidate_rows')}**",
        f"- All tradable paper rows: **{s.get('paper_supported_rows_all')}**",
        f"- All simulated paper rows: **{s.get('paper_simulated_rows_all')}**",
        f"- Blocked rows / actionable blocked / strategy-without-bucket: **{s.get('paper_blocked_rows')} / {s.get('paper_actionable_blocked_rows')} / {s.get('paper_blocked_strategy_without_bucket_rows')}**",
        f"- Money-lane rows / blocked / actionable blocked: **{s.get('paper_money_lane_rows')} / {s.get('paper_money_lane_blocked_rows')} / {s.get('paper_money_lane_actionable_blocked_rows')}**",
        f"- Money-lane current repair-focus rows: **{s.get('paper_money_lane_current_repair_focus_rows')}** `{s.get('paper_money_lane_current_repair_focus_icaos')}`",
        f"- Money-lane live-now repair-focus rows: **{s.get('paper_money_lane_current_live_repair_focus_rows')}** `{s.get('paper_money_lane_current_live_repair_focus_icaos')}`",
        f"- Money-lane post-window repair-focus rows: **{s.get('paper_money_lane_post_window_repair_focus_rows')}** `{s.get('paper_money_lane_post_window_repair_focus_icaos')}`",
        f"- Money-lane post-window repair-focus details: `{s.get('paper_money_lane_post_window_repair_focus_details')}`",
        f"- Money-lane source-shadowed quality rows: **{s.get('paper_money_lane_source_shadowed_quality_focus_rows')}** `{s.get('paper_money_lane_source_shadowed_quality_focus_icaos')}`",
        f"- Money-lane source-shadowed quality details: `{s.get('paper_money_lane_source_shadowed_quality_focus_details')}`",
        f"- Money-lane zero reason: `{s.get('paper_money_lane_zero_reason')}`",
        f"- Research rows / actionable blocked: **{s.get('paper_research_rows')} / {s.get('paper_research_actionable_blocked_rows')}**",
        f"- Closed paper rows: **{s.get('paper_closed_rows')}**",
        f"- Soft-closed paper rows: **{s.get('paper_soft_closed_rows')}**",
        f"- Trial-closed paper rows: **{s.get('paper_trial_closed_rows')}**",
        f"- Pending truth rows: **{s.get('paper_pending_truth_rows')}**",
        f"- Soft pending truth rows: **{s.get('paper_soft_pending_truth_rows')}**",
        f"- Trial pending truth rows: **{s.get('paper_trial_pending_truth_rows')}**",
        f"- Observation pending truth rows: **{s.get('paper_observation_pending_truth_rows')}**",
        f"- Paper wins/losses: **{s.get('paper_wins')} / {s.get('paper_losses')}**",
        f"- Paper PnL: **{s.get('paper_pnl_usd')}**",
        f"- Soft paper PnL: **{s.get('paper_soft_pnl_usd')}**",
        f"- Trial paper PnL: **{s.get('paper_trial_pnl_usd')}**",
        f"- Observation paper PnL: **{s.get('paper_observation_pnl_usd')}**",
        f"- Actionable blocker classes: `{s.get('by_actionable_blocker_class')}`",
        f"- All strategy rows: `{s.get('by_strategy_all_rows')}`",
        f"- Money-lane strategy rows: `{s.get('by_money_lane_strategy')}`",
        f"- Money-lane strategy vs blocker classes: `{s.get('by_money_lane_strategy_actionable_blocker_class')}`",
        f"- Money-lane strategy vs reason groups: `{s.get('by_money_lane_strategy_actionable_reason_group')}`",
        f"- Money-lane strategy vs preflip link status: `{s.get('by_money_lane_strategy_preflip_bucket_link_status')}`",
        f"- Money-lane strategy vs candidate source: `{s.get('by_money_lane_strategy_candidate_bucket_source')}`",
        f"- Money-lane current bucket-alignment details: `{s.get('paper_money_lane_current_bucket_alignment_details')}`",
        f"- Money-lane current timing details: `{s.get('paper_money_lane_current_timing_details')}`",
        f"- Money-lane current preflip reasons: `{s.get('by_money_lane_current_preflip_signal_reason')}`",
        f"- Money-lane current Telegram blockers: `{s.get('by_money_lane_current_telegram_blocker')}`",
        f"- Money-lane current before-peak hours: `{s.get('paper_money_lane_current_before_peak_hours')}`",
        f"- Strategy bucket missing classes: `{s.get('by_strategy_bucket_missing_class')}`",
        f"- Preflip bucket sources: `{s.get('by_preflip_bucket_used_source')}`",
        f"- Preflip bucket link status: `{s.get('by_preflip_bucket_link_status')}`",
        "",
        "| Permission | Outcome | ICAO | Strategy | Side | Bucket | Gate | Truth | PnL |",
        "|---|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {perm} | {outcome} | `{icao}` | {strategy} | {side} | {bucket} | {gate} | {truth} | {pnl} |".format(
                perm=row.get("paper_permission"),
                outcome=row.get("paper_outcome"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                gate=row.get("weather_brain_gate"),
                truth=row.get("truth_bucket"),
                pnl=row.get("paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"


def render_history_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    strict = s.get("history_strict_performance") if isinstance(s.get("history_strict_performance"), Mapping) else {}
    soft = s.get("history_soft_performance") if isinstance(s.get("history_soft_performance"), Mapping) else {}
    trial = s.get("history_trial_performance") if isinstance(s.get("history_trial_performance"), Mapping) else {}
    observation = (
        s.get("history_observation_performance")
        if isinstance(s.get("history_observation_performance"), Mapping)
        else {}
    )
    lines = [
        "# Weather Brain Paper Trade Simulator History",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **persistent paper simulation history**. This accumulates paper cases across snapshot rebuilds. No real orders, no live flags.",
        "",
        f"- History rows: **{s.get('history_rows')}**",
        f"- Ever strict / soft / trial / observation: **{s.get('history_ever_strict_supported_rows')} / {s.get('history_ever_soft_supported_rows')} / {s.get('history_ever_trial_supported_rows')} / {s.get('history_ever_observation_candidate_rows')}**",
        f"- Ever closed rows: **{s.get('history_ever_closed_rows')}**",
        f"- Strict closed W/L/PnL: **{strict.get('wins')} / {strict.get('losses')} / {strict.get('pnl_usd')}**",
        f"- Soft closed W/L/PnL: **{soft.get('wins')} / {soft.get('losses')} / {soft.get('pnl_usd')}**",
        f"- Trial closed W/L/PnL: **{trial.get('wins')} / {trial.get('losses')} / {trial.get('pnl_usd')}**",
        f"- Observation closed W/L/PnL: **{observation.get('wins')} / {observation.get('losses')} / {observation.get('pnl_usd')}**",
        "",
        "| First seen | Last seen | ICAO | Strategy | Side | Bucket | Current permission | Historical outcome | PnL |",
        "|---|---|---:|---|---:|---:|---|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {first} | {last} | `{icao}` | {strategy} | {side} | {bucket} | {perm} | {outcome} | {pnl} |".format(
                first=row.get("first_seen_at_utc"),
                last=row.get("last_seen_at_utc"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                perm=row.get("current_paper_permission"),
                outcome=row.get("historical_paper_outcome"),
                pnl=row.get("historical_paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"


def _write_rows_csv(path: Path, payload: Mapping[str, Any], csv_fields: Sequence[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_fields), extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def write_outputs(
    payload: Mapping[str, Any],
    history_payload: Mapping[str, Any] | None = None,
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    history_json: Path,
    history_md: Path,
    history_csv: Path,
    csv_fields: Sequence[str] = CSV_FIELDS,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    _write_rows_csv(output_csv, payload, csv_fields)
    if history_payload is not None:
        history_json.write_text(json.dumps(history_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        history_md.write_text(render_history_markdown(history_payload), encoding="utf-8")
        _write_rows_csv(history_csv, history_payload, csv_fields)
