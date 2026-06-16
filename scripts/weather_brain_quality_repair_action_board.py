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
    build_settlement_actions,
    build_source_quality_execution_actions,
    compact_operator_focus,
    dedupe_actions,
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

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.csv"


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
    source_quality_execution_payload = read_json(source_quality_execution_json)
    source_runtime_tail_payload = read_json(source_runtime_tail_json)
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
    by_priority = Counter(str(row.get("priority")) for row in actions)
    by_domain = Counter(str(row.get("domain")) for row in actions)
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
            "next_action": (
                str(compact_focus[0].get("next_action") or compact_focus[0].get("recommended_action"))
                if compact_focus
                else "no quality repair action needed"
            ),
            "next_focus": [row for row in compact_focus[:8]],
        },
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
            "source_runtime_tail_json": str(source_runtime_tail_json),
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
