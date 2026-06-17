#!/usr/bin/env python3
"""Read-only action board for calibration/source/probability repairs.

This board does not alter forecast, Telegram, trading, live flags, or risk
limits. It only turns existing diagnostic boards into a prioritized repair list.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_quality_execution_board import (  # noqa: E402
    build_payload as build_source_quality_execution_payload,
)
from scripts.weather_brain_quality_repair_action_support import (  # noqa: E402
    CSV_FIELDS,
    active_current_probability_context_rows,
    active_source_quality_execution_rows,
    apply_current_live_repair_focus,
    apply_current_probability_source_drilldown_context,
    apply_current_probability_timing_only_context,
    apply_probability_surface_runtime_context,
    build_consensus_actions,
    build_current_probability_context_actions,
    build_go_no_go_watch_actions,
    build_settlement_actions,
    build_source_quality_execution_actions,
    compact_operator_focus,
    dedupe_actions,
    limit_operator_queue_noise,
    normalize_action_aliases,
    operator_focus_rows,
    render_markdown,
)
from scripts.weather_brain_quality_repair_helpers import (  # noqa: E402
    apply_source_drilldown_context,
    build_calibration_actions,
    build_gap_actions,
    build_probability_actions,
    build_probability_repair_actions,
    build_shadow_cap_actions,
    build_source_actions,
    build_source_drilldown_actions,
    executive_summary,
    now_utc,
    read_json,
    rows,
    summary,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
PROBABILITY_JSON = ANALYSIS_DIR / "probability_calibration_board.json"
CALIBRATION_HARDENING_JSON = ANALYSIS_DIR / "weather_brain_calibration_hardening_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
PROBABILITY_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_probability_repair_board.json"
TELEGRAM_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
PAPER_SIMULATOR_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOFT_SUPPORT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
CORE_ERROR_JSON = ANALYSIS_DIR / "core_error_board.json"
BUCKET_PROBABILITY_CORE_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
TOOLING_READINESS_JSON = ANALYSIS_DIR / "polymeteo_2_0_tooling_readiness.json"
SETTLEMENT_VERIFICATION_JSON = ANALYSIS_DIR / "weather_brain_settlement_city_verification_board.json"
CONSENSUS_SHADOW_JSON = ANALYSIS_DIR / "weather_brain_consensus_vs_primary_shadow_board.json"
SOURCE_QUALITY_EXECUTION_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
SOURCE_RUNTIME_TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
GO_NO_GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.csv"


def load_source_quality_execution_payload(
    *,
    source_quality_execution_json: Path,
    generated_at_utc: str | None,
) -> Mapping[str, Any]:
    if source_quality_execution_json != SOURCE_QUALITY_EXECUTION_JSON:
        return read_json(source_quality_execution_json)
    try:
        return build_source_quality_execution_payload(generated_at_utc=generated_at_utc)
    except Exception:
        return read_json(source_quality_execution_json)


def build_payload(
    *,
    calibration_json: Path = CALIBRATION_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    probability_json: Path = PROBABILITY_JSON,
    calibration_hardening_json: Path = CALIBRATION_HARDENING_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    probability_repair_json: Path = PROBABILITY_REPAIR_JSON,
    telegram_blocker_json: Path = TELEGRAM_BLOCKER_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    paper_simulator_json: Path = PAPER_SIMULATOR_JSON,
    soft_support_json: Path = SOFT_SUPPORT_JSON,
    core_error_json: Path = CORE_ERROR_JSON,
    bucket_probability_core_json: Path = BUCKET_PROBABILITY_CORE_JSON,
    tooling_readiness_json: Path = TOOLING_READINESS_JSON,
    settlement_verification_json: Path = SETTLEMENT_VERIFICATION_JSON,
    consensus_shadow_json: Path = CONSENSUS_SHADOW_JSON,
    source_quality_execution_json: Path = SOURCE_QUALITY_EXECUTION_JSON,
    source_runtime_tail_json: Path = SOURCE_RUNTIME_TAIL_JSON,
    go_no_go_json: Path = GO_NO_GO_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    calibration_payload = read_json(calibration_json)
    gap_payload = read_json(gap_repair_json)
    probability_payload = read_json(probability_json)
    calibration_hardening_payload = read_json(calibration_hardening_json)
    source_drilldown_payload = read_json(source_drilldown_json)
    probability_repair_payload = read_json(probability_repair_json)
    telegram_blocker_payload = read_json(telegram_blocker_json)
    strict_signal_payload = read_json(strict_signal_json)
    paper_simulator_payload = read_json(paper_simulator_json)
    soft_support_payload = read_json(soft_support_json)
    core_error_payload = read_json(core_error_json)
    bucket_probability_payload = read_json(bucket_probability_core_json)
    tooling_readiness_payload = read_json(tooling_readiness_json)
    settlement_payload = read_json(settlement_verification_json)
    consensus_payload = read_json(consensus_shadow_json)
    source_quality_execution_payload = load_source_quality_execution_payload(
        source_quality_execution_json=source_quality_execution_json,
        generated_at_utc=generated_at_utc,
    )
    source_runtime_tail_payload = read_json(source_runtime_tail_json)
    source_quality_execution_summary = summary(source_quality_execution_payload)
    go_no_go_payload = read_json(go_no_go_json)
    actions: list[dict[str, Any]] = []
    build_source_quality_execution_actions(source_quality_execution_payload, actions)
    build_source_actions(calibration_payload, actions)
    build_calibration_actions(calibration_payload, actions)
    build_gap_actions(gap_payload, actions)
    build_probability_actions(probability_payload, actions)
    build_shadow_cap_actions(calibration_hardening_payload, actions)
    build_source_drilldown_actions(
        source_drilldown_payload,
        actions,
        strict_signal_payload=strict_signal_payload,
        paper_simulator_payload=paper_simulator_payload,
    )
    apply_source_drilldown_context(actions, source_drilldown_payload)
    build_probability_repair_actions(probability_repair_payload, actions)
    build_current_probability_context_actions(
        telegram_blocker_payload,
        probability_repair_payload,
        actions,
        strict_signal_payload=strict_signal_payload,
    )
    build_go_no_go_watch_actions(go_no_go_payload, actions)
    build_settlement_actions(settlement_payload, actions)
    build_consensus_actions(consensus_payload, actions)
    apply_current_live_repair_focus(actions, soft_support_payload)
    apply_probability_surface_runtime_context(
        actions,
        core_error_payload=core_error_payload,
        bucket_probability_payload=bucket_probability_payload,
        tooling_readiness_payload=tooling_readiness_payload,
    )
    apply_current_probability_source_drilldown_context(actions, source_drilldown_payload)
    apply_current_probability_timing_only_context(
        actions,
        strict_signal_payload=strict_signal_payload,
        paper_simulator_payload=paper_simulator_payload,
        source_payload=source_drilldown_payload,
    )
    actions = dedupe_actions(actions)
    actions = normalize_action_aliases(actions)
    operator_focus = operator_focus_rows(actions)
    compact_focus = compact_operator_focus(
        operator_focus,
        source_runtime_tail_payload=source_runtime_tail_payload,
    )
    compact_focus, suppressed_operator_queue_by_domain = limit_operator_queue_noise(compact_focus)
    source_quality_rows_all = list(rows(source_quality_execution_payload))
    source_runtime_repair_execution_rows = [
        row for row in source_quality_rows_all if str(row.get("row_scope") or "") == "runtime_repair_execution"
    ]
    source_drilldown_watch_followup_rows = [
        row for row in source_quality_rows_all if str(row.get("row_scope") or "") == "source_drilldown_watch_followup"
    ]
    source_watch_followup_wait_rows = [
        row
        for row in source_drilldown_watch_followup_rows
        if str(row.get("immediate_operator_state") or "").startswith("wait_")
    ]
    source_watch_followup_ready_rows = [
        row
        for row in source_drilldown_watch_followup_rows
        if str(row.get("immediate_operator_state") or "") == "repair_review_ready"
    ]
    source_runtime_sampling_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in source_quality_rows_all
            if str(row.get("icao") or "").strip()
            and (
                str(row.get("action") or "") in {"monitor_clean_samples", "source_c_evidence_upgrade"}
                or str(row.get("repair_status") or "") == "collecting_clean_samples"
            )
        }
    )
    source_runtime_ready_to_clear_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in source_quality_rows_all
            if str(row.get("icao") or "").strip()
            and (
                str(row.get("action") or "") == "clear_to_watch_review"
                or str(row.get("repair_status") or "") == "repair_ready_to_clear_to_watch"
            )
        }
        | {
            str(icao).strip().upper()
            for icao in (source_quality_execution_summary.get("cleared_from_execution_queue_icaos") or [])
            if str(icao).strip()
        }
    )
    go_no_go_summary = summary(go_no_go_payload)
    source_replay_watch_icaos = sorted(
        str(item).strip().upper()
        for item in (go_no_go_summary.get("source_replay_watch_icaos") or [])
        if str(item).strip()
    )
    background_quality_repair_icaos = sorted(
        str(item).strip().upper()
        for item in (go_no_go_summary.get("background_quality_repair_icaos") or [])
        if str(item).strip()
    )
    source_watch_icaos = sorted(
        set(source_runtime_sampling_icaos)
        | set(source_runtime_ready_to_clear_icaos)
        | set(source_replay_watch_icaos)
        | set(background_quality_repair_icaos)
    )
    concrete_focus_rows = [
        row
        for row in compact_focus
        if str(row.get("icao") or "").strip()
        and str(row.get("icao") or "").strip().upper() != "ALL"
    ]
    next_focus_icaos: list[str] = []
    for row in concrete_focus_rows[:8]:
        icao = str(row.get("icao") or "").strip().upper()
        if icao and icao not in next_focus_icaos:
            next_focus_icaos.append(icao)
    current_focus = dict(concrete_focus_rows[0]) if concrete_focus_rows else (dict(compact_focus[0]) if compact_focus else None)
    quality_focus_rows = [
        dict(row)
        for row in operator_focus
        if str(row.get("priority") or "") in {"P0", "P1"}
        and str(row.get("domain") or "") in {"brain_gap_repair", "current_probability_context", "go_no_go_watch"}
    ]
    quality_focus_rows.sort(
        key=lambda row: (
            {"P0": 0, "P1": 1}.get(str(row.get("priority") or ""), 9),
            {"brain_gap_repair": 0, "current_probability_context": 1, "go_no_go_watch": 2}.get(
                str(row.get("domain") or ""),
                9,
            ),
            str(row.get("icao") or ""),
        )
    )
    top_quality_focus = quality_focus_rows[0] if quality_focus_rows else None
    compact_next_action = (
        str(compact_focus[0].get("next_action") or compact_focus[0].get("recommended_action"))
        if compact_focus
        else "no quality repair action needed"
    )
    quality_next_action = (
        str(top_quality_focus.get("next_action") or top_quality_focus.get("recommended_action"))
        if top_quality_focus
        else ""
    )
    if (
        top_quality_focus
        and str(top_quality_focus.get("priority") or "") == "P0"
        and current_focus
        and top_quality_focus != current_focus
    ):
        next_action = (
            f"current frontier: {compact_next_action}; "
            f"top quality focus: {top_quality_focus.get('priority')} "
            f"{top_quality_focus.get('domain')} {top_quality_focus.get('icao')} - {quality_next_action}"
        )
    else:
        next_action = compact_next_action
    by_priority = Counter(str(row.get("priority")) for row in actions)
    by_domain = Counter(str(row.get("domain")) for row in actions)
    candidate_selection_focus_rows = [
        row
        for row in compact_focus
        if str(row.get("candidate_selection_repair_class") or "").strip()
    ]
    candidate_selection_by_class = Counter(
        str(row.get("candidate_selection_repair_class") or "")
        for row in candidate_selection_focus_rows
    )
    candidate_selection_by_action = Counter(
        str(row.get("candidate_selection_repair_action") or "")
        for row in candidate_selection_focus_rows
        if str(row.get("candidate_selection_repair_action") or "").strip()
    )
    probability_surface_actions = [row for row in actions if row.get("probability_surface_runtime_context")]
    source_downgraded_actions = [row for row in actions if row.get("source_drilldown_downgrade")]
    source_downgraded_gap_actions = [
        row for row in source_downgraded_actions if str(row.get("domain") or "") == "brain_gap_repair"
    ]
    active_probability_context = active_current_probability_context_rows(actions)
    ex = executive_summary(calibration_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_quality_repair_action_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "actions": len(actions),
            "by_priority": dict(by_priority),
            "by_domain": dict(by_domain),
            "forecast_scored_rows": ex.get("forecast_scored_rows"),
            "overall_calibration_quality": ex.get("overall_calibration_quality"),
            "probability_scored_observations": summary(probability_payload).get("scored_observations"),
            "probability_repair_rows": len(rows(probability_repair_payload)),
            "current_probability_context_actions": by_domain.get("current_probability_context", 0),
            "active_current_probability_context_actions": len(active_probability_context),
            "downgraded_current_probability_context_actions": by_domain.get("current_probability_context", 0) - len(active_probability_context),
            "current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if str(row.get("domain") or "") == "current_probability_context" and row.get("icao")
                }
            ),
            "active_current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in active_probability_context
                    if row.get("icao")
                }
            ),
            "downgraded_current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if str(row.get("domain") or "") == "current_probability_context"
                    and row.get("icao")
                    and row not in active_probability_context
                }
            ),
            "current_live_repair_focus_actions": sum(1 for row in actions if row.get("current_live_repair_focus")),
            "current_live_repair_focus_icaos": sorted(
                {str(row.get("icao") or "") for row in actions if row.get("current_live_repair_focus") and row.get("icao")}
            ),
            "probability_surface_runtime_context_actions": sum(
                1 for row in actions if row.get("probability_surface_runtime_context")
            ),
            "probability_surface_runtime_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if row.get("probability_surface_runtime_context") and row.get("icao")
                }
            ),
            "probability_surface_status_by_icao": {
                str(row.get("icao") or ""): {
                    "bucket_probability_method": row.get("bucket_probability_method"),
                    "herbie_surface_status": row.get("herbie_surface_status"),
                    "herbie_surface_local_date": row.get("herbie_surface_local_date"),
                    "bucket_core_confidence": row.get("bucket_core_confidence"),
                    "core_error_types": row.get("core_error_types") or [],
                }
                for row in probability_surface_actions
                if row.get("icao")
            },
            "probability_surface_missing_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "") == "missing_surface" and row.get("icao")
                }
            ),
            "probability_surface_stale_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "").startswith("stale") and row.get("icao")
                }
            ),
            "probability_surface_current_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "") == "matched_current_local_date" and row.get("icao")
                }
            ),
            "source_drilldown_rows": len(rows(source_drilldown_payload)),
            "source_downgraded_actions": len(source_downgraded_actions),
            "source_downgraded_action_icaos": sorted(
                {str(row.get("icao") or "") for row in source_downgraded_actions if row.get("icao")}
            ),
            "source_downgraded_gap_actions": len(source_downgraded_gap_actions),
            "source_downgraded_gap_action_icaos": sorted(
                {str(row.get("icao") or "") for row in source_downgraded_gap_actions if row.get("icao")}
            ),
            "shadow_cap_rows": len(rows(calibration_hardening_payload)),
            "consensus_shadow_verdict": summary(consensus_payload).get("verdict"),
            "source_quality_execution_rows": len(active_source_quality_execution_rows(source_quality_execution_payload)),
            "source_quality_execution_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in active_source_quality_execution_rows(source_quality_execution_payload)
                    if row.get("icao")
                }
            ),
            "source_runtime_repair_execution_rows": len(source_runtime_repair_execution_rows),
            "source_runtime_repair_execution_icaos": sorted(
                {str(row.get("icao") or "") for row in source_runtime_repair_execution_rows if row.get("icao")}
            ),
            "source_drilldown_watch_followup_rows": len(source_drilldown_watch_followup_rows),
            "source_drilldown_watch_followup_icaos": sorted(
                {str(row.get("icao") or "") for row in source_drilldown_watch_followup_rows if row.get("icao")}
            ),
            "source_watch_followup_wait_rows": len(source_watch_followup_wait_rows),
            "source_watch_followup_wait_icaos": sorted(
                {str(row.get("icao") or "") for row in source_watch_followup_wait_rows if row.get("icao")}
            ),
            "source_watch_followup_repair_review_ready_rows": len(source_watch_followup_ready_rows),
            "source_watch_followup_repair_review_ready_icaos": sorted(
                {str(row.get("icao") or "") for row in source_watch_followup_ready_rows if row.get("icao")}
            ),
            "source_runtime_sampling_icaos": source_runtime_sampling_icaos,
            "source_runtime_ready_to_clear_icaos": source_runtime_ready_to_clear_icaos,
            "source_watch_icaos": source_watch_icaos,
            "candidate_selection_repair_rows": len(candidate_selection_focus_rows),
            "candidate_selection_repair_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in candidate_selection_focus_rows
                    if row.get("icao")
                }
            ),
            "candidate_selection_repair_classes": dict(candidate_selection_by_class),
            "candidate_selection_repair_actions": dict(candidate_selection_by_action),
            "background_focus_icaos": sorted(
                set(source_replay_watch_icaos) | set(background_quality_repair_icaos)
            ),
            "active_focus_icaos": next_focus_icaos,
            "operator_queue_rows": len(compact_focus),
            "operator_queue_suppressed_by_domain": suppressed_operator_queue_by_domain,
            "operator_queue_suppressed_rows": sum(suppressed_operator_queue_by_domain.values()),
            "current_focus": current_focus,
            "top_quality_focus": top_quality_focus,
            "quality_next_action": quality_next_action or None,
            "next_action": next_action,
            "next_focus": [row for row in compact_focus[:8]],
        },
        "operator_queue": compact_focus,
        "rows": actions,
        "source_paths": {
            "calibration_json": str(calibration_json),
            "gap_repair_json": str(gap_repair_json),
            "probability_json": str(probability_json),
            "calibration_hardening_json": str(calibration_hardening_json),
            "source_drilldown_json": str(source_drilldown_json),
            "probability_repair_json": str(probability_repair_json),
            "telegram_blocker_json": str(telegram_blocker_json),
            "strict_signal_json": str(strict_signal_json),
            "paper_simulator_json": str(paper_simulator_json),
            "soft_support_json": str(soft_support_json),
            "core_error_json": str(core_error_json),
            "bucket_probability_core_json": str(bucket_probability_core_json),
            "tooling_readiness_json": str(tooling_readiness_json),
            "settlement_verification_json": str(settlement_verification_json),
            "consensus_shadow_json": str(consensus_shadow_json),
            "source_quality_execution_json": str(source_quality_execution_json),
            "source_quality_execution_refresh_mode": (
                "rebuilt_from_live_inputs"
                if source_quality_execution_json == SOURCE_QUALITY_EXECUTION_JSON
                else "artifact_file"
            ),
            "source_runtime_tail_json": str(source_runtime_tail_json),
            "go_no_go_json": str(go_no_go_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_quality_repair_action_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_quality_repair_action_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
