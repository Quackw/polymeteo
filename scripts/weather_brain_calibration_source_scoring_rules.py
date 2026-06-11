#!/usr/bin/env python3
"""Policy/rules helpers for calibration and source scoring reports."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def tg_risk_for_city(
    icao: str,
    source_row: Mapping[str, Any],
    preflip_row: Mapping[str, Any],
    tg_row: Mapping[str, Any],
    calibration_row: Mapping[str, Any],
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    status = str(source_row.get("operational_status") or "")
    quality = str(calibration_row.get("quality") or "no_verified_rows")
    if status in {"blocked", "noisy", "experimental"}:
        reasons.append(f"source_status:{status}")
    if quality in {"needs_penalty_or_review", "bootstrap_only", "no_verified_rows"}:
        reasons.append(f"calibration:{quality}")
    if tg_row and str(tg_row.get("row_state") or "") != "telegram_ready":
        reasons.append(f"telegram_blocked:{tg_row.get('row_state')}")
    if preflip_row and str(preflip_row.get("entry_timing_state") or "") not in {"entry_window", ""}:
        reasons.append(f"timing:{preflip_row.get('entry_timing_state')}")
    if not reasons:
        return "low", []
    if any(reason.startswith(("source_status:blocked", "calibration:needs_penalty")) for reason in reasons):
        return "high", reasons
    if len(reasons) >= 2:
        return "medium", reasons
    return "watch", reasons


def main_issue(
    source: Mapping[str, Any],
    calibration: Mapping[str, Any],
    tg: Mapping[str, Any],
    weather: Mapping[str, Any],
    heating: Mapping[str, Any],
) -> str:
    if source.get("operational_status") == "blocked":
        return f"source blocked/noisy: {source.get('source_conflict_class')}"
    if calibration.get("quality") == "needs_penalty_or_review":
        return f"calibration error: mae={calibration.get('mae')} bias={calibration.get('bias')}"
    if tg and tg.get("row_state") not in {None, "", "telegram_ready"}:
        return f"telegram gate: {tg.get('row_state')}"
    weather_verdict = str(weather.get("weather_trust_verdict") or "")
    if weather_verdict in {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}:
        return f"weather variables: {weather_verdict}"
    if heating and str(heating.get("early_signal_verdict") or "") in {"early_watch", "weather_core_watch"}:
        return f"heating path watch: {heating.get('early_signal_verdict')}"
    if calibration.get("quality") in {"bootstrap_only", "no_verified_rows"}:
        return "not enough verified calibration rows"
    return "no major issue in current evidence"


def confidence_policy(source: Mapping[str, Any], calibration: Mapping[str, Any]) -> str:
    status = str(source.get("operational_status") or "")
    quality = str(calibration.get("quality") or "no_verified_rows")
    cap = source.get("brain_gate_confidence_cap")
    if status == "blocked":
        return "cap confidence <=35 and force review/block until source repair closes"
    if quality == "needs_penalty_or_review":
        return "apply city/regime penalty and require multi-source confirmation before strong confidence"
    if status in {"noisy", "experimental"}:
        return f"cap confidence <= {cap or 50}; require confirmation and keep TG review-only"
    if quality in {"bootstrap_only", "no_verified_rows"}:
        return "cap strong confidence until verified city/regime sample grows"
    if quality == "needs_light_penalty":
        return "apply light city/regime penalty; no direct TG promotion from confidence alone"
    return "no extra penalty beyond existing weather-brain gates"


def candidate_safety_rule(
    source: Mapping[str, Any],
    calibration: Mapping[str, Any],
    tg: Mapping[str, Any],
    preflip: Mapping[str, Any],
) -> str:
    status = str(source.get("operational_status") or "")
    quality = str(calibration.get("quality") or "")
    if status == "blocked":
        return "block candidate"
    if status in {"noisy", "experimental"}:
        return "downgrade to review; require source confirmation"
    if quality == "needs_penalty_or_review":
        return "suppress TG unless calibration penalty still leaves strategy_core_ready"
    if tg and str(tg.get("row_state") or "") != "telegram_ready":
        return "keep review/blocked according to Telegram blocker board"
    if preflip and str(preflip.get("entry_timing_state") or "") != "entry_window":
        return "suppress TG outside useful entry window"
    return "candidate may pass only through existing strict TG gate"


def source_map_rows() -> list[dict[str, Any]]:
    return [
        {
            "source": "Weather Underground / WU daily history",
            "parser_or_adapter": "project_wu_history_confirm + city-specific probe/refresh scripts",
            "state_or_artifact": "thermal_core_paper_order_closeout, settlement/source audit rows",
            "forecast_truth_role": "settlement truth / official market resolution support",
            "downstream_outputs": "truth audit, paper simulator, supported closeout diagnostic, settlement verification",
        },
        {
            "source": "METAR airport observations",
            "parser_or_adapter": "forecast.project_airport_live / project_source_qc",
            "state_or_artifact": "runtime state, source_response_integrity_audit, weather_variable_impact_board",
            "forecast_truth_role": "live observational state and weather-variable conditioning",
            "downstream_outputs": "weather brain, source conflict board, Telegram candidate risk",
        },
        {
            "source": "PWS / nearby observations",
            "parser_or_adapter": "project_source_qc nearby/consensus handling",
            "state_or_artifact": "source QC state, source flags",
            "forecast_truth_role": "supporting or conflicting observation layer",
            "downstream_outputs": "source grade, conflict class, confidence cap",
        },
        {
            "source": "Forecast model / ensemble maxes",
            "parser_or_adapter": "forecast ensemble registry, build_data_snapshot, weather brain probability surface",
            "state_or_artifact": "weather_brain_decision_board, bucket_probability_core_board",
            "forecast_truth_role": "forecast target / probability surface",
            "downstream_outputs": "weather brain decision, pre-flip alert board, paper simulator",
        },
        {
            "source": "Nowcast / day_state / thermal movement",
            "parser_or_adapter": "thermal core boards and weather_core_watch_evidence_queue",
            "state_or_artifact": "heating_path_quality_board, source_response_integrity_audit",
            "forecast_truth_role": "intraday path and source conflict detection",
            "downstream_outputs": "early signal timing, P2 repairs, Telegram review blockers",
        },
        {
            "source": "Polymarket topology / settlement rules",
            "parser_or_adapter": "polymarket_settlement_source_audit, market scanners",
            "state_or_artifact": "polymarket_settlement_source_audit, settlement_adapter_board",
            "forecast_truth_role": "official market truth contract",
            "downstream_outputs": "paper simulator, closeout diagnostic, city settlement risk",
        },
    ]


def build_rules(calibration_report: Mapping[str, Any], source_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    blocked = [row.get("icao") for row in source_rows if row.get("operational_status") == "blocked"]
    noisy = [row.get("icao") for row in source_rows if row.get("operational_status") == "noisy"]
    experimental = [row.get("icao") for row in source_rows if row.get("operational_status") == "experimental"]
    city_penalty = [
        row.get("icao")
        for row in calibration_report.get("by_city", [])
        if isinstance(row, Mapping) and row.get("quality") == "needs_penalty_or_review"
    ]
    return {
        "confidence_correction_rules": [
            "Do not change core forecast logic in this phase; use rules as shadow/decision-support annotations only.",
            "If source operational_status=blocked: cap confidence <=35 and block TG candidate.",
            "If source operational_status=noisy/experimental: cap confidence to source gate cap or 50; require multi-source confirmation.",
            "If city/regime calibration quality=needs_penalty_or_review: apply review-only posture until verified sample improves.",
            "If confidence bin shows overconfidence wrong pattern: require runner-up distance and source confirmation before strong candidate.",
            "Freshness is not reliability: fresh source can still be noisy if conflict/bias history is bad.",
        ],
        "candidate_safety_rules": [
            "Suppress Telegram when source status is blocked, settlement mismatch exists, or market already moved.",
            "Downgrade to review when source is noisy/experimental, city calibration is bootstrap-only, or weather variables are fragile.",
            "Require confirmation when nowcast conflicts with forecast, TAF conflicts with observed state, or runner-up is too close.",
            "Block after-fact bucket-hold signals even if core probability is high.",
            "Never promote candidate solely because source score is high; strategy_core_ready and fresh entry window are still required.",
        ],
        "affected_icaos": {
            "source_blocked": sorted(str(item) for item in blocked if item),
            "source_noisy": sorted(str(item) for item in noisy if item),
            "source_experimental": sorted(str(item) for item in experimental if item),
            "city_penalty_candidates": sorted(str(item) for item in city_penalty if item),
        },
    }
