#!/usr/bin/env python3
"""Read-only action board for calibration/source/probability repairs.

This board does not alter forecast, Telegram, trading, live flags, or risk
limits. It only turns existing diagnostic boards into a prioritized repair list.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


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

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def executive_summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("executive_summary")
    return value if isinstance(value, Mapping) else {}


def calibration_city_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    report = payload.get("forecast_calibration_report")
    if not isinstance(report, Mapping):
        return []
    value = report.get("by_city")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def city_trust_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("city_trust_matrix")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def source_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("source_scoring_table")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def blocker_codes(row: Mapping[str, Any]) -> list[str]:
    def normalize(value: Any) -> str:
        if isinstance(value, Mapping):
            return str(value.get("blocker") or "")
        return str(value or "")

    value = row.get("blockers")
    if isinstance(value, list):
        return [code for item in value if (code := normalize(item))]
    value = row.get("telegram_blockers")
    if isinstance(value, list):
        return [code for item in value if (code := normalize(item))]
    return []


def candidate_value(row: Mapping[str, Any], field: str) -> Any:
    value = row.get(field)
    if value not in (None, ""):
        return value
    return row.get(f"preflip_{field}")


def probability_bin_for(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return ""
    pct = int(parsed if parsed > 1 else parsed * 100)
    low = max(0, min(90, (pct // 10) * 10))
    return f"{low}-{low + 9}"


def probability_repair_by_bin(probability_repair_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(probability_repair_payload):
        if str(row.get("segment") or "") != "probability_bin":
            continue
        value = str(row.get("segment_value") or "")
        if value:
            out[value] = row
    return out


def current_live_repair_focus_by_icao(soft_support_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    soft_summary = summary(soft_support_payload)
    details = soft_summary.get("upstream_money_lane_current_live_repair_focus_details")
    if not isinstance(details, list):
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for row in details:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def first_row_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao and icao not in out:
            out[icao] = row
    return out


def first_strict_probability_row_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in out:
            continue
        if safe_float(candidate_value(row, "candidate_core_probability")) is None:
            continue
        out[icao] = row
    return out


def first_simulator_blocker_row_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in out:
            continue
        if blocker_codes(row):
            out[icao] = row
    return out


def add_action(
    out: list[dict[str, Any]],
    *,
    priority: str,
    domain: str,
    icao: str,
    issue: str,
    action: str,
    evidence: str,
    safety: str,
) -> None:
    out.append(
        {
            "priority": priority,
            "domain": domain,
            "icao": icao or "ALL",
            "issue": issue,
            "recommended_action": action,
            "next_action": action,
            "evidence": evidence,
            "safety": safety,
            "read_only": True,
            "core_forecast_logic_changed": False,
            "trading_logic_changed": False,
            "telegram_sent": 0,
            "orders_sent": 0,
            "live_flags_changed": False,
            "risk_limits_changed": False,
        }
    )


def set_action_text(action: dict[str, Any], value: Any) -> None:
    text = str(value or "")
    action["recommended_action"] = text
    action["next_action"] = text


def build_source_actions(calibration_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    trust_by_icao = {str(row.get("icao") or "").upper(): row for row in city_trust_rows(calibration_payload)}
    for row in source_rows(calibration_payload):
        status = str(row.get("operational_status") or "")
        if status not in {"blocked", "noisy"}:
            continue
        icao = str(row.get("icao") or "").upper()
        trust = trust_by_icao.get(icao, {})
        add_action(
            out,
            priority="P1" if status == "blocked" else "P2",
            domain="source_reliability",
            icao=icao,
            issue=f"source_status={status}; conflict={row.get('conflict_class')}",
            action=(
                "keep Telegram suppressed for this city until source conflict is repaired/cleared"
                if status == "blocked"
                else "keep city conditional and collect more source truth before promotion"
            ),
            evidence=(
                f"score={row.get('reliability_score')}; grade={row.get('effective_brain_grade')}; "
                f"tg_risk={trust.get('telegram_candidate_risk')}"
            ),
            safety="diagnostic advisory only; no gate/live/risk change",
        )


def build_calibration_actions(calibration_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    for row in calibration_city_rows(calibration_payload):
        quality = str(row.get("quality") or "")
        bias = safe_float(row.get("bias"))
        mae = safe_float(row.get("mae"))
        if quality not in {"needs_penalty_or_review", "needs_light_penalty"}:
            continue
        issue = "systematic_underforecast" if bias is not None and bias < -1.0 else "calibration_penalty_candidate"
        add_action(
            out,
            priority="P1" if quality == "needs_penalty_or_review" else "P2",
            domain="forecast_calibration",
            icao=str(row.get("icao") or "").upper(),
            issue=f"{issue}; quality={quality}",
            action="apply as shadow confidence-cap candidate; validate by city/regime before any decision influence",
            evidence=f"rows={row.get('rows')}; bias={bias}; mae={mae}; usable_hit_rate={row.get('usable_hit_rate')}",
            safety="shadow-only; do not change core forecast logic",
        )


def build_gap_actions(gap_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    for row in rows(gap_payload):
        priority = str(row.get("priority") or "")
        if priority not in {"P0", "P1", "P2"}:
            continue
        if priority == "P2" and len(out) >= 30:
            continue
        add_action(
            out,
            priority=priority,
            domain="brain_gap_repair",
            icao=str(row.get("icao") or "").upper(),
            issue=";".join(str(item) for item in (row.get("brain_gaps") or [])) or "brain_gap",
            action=str(row.get("primary_repair") or "review_gap_repair"),
            evidence=(
                f"brain_verdict={row.get('brain_verdict')}; runner_gap={row.get('runner_gap')}; "
                f"surface={row.get('surface_concentration')}; weather={row.get('weather_trust_verdict')}"
            ),
            safety="model-quality repair list only",
        )


def apply_source_drilldown_context(actions: list[dict[str, Any]], source_payload: Mapping[str, Any]) -> None:
    source_by_icao = source_drilldown_context_by_icao(source_payload)
    for action in actions:
        domain = str(action.get("domain") or "")
        if domain not in {"brain_gap_repair", "source_reliability"}:
            continue
        icao = str(action.get("icao") or "").strip().upper()
        source_row = source_by_icao.get(icao)
        if not source_row:
            continue
        issue = str(action.get("issue") or "").lower()
        if domain == "brain_gap_repair" and not any(
            token in issue for token in ("source", "taf", "nowcast", "temperature_trace_missing")
        ):
            continue
        source_hard = bool(source_row.get("source_hard_repair_required"))
        alert_scope = str(source_row.get("source_alert_scope") or "")
        replay_queue = str(source_row.get("source_replay_queue") or "")
        if source_drilldown_is_review_ready(source_row):
            if str(action.get("priority") or "") in {"P0", "P1"}:
                action["priority"] = "P2"
            action["source_drilldown_downgrade"] = True
            action["source_drilldown_review_ready"] = True
            action["issue"] = (
                f"{action.get('issue')};source_drilldown_review_ready;"
                f"resolution={source_row.get('resolution_class')}"
            )
            set_action_text(
                action,
                source_row.get("next_evidence_gate")
                or source_row.get("runtime_repair_next_action")
                or source_row.get("next_action")
                or action.get("recommended_action")
            )
            action["evidence"] = (
                f"{action.get('evidence')}; source_drilldown_root={source_row.get('root_cause')}; "
                f"source_replay_queue={replay_queue}; source_scope={alert_scope}; "
                f"source_resolution={source_row.get('resolution_class')}; "
                f"source_hard_repair_required={source_hard}"
            )
            action["safety"] = (
                "model-quality repair list only; source drilldown marks this as operator-review ready, "
                "not active hard promotion repair; Telegram/live unchanged"
            )
            continue
        if source_drilldown_is_timing_wait(source_row):
            if str(action.get("priority") or "") in {"P0", "P1"}:
                action["priority"] = "P2"
            action["source_drilldown_downgrade"] = True
            action["source_drilldown_timing_wait"] = True
            action["issue"] = (
                f"{action.get('issue')};source_drilldown_timing_wait;"
                f"resolution={source_row.get('resolution_class')}"
            )
            set_action_text(
                action,
                source_row.get("next_evidence_gate")
                or source_row.get("runtime_repair_next_action")
                or source_row.get("next_action")
                or action.get("recommended_action")
            )
            action["evidence"] = (
                f"{action.get('evidence')}; source_drilldown_root={source_row.get('root_cause')}; "
                f"source_replay_queue={replay_queue}; source_scope={alert_scope}; "
                f"source_resolution={source_row.get('resolution_class')}; "
                f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}; "
                f"city_timing_status={source_row.get('city_timing_status')}; "
                f"source_hard_repair_required={source_hard}"
            )
            action["safety"] = (
                "model-quality repair list only; source drilldown marks this as timing-wait evidence, "
                "not active hard promotion repair; Telegram/live unchanged"
            )
            continue
        if source_hard and domain == "brain_gap_repair":
            action["source_drilldown_hard_context"] = True
            action["issue"] = (
                f"{action.get('issue')};source_hard_repair_required;"
                f"resolution={source_row.get('resolution_class')}"
            )
            set_action_text(
                action,
                source_row.get("runtime_repair_next_action")
                or source_row.get("next_action")
                or source_row.get("recommended_action")
                or source_row.get("next_evidence_gate")
                or action.get("recommended_action")
            )
            action["evidence"] = (
                f"{action.get('evidence')}; source_drilldown_root={source_row.get('root_cause')}; "
                f"source_replay_queue={replay_queue}; source_replay_priority={source_row.get('source_replay_priority')}; "
                f"source_resolution={source_row.get('resolution_class')}; "
                f"minimum_evidence={source_row.get('minimum_evidence_target')}; "
                f"source_hard_repair_required={source_hard}; source_scope={alert_scope}"
            )
            action["safety"] = (
                "model-quality repair list only; hard source context attached from drilldown; "
                "Telegram/live unchanged"
            )
            continue
        if source_hard or not source_drilldown_is_watch_or_timing(source_row):
            continue
        if str(action.get("priority") or "") not in {"P0", "P1"}:
            continue
        action["priority"] = "P2"
        action["source_drilldown_downgrade"] = True
        action["issue"] = f"{action.get('issue')};source_drilldown_watch_or_timing"
        set_action_text(
            action,
            source_row.get("next_evidence_gate")
            or source_row.get("next_action")
            or action.get("recommended_action")
        )
        action["evidence"] = (
            f"{action.get('evidence')}; source_drilldown_root={source_row.get('root_cause')}; "
            f"source_replay_queue={replay_queue}; source_scope={alert_scope}; "
            f"source_hard_repair_required={source_hard}"
        )
        action["safety"] = (
            "model-quality repair list only; source drilldown downgraded this from active hard repair "
            "to watch/timing evidence"
        )


def build_probability_actions(probability_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    prob_summary = summary(probability_payload)
    scored = int(prob_summary.get("scored_observations") or 0)
    if scored <= 0:
        add_action(
            out,
            priority="P1",
            domain="probability_calibration",
            icao="ALL",
            issue="probability_calibration_has_no_scored_observations",
            action="verify closeout truth bridge and keep collecting scored probability snapshots",
            evidence=f"scored_observations={scored}; current_observations={prob_summary.get('current_observations')}",
            safety="read-only scoring repair; no probability thresholds changed",
        )
    for row in prob_summary.get("top_repair_icaos") or []:
        if not isinstance(row, Mapping):
            continue
        add_action(
            out,
            priority="P2",
            domain="probability_calibration",
            icao=str(row.get("icao") or "").upper(),
            issue=f"probability_{row.get('quality')}",
            action="review bucket probability surface calibration for this city",
            evidence=(
                f"n={row.get('n')}; expected={row.get('expected_hit_rate')}; "
                f"observed={row.get('observed_hit_rate')}; gap={row.get('calibration_gap')}"
            ),
            safety="advisory only",
        )


def build_shadow_cap_actions(calibration_hardening_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    priority_by_cap = {
        "strong_shadow_confidence_cap": "P1",
        "medium_shadow_confidence_cap": "P1",
        "light_shadow_confidence_cap": "P2",
    }
    for row in rows(calibration_hardening_payload):
        cap = str(row.get("cap_recommendation") or "")
        priority = priority_by_cap.get(cap)
        if not priority:
            continue
        segment = str(row.get("segment") or "segment")
        value = str(row.get("segment_value") or row.get("icao") or "ALL")
        add_action(
            out,
            priority=priority,
            domain="calibration_hardening",
            icao=str(row.get("icao") or "ALL").upper(),
            issue=f"{cap}:{segment}:{value}",
            action="keep this as shadow confidence-cap evidence; validate by city/regime before any core/TG influence",
            evidence=(
                f"rows={row.get('rows')}; bias={row.get('bias')}; mae={row.get('mae')}; "
                f"hit_rate={row.get('usable_hit_rate')}; shadow_cap={row.get('shadow_confidence_cap')}"
            ),
            safety="shadow-only calibration hardening; no forecast/gate/trading change",
        )


def source_drilldown_context_by_icao(source_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {
        str(row.get("icao") or "").strip().upper(): row
        for row in rows(source_payload)
        if str(row.get("icao") or "").strip()
    }


def source_drilldown_is_review_ready(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("resolution_class") or "") == "source_preference_review_ready"
        or str(row.get("source_replay_queue") or "") == "hard_source_operator_review"
        or str(row.get("hard_source_diagnostic_class") or "") == "observed_source_preference_review_ready"
    )


def source_drilldown_is_timing_wait(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("resolution_class") or "") == "timing_wait"
        or bool(row.get("city_timing_blocks_active_exposure"))
        or str(row.get("current_lane_exposure_state") or "") == "strict_blocked_by_timing"
    )


def source_drilldown_is_watch_or_timing(row: Mapping[str, Any]) -> bool:
    return (
        not bool(row.get("source_hard_repair_required"))
        and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
    )


def build_source_drilldown_actions(
    source_drilldown_payload: Mapping[str, Any],
    out: list[dict[str, Any]],
    *,
    strict_signal_payload: Mapping[str, Any] | None = None,
    paper_simulator_payload: Mapping[str, Any] | None = None,
) -> None:
    strict_by_icao = first_strict_probability_row_by_icao(strict_signal_payload or {})
    simulator_by_icao = first_simulator_blocker_row_by_icao(paper_simulator_payload or {})
    for row in rows(source_drilldown_payload):
        status = str(row.get("operational_status") or "")
        tg_risk = str(row.get("telegram_candidate_risk") or "")
        root_cause = str(row.get("root_cause") or row.get("conflict_class") or "source_gap")
        if status not in {"blocked", "noisy", "conditional"} and tg_risk not in {"high", "medium"}:
            continue
        hard_repair = bool(row.get("source_hard_repair_required"))
        watch_or_timing = source_drilldown_is_watch_or_timing(row)
        review_ready = source_drilldown_is_review_ready(row)
        timing_wait = source_drilldown_is_timing_wait(row)
        strict_row = strict_by_icao.get(str(row.get("icao") or "").strip().upper(), {})
        simulator_row = simulator_by_icao.get(str(row.get("icao") or "").strip().upper(), {})
        strict_core_probability = safe_float(candidate_value(strict_row, "candidate_core_probability"))
        strict_market_verdict = candidate_value(strict_row, "candidate_market_verdict")
        strict_probability_method = candidate_value(strict_row, "candidate_probability_method")
        simulator_blockers = blocker_codes(simulator_row)
        priority = "P2" if review_ready or timing_wait else "P1" if hard_repair else "P2"
        if hard_repair:
            recommended_action = str(
                row.get("runtime_repair_next_action")
                or row.get("next_action")
                or row.get("recommended_action")
                or row.get("next_evidence_gate")
                or row.get("candidate_safety_rule")
                or "resolve source root cause before promotion"
            )
        else:
            recommended_action = str(
                row.get("next_evidence_gate")
                or row.get("recommended_action")
                or row.get("candidate_safety_rule")
                or "resolve source root cause before promotion"
            )
        add_action(
            out,
            priority=priority,
            domain="source_reliability_drilldown",
            icao=str(row.get("icao") or "").upper(),
            issue=(
                f"{root_cause}; status={status}; tg_risk={tg_risk}"
                + (";source_drilldown_review_ready" if review_ready else "")
                + (";source_drilldown_timing_wait" if timing_wait else "")
                + (";source_drilldown_watch_or_timing" if watch_or_timing else "")
            ),
            action=recommended_action,
            evidence=(
                f"source={row.get('source_name')}; score={row.get('reliability_score')}; "
                f"truth_hit_rate={row.get('source_truth_usable_hit_rate')}; settlement={row.get('settlement_status')}; "
                f"resolution={row.get('resolution_class')}; minimum_evidence={row.get('minimum_evidence_target')}; "
                f"source_hard_repair_required={hard_repair}; source_scope={row.get('source_alert_scope')}; "
                f"strict_core_probability={strict_core_probability}; "
                f"strict_market_verdict={strict_market_verdict}; "
                f"strict_probability_method={strict_probability_method}; "
                f"paper_simulator_blockers={','.join(simulator_blockers[:8])}"
            ),
            safety=(
                "candidate safety classification only; Telegram/live unchanged"
                if hard_repair
                else "candidate safety classification only; source drilldown classifies this as watch/timing, not active hard repair"
            ),
        )
        if review_ready:
            out[-1]["source_drilldown_downgrade"] = True
            out[-1]["source_drilldown_review_ready"] = True
        if timing_wait:
            out[-1]["source_drilldown_downgrade"] = True
            out[-1]["source_drilldown_timing_wait"] = True
        if watch_or_timing:
            out[-1]["source_drilldown_downgrade"] = True
        if strict_core_probability is not None:
            out[-1]["strict_signal_context_attached"] = True
        if simulator_blockers:
            out[-1]["paper_simulator_context_attached"] = True


def build_probability_repair_actions(probability_repair_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    priority_by_action = {
        "strong_overconfidence_repair": "P1",
        "medium_overconfidence_repair": "P1",
        "light_overconfidence_watch": "P2",
        "brier_shape_repair": "P2",
    }
    for row in rows(probability_repair_payload):
        action = str(row.get("repair_action") or "")
        priority = priority_by_action.get(action)
        if not priority:
            continue
        segment = str(row.get("segment") or "")
        value = str(row.get("segment_value") or "")
        add_action(
            out,
            priority=priority,
            domain="probability_overconfidence",
            icao=str(row.get("icao") or "ALL").upper(),
            issue=f"{action}:{segment}:{value}",
            action="downgrade/suppress TG if this probability segment is the only support; keep repair shadow-only until validated",
            evidence=(
                f"n={row.get('n')}; expected={row.get('expected_hit_rate')}; observed={row.get('observed_hit_rate')}; "
                f"gap={row.get('calibration_gap')}; shadow_probability_cap={row.get('shadow_probability_cap')}"
            ),
            safety="probability safety advisory only; no threshold/trading change",
        )


def build_current_probability_context_actions(
    telegram_blocker_payload: Mapping[str, Any],
    probability_repair_payload: Mapping[str, Any],
    out: list[dict[str, Any]],
    *,
    strict_signal_payload: Mapping[str, Any] | None = None,
) -> None:
    repairs_by_bin = probability_repair_by_bin(probability_repair_payload)
    if not repairs_by_bin:
        return
    priority_by_action = {
        "strong_overconfidence_repair": "P1",
        "medium_overconfidence_repair": "P1",
        "light_overconfidence_watch": "P2",
        "brier_shape_repair": "P2",
    }
    probability_blockers = {
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    }
    context_rows = list(rows(telegram_blocker_payload))
    context_rows.extend(rows(strict_signal_payload or {}))
    for row in context_rows:
        icao = str(row.get("icao") or "").strip().upper()
        core_probability = safe_float(candidate_value(row, "candidate_core_probability"))
        bin_value = probability_bin_for(core_probability)
        repair = repairs_by_bin.get(bin_value)
        if not icao or core_probability is None or not repair:
            continue
        blockers = blocker_codes(row)
        blocker_set = set(blockers)
        if not blocker_set.intersection(probability_blockers):
            continue
        repair_action = str(repair.get("repair_action") or "")
        priority = priority_by_action.get(repair_action)
        if not priority:
            continue
        source_first = bool(blocker_set.intersection({"source_repair_required", "source_context_replay"}))
        if source_first:
            priority = "P2"
        issue_parts = [
            f"probability_bin={bin_value}",
            repair_action,
            *[blocker for blocker in blockers if blocker in probability_blockers],
        ]
        if source_first:
            issue_parts.append("source_first")
        add_action(
            out,
            priority=priority,
            domain="current_probability_context",
            icao=icao,
            issue=";".join(issue_parts),
            action=(
                "keep TG/live suppressed; refresh model/Herbie probability surface and validate "
                f"probability bin {bin_value} before promotion"
            ),
            evidence=(
                f"core_probability={core_probability}; yes_price={candidate_value(row, 'candidate_market_yes_price')}; "
                f"method={candidate_value(row, 'candidate_probability_method')}; "
                f"market_verdict={candidate_value(row, 'candidate_market_verdict')}; "
                f"weather_trust={row.get('weather_trust_verdict')}; row_state={row.get('row_state')}; "
                f"expected={repair.get('expected_hit_rate')}; observed={repair.get('observed_hit_rate')}; "
                f"gap={repair.get('calibration_gap')}; shadow_probability_cap={repair.get('shadow_probability_cap')}"
            ),
            safety="diagnostic action only; no forecast/gate/TG/live/risk/trading change",
        )
        out[-1]["current_probability_row_state"] = str(row.get("row_state") or "")
        out[-1]["current_probability_market_verdict"] = str(candidate_value(row, "candidate_market_verdict") or "")
        out[-1]["current_probability_weather_trust"] = str(row.get("weather_trust_verdict") or "")
        out[-1]["current_probability_blockers"] = blockers


def build_settlement_actions(settlement_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    for row in rows(settlement_payload):
        status = str(row.get("settlement_verification_status") or "")
        if not (status.startswith("blocked") or status.startswith("missing")):
            continue
        priority = "P1" if status.startswith("blocked") else "P2"
        add_action(
            out,
            priority=priority,
            domain="settlement_verification",
            icao=str(row.get("icao") or "").upper(),
            issue=status,
            action=str(row.get("recommended_action") or "verify official settlement source before scoring/promotion"),
            evidence=f"source_match={row.get('source_match_status')}; issues={row.get('issues')}",
            safety="settlement audit only; no order/live behavior",
        )


def build_consensus_actions(consensus_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    consensus_summary = summary(consensus_payload)
    verdict = str(consensus_summary.get("verdict") or "")
    if verdict == "missing_consensus_history":
        add_action(
            out,
            priority="P2",
            domain="consensus_shadow",
            icao="ALL",
            issue="missing_consensus_history",
            action="verify consensus bucket snapshots are being written before 30-day uplift evaluation",
            evidence=(
                f"truth_rows_30d={consensus_summary.get('truth_rows_30d')}; "
                f"journal_rows={consensus_summary.get('journal_rows')}; "
                f"new_snapshots_appended={consensus_summary.get('new_snapshots_appended')}"
            ),
            safety="shadow-only comparison; no decision influence",
        )


def apply_current_live_repair_focus(actions: list[dict[str, Any]], soft_support_payload: Mapping[str, Any]) -> None:
    focus_by_icao = current_live_repair_focus_by_icao(soft_support_payload)
    if not focus_by_icao:
        return
    for action in actions:
        icao = str(action.get("icao") or "").strip().upper()
        focus = focus_by_icao.get(icao)
        if not focus:
            continue
        domain = str(action.get("domain") or "")
        issue = str(action.get("issue") or "")
        if domain not in {"current_probability_context", "brain_gap_repair"}:
            continue
        if domain == "current_probability_context" and not any(
            token in issue
            for token in (
                "fallback_probability_surface",
                "core_market_not_confirming_strategy",
                "core_probability_too_low",
                "fragile_weather_context",
            )
        ):
            continue
        action["current_live_repair_focus"] = True
        action["issue"] = f"{action.get('issue')};current_live_repair_focus"
        action["evidence"] = (
            f"{action.get('evidence')}; current_repair_focus_class={focus.get('current_repair_focus_class')}; "
            f"focus_blocker_class={focus.get('diagnostic_blocker_class')}; "
            f"focus_reason_group={focus.get('diagnostic_blocker_reason_group')}; "
            f"focus_timing={focus.get('paper_timing_label')}"
        )
        action["safety"] = f"{action.get('safety')}; soft-support focus annotation only"


def apply_probability_surface_runtime_context(
    actions: list[dict[str, Any]],
    *,
    core_error_payload: Mapping[str, Any],
    bucket_probability_payload: Mapping[str, Any],
    tooling_readiness_payload: Mapping[str, Any],
) -> None:
    core_errors_by_icao = rows_by_icao(core_error_payload)
    bucket_by_icao = first_row_by_icao(bucket_probability_payload)
    tooling_summary = summary(tooling_readiness_payload)
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        core_errors = core_errors_by_icao.get(icao, [])
        bucket_row = bucket_by_icao.get(icao, {})
        error_types = [str(row.get("error_type") or "") for row in core_errors if row.get("error_type")]
        relevant_errors = [
            error
            for error in error_types
            if error
            in {
                "stale_herbie_probability_surface",
                "fallback_probability_surface",
                "low_core_confidence",
                "market_richer_than_core",
                "market_seen_but_core_probability_too_low",
                "forward_core_false_positive",
                "weather_contradicts_chase",
            }
        ]
        if not relevant_errors and not bucket_row:
            continue
        issue = str(action.get("issue") or "")
        unique_errors = list(dict.fromkeys(relevant_errors))
        current_surface_refreshed = (
            str(bucket_row.get("probability_method") or "") == "herbie_probability_surface"
            and str(bucket_row.get("herbie_surface_status") or "") == "matched_current_local_date"
            and "fallback_probability_surface" not in unique_errors
            and "stale_herbie_probability_surface" not in unique_errors
        )
        action["probability_surface_runtime_context"] = True
        action["bucket_probability_method"] = bucket_row.get("probability_method")
        action["herbie_surface_status"] = bucket_row.get("herbie_surface_status")
        action["herbie_surface_local_date"] = bucket_row.get("herbie_surface_local_date")
        action["bucket_core_confidence"] = bucket_row.get("core_confidence")
        action["bucket_core_confidence_score"] = bucket_row.get("core_confidence_score")
        action["core_error_types"] = unique_errors
        if current_surface_refreshed:
            action["current_probability_surface_refreshed"] = True
            action["issue"] = f"{action.get('issue')};current_probability_surface_refreshed"
        if unique_errors:
            action["issue"] = f"{action.get('issue')};core_errors={','.join(unique_errors[:4])}"
        action["evidence"] = (
            f"{action.get('evidence')}; bucket_probability_method={bucket_row.get('probability_method')}; "
            f"herbie_surface_status={bucket_row.get('herbie_surface_status')}; "
            f"herbie_surface_local_date={bucket_row.get('herbie_surface_local_date')}; "
            f"bucket_core_confidence={bucket_row.get('core_confidence')}; "
            f"bucket_core_confidence_score={bucket_row.get('core_confidence_score')}; "
            f"surface_width={bucket_row.get('surface_width')}; surface_entropy={bucket_row.get('surface_entropy')}; "
            f"core_error_types={','.join(unique_errors[:6])}; "
            f"tooling_verdict={tooling_summary.get('verdict')}; "
            f"tooling_critical_missing={tooling_summary.get('critical_missing')}"
        )
        if current_surface_refreshed and "market_richer_than_core" in unique_errors:
            set_action_text(
                action,
                "current-day Herbie/model probability surface is refreshed, but market already prices richer than core; "
                "keep TG strict and require stronger core-vs-market confirmation before any promotion"
            )
        elif current_surface_refreshed:
            set_action_text(
                action,
                "current-day Herbie/model probability surface is refreshed; now re-check core confidence, "
                "core-vs-market alignment, and fragile weather context before any promotion"
            )
        else:
            set_action_text(
                action,
                "refresh current-day Herbie/model probability surface, then re-check core confidence, "
                "core-vs-market alignment, and fragile weather context before any promotion"
            )
        late_context_review_only = (
            str(action.get("current_probability_row_state") or "") == "observe_blocked"
            and str(action.get("current_probability_market_verdict") or "") == "core_context_only"
            and str(action.get("current_probability_weather_trust") or "") == "late_weather_context_only"
            and "not_in_entry_window" in list(action.get("current_probability_blockers") or [])
            and (
                str(bucket_row.get("core_confidence") or "") == "core_blocked_late"
                or "late_core_context_only" in unique_errors
            )
        )
        if late_context_review_only:
            if str(action.get("priority") or "") in {"P0", "P1"}:
                action["priority"] = "P2"
            action["late_context_review_only"] = True
            action["issue"] = f"{action.get('issue')};late_context_review_only"
            set_action_text(
                action,
                "current-day probability surface is refreshed, but this row is late-context/core-context-only; "
                "wait for a real entry window and active pre-flip core before any promotion"
            )
            action["safety"] = (
                f"{action.get('safety')}; late-context review-only downgrade; no Telegram/live/risk/trading change"
            )
        action["safety"] = f"{action.get('safety')}; probability surface context annotation only"


def apply_current_probability_source_drilldown_context(
    actions: list[dict[str, Any]],
    source_payload: Mapping[str, Any],
) -> None:
    source_by_icao = source_drilldown_context_by_icao(source_payload)
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        source_row = source_by_icao.get(icao)
        if not source_row or not source_drilldown_is_timing_wait(source_row):
            continue
        if str(action.get("current_probability_row_state") or "") not in {"observe_blocked", "review_only"}:
            continue
        if str(source_row.get("source_alert_scope") or "") != "watch_or_advisory_no_hard_source":
            continue
        if str(source_row.get("current_lane_exposure_state") or "") not in {
            "strict_blocked_by_timing",
            "strict_blocked_by_gate_or_policy",
        }:
            continue
        if str(action.get("priority") or "") in {"P0", "P1"}:
            action["priority"] = "P2"
        action["source_drilldown_downgrade"] = True
        action["source_drilldown_timing_wait"] = True
        action["issue"] = (
            f"{action.get('issue')};source_drilldown_timing_wait;"
            f"resolution={source_row.get('resolution_class')}"
        )
        set_action_text(
            action,
            source_row.get("next_evidence_gate")
            or source_row.get("next_action")
            or action.get("recommended_action")
        )
        action["evidence"] = (
            f"{action.get('evidence')}; source_resolution={source_row.get('resolution_class')}; "
            f"source_current_flow={source_row.get('current_flow_interpretation')}; "
            f"city_timing_blocks_active_exposure={source_row.get('city_timing_blocks_active_exposure')}; "
            f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}"
        )
        action["safety"] = (
            f"{action.get('safety')}; source timing-wait downgrade; "
            "keep as evidence-collection row only; Telegram/live/risk/trading unchanged"
        )
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        source_row = source_by_icao.get(icao)
        if not source_row or not source_drilldown_is_review_ready(source_row):
            continue
        if str(action.get("current_probability_row_state") or "") not in {"observe_blocked", "review_only"}:
            continue
        if str(source_row.get("source_alert_scope") or "") != "watch_or_advisory_no_hard_source":
            continue
        if str(source_row.get("current_lane_exposure_state") or "") != "strict_blocked_by_gate_or_policy":
            continue
        if str(action.get("priority") or "") in {"P0", "P1"}:
            action["priority"] = "P2"
        action["source_drilldown_downgrade"] = True
        action["source_drilldown_review_ready"] = True
        action["issue"] = (
            f"{action.get('issue')};source_drilldown_review_ready;"
            f"resolution={source_row.get('resolution_class')}"
        )
        set_action_text(
            action,
            source_row.get("next_evidence_gate")
            or source_row.get("next_action")
            or action.get("recommended_action")
        )
        action["evidence"] = (
            f"{action.get('evidence')}; source_resolution={source_row.get('resolution_class')}; "
            f"source_current_flow={source_row.get('current_flow_interpretation')}; "
            f"source_replay_queue={source_row.get('source_replay_queue')}; "
            f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}"
        )
        action["safety"] = (
            f"{action.get('safety')}; source review-ready downgrade; "
            "keep as operator-review/watch row only; Telegram/live/risk/trading unchanged"
        )


def normalize_action_aliases(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for action in actions:
        row = dict(action)
        recommended = str(row.get("recommended_action") or "").strip()
        next_action = str(row.get("next_action") or "").strip()
        if recommended and not next_action:
            row["next_action"] = recommended
        elif next_action and not recommended:
            row["recommended_action"] = next_action
        normalized.append(row)
    return normalized


def dedupe_actions(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for action in actions:
        key = (
            str(action.get("priority") or ""),
            str(action.get("domain") or ""),
            str(action.get("icao") or ""),
            str(action.get("issue") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(action))
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    domain_order = {
        "brain_gap_repair": 0,
        "current_probability_context": 1,
        "source_reliability_drilldown": 2,
        "source_reliability": 3,
        "probability_overconfidence": 4,
        "probability_calibration": 5,
        "forecast_calibration": 6,
        "calibration_hardening": 7,
        "settlement_verification": 8,
        "consensus_shadow": 9,
    }
    out.sort(
        key=lambda row: (
            priority_order.get(str(row.get("priority")), 9),
            0 if row.get("current_live_repair_focus") else 1,
            domain_order.get(str(row.get("domain")), 99),
            str(row.get("domain")),
            str(row.get("icao")),
        )
    )
    return out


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
    actions: list[dict[str, Any]] = []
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
    actions = dedupe_actions(actions)
    actions = normalize_action_aliases(actions)
    by_priority = Counter(str(row.get("priority")) for row in actions)
    by_domain = Counter(str(row.get("domain")) for row in actions)
    probability_surface_actions = [row for row in actions if row.get("probability_surface_runtime_context")]
    source_downgraded_actions = [row for row in actions if row.get("source_drilldown_downgrade")]
    source_downgraded_gap_actions = [
        row for row in source_downgraded_actions if str(row.get("domain") or "") == "brain_gap_repair"
    ]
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
            "current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if str(row.get("domain") or "") == "current_probability_context" and row.get("icao")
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
            "next_action": (
                str(actions[0].get("next_action") or actions[0].get("recommended_action"))
                if actions
                else "no quality repair action needed"
            ),
            "next_focus": [row for row in actions[:8]],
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
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_payload = summary(payload)
    lines = [
        "# Weather Brain Quality Repair Action Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no core forecast changes, no trading logic changes, no Telegram sends, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Actions: **{summary_payload.get('actions')}**",
        f"- By priority: `{summary_payload.get('by_priority')}`",
        f"- By domain: `{summary_payload.get('by_domain')}`",
        f"- Forecast scored rows: **{summary_payload.get('forecast_scored_rows')}**",
        f"- Probability scored observations: **{summary_payload.get('probability_scored_observations')}**",
        f"- Probability surface missing: **{len(summary_payload.get('probability_surface_missing_icaos') or [])}** "
        f"`{summary_payload.get('probability_surface_missing_icaos')}`",
        f"- Probability surface current: **{len(summary_payload.get('probability_surface_current_icaos') or [])}** "
        f"`{summary_payload.get('probability_surface_current_icaos')}`",
        f"- Source-downgraded actions: **{summary_payload.get('source_downgraded_actions')}** "
        f"`{summary_payload.get('source_downgraded_action_icaos')}`",
        f"- Source-downgraded gap actions: **{summary_payload.get('source_downgraded_gap_actions')}** "
        f"`{summary_payload.get('source_downgraded_gap_action_icaos')}`",
        "",
        "## Next Focus",
        "",
        "| Priority | Domain | ICAO | Issue | Action |",
        "|---|---|---|---|---|",
    ]
    for row in (payload.get("rows") or [])[:40]:
        lines.append(
            f"| {row.get('priority')} | {row.get('domain')} | {row.get('icao')} | "
            f"{row.get('issue')} | {row.get('recommended_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "priority",
    "domain",
    "icao",
    "issue",
    "recommended_action",
    "evidence",
    "safety",
    "source_drilldown_downgrade",
    "current_live_repair_focus",
    "probability_surface_runtime_context",
    "bucket_probability_method",
    "herbie_surface_status",
    "herbie_surface_local_date",
    "bucket_core_confidence",
    "bucket_core_confidence_score",
    "current_probability_surface_refreshed",
]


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
