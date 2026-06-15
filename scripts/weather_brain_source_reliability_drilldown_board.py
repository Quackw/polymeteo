#!/usr/bin/env python3
"""Source reliability drilldown for blocked/noisy weather-brain cities.

Read-only root-cause board for source reliability and Telegram safety. It does
not change source policy, forecast logic, trading logic, Telegram sends, live
flags, or risk limits.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_brain_policy import SOURCE_REGISTRY_JSON, source_registry_entry  # noqa: E402
from scripts.weather_brain_source_detail import source_detail  # noqa: E402
from scripts.weather_brain_source_context_repairs import (  # noqa: E402,F401
    post_peak_closeout_repair_detail,
    preview_policy_detail,
    taf_conflict_repair_detail,
)
from scripts.weather_brain_current_flow_block import current_flow_block_detail  # noqa: E402
from scripts.weather_brain_hard_source_diagnostic import hard_source_diagnostic  # noqa: E402
from scripts.weather_brain_nowcast_repair import nowcast_repair_detail  # noqa: E402,F401
from scripts.weather_brain_source_lane_exposure import lane_exposure_detail  # noqa: E402
from scripts.weather_brain_source_replay_priority import (  # noqa: E402,F401
    source_repair_priority_item,
    source_replay_priority,
    source_replay_queue,
)
from scripts.weather_brain_source_replay_detail import (  # noqa: E402,F401
    replay_evidence_detail,
    replay_operator_detail,
)
from scripts.weather_brain_source_policy_context import (  # noqa: E402,F401
    policy_artifact_detail,
    settlement_status_for_icao,
)
from scripts.weather_brain_source_resolution import resolution_detail  # noqa: E402
from scripts.weather_brain_source_root_cause import root_cause  # noqa: E402
from scripts.weather_brain_source_split_journal import (  # noqa: E402,F401
    add_source_split_backfill_samples,
    add_source_split_sample,
    observed_source_split_sample,
    read_source_split_journal,
    source_split_sample_from_backtest_snapshot,
    write_source_split_journal,
)
from scripts.weather_brain_source_split_durability import observed_source_split_durable_detail  # noqa: E402
from scripts.weather_brain_source_split_detail import observed_source_split_detail  # noqa: E402
from scripts.weather_brain_source_reliability_outputs import (  # noqa: E402,F401
    CSV_FIELDS,
    render_markdown,
    write_outputs as write_source_reliability_outputs,
)
from scripts.weather_brain_source_reliability_summary import build_source_reliability_summary  # noqa: E402
from scripts.weather_brain_source_reliability_io import (  # noqa: E402,F401
    by_icao,
    csv_icaos,
    now_utc,
    read_csv_rows,
    read_json,
    rows,
    rows_by_icao_multi,
    safe_float,
    source_truth_by_name,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SOURCE_TRUTH_JSON = ANALYSIS_DIR / "source_truth_scoreboard.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
INTRADAY_REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
PAPER_SIM_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
SOURCE_REPAIR_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
SOURCE_REPAIR_WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
SOURCE_REPAIR_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
POSITIONING_CSV = ANALYSIS_DIR / "current_positioning_matrix.csv"
CITY_STATUS_CSV = ANALYSIS_DIR / "city_status_matrix.csv"
READINESS_CSV = ANALYSIS_DIR / "confidence_activation_readiness.csv"
PROMOTION_REVIEW_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
MATURITY_REPORT_CSV = ANALYSIS_DIR / "city_maturity_report.csv"
BACKTEST_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
SOURCE_SPLIT_BACKFILL_MAX_FILES = 14
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.csv"
SOURCE_SPLIT_JOURNAL_JSON = ANALYSIS_DIR / "weather_brain_source_split_evidence_journal.json"

GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS = {
    "repair source/runtime before clearing",
}


def runtime_repair_next_action_detail(
    *,
    clearance_row: Mapping[str, Any],
    progress_row: Mapping[str, Any],
    worklist_row: Mapping[str, Any],
) -> str:
    clearance_action = str(clearance_row.get("next_action") or "").strip()
    progress_action = str(progress_row.get("next_action") or "").strip()
    worklist_action = str(worklist_row.get("next_action") or "").strip()
    if clearance_action and clearance_action not in GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS:
        return clearance_action
    return progress_action or worklist_action or clearance_action


def build_payload(
    *,
    calibration_json: Path = CALIBRATION_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_truth_json: Path = SOURCE_TRUTH_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    intraday_replay_json: Path = INTRADAY_REPLAY_JSON,
    paper_sim_json: Path = PAPER_SIM_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    source_repair_progress_json: Path | None = None,
    source_repair_worklist_json: Path | None = None,
    source_repair_clearance_json: Path | None = None,
    positioning_csv: Path = POSITIONING_CSV,
    city_status_csv: Path = CITY_STATUS_CSV,
    readiness_csv: Path = READINESS_CSV,
    promotion_review_csv: Path = PROMOTION_REVIEW_CSV,
    maturity_report_csv: Path = MATURITY_REPORT_CSV,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_split_journal_json: Path | None = None,
    write_source_split_journal_enabled: bool = False,
    backtest_snapshot_dir: Path | None = None,
    source_split_backfill_enabled: bool = False,
    source_split_backfill_max_files: int = SOURCE_SPLIT_BACKFILL_MAX_FILES,
    source_split_backfill_icaos: set[str] | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    calibration_payload = read_json(calibration_json)
    response_by_icao = by_icao(read_json(source_response_json))
    conflict_by_icao = by_icao(read_json(source_conflict_json))
    source_truth_map = source_truth_by_name(read_json(source_truth_json))
    settlement_payload = read_json(settlement_json)
    tg_by_icao = by_icao(read_json(tg_blocker_json))
    intraday_replay_payload = read_json(intraday_replay_json)
    paper_by_icao = rows_by_icao_multi(read_json(paper_sim_json))
    strict_by_icao = rows_by_icao_multi(read_json(strict_signal_json))
    city_timing_by_icao = by_icao(read_json(city_timing_json))
    source_repair_progress_by_icao = by_icao(read_json(source_repair_progress_json)) if source_repair_progress_json else {}
    source_repair_worklist_by_icao = by_icao(read_json(source_repair_worklist_json)) if source_repair_worklist_json else {}
    source_repair_clearance_by_icao = by_icao(read_json(source_repair_clearance_json)) if source_repair_clearance_json else {}
    positioning_icaos = csv_icaos(positioning_csv)
    city_status_icaos = csv_icaos(city_status_csv)
    readiness_rows = read_csv_rows(readiness_csv)
    maturity_icaos = csv_icaos(promotion_review_csv) or csv_icaos(maturity_report_csv)
    source_split_journal = read_source_split_journal(source_split_journal_json)
    source_split_journal_changed = False
    city_trust = {
        str(row.get("icao") or "").upper(): row
        for row in calibration_payload.get("city_trust_matrix", [])
        if isinstance(row, Mapping)
    }
    source_candidates: list[Mapping[str, Any]] = [
        row for row in calibration_payload.get("source_scoring_table", []) if isinstance(row, Mapping)
    ]
    candidate_icaos = {
        str(row.get("icao") or "").strip().upper()
        for row in source_candidates
        if str(row.get("operational_status") or "") in {"blocked", "noisy"}
        or str((city_trust.get(str(row.get("icao") or "").strip().upper()) or {}).get("telegram_candidate_risk") or "") == "high"
    }
    for icao, response in response_by_icao.items():
        if icao in candidate_icaos:
            continue
        if (
            response.get("brain_gate_recommendation") != "source_repair_required"
            and response.get("source_conflict_class") != "hard_source_conflict"
        ):
            continue
        source_candidates.append(
            {
                "icao": icao,
                "city": response.get("city"),
                "source_name": response.get("primary_observed_source") or response.get("fastest_obs_source") or "unknown",
                "operational_status": "blocked",
                "source_conflict_class": response.get("source_conflict_class"),
                "reliability_score": response.get("source_reliability_score"),
                "effective_grade": response.get("effective_brain_grade") or response.get("source_grade"),
                "source_flags": response.get("source_flags"),
                "issues": response.get("issues"),
                "freshest_source": response.get("fastest_obs_source"),
                "freshest_age_min": response.get("fastest_obs_age_min"),
                "metar_age_min": response.get("metar_age_min"),
                "wu_age_min": response.get("wu_age_min"),
                "pws_age_min": response.get("pws_age_min"),
            }
        )
        candidate_icaos.add(icao)
    repair_candidate_icaos = (
        set(source_repair_progress_by_icao)
        | set(source_repair_worklist_by_icao)
        | set(source_repair_clearance_by_icao)
    )
    for icao in sorted(repair_candidate_icaos):
        if icao in candidate_icaos:
            continue
        progress = source_repair_progress_by_icao.get(icao, {})
        worklist = source_repair_worklist_by_icao.get(icao, {})
        clearance = source_repair_clearance_by_icao.get(icao, {})
        clearance_verdict = str(clearance.get("clearance_verdict") or "")
        repair_status = str(progress.get("repair_status") or "")
        if clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
            continue
        if clearance_verdict not in {"hold_repair", "continue_sampling"} and repair_status not in {
            "still_blocked",
            "collecting_clean_samples",
            "repair_ready_to_clear_to_watch",
            "evidence_ready_for_review",
        }:
            continue
        response = response_by_icao.get(icao, {})
        conflict_candidates = [
            str(progress.get("source_conflict_class") or ""),
            str(worklist.get("source_conflict_class") or ""),
            str(response.get("source_conflict_class") or ""),
        ]
        conflict_class = (
            "hard_source_conflict"
            if "hard_source_conflict" in conflict_candidates
            else next((item for item in conflict_candidates if item), "")
        )
        operational_status = (
            "blocked"
            if clearance_verdict == "hold_repair"
            or repair_status == "still_blocked"
            or str(worklist.get("priority") or "").upper() == "P1"
            else "noisy"
        )
        source_candidates.append(
            {
                "icao": icao,
                "city": progress.get("city") or worklist.get("city") or clearance.get("city") or response.get("city"),
                "source_name": response.get("primary_observed_source") or response.get("fastest_obs_source") or "unknown",
                "operational_status": operational_status,
                "brain_gate_recommendation": (
                    worklist.get("brain_gate_recommendation")
                    or progress.get("brain_gate_recommendation")
                    or response.get("brain_gate_recommendation")
                ),
                "source_conflict_class": conflict_class,
                "reliability_score": response.get("source_reliability_score"),
                "effective_grade": (
                    progress.get("effective_brain_grade")
                    or worklist.get("effective_brain_grade")
                    or response.get("effective_brain_grade")
                    or progress.get("runtime_source_grade")
                    or worklist.get("runtime_source_grade")
                ),
                "source_flags": response.get("source_flags"),
                "issues": response.get("issues") or worklist.get("issues"),
                "freshest_source": response.get("fastest_obs_source"),
                "freshest_age_min": (
                    response.get("fastest_obs_age_min")
                    or worklist.get("fastest_obs_age_min")
                    or progress.get("fastest_obs_age_min")
                ),
                "metar_age_min": response.get("metar_age_min"),
                "wu_age_min": response.get("wu_age_min"),
                "pws_age_min": response.get("pws_age_min"),
            }
        )
        candidate_icaos.add(icao)
    source_split_backfill_added = (
        add_source_split_backfill_samples(
            journal_payload=source_split_journal,
            snapshot_dir=backtest_snapshot_dir,
            candidate_icaos=source_split_backfill_icaos or candidate_icaos,
            generated_at_utc=generated_at,
            max_files=source_split_backfill_max_files,
        )
        if source_split_backfill_enabled
        else 0
    )
    source_split_journal_changed = source_split_backfill_added > 0
    out_rows: list[dict[str, Any]] = []
    for source_row in source_candidates:
        icao = str(source_row.get("icao") or "").upper()
        status = str(source_row.get("operational_status") or "")
        tg_risk = str((city_trust.get(icao) or {}).get("telegram_candidate_risk") or "")
        if status not in {"blocked", "noisy"} and tg_risk != "high":
            continue
        source_name = str(source_row.get("source_name") or source_row.get("primary_source") or "unknown")
        response = response_by_icao.get(icao, {})
        conflict = conflict_by_icao.get(icao, {})
        settlement_status, settlement_issues = settlement_status_for_icao(settlement_payload, icao)
        truth = source_truth_map.get(source_name, {})
        registry = source_registry_entry(icao, source_registry_json)
        cause, action = root_cause(
            source_row=source_row,
            response_row=response,
            conflict_row=conflict,
            source_truth_row=truth,
            settlement_status=settlement_status,
            settlement_issues=settlement_issues,
            source_registry_row=registry,
        )
        tg_row = tg_by_icao.get(icao, {})
        detail = source_detail(
            source_row=source_row,
            response_row=response,
            conflict_row=conflict,
            root_cause_name=cause,
            tg_row=tg_row,
            source_registry_row=registry,
        )
        split_sample = observed_source_split_sample(icao=icao, detail=detail, generated_at_utc=generated_at)
        source_split_journal_changed = add_source_split_sample(source_split_journal, split_sample) or source_split_journal_changed
        detail.update(
            observed_source_split_durable_detail(
                icao=icao,
                journal_payload=source_split_journal,
                journal_path=source_split_journal_json,
            )
        )
        resolution = resolution_detail(root_cause_name=cause, detail=detail)
        output_status = status
        output_tg_risk = tg_risk
        candidate_safety_rule = "suppress Telegram until source root cause is resolved"
        clearance = source_repair_clearance_by_icao.get(icao, {})
        clearance_verdict = str(clearance.get("clearance_verdict") or "")
        worklist_row = source_repair_worklist_by_icao.get(icao, {})
        progress_row = source_repair_progress_by_icao.get(icao, {})
        response_gate = str(response.get("brain_gate_recommendation") or "")
        conflict_gate = str(conflict.get("brain_gate_recommendation") or "")
        worklist_gate = str(worklist_row.get("brain_gate_recommendation") or "")
        progress_gate = str(progress_row.get("brain_gate_recommendation") or "")
        response_conflict = str(response.get("source_conflict_class") or "")
        conflict_conflict = str(conflict.get("conflict_class") or "")
        worklist_conflict = str(worklist_row.get("source_conflict_class") or "")
        progress_conflict = str(progress_row.get("source_conflict_class") or "")
        runtime_repair_rows_active = bool(worklist_row) or bool(progress_row)
        clearance_soft_override = (
            clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
            and not runtime_repair_rows_active
            and conflict_gate in {"", "advisory_watch", "source_clear"}
            and conflict_conflict != "hard_source_conflict"
        )
        runtime_source_gate_recommendation = str(
            conflict_gate
            if clearance_soft_override
            else response_gate
            or worklist_gate
            or progress_gate
            or ""
        )
        source_gate_recommendation = str(
            runtime_source_gate_recommendation
            or source_row.get("brain_gate_recommendation")
            or ""
        )
        runtime_conflict_candidates = [
            *(
                [conflict_conflict]
                if clearance_soft_override
                else [response_conflict, conflict_conflict]
            ),
            worklist_conflict,
            progress_conflict,
        ]
        snapshot_conflict_candidates = [str(source_row.get("source_conflict_class") or "")]
        runtime_has_current_signal = bool(runtime_source_gate_recommendation) or any(runtime_conflict_candidates)
        conflict_candidates = (
            runtime_conflict_candidates + snapshot_conflict_candidates
            if runtime_has_current_signal
            else snapshot_conflict_candidates + runtime_conflict_candidates
        )
        current_conflict_class = (
            "hard_source_conflict"
            if (
                runtime_has_current_signal
                and "hard_source_conflict" in runtime_conflict_candidates
            )
            else next((item for item in runtime_conflict_candidates if item), "")
            if runtime_has_current_signal
            else "hard_source_conflict"
            if "hard_source_conflict" in conflict_candidates
            else next((item for item in conflict_candidates if item), "")
        )
        runtime_soft_clearance = (
            clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
            and runtime_has_current_signal
            and runtime_source_gate_recommendation in {"", "advisory_watch", "source_clear"}
            and current_conflict_class != "hard_source_conflict"
        )
        source_hard_repair_required = (
            runtime_source_gate_recommendation == "source_repair_required"
            or current_conflict_class == "hard_source_conflict"
            if runtime_has_current_signal
            else source_gate_recommendation == "source_repair_required"
            or current_conflict_class == "hard_source_conflict"
        )
        if runtime_soft_clearance:
            source_hard_repair_required = False
            if output_status == "blocked":
                output_status = "conditional"
        if source_hard_repair_required:
            promotion_block_type = "hard_source_repair"
        elif cause in {"intraday_pending_bucket", "late_context_conflict"}:
            promotion_block_type = "timing_or_late_context_wait"
        elif cause in {
            "nowcast_conflict",
            "taf_conflict",
            "taf_missing",
            "taf_observed_source_divergence",
            "nocturnal_daymax_taf_nowcast_conflict",
            "post_peak_forecast_above_daymax_conflict",
        }:
            promotion_block_type = "advisory_source_replay_before_promotion"
        elif cause == "taf_context_bypass_recorded":
            promotion_block_type = "advisory_or_bootstrap_watch"
        else:
            promotion_block_type = "advisory_or_bootstrap_watch"
        if cause == "intraday_pending_bucket":
            output_status = "conditional"
            output_tg_risk = "medium"
            candidate_safety_rule = "suppress Telegram until first usable bucket, fresh timing, and real price"
        queue = source_replay_queue(
            root_cause_name=cause,
            resolution_class=str(resolution.get("resolution_class") or ""),
            detail=detail,
            hard_source=source_hard_repair_required,
        )
        replay_detail = (
            replay_evidence_detail(intraday_replay_payload, icao)
            if queue
            in {
                "direct_nowcast_replay",
                "observed_support_refresh",
                "taf_context_or_bypass",
                "taf_vs_observed_reconcile",
                "nocturnal_daymax_replay",
                "post_peak_closeout_replay",
                "hard_source_repair",
            }
            else {}
        )
        replay_priority = source_replay_priority(queue=queue, hard_source=source_hard_repair_required)
        runtime_repair_lane = str(progress_row.get("repair_lane") or worklist_row.get("repair_lane") or "")
        runtime_repair_status = str(progress_row.get("repair_status") or "")
        runtime_repair_priority = str(progress_row.get("priority") or worklist_row.get("priority") or "")
        runtime_repair_clearance_verdict = clearance_verdict or None
        runtime_repair_blockers = [
            str(item)
            for item in (
                clearance.get("clearance_blockers")
                or progress_row.get("sample_blockers")
                or []
            )
            if str(item).strip()
        ]
        runtime_repair_next_action = runtime_repair_next_action_detail(
            clearance_row=clearance,
            progress_row=progress_row,
            worklist_row=worklist_row,
        )
        runtime_repair_is_active_blocker = (
            clearance_verdict in {"hold_repair", "continue_sampling"}
            or runtime_repair_status in {
                "still_blocked",
                "collecting_clean_samples",
                "repair_ready_to_clear_to_watch",
                "evidence_ready_for_review",
            }
        )
        next_action = str(
            runtime_repair_next_action
            if runtime_repair_is_active_blocker and runtime_repair_next_action
            else resolution.get("next_evidence_gate") or action or ""
        )
        flow_detail = current_flow_block_detail(
            root_cause_name=cause,
            detail=detail,
            hard_source=source_hard_repair_required,
        )
        hard_diagnostic = hard_source_diagnostic(
            hard_source=source_hard_repair_required,
            root_cause_name=cause,
            detail=detail,
        )
        city_timing_row = city_timing_by_icao.get(icao, {})
        exposure_detail = lane_exposure_detail(
            hard_source=source_hard_repair_required,
            paper_rows=paper_by_icao.get(icao, []),
            strict_rows=strict_by_icao.get(icao, []),
            tg_row=tg_row,
            city_timing_row=city_timing_row,
        )
        runtime_background_repair_required = (
            not source_hard_repair_required
            and runtime_repair_is_active_blocker
            and clearance_verdict in {"hold_repair", "continue_sampling"}
            and exposure_detail.get("current_lane_exposure_state") == "no_current_lane_exposure"
        )
        if runtime_background_repair_required:
            exposure_detail = {
                **exposure_detail,
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
            }
            flow_detail = {
                "current_flow_block_type": "runtime_source_background_repair",
                "current_flow_interpretation": (
                    "runtime/source repair is still holding the city out before watch/strict promotion; "
                    "keep TG/live suppressed and repair runtime freshness/grade evidence"
                ),
            }
        if (
            source_hard_repair_required
            and exposure_detail.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
        ):
            flow_detail = {
                "current_flow_block_type": "hard_source_background_repair",
                "current_flow_interpretation": (
                    "source evidence still needs repair/review, but no active strict/TG lane is currently exposed; "
                    "keep TG/live suppressed and collect forward evidence"
                ),
            }
            if cause == "taf_context_bypass_recorded":
                promotion_block_type = "hard_source_background_repair"
        policy_detail = policy_artifact_detail(
            icao=icao,
            positioning_icaos=positioning_icaos,
            city_status_icaos=city_status_icaos,
            readiness_rows=readiness_rows,
            maturity_icaos=maturity_icaos,
        )
        operator_detail = replay_operator_detail(
            replay_detail=replay_detail,
            exposure_detail=exposure_detail,
            hard_source=source_hard_repair_required,
        )
        out_rows.append(
            {
                "icao": icao,
                "city": source_row.get("city"),
                "source_name": source_name,
                "operational_status": output_status,
                "telegram_candidate_risk": output_tg_risk,
                "source_gate_recommendation": source_gate_recommendation,
                "source_hard_repair_required": source_hard_repair_required,
                "hard_source_diagnostic_class": hard_diagnostic.get("hard_source_diagnostic_class"),
                "hard_source_diagnostic_components": hard_diagnostic.get("hard_source_diagnostic_components"),
                "hard_source_operator_reason": hard_diagnostic.get("hard_source_operator_reason"),
                "promotion_block_type": promotion_block_type,
                "source_replay_queue": queue,
                "source_replay_priority": replay_priority,
                "repair_queue": queue,
                "replay_priority": replay_priority,
                "runtime_repair_lane": runtime_repair_lane or None,
                "runtime_repair_status": runtime_repair_status or None,
                "runtime_repair_priority": runtime_repair_priority or None,
                "runtime_repair_clearance_verdict": runtime_repair_clearance_verdict,
                "runtime_repair_blockers": runtime_repair_blockers,
                "runtime_repair_next_action": runtime_repair_next_action or None,
                "current_flow_block_type": flow_detail.get("current_flow_block_type"),
                "current_flow_interpretation": flow_detail.get("current_flow_interpretation"),
                "current_lane_exposure_state": exposure_detail.get("current_lane_exposure_state"),
                "source_alert_scope": exposure_detail.get("source_alert_scope"),
                "active_lane_exposure": exposure_detail.get("active_lane_exposure"),
                "paper_row_count": exposure_detail.get("paper_row_count"),
                "strict_signal_row_count": exposure_detail.get("strict_signal_row_count"),
                "paper_permissions_seen": exposure_detail.get("paper_permissions_seen"),
                "paper_timing_labels_seen": exposure_detail.get("paper_timing_labels_seen"),
                "city_timing_status": exposure_detail.get("city_timing_status"),
                "city_timing_recommended_action": exposure_detail.get("city_timing_recommended_action"),
                "city_timing_blocks_active_exposure": exposure_detail.get("city_timing_blocks_active_exposure"),
                "city_timing_timezone": city_timing_row.get("timezone"),
                "city_timing_local_time": city_timing_row.get("local_time"),
                "city_timing_local_hour": city_timing_row.get("local_hour"),
                "city_timing_entry_open_hour": city_timing_row.get("entry_open_hour"),
                "city_timing_entry_close_hour": city_timing_row.get("entry_close_hour"),
                "city_timing_minutes_until_entry_open": city_timing_row.get("minutes_until_entry_open"),
                "city_timing_minutes_until_entry_close": city_timing_row.get("minutes_until_entry_close"),
                "strict_blockers_seen": exposure_detail.get("strict_blockers_seen"),
                "telegram_row_state": exposure_detail.get("telegram_row_state"),
                "telegram_blockers_seen": exposure_detail.get("telegram_blockers_seen"),
                "root_cause": cause,
                "recommended_action": action,
                "next_action": next_action,
                "reliability_score": source_row.get("reliability_score"),
                "effective_grade": source_row.get("effective_grade"),
                "conflict_class": current_conflict_class or source_row.get("source_conflict_class") or conflict.get("conflict_class"),
                "freshest_age_min": source_row.get("freshest_age_min"),
                "source_truth_scored_rows": truth.get("scored_rows"),
                "source_truth_usable_hit_rate": truth.get("usable_hit_rate"),
                "settlement_status": settlement_status,
                "settlement_issues": settlement_issues,
                "tg_row_state": tg_row.get("row_state"),
                "source_role": detail.get("source_role"),
                "taf_context_policy": detail.get("taf_context_policy"),
                "settlement_reference_source": detail.get("settlement_reference_source"),
                "support_hourly_icao": detail.get("support_hourly_icao"),
                "data_gap_type": detail.get("data_gap_type"),
                "promotion_safety_state": detail.get("promotion_safety_state"),
                "source_flags": detail.get("source_flags"),
                "source_issues": detail.get("issues"),
                "fastest_source": detail.get("fastest_source"),
                "metar_age_min": detail.get("metar_age_min"),
                "wu_age_min": detail.get("wu_age_min"),
                "pws_age_min": detail.get("pws_age_min"),
                "wu_metar_delta_c": detail.get("wu_metar_delta_c"),
                "pws_metar_delta_c": detail.get("pws_metar_delta_c"),
                "source_consistency_score": detail.get("source_consistency_score"),
                "observation_trust_score": detail.get("observation_trust_score"),
                "pws_support_rate": detail.get("pws_support_rate"),
                "pws_metar_divergence_rate": detail.get("pws_metar_divergence_rate"),
                "nearby_support_rate": detail.get("nearby_support_rate"),
                "source_reliability_score": detail.get("source_reliability_score"),
                "source_reliability_sample_size": detail.get("source_reliability_sample_size"),
                "metar_observed_temp_c": detail.get("metar_observed_temp_c"),
                "wu_observed_temp_c": detail.get("wu_observed_temp_c"),
                "pws_observed_temp_c": detail.get("pws_observed_temp_c"),
                "day_max_c": detail.get("day_max_c"),
                "actual_bucket_unit": detail.get("actual_bucket_unit"),
                "actual_bucket_c": detail.get("actual_bucket_c"),
                "observed_source_split_class": detail.get("observed_source_split_class"),
                "observed_source_split_tags": detail.get("observed_source_split_tags"),
                "observed_source_split_summary": detail.get("observed_source_split_summary"),
                "observed_source_errors_c": detail.get("observed_source_errors_c"),
                "observed_source_signed_errors_c": detail.get("observed_source_signed_errors_c"),
                "observed_source_exact_match_sources": detail.get("observed_source_exact_match_sources"),
                "observed_source_closest_sources": detail.get("observed_source_closest_sources"),
                "observed_source_split_sample_count": detail.get("observed_source_split_sample_count"),
                "observed_source_split_min_samples": detail.get("observed_source_split_min_samples"),
                "observed_source_split_rows_to_resolution": detail.get("observed_source_split_rows_to_resolution"),
                "observed_source_split_sample_state": detail.get("observed_source_split_sample_state"),
                "observed_source_split_decision": detail.get("observed_source_split_decision"),
                "observed_source_preferred_source": detail.get("observed_source_preferred_source"),
                "observed_source_deweight_candidates": detail.get("observed_source_deweight_candidates"),
                "observed_source_split_operator_decision": detail.get("observed_source_split_operator_decision"),
                "observed_source_split_durable_sample_count": detail.get("observed_source_split_durable_sample_count"),
                "observed_source_split_durable_min_samples": detail.get("observed_source_split_durable_min_samples"),
                "observed_source_split_durable_rows_to_resolution": detail.get("observed_source_split_durable_rows_to_resolution"),
                "observed_source_split_journal_state": detail.get("observed_source_split_journal_state"),
                "observed_source_split_journal_path": detail.get("observed_source_split_journal_path"),
                "observed_source_truth_exact_counts": detail.get("observed_source_truth_exact_counts"),
                "observed_source_truth_closest_counts": detail.get("observed_source_truth_closest_counts"),
                "observed_source_avg_abs_error_c": detail.get("observed_source_avg_abs_error_c"),
                "observed_source_durable_decision": detail.get("observed_source_durable_decision"),
                "observed_source_durable_preferred_source": detail.get("observed_source_durable_preferred_source"),
                "observed_source_durable_deweight_candidates": detail.get("observed_source_durable_deweight_candidates"),
                "observed_source_durable_operator_decision": detail.get("observed_source_durable_operator_decision"),
                "observed_source_recent_split_decisions": detail.get("observed_source_recent_split_decisions"),
                "suggested_source_repair_step": detail.get("suggested_source_repair_step"),
                "runtime_cycle_status": detail.get("runtime_cycle_status"),
                "runtime_updated_this_cycle": detail.get("runtime_updated_this_cycle"),
                "preview_verdict": detail.get("preview_verdict"),
                "preview_blocking_gates": detail.get("preview_blocking_gates"),
                "preview_blocking_reason": detail.get("preview_blocking_reason"),
                "preview_policy_class": detail.get("preview_policy_class"),
                "next_preview_policy_step": detail.get("next_preview_policy_step"),
                "policy_artifact_state": policy_detail.get("policy_artifact_state"),
                "policy_artifact_gaps": policy_detail.get("policy_artifact_gaps"),
                "thermal_issues": detail.get("thermal_issues"),
                "day_max_time_local": detail.get("day_max_time_local"),
                "day_state": detail.get("day_state"),
                "temperature_phase": detail.get("temperature_phase"),
                "thermal_movement": detail.get("thermal_movement"),
                "actual_bucket": detail.get("actual_bucket"),
                "actual_bucket_scanned": detail.get("actual_bucket_scanned"),
                "nowcast_repair_class": detail.get("nowcast_repair_class"),
                "nowcast_repair_tags": detail.get("nowcast_repair_tags"),
                "next_nowcast_repair_step": detail.get("next_nowcast_repair_step"),
                "post_peak_closeout_repair_class": detail.get("post_peak_closeout_repair_class"),
                "post_peak_closeout_repair_tags": detail.get("post_peak_closeout_repair_tags"),
                "next_post_peak_closeout_repair_step": detail.get("next_post_peak_closeout_repair_step"),
                "taf_conflict_repair_class": detail.get("taf_conflict_repair_class"),
                "taf_conflict_repair_tags": detail.get("taf_conflict_repair_tags"),
                "next_taf_conflict_repair_step": detail.get("next_taf_conflict_repair_step"),
                "resolution_class": resolution.get("resolution_class"),
                "next_evidence_gate": resolution.get("next_evidence_gate"),
                "auto_unblock_allowed": resolution.get("auto_unblock_allowed"),
                "safe_policy_effect": resolution.get("safe_policy_effect"),
                "minimum_evidence_target": resolution.get("minimum_evidence_target"),
                "replay_evidence_state": replay_detail.get("replay_evidence_state"),
                "replay_series_rows": replay_detail.get("replay_series_rows"),
                "replay_closed_rows": replay_detail.get("replay_closed_rows"),
                "replay_truth_hit_rows": replay_detail.get("replay_truth_hit_rows"),
                "replay_exact_rows": replay_detail.get("replay_exact_rows"),
                "replay_miss_rows": replay_detail.get("replay_miss_rows"),
                "replay_closed_dates": replay_detail.get("replay_closed_dates"),
                "replay_current_local_date": replay_detail.get("replay_current_local_date"),
                "replay_current_status": replay_detail.get("replay_current_status"),
                "replay_current_timing_class": replay_detail.get("replay_current_timing_class"),
                "replay_current_head_visibility": replay_detail.get("replay_current_head_visibility"),
                "replay_current_truth_verdict": replay_detail.get("replay_current_truth_verdict"),
                "replay_current_truth_bucket": replay_detail.get("replay_current_truth_bucket"),
                "replay_current_bucket_error": replay_detail.get("replay_current_bucket_error"),
                "replay_current_primary_path": replay_detail.get("replay_current_primary_path"),
                "replay_current_heating_path": replay_detail.get("replay_current_heating_path"),
                "replay_current_latest_primary_bucket": replay_detail.get("replay_current_latest_primary_bucket"),
                "replay_current_next_action": replay_detail.get("replay_current_next_action"),
                "replay_promotion_hint": replay_detail.get("replay_promotion_hint"),
                "replay_operator_state": operator_detail.get("replay_operator_state"),
                "replay_operator_action": operator_detail.get("replay_operator_action"),
                "unblock_conditions": detail.get("unblock_conditions"),
                "candidate_safety_rule": candidate_safety_rule,
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    out_rows.sort(key=lambda row: (str(row.get("operational_status") != "blocked"), str(row.get("root_cause")), str(row.get("icao"))))
    summary = build_source_reliability_summary(
        out_rows=out_rows,
        source_split_journal=source_split_journal,
        source_split_journal_json=source_split_journal_json,
        source_split_backfill_enabled=source_split_backfill_enabled,
        source_split_backfill_added=source_split_backfill_added,
        backtest_snapshot_dir=backtest_snapshot_dir,
        source_split_backfill_max_files=source_split_backfill_max_files,
        source_split_backfill_icaos=source_split_backfill_icaos,
    )
    if source_split_journal_json is not None and write_source_split_journal_enabled and source_split_journal_changed:
        write_source_split_journal(source_split_journal_json, source_split_journal, generated_at)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "weather_brain_source_reliability_drilldown_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summary,
        "rows": out_rows,
        "source_paths": {
            "calibration_json": str(calibration_json),
            "source_response_json": str(source_response_json),
            "source_conflict_json": str(source_conflict_json),
            "source_truth_json": str(source_truth_json),
            "settlement_json": str(settlement_json),
            "tg_blocker_json": str(tg_blocker_json),
            "intraday_replay_json": str(intraday_replay_json),
            "paper_sim_json": str(paper_sim_json),
            "strict_signal_json": str(strict_signal_json),
            "source_repair_progress_json": str(source_repair_progress_json) if source_repair_progress_json else None,
            "source_repair_worklist_json": str(source_repair_worklist_json) if source_repair_worklist_json else None,
            "source_repair_clearance_json": str(source_repair_clearance_json) if source_repair_clearance_json else None,
            "source_registry_json": str(source_registry_json),
            "source_split_journal_json": str(source_split_journal_json) if source_split_journal_json else None,
            "backtest_snapshot_dir": str(backtest_snapshot_dir) if backtest_snapshot_dir else None,
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_source_reliability_outputs(
        payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        csv_fields=CSV_FIELDS,
    )


def run_weather_brain_source_reliability_drilldown_board() -> dict[str, Any]:
    payload = build_payload(
        source_repair_progress_json=SOURCE_REPAIR_PROGRESS_JSON,
        source_repair_worklist_json=SOURCE_REPAIR_WORKLIST_JSON,
        source_repair_clearance_json=SOURCE_REPAIR_CLEARANCE_JSON,
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
    )
    write_outputs(payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backfill-source-split",
        action="store_true",
        help="Also backfill source-split evidence from recent data/backtest_snapshots files.",
    )
    parser.add_argument(
        "--backfill-max-files",
        type=int,
        default=SOURCE_SPLIT_BACKFILL_MAX_FILES,
        help="Maximum recent backtest snapshot files to scan when --backfill-source-split is enabled.",
    )
    parser.add_argument(
        "--backfill-icaos",
        default="",
        help="Comma-separated ICAOs to backfill. Defaults to current candidate/high-risk ICAOs.",
    )
    args = parser.parse_args()
    backfill_icaos = {
        item.strip().upper()
        for item in str(args.backfill_icaos or "").replace(";", ",").split(",")
        if item.strip()
    }
    payload = build_payload(
        source_repair_progress_json=SOURCE_REPAIR_PROGRESS_JSON,
        source_repair_worklist_json=SOURCE_REPAIR_WORKLIST_JSON,
        source_repair_clearance_json=SOURCE_REPAIR_CLEARANCE_JSON,
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
        backtest_snapshot_dir=BACKTEST_SNAPSHOT_DIR if args.backfill_source_split else None,
        source_split_backfill_enabled=args.backfill_source_split,
        source_split_backfill_max_files=args.backfill_max_files,
        source_split_backfill_icaos=backfill_icaos or None,
    )
    write_outputs(payload)
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
