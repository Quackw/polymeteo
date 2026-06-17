"""Summary helpers for source reliability drilldown board.

Pure aggregation only: no file reads/writes, no policy changes, no Telegram,
live, risk, or order side effects.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.weather_brain_source_replay_priority import (
    source_repair_operator_priority,
    source_repair_priority_item,
)


def _counter(rows: Sequence[Mapping[str, Any]], field: str) -> dict[str, int]:
    return dict(Counter(str(row.get(field)) for row in rows))


def _counter_present(rows: Sequence[Mapping[str, Any]], field: str) -> dict[str, int]:
    return dict(Counter(str(row.get(field)) for row in rows if row.get(field)))


def _ordered_unique_icaos(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in seen:
            continue
        seen.add(icao)
        ordered.append(icao)
    return ordered


def _format_icao_list(rows: Sequence[Mapping[str, Any]], *, limit: int = 5) -> str:
    ordered = _ordered_unique_icaos(rows)
    if not ordered:
        return ""
    if len(ordered) <= limit:
        return ", ".join(ordered)
    shown = ", ".join(ordered[:limit])
    return f"{shown} (+{len(ordered) - limit} more)"


def _observed_source_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "root_cause": row.get("root_cause"),
        "current_lane_exposure_state": row.get("current_lane_exposure_state"),
        "source_alert_scope": row.get("source_alert_scope"),
        "observed_source_split_class": row.get("observed_source_split_class"),
        "observed_source_split_tags": row.get("observed_source_split_tags"),
        "observed_source_split_summary": row.get("observed_source_split_summary"),
        "observed_source_errors_c": row.get("observed_source_errors_c"),
        "observed_source_signed_errors_c": row.get("observed_source_signed_errors_c"),
        "observed_source_exact_match_sources": row.get("observed_source_exact_match_sources"),
        "observed_source_closest_sources": row.get("observed_source_closest_sources"),
        "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
        "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
        "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
        "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
        "observed_source_split_decision": row.get("observed_source_split_decision"),
        "observed_source_preferred_source": row.get("observed_source_preferred_source"),
        "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
        "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
        "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
        "observed_source_split_durable_min_samples": row.get("observed_source_split_durable_min_samples"),
        "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
        "observed_source_durable_decision": row.get("observed_source_durable_decision"),
        "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
        "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
        "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
        "next_evidence_gate": row.get("next_evidence_gate"),
        "minimum_evidence_target": row.get("minimum_evidence_target"),
        "suggested_source_repair_step": row.get("suggested_source_repair_step"),
    }


def _replay_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "data_gap_type": row.get("data_gap_type"),
        "repair_queue": row.get("source_replay_queue"),
        "replay_priority": row.get("source_replay_priority"),
        "current_lane_exposure_state": row.get("current_lane_exposure_state"),
        "source_alert_scope": row.get("source_alert_scope"),
        "active_lane_exposure": row.get("active_lane_exposure"),
        "replay_evidence_state": row.get("replay_evidence_state"),
        "replay_closed_rows": row.get("replay_closed_rows"),
        "replay_miss_rows": row.get("replay_miss_rows"),
        "replay_operator_state": row.get("replay_operator_state"),
        "replay_operator_action": row.get("replay_operator_action"),
        "next_evidence_gate": row.get("next_evidence_gate"),
        "observed_source_split_class": row.get("observed_source_split_class"),
        "observed_source_split_summary": row.get("observed_source_split_summary"),
        "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
        "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
        "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
        "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
        "observed_source_split_decision": row.get("observed_source_split_decision"),
        "observed_source_preferred_source": row.get("observed_source_preferred_source"),
        "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
        "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
        "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
        "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
        "observed_source_durable_decision": row.get("observed_source_durable_decision"),
        "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
        "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
        "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
        "suggested_source_repair_step": row.get("suggested_source_repair_step"),
    }


def _source_repair_wait_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "root_cause": row.get("root_cause"),
        "current_lane_exposure_state": row.get("current_lane_exposure_state"),
        "city_timing_status": row.get("city_timing_status"),
        "city_timing_recommended_action": row.get("city_timing_recommended_action"),
        "city_timing_blocks_active_exposure": row.get("city_timing_blocks_active_exposure"),
        "next_evidence_gate": row.get("next_evidence_gate"),
        "safe_policy_effect": row.get("safe_policy_effect"),
        "observed_source_split_class": row.get("observed_source_split_class"),
        "observed_source_split_summary": row.get("observed_source_split_summary"),
        "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
        "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
        "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
        "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
        "observed_source_split_decision": row.get("observed_source_split_decision"),
        "observed_source_preferred_source": row.get("observed_source_preferred_source"),
        "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
        "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
        "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
        "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
        "observed_source_durable_decision": row.get("observed_source_durable_decision"),
        "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
        "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
        "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
        "suggested_source_repair_step": row.get("suggested_source_repair_step"),
    }


def _current_evidence_gate_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    durable_rows_to_resolution = row.get("observed_source_split_durable_rows_to_resolution")
    current_rows_to_resolution = row.get("observed_source_split_rows_to_resolution")
    sample_state = str(row.get("observed_source_split_sample_state") or "")
    durable_complete = durable_rows_to_resolution == 0
    current_gap = bool(current_rows_to_resolution)
    timing_blocks = bool(row.get("city_timing_blocks_active_exposure"))
    historical_backfill_helpful = not (
        durable_complete and current_gap and sample_state == "current_snapshot_only"
    )
    if timing_blocks and current_gap:
        blocking_gate = "local_timing_window_and_fresh_current_source_split"
    elif timing_blocks:
        blocking_gate = "local_timing_window"
    elif current_gap:
        blocking_gate = "fresh_current_source_split"
    else:
        blocking_gate = str(row.get("next_evidence_gate") or "operator_review")
    return {
        "icao": row.get("icao"),
        "repair_queue": row.get("source_replay_queue"),
        "replay_priority": row.get("source_replay_priority"),
        "root_cause": row.get("root_cause"),
        "blocking_gate": blocking_gate,
        "historical_backfill_helpful": historical_backfill_helpful,
        "current_lane_exposure_state": row.get("current_lane_exposure_state"),
        "source_alert_scope": row.get("source_alert_scope"),
        "city_timing_status": row.get("city_timing_status"),
        "city_timing_recommended_action": row.get("city_timing_recommended_action"),
        "city_timing_timezone": row.get("city_timing_timezone"),
        "city_timing_local_time": row.get("city_timing_local_time"),
        "city_timing_local_hour": row.get("city_timing_local_hour"),
        "city_timing_entry_open_hour": row.get("city_timing_entry_open_hour"),
        "city_timing_entry_close_hour": row.get("city_timing_entry_close_hour"),
        "city_timing_minutes_until_entry_open": row.get("city_timing_minutes_until_entry_open"),
        "city_timing_minutes_until_entry_close": row.get("city_timing_minutes_until_entry_close"),
        "next_evidence_gate": row.get("next_evidence_gate"),
        "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
        "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
        "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
        "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
        "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
        "observed_source_split_durable_rows_to_resolution": durable_rows_to_resolution,
        "observed_source_durable_decision": row.get("observed_source_durable_decision"),
        "suggested_source_repair_step": row.get("suggested_source_repair_step"),
    }


def _summary_next_action(
    *,
    active_hard_source_repairs: Sequence[Mapping[str, Any]],
    runtime_repair_sampling_rows: Sequence[Mapping[str, Any]],
    runtime_repair_ready_to_clear_rows: Sequence[Mapping[str, Any]],
    nowcast_replay_rows: Sequence[Mapping[str, Any]],
    source_watch_or_timing_rows: Sequence[Mapping[str, Any]],
) -> str:
    if active_hard_source_repairs:
        focus = _format_icao_list(active_hard_source_repairs)
        return (
            f"repair active hard source blockers first: {focus}; "
            "keep Telegram and strict-review promotion suppressed until source paths are clean"
        )
    if runtime_repair_sampling_rows:
        sampling = _format_icao_list(runtime_repair_sampling_rows)
        ready = _format_icao_list(runtime_repair_ready_to_clear_rows)
        if ready:
            return (
                f"collect required clean runtime/source samples for {sampling}; "
                f"separately clear {ready} from repair queue to normal watch/shadow review"
            )
        return f"collect required clean runtime/source samples for {sampling} before normal watch/shadow clearance"
    if runtime_repair_ready_to_clear_rows:
        ready = _format_icao_list(runtime_repair_ready_to_clear_rows)
        return (
            f"clear {ready} from runtime repair queue to normal watch/shadow review; "
            "no active hard source blocker is currently leading"
        )
    if nowcast_replay_rows:
        focus_row = nowcast_replay_rows[0]
        focus_icao = str(focus_row.get("icao") or "").strip().upper() or "watch-only replay rows"
        replay_action = str(
            focus_row.get("replay_operator_action")
            or focus_row.get("replay_current_next_action")
            or focus_row.get("next_action")
            or "keep replay in watch/shadow mode until fresh truth and timing arrive"
        ).strip()
        return f"keep {focus_icao} in watch/shadow replay only: {replay_action}"
    if source_watch_or_timing_rows:
        focus = _format_icao_list(source_watch_or_timing_rows)
        return (
            f"no active source repair fire; keep {focus} in normal watch/shadow review "
            "until fresh in-window evidence arrives"
        )
    return "no active source repair blocker is currently leading; continue normal watch/shadow monitoring"


def build_source_reliability_summary(
    *,
    out_rows: Sequence[Mapping[str, Any]],
    source_split_journal: Mapping[str, Any],
    source_split_journal_json: Path | None,
    source_split_backfill_enabled: bool,
    source_split_backfill_added: int,
    backtest_snapshot_dir: Path | None,
    source_split_backfill_max_files: int,
    source_split_backfill_icaos: set[str] | None,
) -> dict[str, Any]:
    runtime_repair_active_statuses = {
        "still_blocked",
        "collecting_clean_samples",
    }
    runtime_repair_ready_statuses = {
        "repair_ready_to_clear_to_watch",
        "evidence_ready_for_review",
    }
    runtime_repair_active_verdicts = {"hold_repair", "continue_sampling"}
    priority_rank = {"P1": 0, "P2": 1, "watch": 2}
    immediate_next_actions = [
        {
            "icao": row.get("icao"),
            "root_cause": row.get("root_cause"),
            "repair_queue": row.get("repair_queue"),
            "replay_priority": row.get("replay_priority"),
            "next_action": row.get("next_action"),
            "data_gap_type": row.get("data_gap_type"),
            "observed_source_split_class": row.get("observed_source_split_class"),
            "observed_source_split_summary": row.get("observed_source_split_summary"),
            "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
            "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
            "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
            "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
            "observed_source_split_decision": row.get("observed_source_split_decision"),
            "observed_source_preferred_source": row.get("observed_source_preferred_source"),
            "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
            "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
            "suggested_source_repair_step": row.get("suggested_source_repair_step"),
            "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
            "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
            "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
            "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
            "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
            "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
        }
        for row in sorted(
            out_rows,
            key=lambda item: (
                priority_rank.get(str(item.get("replay_priority") or ""), 9),
                str(item.get("repair_queue") or ""),
                str(item.get("icao") or ""),
            ),
        )
        if row.get("replay_priority") in {"P1", "P2"}
    ][:12]
    active_hard_source_repairs = [
        row
        for row in out_rows
        if row.get("source_hard_repair_required")
        and row.get("source_alert_scope") == "active_lane_source_blocker"
    ]
    background_hard_source_repairs = [
        row
        for row in out_rows
        if row.get("source_hard_repair_required")
        and row.get("source_alert_scope") != "active_lane_source_blocker"
    ]
    background_runtime_source_repairs = [
        row
        for row in out_rows
        if not row.get("source_hard_repair_required")
        and row.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
    ]
    runtime_repair_active_rows = [
        row
        for row in out_rows
        if str(row.get("runtime_repair_clearance_verdict") or "") in runtime_repair_active_verdicts
        or str(row.get("runtime_repair_status") or "") in runtime_repair_active_statuses
    ]
    runtime_repair_hold_rows = [
        row
        for row in runtime_repair_active_rows
        if str(row.get("runtime_repair_clearance_verdict") or "") == "hold_repair"
        or str(row.get("runtime_repair_status") or "") == "still_blocked"
    ]
    runtime_repair_sampling_rows = [
        row
        for row in runtime_repair_active_rows
        if str(row.get("runtime_repair_clearance_verdict") or "") == "continue_sampling"
        or str(row.get("runtime_repair_status") or "") == "collecting_clean_samples"
    ]
    runtime_repair_ready_to_clear_rows = [
        row
        for row in out_rows
        if str(row.get("runtime_repair_status") or "") in runtime_repair_ready_statuses
    ]
    runtime_repair_watch_scope_rows = [
        row
        for row in out_rows
        if str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
        and (
            str(row.get("runtime_repair_clearance_verdict") or "") in runtime_repair_active_verdicts
            or str(row.get("runtime_repair_status") or "") in runtime_repair_active_statuses
            or str(row.get("runtime_repair_status") or "") in runtime_repair_ready_statuses
        )
    ]
    source_watch_or_timing_rows = [
        row
        for row in out_rows
        if not row.get("source_hard_repair_required")
        and row.get("source_alert_scope") == "watch_or_advisory_no_hard_source"
    ]
    observed_source_split_repair_rows = [
        row
        for row in out_rows
        if row.get("resolution_class") == "observed_source_split_replay_required"
    ]
    observed_source_split_repair_details = [
        _observed_source_detail(row) for row in observed_source_split_repair_rows
    ]
    nowcast_replay_rows = [
        row
        for row in out_rows
        if row.get("source_replay_queue")
        in {"direct_nowcast_replay", "observed_source_split_replay", "observed_support_refresh", "nocturnal_daymax_replay"}
        or row.get("data_gap_type")
        in {"nowcast_vs_observed_conflict", "nocturnal_daymax_vs_daytime_heating_conflict"}
    ]
    nowcast_replay_plan = [
        {
            "icao": row.get("icao"),
            "root_cause": row.get("root_cause"),
            "data_gap_type": row.get("data_gap_type"),
            "repair_queue": row.get("source_replay_queue"),
            "replay_priority": row.get("source_replay_priority"),
            "current_lane_exposure_state": row.get("current_lane_exposure_state"),
            "active_lane_exposure": row.get("active_lane_exposure"),
            "source_alert_scope": row.get("source_alert_scope"),
            "source_hard_repair_required": row.get("source_hard_repair_required"),
            "replay_operator_state": row.get("replay_operator_state"),
            "replay_operator_action": row.get("replay_operator_action"),
            "next_evidence_gate": row.get("next_evidence_gate"),
            "minimum_evidence_target": row.get("minimum_evidence_target"),
            "observed_source_split_class": row.get("observed_source_split_class"),
            "observed_source_split_summary": row.get("observed_source_split_summary"),
            "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
            "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
            "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
            "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
            "observed_source_split_decision": row.get("observed_source_split_decision"),
            "observed_source_preferred_source": row.get("observed_source_preferred_source"),
            "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
            "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
            "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
            "observed_source_split_durable_min_samples": row.get("observed_source_split_durable_min_samples"),
            "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
            "observed_source_split_journal_state": row.get("observed_source_split_journal_state"),
            "observed_source_truth_exact_counts": row.get("observed_source_truth_exact_counts"),
            "observed_source_truth_closest_counts": row.get("observed_source_truth_closest_counts"),
            "observed_source_avg_abs_error_c": row.get("observed_source_avg_abs_error_c"),
            "observed_source_durable_decision": row.get("observed_source_durable_decision"),
            "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
            "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
            "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
            "suggested_source_repair_step": row.get("suggested_source_repair_step"),
        }
        for row in nowcast_replay_rows
    ]
    operator_priority_rank = {"P0": 0, "P1": 1, "P2": 2, "watch": 3}
    source_repair_priority_queue = [
        source_repair_priority_item(row)
        for row in sorted(
            out_rows,
            key=lambda item: (
                operator_priority_rank.get(source_repair_operator_priority(item), 9),
                str(item.get("repair_queue") or ""),
                str(item.get("root_cause") or ""),
                str(item.get("icao") or ""),
            ),
        )
        if source_repair_operator_priority(row) in {"P0", "P1", "P2"}
        or row.get("repair_queue") in {"source_preference_review", "source_truth_sample"}
    ][:24]
    current_evidence_gate_rows = [
        row
        for row in out_rows
        if row.get("source_replay_priority") in {"P1", "P2"}
        and (
            row.get("source_hard_repair_required")
            or row.get("source_replay_queue")
            in {"observed_source_split_replay", "observed_support_refresh", "nocturnal_daymax_replay"}
        )
    ]
    return {
        "rows": len(out_rows),
        "by_root_cause": _counter(out_rows, "root_cause"),
        "by_nowcast_repair_class": _counter_present(out_rows, "nowcast_repair_class"),
        "by_post_peak_closeout_repair_class": _counter_present(out_rows, "post_peak_closeout_repair_class"),
        "by_taf_conflict_repair_class": _counter_present(out_rows, "taf_conflict_repair_class"),
        "by_preview_policy_class": _counter_present(out_rows, "preview_policy_class"),
        "by_policy_artifact_state": _counter(out_rows, "policy_artifact_state"),
        "by_resolution_class": _counter(out_rows, "resolution_class"),
        "by_replay_evidence_state": _counter_present(out_rows, "replay_evidence_state"),
        "by_replay_promotion_hint": _counter_present(out_rows, "replay_promotion_hint"),
        "by_replay_operator_state": _counter_present(out_rows, "replay_operator_state"),
        "by_operational_status": _counter(out_rows, "operational_status"),
        "by_promotion_block_type": _counter(out_rows, "promotion_block_type"),
        "by_source_replay_queue": _counter(out_rows, "source_replay_queue"),
        "by_source_replay_priority": _counter(out_rows, "source_replay_priority"),
        "by_source_repair_operator_priority": dict(
            Counter(source_repair_operator_priority(row) for row in out_rows)
        ),
        "source_repair_priority_queue": source_repair_priority_queue,
        "by_current_flow_block_type": _counter(out_rows, "current_flow_block_type"),
        "by_current_lane_exposure_state": _counter(out_rows, "current_lane_exposure_state"),
        "by_source_alert_scope": _counter(out_rows, "source_alert_scope"),
        "by_hard_source_diagnostic_class": _counter_present(out_rows, "hard_source_diagnostic_class"),
        "by_observed_source_split_class": _counter_present(out_rows, "observed_source_split_class"),
        "source_split_journal_path": str(source_split_journal_json) if source_split_journal_json else None,
        "source_split_journal_samples": len(source_split_journal.get("samples") or []),
        "source_split_backfill_enabled": source_split_backfill_enabled,
        "source_split_backfill_added": source_split_backfill_added,
        "source_split_backfill_snapshot_dir": str(backtest_snapshot_dir) if backtest_snapshot_dir else None,
        "source_split_backfill_max_files": source_split_backfill_max_files,
        "source_split_backfill_icaos": sorted(source_split_backfill_icaos) if source_split_backfill_icaos else [],
        "current_evidence_gate_details": [
            _current_evidence_gate_detail(row)
            for row in sorted(
                current_evidence_gate_rows,
                key=lambda item: (
                    priority_rank.get(str(item.get("source_replay_priority") or ""), 9),
                    str(item.get("source_replay_queue") or ""),
                    str(item.get("icao") or ""),
                ),
            )
        ],
        "by_observed_source_durable_decision": _counter_present(out_rows, "observed_source_durable_decision"),
        "hard_source_repair_icaos": [row.get("icao") for row in out_rows if row.get("source_hard_repair_required")],
        "active_hard_source_repair_icaos": [row.get("icao") for row in active_hard_source_repairs],
        "background_hard_source_repair_icaos": [row.get("icao") for row in background_hard_source_repairs],
        "background_runtime_source_repair_icaos": [
            row.get("icao") for row in background_runtime_source_repairs
        ],
        "runtime_repair_active_icaos": [row.get("icao") for row in runtime_repair_active_rows],
        "runtime_repair_hold_icaos": [row.get("icao") for row in runtime_repair_hold_rows],
        "runtime_repair_sampling_icaos": [row.get("icao") for row in runtime_repair_sampling_rows],
        "runtime_repair_ready_to_clear_icaos": [
            row.get("icao") for row in runtime_repair_ready_to_clear_rows
        ],
        "runtime_repair_watch_scope_icaos": [row.get("icao") for row in runtime_repair_watch_scope_rows],
        "source_watch_or_timing_icaos": [row.get("icao") for row in source_watch_or_timing_rows],
        "source_watch_or_timing_by_flow_block": dict(
            Counter(str(row.get("current_flow_block_type")) for row in source_watch_or_timing_rows)
        ),
        "observed_source_split_repair_icaos": [row.get("icao") for row in observed_source_split_repair_rows],
        "observed_source_split_repair_details": observed_source_split_repair_details,
        "observed_source_split_replay_details": observed_source_split_repair_details,
        "hard_source_repair_by_alert_scope": dict(
            Counter(
                str(row.get("source_alert_scope"))
                for row in out_rows
                if row.get("source_hard_repair_required") and row.get("source_alert_scope")
            )
        ),
        "hard_source_repair_details": [
            {
                "icao": row.get("icao"),
                "root_cause": row.get("root_cause"),
                "diagnostic_class": row.get("hard_source_diagnostic_class"),
                "components": row.get("hard_source_diagnostic_components"),
                "next_evidence_gate": row.get("next_evidence_gate"),
                "observed_source_split_class": row.get("observed_source_split_class"),
                "observed_source_split_summary": row.get("observed_source_split_summary"),
                "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
                "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
                "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
                "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
                "observed_source_split_decision": row.get("observed_source_split_decision"),
                "observed_source_preferred_source": row.get("observed_source_preferred_source"),
                "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
                "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
                "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
                "observed_source_durable_decision": row.get("observed_source_durable_decision"),
                "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
                "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
                "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
                "suggested_source_repair_step": row.get("suggested_source_repair_step"),
                "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                "source_alert_scope": row.get("source_alert_scope"),
                "city_timing_status": row.get("city_timing_status"),
                "city_timing_recommended_action": row.get("city_timing_recommended_action"),
                "city_timing_blocks_active_exposure": row.get("city_timing_blocks_active_exposure"),
            }
            for row in out_rows
            if row.get("source_hard_repair_required")
        ],
        "active_lane_source_blocker_icaos": [
            row.get("icao")
            for row in out_rows
            if row.get("source_alert_scope") == "active_lane_source_blocker"
        ],
        "source_repair_waiting_for_timing_or_evidence_icaos": [
            row.get("icao")
            for row in out_rows
            if row.get("source_hard_repair_required")
            and row.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
        ],
        "source_repair_waiting_for_timing_or_evidence_details": [
            _source_repair_wait_detail(row)
            for row in out_rows
            if row.get("source_hard_repair_required")
            and row.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
        ],
        "direct_nowcast_replay_icaos": [
            row.get("icao") for row in out_rows if row.get("source_replay_queue") == "direct_nowcast_replay"
        ],
        "observed_source_split_replay_icaos": [
            row.get("icao") for row in out_rows if row.get("source_replay_queue") == "observed_source_split_replay"
        ],
        "observed_support_refresh_icaos": [
            row.get("icao") for row in out_rows if row.get("source_replay_queue") == "observed_support_refresh"
        ],
        "nowcast_vs_observed_replay_icaos": [row.get("icao") for row in nowcast_replay_rows],
        "nowcast_vs_observed_replay_details": [_replay_detail(row) for row in nowcast_replay_rows],
        "nowcast_replay_plan": nowcast_replay_plan,
        "post_peak_closeout_replay_icaos": [
            row.get("icao")
            for row in out_rows
            if row.get("source_replay_queue") == "post_peak_closeout_replay"
        ],
        "post_peak_closeout_replay_details": [
            {
                "icao": row.get("icao"),
                "data_gap_type": row.get("data_gap_type"),
                "repair_queue": row.get("source_replay_queue"),
                "replay_priority": row.get("source_replay_priority"),
                "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                "active_lane_exposure": row.get("active_lane_exposure"),
                "source_alert_scope": row.get("source_alert_scope"),
                "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
                "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
                "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
                "observed_source_split_summary": row.get("observed_source_split_summary"),
                "observed_source_split_decision": row.get("observed_source_split_decision"),
                "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                "replay_evidence_state": row.get("replay_evidence_state"),
                "replay_closed_rows": row.get("replay_closed_rows"),
                "replay_exact_rows": row.get("replay_exact_rows"),
                "replay_miss_rows": row.get("replay_miss_rows"),
                "replay_current_status": row.get("replay_current_status"),
                "replay_current_timing_class": row.get("replay_current_timing_class"),
                "replay_current_next_action": row.get("replay_current_next_action"),
                "replay_operator_state": row.get("replay_operator_state"),
                "replay_operator_action": row.get("replay_operator_action"),
            }
            for row in out_rows
            if row.get("source_replay_queue") == "post_peak_closeout_replay"
        ],
        "taf_context_icaos": [
            row.get("icao")
            for row in out_rows
            if row.get("source_replay_queue") in {"taf_context_or_bypass", "taf_vs_observed_reconcile"}
        ],
        "taf_vs_observed_replay_icaos": [
            row.get("icao") for row in out_rows if row.get("source_replay_queue") == "taf_vs_observed_reconcile"
        ],
        "taf_vs_observed_replay_details": [
            {
                "icao": row.get("icao"),
                "data_gap_type": row.get("data_gap_type"),
                "repair_queue": row.get("source_replay_queue"),
                "replay_priority": row.get("source_replay_priority"),
                "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                "source_alert_scope": row.get("source_alert_scope"),
                "active_lane_exposure": row.get("active_lane_exposure"),
                "replay_evidence_state": row.get("replay_evidence_state"),
                "replay_closed_rows": row.get("replay_closed_rows"),
                "replay_miss_rows": row.get("replay_miss_rows"),
                "replay_operator_state": row.get("replay_operator_state"),
                "replay_operator_action": row.get("replay_operator_action"),
                "next_evidence_gate": row.get("next_evidence_gate"),
                "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
                "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
                "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
            }
            for row in out_rows
            if row.get("source_replay_queue") == "taf_vs_observed_reconcile"
        ],
        "high_tg_risk_icaos": [row.get("icao") for row in out_rows if row.get("telegram_candidate_risk") == "high"],
        "immediate_next_actions": immediate_next_actions,
        "next_action": _summary_next_action(
            active_hard_source_repairs=active_hard_source_repairs,
            runtime_repair_sampling_rows=runtime_repair_sampling_rows,
            runtime_repair_ready_to_clear_rows=runtime_repair_ready_to_clear_rows,
            nowcast_replay_rows=nowcast_replay_rows,
            source_watch_or_timing_rows=source_watch_or_timing_rows,
        ),
    }
