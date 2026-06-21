"""Pure helper layer for the quality repair action board.

These helpers are kept behavior-identical to the original in-file action-board
implementations so we can reduce review surface without changing runtime logic.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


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
        if brain_gap_waits_for_truth(row):
            set_action_text(out[-1], brain_gap_wait_for_truth_action(row))
            out[-1]["truth_wait"] = True
        if row.get("local_date") not in (None, ""):
            out[-1]["local_date"] = row.get("local_date")
        out[-1]["closure_criterion"] = brain_gap_closure_criterion(row)
        out[-1]["operator_decision_basis"] = brain_gap_operator_decision_basis(row)


def brain_gap_waits_for_truth(row: Mapping[str, Any]) -> bool:
    gaps = {str(item) for item in (row.get("brain_gaps") or []) if str(item)}
    return "pending_truth" in gaps


def brain_gap_wait_for_truth_action(row: Mapping[str, Any]) -> str:
    repair = str(row.get("primary_repair") or "review_gap_repair")
    return f"wait for closed truth row, then {repair}"


def brain_gap_closure_criterion(row: Mapping[str, Any]) -> str:
    gaps = [str(item) for item in (row.get("brain_gaps") or []) if str(item)]
    checks: list[str] = []
    if "pending_truth" in gaps:
        checks.append("closed truth row is available before calling the brain repair actionable")
    if any("source" in gap or "taf" in gap or "nowcast" in gap for gap in gaps):
        checks.append("source advisory/TAF/nowcast conflict no longer appears in the gap board")
    if any("truth_miss" in gap or "wrong_bucket" in gap for gap in gaps):
        checks.append("next closed truth row no longer repeats the wrong-bucket miss")
    if any("surface" in gap or "runner" in gap for gap in gaps):
        checks.append("runner gap is wide enough and the probability surface is no longer broad/blurred")
    if any("weather_variables" in gap or "heating" in gap for gap in gaps):
        checks.append("weather variables agree with the heating/bucket direction before review")
        weather_metrics = brain_gap_weather_metric_text(row)
        if weather_metrics:
            checks.append(f"current weather metrics: {weather_metrics}")
    surface_metrics = brain_gap_surface_metric_text(row)
    if surface_metrics and any("surface" in gap or "runner" in gap for gap in gaps):
        checks.append(f"current surface metrics: {surface_metrics}")
    if not checks:
        checks.append("brain gap no longer appears in weather_brain_gap_repair_board")
    checks.append("keep as repair evidence only; no TG/live/risk promotion from this closure alone")
    return "; ".join(dict.fromkeys(checks))


def brain_gap_surface_metric_text(row: Mapping[str, Any]) -> str:
    parts: list[str] = []
    runner_gap = safe_float(row.get("runner_gap") or row.get("surface_runner_gap"))
    surface_width = safe_float(row.get("surface_width"))
    surface = str(row.get("surface_concentration") or "").strip()
    if runner_gap is not None:
        parts.append(f"runner_gap={runner_gap:.3f}")
    if surface_width is not None:
        parts.append(f"surface_width={int(surface_width) if surface_width.is_integer() else surface_width:g}")
    if surface:
        parts.append(f"surface={surface}")
    if runner_gap is not None or surface_width is not None:
        parts.append("close when runner_gap >= 0.10 or surface_width <= 3/concentrated")
    return "; ".join(parts)


def brain_gap_weather_metric_text(row: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for field in (
        "weather_trust_verdict",
        "weather_impact",
        "weather_impact_score",
        "cloud_signal",
        "moisture_signal",
        "wind_signal",
        "precip_signal",
        "weather_source",
        "source_quality_grade",
        "observation_trust_score",
    ):
        value = row.get(field)
        if value not in (None, "", [], {}):
            parts.append(f"{field}={value}")
    return "; ".join(parts)


def brain_gap_operator_decision_basis(row: Mapping[str, Any]) -> str:
    gaps = ",".join(str(item) for item in (row.get("brain_gaps") or []) if str(item)) or "brain_gap"
    runner_gap = row.get("runner_gap")
    surface = row.get("surface_concentration")
    weather = row.get("weather_trust_verdict")
    verdict = row.get("brain_verdict")
    repair = row.get("primary_repair")
    wait_note = "; truth_wait=closed truth required before active repair" if brain_gap_waits_for_truth(row) else ""
    metric_parts = []
    surface_metrics = brain_gap_surface_metric_text(row)
    weather_metrics = brain_gap_weather_metric_text(row)
    if surface_metrics:
        metric_parts.append(surface_metrics)
    if weather_metrics:
        metric_parts.append(weather_metrics)
    metric_note = f"; metrics={' | '.join(metric_parts)}" if metric_parts else ""
    return (
        f"brain_gap_repair; brain_verdict={verdict or 'unknown'}; "
        f"gaps={gaps}; runner_gap={runner_gap}; surface={surface}; weather={weather}; "
        f"repair={repair or 'review_gap_repair'}{wait_note}{metric_note}; "
        "read-only quality queue, not a promotion gate"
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
    # Treat gate/policy-suppressed rows with no current signal exposure the same
    # as timing-wait from an operator-priority standpoint: they are real repair
    # work, but not an active current-lane fire.
    return (
        str(row.get("resolution_class") or "") == "timing_wait"
        or bool(row.get("city_timing_blocks_active_exposure"))
        or str(row.get("current_lane_exposure_state") or "") == "strict_blocked_by_timing"
        or (
            str(row.get("current_lane_exposure_state") or "") == "strict_blocked_by_gate_or_policy"
            and str(row.get("source_alert_scope") or "") == "quality_repair_no_current_signal_exposure"
        )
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
            out[-1]["operator_decision_basis"] = (
                f"source_drilldown_timing_wait; city_timing_status={row.get('city_timing_status')}; "
                f"current_lane_exposure_state={row.get('current_lane_exposure_state')}; "
                "keep as watch/timing evidence until a fresh local entry window makes source replay actionable"
            )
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
        sample_rows = row.get("rows")
        if sample_rows in (None, ""):
            sample_rows = row.get("n")
        add_action(
            out,
            priority=priority,
            domain="probability_overconfidence",
            icao=str(row.get("icao") or "ALL").upper(),
            issue=f"{action}:{segment}:{value}",
            action="downgrade/suppress TG if this probability segment is the only support; keep repair shadow-only until validated",
            evidence=(
                f"rows={sample_rows}; expected={row.get('expected_hit_rate')}; observed={row.get('observed_hit_rate')}; "
                f"excess_expected_hits={row.get('excess_expected_hits')}; gap={row.get('calibration_gap')}; "
                f"shadow_probability_cap={row.get('shadow_probability_cap')}"
            ),
            safety="probability safety advisory only; no threshold/trading change",
        )
