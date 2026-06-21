#!/usr/bin/env python3
"""Short money-lane repair worklist for actionable weather-brain P2 tails.

This intentionally ignores generic pending-truth-only rows and focuses on the
P2 gaps that can block better early entries: trace, surface, runner distance,
and weather-variable conflicts.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
CORE_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
WEATHER_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
QUALITY_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
HISTORICAL_PRIOR_JSON = ANALYSIS_DIR / "weather_brain_historical_station_prior.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.csv"

ACTIONABLE_GAPS = {
    "temperature_trace_missing",
    "surface_too_broad",
    "runner_up_too_close",
    "weather_variables_disagree_with_heating",
}

NEXT_ACTION_BY_GAP = {
    "temperature_trace_missing": "restore_temperature_trace_before_bucket_judgment",
    "surface_too_broad": "separate_or_concentrate_probability_surface",
    "runner_up_too_close": "tighten_primary_vs_runner_weather_separation",
    "weather_variables_disagree_with_heating": "repair_weather_variable_weighting_or_heating_path",
}

CLOSURE_CRITERION_BY_GAP = {
    "temperature_trace_missing": "recent temperature trace exists and bucket judgment is not trace-stale",
    "surface_too_broad": "probability surface is concentrated or broad-surface row stays review-only",
    "runner_up_too_close": "primary vs runner separation is wide enough for bucket-specific confidence",
    "weather_variables_disagree_with_heating": "weather variables no longer contradict heating path, or row remains review-only",
}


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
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


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def select_core_market_row(
    *,
    icao: str,
    preflip: Mapping[str, Any],
    core_market_rows_by_icao: Mapping[str, list[Mapping[str, Any]]],
) -> Mapping[str, Any]:
    market_rows = core_market_rows_by_icao.get(icao, [])
    if not market_rows:
        return {}
    candidate_bucket = bucket_int(preflip.get("candidate_next_bucket"))
    primary_bucket = bucket_int(preflip.get("primary_bucket"))
    for target_bucket in (candidate_bucket, primary_bucket):
        if target_bucket is None:
            continue
        for row in market_rows:
            if bucket_int(row.get("bucket")) == target_bucket:
                return row
    return market_rows[0]


def candidate_selection_quality_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    repair_class = str(row.get("candidate_selection_repair_class") or "").strip()
    repair_action = str(row.get("candidate_selection_repair_action") or "").strip()
    if repair_class and repair_action:
        return dict(row)

    blocker_class = str(row.get("go_no_go_blocker_class") or "").strip()
    timing_failure = str(row.get("timing_allowed_failure_class") or "").strip()
    timing_repair = str(row.get("timing_allowed_core_repair_class") or "").strip()
    next_action = str(
        row.get("timing_allowed_next_repair")
        or row.get("recommended_action")
        or row.get("next_action")
        or ""
    ).strip()
    is_current_bucket_mismatch = (
        blocker_class == "candidate_bucket_mismatch_current"
        or (timing_failure == "candidate_bucket_mismatch" and timing_repair == "repair_bucket_alignment_before_core_confirmation")
    )
    if not is_current_bucket_mismatch or not next_action:
        return None

    out = dict(row)
    out["candidate_selection_repair_class"] = "candidate_bucket_mismatch_current"
    out["candidate_selection_repair_action"] = next_action
    out.setdefault(
        "candidate_selection_closure_criterion",
        "paper strategy bucket aligns with the current preflip candidate bucket before strict review",
    )
    return out


def quality_repair_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        candidate_row = candidate_selection_quality_row(row)
        if candidate_row is None:
            continue
        out[icao] = candidate_row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def actionable_gaps(row: Mapping[str, Any]) -> list[str]:
    return sorted(set(listify(row.get("gaps")) or listify(row.get("brain_gaps"))) & ACTIONABLE_GAPS)


def main_gap(gaps: list[str]) -> str:
    order = [
        "runner_up_too_close",
        "surface_too_broad",
        "weather_variables_disagree_with_heating",
        "temperature_trace_missing",
    ]
    for item in order:
        if item in gaps:
            return item
    return gaps[0] if gaps else ""


def operator_gap_next_action(
    *,
    lead_gap: str,
    current_repair: Any,
    repair_actions: list[str],
) -> str:
    gap_action = NEXT_ACTION_BY_GAP.get(lead_gap, str(current_repair or "inspect_gap_before_policy_change"))
    source_validation = "validate_source_advisory_against_next_truth"
    if (
        source_validation in {str(action).strip() for action in repair_actions}
        and gap_action
        and gap_action != source_validation
    ):
        return f"{source_validation}; then {gap_action}"
    return gap_action


def repair_score(
    *,
    gap_row: Mapping[str, Any],
    preflip: Mapping[str, Any],
    city_timing: Mapping[str, Any],
    core_market: Mapping[str, Any],
    gaps: list[str],
) -> int:
    score = int(safe_float(gap_row.get("score"), 0.0) or 0)
    if preflip.get("review_alert_candidate"):
        score += 30
    elif str(preflip.get("alert_status") or "") in {"pre_flip_watch", "pre_flip_strong"}:
        score += 20
    effective_timing = str(city_timing.get("entry_timing_state") or preflip.get("entry_timing_state") or "")
    if effective_timing == "entry_window" and city_timing.get("tg_timing_allowed") is not False:
        score += 10
    if str(core_market.get("market_verdict") or "").startswith("core_market_edge"):
        score += 8
    if "runner_up_too_close" in gaps and "surface_too_broad" in gaps:
        score += 7
    if "weather_variables_disagree_with_heating" in gaps:
        score += 5
    return score


def p2_timing_wait_reason(city_timing: Mapping[str, Any], effective_timing: Any) -> str:
    timing_status = str(city_timing.get("timing_status") or "").strip()
    recommended = str(city_timing.get("recommended_action") or "").strip()
    timing_label = str(effective_timing or "").strip()
    lowered = " ".join([timing_status, recommended, timing_label]).lower()
    if "preheat" in lowered:
        return recommended or timing_status or "wait_preheat"
    if timing_status.startswith("wait_") or recommended.startswith("wait_"):
        return recommended or timing_status
    if city_timing.get("tg_timing_allowed") is False and timing_label != "entry_window":
        return recommended or timing_status or "wait_for_timing_window"
    return ""


def build_payload(
    *,
    gap_json: Path = GAP_JSON,
    preflip_json: Path = PREFLIP_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    core_market_json: Path = CORE_MARKET_JSON,
    heating_json: Path = HEATING_JSON,
    weather_json: Path = WEATHER_JSON,
    quality_json: Path = QUALITY_JSON,
    historical_prior_json: Path = HISTORICAL_PRIOR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_by_icao = by_icao(read_json(preflip_json))
    city_timing_by_icao = by_icao(read_json(city_timing_json))
    core_market_rows_by_icao = rows_by_icao(read_json(core_market_json))
    heating_by_icao = by_icao(read_json(heating_json))
    weather_by_icao = by_icao(read_json(weather_json))
    quality_repair = quality_repair_by_icao(read_json(quality_json))
    historical_prior_by_icao = by_icao(read_json(historical_prior_json))
    out_rows: list[dict[str, Any]] = []
    for gap in rows(read_json(gap_json)):
        icao = str(gap.get("icao") or "").strip().upper()
        if not icao or str(gap.get("priority") or "") != "P2":
            continue
        gaps = actionable_gaps(gap)
        if not gaps:
            continue
        preflip = preflip_by_icao.get(icao, {})
        city_timing = city_timing_by_icao.get(icao, {})
        core_market = select_core_market_row(
            icao=icao,
            preflip=preflip,
            core_market_rows_by_icao=core_market_rows_by_icao,
        )
        heating = heating_by_icao.get(icao, {})
        weather = weather_by_icao.get(icao, {})
        candidate_selection = quality_repair.get(icao, {})
        historical_prior = historical_prior_by_icao.get(icao, {})
        lead_gap = main_gap(gaps)
        current_repair = gap.get("repair") or gap.get("primary_repair")
        repair_actions = listify(gap.get("repair_actions"))
        candidate_selection_action = str(candidate_selection.get("candidate_selection_repair_action") or "").strip()
        candidate_selection_class = str(candidate_selection.get("candidate_selection_repair_class") or "").strip()
        gap_next_action = operator_gap_next_action(
            lead_gap=lead_gap,
            current_repair=current_repair,
            repair_actions=repair_actions,
        )
        operator_repair_track = "candidate_selection" if candidate_selection_action else "gap_board"
        operator_next_action = candidate_selection_action or gap_next_action
        score = repair_score(
            gap_row=gap,
            preflip=preflip,
            city_timing=city_timing,
            core_market=core_market,
            gaps=gaps,
        )
        effective_timing = city_timing.get("entry_timing_state") or preflip.get("entry_timing_state")
        timing_wait_reason = p2_timing_wait_reason(city_timing, effective_timing)
        next_action = (
            f"{timing_wait_reason}; then {operator_next_action}"
            if timing_wait_reason
            else operator_next_action
        )
        out_rows.append(
            {
                "icao": icao,
                "city": gap.get("city") or preflip.get("city") or heating.get("city"),
                "local_date": gap.get("local_date") or preflip.get("local_date") or heating.get("local_date"),
                "repair_rank_score": score,
                "priority": "P2",
                "lead_gap": lead_gap,
                "gaps": gaps,
                "current_repair": current_repair,
                "repair_actions": repair_actions,
                "brain_verdict": gap.get("brain_verdict"),
                "bucket_risk": gap.get("bucket_risk"),
                "surface_concentration": gap.get("surface_concentration"),
                "surface_width": gap.get("surface_width"),
                "surface_runner_gap": gap.get("surface_runner_gap"),
                "operator_repair_track": operator_repair_track,
                "gap_board_next_action": gap_next_action,
                "operator_timing_state": "wait_for_timing_window" if timing_wait_reason else "repair_ready",
                "operator_timing_wait_reason": timing_wait_reason or None,
                "next_action": next_action,
                "what_it_means_for_head": head_meaning(gaps),
                "closure_criterion": closure_criterion(
                    gaps,
                    gap_row=gap,
                    historical_prior=historical_prior,
                ),
                "candidate_selection_repair_class": candidate_selection_class or None,
                "candidate_selection_repair_action": candidate_selection_action or None,
                "candidate_selection_closure_criterion": candidate_selection_closure_criterion(
                    gap_row=gap,
                    historical_prior=historical_prior,
                    fallback=candidate_selection.get("candidate_selection_closure_criterion"),
                ),
                "candidate_selection_decision_basis": candidate_selection.get("operator_decision_basis"),
                "alert_status": preflip.get("alert_status"),
                "review_alert_candidate": bool(preflip.get("review_alert_candidate")),
                "telegram_alert_candidate": bool(preflip.get("telegram_alert_candidate")),
                "entry_timing_state": effective_timing,
                "preflip_entry_timing_state": preflip.get("entry_timing_state"),
                "city_timing_status": city_timing.get("timing_status"),
                "city_timing_tg_allowed": city_timing.get("tg_timing_allowed"),
                "city_timing_recommended_action": city_timing.get("recommended_action"),
                "strategy_core_gate": preflip.get("strategy_core_gate"),
                "candidate_bucket": preflip.get("candidate_next_bucket"),
                "candidate_core_probability": (preflip.get("market_comparison") or {}).get("candidate_core_probability")
                if isinstance(preflip.get("market_comparison"), Mapping)
                else None,
                "candidate_market_yes_price": (preflip.get("market_comparison") or {}).get("candidate_market_yes_price")
                if isinstance(preflip.get("market_comparison"), Mapping)
                else None,
                "heating_path": heating.get("heating_path") or preflip.get("heating_path"),
                "weather_trust_verdict": weather.get("weather_trust_verdict") or preflip.get("weather_trust_verdict"),
                "weather_impact": weather.get("weather_impact"),
                "weather_impact_score": weather.get("weather_impact_score"),
                "cloud_signal": weather.get("cloud_signal"),
                "cloud_reason": weather.get("cloud_reason"),
                "moisture_signal": weather.get("moisture_signal"),
                "moisture_reason": weather.get("moisture_reason"),
                "wind_signal": weather.get("wind_signal"),
                "wind_reason": weather.get("wind_reason"),
                "precip_signal": weather.get("precip_signal"),
                "precip_reason": weather.get("precip_reason"),
                "weather_source": weather.get("weather_source"),
                "metar_age_min": weather.get("metar_age_min"),
                "source_quality_grade": weather.get("source_quality_grade"),
                "source_quality_reason": weather.get("source_quality_reason"),
                "source_conflict_flags": listify(weather.get("source_conflict_flags")),
                "stale_flags": listify(weather.get("stale_flags")),
                "observation_trust_score": weather.get("observation_trust_score"),
                "station_prior_verdict": historical_prior.get("prior_verdict"),
                "station_source_scope": historical_prior.get("source_scope"),
                "station_sample_n": historical_prior.get("sample_n"),
                "station_primary_bucket_rate": historical_prior.get("primary_bucket_rate"),
                "station_neighbor_bucket_rate": historical_prior.get("neighbor_bucket_rate"),
                "core_market_bucket": core_market.get("bucket"),
                "core_market_target": core_market.get("target"),
                "core_market_verdict": core_market.get("market_verdict"),
                "core_market_core_probability": core_market.get("core_probability"),
                "core_market_yes_price": core_market.get("market_yes_price"),
                "read_only": True,
                "model_quality_only": True,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    out_rows.sort(
        key=lambda row: (
            1 if row.get("operator_timing_wait_reason") else 0,
            -int(row.get("repair_rank_score") or 0),
            str(row.get("icao")),
        )
    )
    by_gap = Counter(gap for row in out_rows for gap in row.get("gaps") or [])
    by_action = Counter(str(row.get("next_action")) for row in out_rows)
    by_operator_repair_track = Counter(str(row.get("operator_repair_track") or "") for row in out_rows)
    by_operator_timing_state = Counter(str(row.get("operator_timing_state") or "unknown") for row in out_rows)
    candidate_selection_rows = [
        row for row in out_rows if str(row.get("candidate_selection_repair_class") or "").strip()
    ]
    repair_ready_rows = [row for row in out_rows if row.get("operator_timing_state") == "repair_ready"]
    timing_wait_rows = [row for row in out_rows if row.get("operator_timing_state") == "wait_for_timing_window"]
    by_candidate_selection_class = Counter(
        str(row.get("candidate_selection_repair_class") or "") for row in candidate_selection_rows
    )
    by_candidate_selection_action = Counter(
        str(row.get("candidate_selection_repair_action") or "") for row in candidate_selection_rows
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_p2_money_repair_worklist",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "top_icaos": [str(row.get("icao")) for row in out_rows[:8]],
            "repair_ready_rows": len(repair_ready_rows),
            "repair_ready_icaos": [str(row.get("icao")) for row in repair_ready_rows[:8]],
            "timing_wait_rows": len(timing_wait_rows),
            "timing_wait_icaos": [str(row.get("icao")) for row in timing_wait_rows[:8]],
            "by_gap": dict(by_gap),
            "by_next_action": dict(by_action),
            "by_operator_repair_track": dict(by_operator_repair_track),
            "by_operator_timing_state": dict(by_operator_timing_state),
            "candidate_selection_repair_rows": len(candidate_selection_rows),
            "candidate_selection_repair_icaos": [str(row.get("icao")) for row in candidate_selection_rows],
            "candidate_selection_repair_classes": dict(by_candidate_selection_class),
            "candidate_selection_repair_actions": dict(by_candidate_selection_action),
            "top_next_action": out_rows[0].get("next_action") if out_rows else "no actionable P2 money repairs",
            "top_repair": out_rows[0] if out_rows else None,
        },
        "rows": out_rows,
        "source_paths": {
            "gap_json": str(gap_json),
            "preflip_json": str(preflip_json),
            "city_timing_json": str(city_timing_json),
            "core_market_json": str(core_market_json),
            "heating_json": str(heating_json),
            "weather_json": str(weather_json),
            "quality_json": str(quality_json),
            "historical_prior_json": str(historical_prior_json),
        },
    }


def head_meaning(gaps: list[str]) -> str:
    if "runner_up_too_close" in gaps and "surface_too_broad" in gaps:
        return "head sees several nearby buckets, so early signal can be directionally right but bucket-specific weak"
    if "weather_variables_disagree_with_heating" in gaps:
        return "weather variables disagree with the heating path, so the head should not trust acceleration blindly"
    if "temperature_trace_missing" in gaps:
        return "head lacks recent temperature trace, so bucket judgment can be stale or after-fact"
    if "surface_too_broad" in gaps:
        return "probability surface is too spread out, so the head needs concentration before stronger action"
    if "runner_up_too_close" in gaps:
        return "primary bucket is not separated enough from runner-up; tighten runner distance before promotion"
    return "actionable P2 quality gap"


def closure_criterion(
    gaps: list[str],
    *,
    gap_row: Mapping[str, Any] | None = None,
    historical_prior: Mapping[str, Any] | None = None,
) -> str:
    criteria = [CLOSURE_CRITERION_BY_GAP[gap] for gap in gaps if gap in CLOSURE_CRITERION_BY_GAP]
    text = "; ".join(criteria) if criteria else "gap no longer appears in weather_brain_gap_repair_board"
    gap_row = gap_row or {}
    historical_prior = historical_prior or {}
    metric_parts: list[str] = []
    surface_gap = safe_float(gap_row.get("surface_runner_gap"))
    surface_width = safe_float(gap_row.get("surface_width"))
    concentration = str(gap_row.get("surface_concentration") or "").strip()
    if surface_gap is not None:
        metric_parts.append(f"current runner_gap={surface_gap:.3f}")
    if surface_width is not None:
        metric_parts.append(f"surface_width={int(surface_width) if surface_width.is_integer() else surface_width:g}")
    if concentration:
        metric_parts.append(f"surface={concentration}")
    primary_rate = safe_float(historical_prior.get("primary_bucket_rate"))
    neighbor_rate = safe_float(historical_prior.get("neighbor_bucket_rate"))
    if primary_rate is not None:
        metric_parts.append(f"station_primary_bucket_rate={primary_rate:.3f}")
    if neighbor_rate is not None:
        metric_parts.append(f"station_neighbor_bucket_rate={neighbor_rate:.3f}")
    if metric_parts and ("runner_up_too_close" in gaps or "surface_too_broad" in gaps):
        text += f"; {'; '.join(metric_parts)}; {surface_closure_rule(gaps)}"
    return text


def surface_closure_rule(gaps: list[str]) -> str:
    has_runner_gap = "runner_up_too_close" in gaps
    has_surface_gap = "surface_too_broad" in gaps
    if has_runner_gap and has_surface_gap:
        return (
            "close runner gap when runner_gap >= 0.10 and close surface gap when "
            "surface_width <= 3/concentrated; otherwise keep review-only"
        )
    if has_runner_gap:
        return "close runner gap when runner_gap >= 0.10, otherwise keep review-only"
    if has_surface_gap:
        return "close surface gap when surface_width <= 3/concentrated; runner_gap is context only"
    return "keep review-only until listed gap criteria are met"


def candidate_selection_closure_criterion(
    *,
    gap_row: Mapping[str, Any],
    historical_prior: Mapping[str, Any],
    fallback: Any,
) -> str | None:
    text = str(fallback or "").strip()
    if not text:
        return None
    surface_gap = safe_float(gap_row.get("surface_runner_gap"))
    surface_width = safe_float(gap_row.get("surface_width"))
    concentration = str(gap_row.get("surface_concentration") or "").strip()
    metric_parts: list[str] = []
    if surface_gap is not None:
        metric_parts.append(f"current runner_gap={surface_gap:.3f}")
    if surface_width is not None:
        metric_parts.append(f"surface_width={int(surface_width) if surface_width.is_integer() else surface_width:g}")
    if concentration:
        metric_parts.append(f"surface={concentration}")
    neighbor_rate = safe_float(historical_prior.get("neighbor_bucket_rate"))
    if neighbor_rate is not None:
        metric_parts.append(f"station_neighbor_bucket_rate={neighbor_rate:.3f}")
    if metric_parts:
        text += f"; {'; '.join(metric_parts)}; {surface_closure_rule(actionable_gaps(gap_row))}"
    return text


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain P2 Money Repair Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. Short repair queue for model quality; no trading actions.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Top ICAO: `{summary.get('top_icaos')}`",
        f"- Repair-ready ICAO: **{summary.get('repair_ready_rows')}** `{summary.get('repair_ready_icaos')}`",
        f"- Timing-wait ICAO: **{summary.get('timing_wait_rows')}** `{summary.get('timing_wait_icaos')}`",
        f"- By gap: `{summary.get('by_gap')}`",
        f"- By timing state: `{summary.get('by_operator_timing_state')}`",
        f"- Candidate selection repairs: **{summary.get('candidate_selection_repair_rows')}** `{summary.get('candidate_selection_repair_icaos')}`",
        f"- Top next action: `{summary.get('top_next_action')}`",
        "",
        "| Rank | ICAO | Gaps | Candidate repair | Alert | Timing | Gate | Core p | Yes | Weather | Meaning | Next action | Closure |",
        "|---:|---:|---|---|---|---|---|---:|---:|---|---|---|---|",
    ]
    for idx, row in enumerate(payload.get("rows") or [], start=1):
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | `{icao}` | `{gaps}` | `{candidate_repair}` | {alert} | {timing} | {gate} | {core} | {yes} | {weather} | {meaning} | {next_action} | {closure} |".format(
                rank=idx,
                icao=row.get("icao"),
                gaps=",".join(row.get("gaps") or []),
                candidate_repair=row.get("candidate_selection_repair_class") or "",
                alert=row.get("alert_status"),
                timing=row.get("entry_timing_state"),
                gate=row.get("strategy_core_gate"),
                core=row.get("candidate_core_probability"),
                yes=row.get("candidate_market_yes_price"),
                weather="{} / {} / {}".format(
                    row.get("weather_trust_verdict"),
                    row.get("weather_impact"),
                    row.get("weather_impact_score"),
                ),
                meaning=row.get("what_it_means_for_head"),
                next_action=row.get("next_action"),
                closure=row.get("closure_criterion"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "repair_rank_score",
    "icao",
    "city",
    "local_date",
    "priority",
    "lead_gap",
    "current_repair",
    "repair_actions",
    "brain_verdict",
    "bucket_risk",
    "surface_concentration",
    "surface_width",
    "surface_runner_gap",
    "operator_repair_track",
    "operator_timing_state",
    "operator_timing_wait_reason",
    "gap_board_next_action",
    "next_action",
    "what_it_means_for_head",
    "closure_criterion",
    "candidate_selection_repair_class",
    "candidate_selection_repair_action",
    "candidate_selection_closure_criterion",
    "candidate_selection_decision_basis",
    "alert_status",
    "review_alert_candidate",
    "entry_timing_state",
    "preflip_entry_timing_state",
    "city_timing_status",
    "city_timing_tg_allowed",
    "city_timing_recommended_action",
    "strategy_core_gate",
    "candidate_bucket",
    "candidate_core_probability",
    "candidate_market_yes_price",
    "heating_path",
    "weather_trust_verdict",
    "weather_impact",
    "weather_impact_score",
    "cloud_signal",
    "cloud_reason",
    "moisture_signal",
    "moisture_reason",
    "wind_signal",
    "wind_reason",
    "precip_signal",
    "precip_reason",
    "weather_source",
    "metar_age_min",
    "source_quality_grade",
    "source_quality_reason",
    "source_conflict_flags",
    "stale_flags",
    "observation_trust_score",
    "core_market_bucket",
    "core_market_target",
    "core_market_verdict",
    "core_market_core_probability",
    "core_market_yes_price",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_p2_money_repair_worklist(
    *,
    gap_json: Path = GAP_JSON,
    preflip_json: Path = PREFLIP_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    core_market_json: Path = CORE_MARKET_JSON,
    heating_json: Path = HEATING_JSON,
    weather_json: Path = WEATHER_JSON,
    quality_json: Path = QUALITY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        gap_json=gap_json,
        preflip_json=preflip_json,
        city_timing_json=city_timing_json,
        core_market_json=core_market_json,
        heating_json=heating_json,
        weather_json=weather_json,
        quality_json=quality_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_p2_money_repair_worklist()
    print(f"weather_brain_p2_money_repair_worklist {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
