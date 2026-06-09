#!/usr/bin/env python3
"""Weather-brain decision board.

This is the head of the system: one weather-first bucket verdict per city.
It deliberately does not read market prices, strategy boards, PnL, or execution
state. The output answers: which bucket should the core look at, which neighbor
buckets matter, how confident the weather brain is, and what would change its
mind.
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
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
CORE_CONFIDENCE_JSON = ANALYSIS_DIR / "core_confidence_board.json"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
BUCKET_LADDER_HEALTH_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
SOURCE_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
RULEBOOK_JSON = ANALYSIS_DIR / "weather_brain_rulebook.json"
CITY_PROFILE_JSON = ANALYSIS_DIR / "weather_brain_city_profile_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_decision_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_decision_board.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def rulebook_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        for icao_raw in listify(row.get("affected_icaos")):
            icao = str(icao_raw).strip().upper()
            if icao:
                out.setdefault(icao, []).append(row)
    return out


def ladder_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped.setdefault(icao, []).append(row)

    def score(row: Mapping[str, Any]) -> tuple[int, str]:
        action = str(row.get("action") or "")
        is_historical_backfill = action == "backfill_market_bucket_coverage_lesson"
        date = str(row.get("local_date") or row.get("latest_surface_date") or "")
        return (0 if is_historical_backfill else 1, date)

    return {icao: max(candidates, key=score) for icao, candidates in grouped.items()}


def ladder_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def select_ladder_row(
    *,
    icao: str,
    local_date: str,
    ladder_map: Mapping[str, Mapping[str, Any]],
    ladder_date_map: Mapping[tuple[str, str], Mapping[str, Any]],
) -> Mapping[str, Any]:
    if local_date and (icao, local_date) in ladder_date_map:
        return ladder_date_map[(icao, local_date)]
    fallback = ladder_map.get(icao, {})
    fallback_date = str(fallback.get("local_date") or "")
    if local_date and fallback_date and fallback_date != local_date:
        return {}
    return fallback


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
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def probability_map(row: Mapping[str, Any]) -> dict[int, float]:
    raw = row.get("probabilities")
    if not isinstance(raw, Mapping):
        return {}
    out: dict[int, float] = {}
    for bucket, prob in raw.items():
        b = safe_float(bucket)
        p = safe_float(prob)
        if b is None or p is None or p <= 0:
            continue
        out[int(round(b))] = p
    total = sum(out.values())
    if total <= 0:
        return {}
    if total > 1.01:
        return {bucket: value / total for bucket, value in sorted(out.items())}
    return dict(sorted(out.items()))


def role_map(row: Mapping[str, Any]) -> dict[int, Mapping[str, Any]]:
    raw = row.get("bucket_roles")
    if not isinstance(raw, Mapping):
        return {}
    out: dict[int, Mapping[str, Any]] = {}
    for key, value in raw.items():
        bucket = bucket_int(key)
        if bucket is not None and isinstance(value, Mapping):
            out[bucket] = value
    return out


def top_buckets(probabilities: Mapping[int, float], roles: Mapping[int, Mapping[str, Any]] | None = None, limit: int = 3) -> list[dict[str, Any]]:
    items = sorted(probabilities.items(), key=lambda item: (-item[1], item[0]))[:limit]
    out = []
    for bucket, prob in items:
        role = roles.get(bucket, {}) if roles else {}
        item = {"bucket": bucket, "probability": round(prob, 6)}
        if role:
            item["roles"] = role.get("roles") or []
            item["support"] = role.get("support") or []
        out.append(item)
    return out


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def apply_rulebook_memory(
    *,
    icao: str,
    primary: int | None,
    runners: Sequence[Mapping[str, Any]],
    rules: Sequence[Mapping[str, Any]],
    source_response_flags: Any = None,
    source_response_issues: Any = None,
    heating_path: Any = None,
    observed_buckets: Sequence[Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    out_runners = [dict(item) for item in runners]
    existing = {bucket_int(item.get("bucket")) for item in out_runners}
    if primary is not None:
        existing.add(primary)

    applied_rules: list[str] = []
    focus_buckets: list[int] = []
    lanes: list[str] = []
    reasoning_rules: list[str] = []
    notes: list[str] = []
    flags = {str(item).strip() for item in listify(source_response_flags)}
    issues = {str(item).strip() for item in listify(source_response_issues)}
    path = str(heating_path or "").strip().lower()

    for rule in rules:
        rule_id = str(rule.get("rule_id") or "")
        rule_type = str(rule.get("rule_type") or "")
        if rule_type == "source_weather_reasoning" and rule_id == "taf_vs_observed_heating_path":
            has_taf_conflict = "taf_conflict" in flags or any("taf_conflict" in issue for issue in issues)
            live_heating_path = path in {"accelerating", "building", "pre_peak", "pre-peak", "warming", "fast_warm"}
            if not has_taf_conflict or not live_heating_path:
                continue
            if rule_id:
                applied_rules.append(rule_id)
                reasoning_rules.append(rule_id)
            notes.append("rulebook_taf_conflict_treated_as_caution_when_observed_heating_is_fast")
            for observed in observed_buckets or []:
                observed_bucket = bucket_int(observed)
                if observed_bucket is None or observed_bucket in existing:
                    continue
                out_runners.append(
                    {
                        "bucket": observed_bucket,
                        "probability": None,
                        "source": "observed_heating_path",
                        "rule_id": rule_id,
                        "support": ["fresh_observed_heating"],
                    }
                )
                existing.add(observed_bucket)
                notes.append(f"rulebook_kept_observed_{observed_bucket}_visible")
            continue
        if rule_type != "city_weather_brain_rule":
            continue
        focus = bucket_int(rule.get("focus_bucket"))
        lane = str(rule.get("source_lesson_lane") or "")
        if rule_id:
            applied_rules.append(rule_id)
        if lane:
            lanes.append(lane)
        if focus is None:
            continue
        if focus not in focus_buckets:
            focus_buckets.append(focus)
        if focus not in existing:
            out_runners.append(
                {
                    "bucket": focus,
                    "probability": None,
                    "source": "weather_brain_rulebook",
                    "rule_id": rule_id,
                    "lesson_lane": lane,
                }
            )
            existing.add(focus)
            notes.append(f"rulebook_kept_{focus}_visible")

    return out_runners[:5], {
        "rulebook_applied": bool(applied_rules),
        "applicable_rule_ids": applied_rules,
        "rulebook_focus_buckets": focus_buckets,
        "rulebook_city_lanes": sorted(set(lanes)),
        "rulebook_reasoning_rules": reasoning_rules,
        "rulebook_adjustment_notes": notes,
    }


def trust_label(
    confidence: Mapping[str, Any],
    weather: Mapping[str, Any],
    ladder: Mapping[str, Any],
    clearance: Mapping[str, Any] | None = None,
    temp: Mapping[str, Any] | None = None,
) -> str:
    core = str(confidence.get("core_confidence") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    brain_gate = str((temp or {}).get("brain_gate_recommendation") or "")
    health = str(ladder.get("health_status") or ladder.get("bucket_ladder_health") or ladder.get("status") or "")
    action = str(ladder.get("action") or "")
    source_status = str(ladder.get("source_status") or "")
    blockers = " ".join(listify(ladder.get("blockers"))).lower()
    source_repair_statuses = {
        "source_runtime_repair",
        "source_clean_sample_collection",
    }
    source_repair_actions = {
        "repair_source_runtime",
        "collect_clean_samples",
    }
    normalized_non_hard_gate = {
        "advisory_watch",
        "source_clear",
    }
    normalized_non_hard_conflicts = {
        "advisory_nowcast_conflict",
        "advisory_taf_mapping_conflict",
        "candidate_for_advisory_downgrade",
        "grade_only_watch",
        "late_context_conflict_watch",
        "no_source_conflict",
    }
    bucket_vision_actions = {
        "repair_quote_coverage",
        "repair_partial_quote_coverage",
        "repair_market_bucket_coverage",
        "backfill_market_bucket_coverage_lesson",
    }
    clearance_verdict = str((clearance or {}).get("clearance_verdict") or "")
    conflict_class = str((temp or {}).get("source_conflict_class") or "")
    source_cleared = clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
    normalized_source_ready = (
        brain_gate in normalized_non_hard_gate
        or conflict_class in normalized_non_hard_conflicts
    )
    if brain_gate == "source_repair_required":
        if str((temp or {}).get("core_verdict") or "") == "blocked_source":
            return "source_repair_required"
        return "low_or_watch_weather_trust"
    if core == "core_blocked_late":
        return "late_context_only"
    if (
        not normalized_source_ready
        and not source_cleared
        and (source_status in source_repair_statuses or action in source_repair_actions or "source_runtime" in blockers)
    ):
        return "source_repair_required"
    if core == "core_bucket_hold_watch":
        return "bucket_hold_watch"
    if action in bucket_vision_actions or "market_gap" in health or "quote_coverage" in blockers:
        return "bucket_vision_incomplete"
    if core == "core_blocked_source":
        return "low_or_watch_weather_trust"
    if core == "core_confidence_high" and weather_trust in {"supports_early_heating_path", "weather_context_watch"}:
        return "high_weather_trust"
    if core == "core_confidence_medium":
        return "medium_weather_trust"
    return "low_or_watch_weather_trust"


def core_confidence_with_temperature_verdict(confidence: Mapping[str, Any], temp: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(confidence)
    temp_verdict = str(temp.get("core_verdict") or "")
    source_grade = str(temp.get("source_grade") or "").upper()
    blockers = [str(item) for item in temp.get("core_blockers") or []]
    hard_source_blockers = [
        blocker
        for blocker in blockers
        if blocker.startswith("source_grade:") or blocker.startswith("source_status:") or blocker.startswith("source_repair:")
    ]
    existing_core = str(out.get("core_confidence") or "")
    if temp_verdict == "blocked_source":
        out["core_confidence"] = "core_blocked_source"
        out.setdefault("core_confidence_score", 0)
    elif temp_verdict == "blocked_late" and existing_core != "core_bucket_hold_watch":
        out["core_confidence"] = "core_blocked_late"
        out.setdefault("core_confidence_score", 5)
    elif (
        temp_verdict in {"watch", "paper"}
        and str(out.get("core_confidence") or "") in {"core_blocked_source", "core_blocked_late"}
        and source_grade in {"A", "B", "C"}
        and not hard_source_blockers
    ):
        out["core_confidence"] = "core_confidence_medium"
        out["core_confidence_score"] = max(safe_float(out.get("core_confidence_score"), 0.0) or 0.0, 45)
    return out


def bucket_risk(primary: int | None, runners: Sequence[Mapping[str, Any]], probability: Mapping[str, Any], heat: Mapping[str, Any], weather: Mapping[str, Any]) -> tuple[str, list[str]]:
    notes: list[str] = []
    best_prob = safe_float(probability.get("best_probability")) or 0.0
    surface_concentration = str(probability.get("surface_concentration") or "")
    surface_width = safe_float(probability.get("surface_width"))
    surface_runner_gap = safe_float(probability.get("runner_gap"))
    heating_path = str(heat.get("heating_path") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    if primary is None:
        return "unknown_bucket_risk", ["missing_primary_bucket"]
    runner_prob = safe_float((runners[0] if runners else {}).get("probability")) or 0.0
    if surface_concentration:
        notes.append(surface_concentration)
    if surface_width is not None and surface_width >= 4:
        notes.append(f"surface_width:{int(surface_width)}")
    if surface_runner_gap is not None and surface_runner_gap <= 0.08:
        notes.append(f"runner_gap:{surface_runner_gap:.3f}")
    if runner_prob >= max(0.18, best_prob * 0.70):
        notes.append("neighbor_bucket_close")
    if heating_path in {"fragile", "stalling"}:
        notes.append(f"heating_path_{heating_path}")
    if weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"}:
        notes.append(weather_trust)
    if best_prob >= 0.45 and not notes:
        return "focused_bucket_risk", notes
    if best_prob >= 0.30 and len(notes) <= 1:
        return "neighbor_bucket_risk", notes
    return "broad_bucket_risk", notes or ["probability_surface_broad"]


def confidence_score(confidence: Mapping[str, Any], probability: Mapping[str, Any], trust: str, risk: str) -> int:
    base = safe_float(confidence.get("core_confidence_score"), 0.0) or 0.0
    best_prob = safe_float(probability.get("best_probability"), 0.0) or 0.0
    score = base * 0.65 + min(100.0, best_prob * 100.0) * 0.35
    if trust == "high_weather_trust":
        score += 8
    elif trust in {"source_repair_required", "bucket_vision_incomplete"}:
        score -= 18
    if risk == "focused_bucket_risk":
        score += 6
    elif risk == "broad_bucket_risk":
        score -= 12
    return max(0, min(100, int(round(score))))


def pre_peak_runner_watch_state(
    *,
    trust: str,
    primary: int | None,
    runners: Sequence[Mapping[str, Any]],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    confidence: Mapping[str, Any],
) -> dict[str, Any]:
    heating_path = str(heat.get("heating_path") or "").strip()
    weather_trust = str(weather.get("weather_trust_verdict") or "").strip()
    core_confidence = str(confidence.get("core_confidence") or "").strip()
    has_runner = bool(runners)
    active_heating = heating_path in {"preheat", "building", "accelerating"}
    no_hard_weather_brake = weather_trust not in {
        "weather_warns_against_bucket_chase",
        "fragile_heating_path_weather_risk",
        "insufficient_weather_variables",
    }
    no_source_block = core_confidence != "core_blocked_source"
    candidate = bool(
        trust == "late_context_only"
        and primary is not None
        and has_runner
        and active_heating
        and no_hard_weather_brake
        and no_source_block
    )
    reasons = [
        reason
        for ok, reason in (
            (trust == "late_context_only", "late_context_can_be_early_watch"),
            (has_runner, "runner_or_neighbor_bucket_visible"),
            (active_heating, f"active_heating_path:{heating_path or 'unknown'}"),
            (no_hard_weather_brake, f"weather_not_hard_brake:{weather_trust or 'unknown'}"),
            (no_source_block, f"core_not_source_blocked:{core_confidence or 'unknown'}"),
        )
        if ok
    ]
    return {
        "timing_watch_state": "pre_peak_runner_watch" if candidate else "none",
        "timing_watch_reasons": reasons if candidate else [],
        "timing_watch_is_signal": False,
        "timing_watch_paper_lane": "watch_only_not_signal" if candidate else "none",
    }


def brain_verdict(trust: str, risk: str, confidence: int, primary: int | None, timing_watch_state: str = "none") -> str:
    if primary is None:
        return "brain_missing_bucket"
    if trust == "source_repair_required":
        return "brain_blocked_source"
    if trust == "bucket_vision_incomplete":
        return "brain_bucket_vision_repair"
    if timing_watch_state == "pre_peak_runner_watch":
        return "brain_pre_peak_runner_watch"
    if trust == "bucket_hold_watch":
        if confidence >= 35 and risk in {"focused_bucket_risk", "neighbor_bucket_risk", "broad_bucket_risk"}:
            return "brain_bucket_hold_market_catchup"
        return "brain_weather_watch"
    if trust == "late_context_only":
        return "brain_late_context"
    if confidence >= 72 and risk == "focused_bucket_risk":
        return "brain_primary_bucket_focus"
    if confidence >= 55 and risk in {"focused_bucket_risk", "neighbor_bucket_risk"}:
        return "brain_primary_with_neighbor_watch"
    if confidence >= 40:
        return "brain_weather_watch"
    return "brain_uncertain"


def why_this_bucket(
    *,
    primary: int | None,
    probability: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    confidence: Mapping[str, Any],
    risk_notes: Sequence[str],
    city_profile: Mapping[str, Any] | None = None,
) -> str:
    if primary is None:
        return "No primary bucket because probability surface is missing."
    parts = [
        f"primary={primary}",
        f"prob={safe_float(probability.get('best_probability'), 0.0) or 0.0:.1%}",
        f"surface={probability.get('surface_concentration') or 'unknown'}",
        f"path={heat.get('heating_path') or 'unknown'}",
        f"weather={weather.get('weather_trust_verdict') or 'unknown'}",
        f"core={confidence.get('core_confidence') or 'unknown'}",
    ]
    roles = role_map(probability).get(primary, {})
    role_names = listify(roles.get("roles")) if roles else []
    support = listify(roles.get("support")) if roles else []
    if role_names:
        parts.append("role=" + ",".join(role_names[:3]))
    if support:
        parts.append("support=" + ",".join(support[:3]))
    if city_profile:
        bias = str(city_profile.get("head_bias") or "")
        bucket_behavior = str(city_profile.get("bucket_behavior") or "")
        if bias:
            parts.append(f"city_bias={bias}")
        if bucket_behavior:
            parts.append(f"city_bucket={bucket_behavior}")
    if risk_notes:
        parts.append("risk=" + ",".join(str(item) for item in risk_notes[:4]))
    return "; ".join(parts)


def mind_changers(trust: str, risk: str, heat: Mapping[str, Any], weather: Mapping[str, Any], probability: Mapping[str, Any]) -> list[str]:
    changes: list[str] = []
    if trust == "source_repair_required":
        changes.append("fresh trusted source clears source repair")
    if trust == "bucket_vision_incomplete":
        changes.append("full bucket ladder/probability surface becomes complete")
    if trust == "bucket_hold_watch":
        changes.append("current bucket loses observed day-max support")
        changes.append("upper runner separates above primary")
    if risk in {"neighbor_bucket_risk", "broad_bucket_risk"}:
        changes.append("neighbor bucket probability separates from primary")
    if str(heat.get("heating_path") or "") in {"fragile", "building", "accelerating"}:
        changes.append("heating path stalls or peak locks")
    if str(weather.get("weather_trust_verdict") or "") in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"}:
        changes.append("weather variables stop suppressing the bucket")
    if safe_float(probability.get("best_probability"), 0.0) is not None and (safe_float(probability.get("best_probability"), 0.0) or 0.0) < 0.35:
        changes.append("probability surface concentrates above 35% on one bucket")
    return changes or ["new temperature trace changes primary bucket"]


def add_rulebook_mind_changers(changes: Sequence[str], rulebook_context: Mapping[str, Any]) -> list[str]:
    out = list(changes)
    if rulebook_context.get("rulebook_city_lanes"):
        out.append("city rulebook memory no longer matches live heating path")
    if "taf_vs_observed_heating_path" in set(listify(rulebook_context.get("rulebook_reasoning_rules"))):
        out.append("observed heating path slows or fresh observations stop corroborating the bucket")
    return out


def add_city_profile_mind_changers(changes: Sequence[str], city_profile: Mapping[str, Any]) -> list[str]:
    out = list(changes)
    bias = str(city_profile.get("head_bias") or "")
    if bias == "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout":
        out.append("city profile needs clear/dry breakout before upper bucket chase")
    elif bias == "watch_wind_shift_before_trusting_late_heating_extension":
        out.append("city profile needs wind shift check before late heating extension")
    elif bias == "do_not_overweight_single_cloud_cap_against_fast_heating":
        out.append("city profile says single cloud cap is weak against fast heating")
    elif bias == "prefer_observed_day_max_until_cloud_or_moisture_breaks":
        out.append("city profile keeps observed day max until cloud/moisture break")
    return out


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    core_confidence_json: Path = CORE_CONFIDENCE_JSON,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    bucket_ladder_health_json: Path = BUCKET_LADDER_HEALTH_JSON,
    source_clearance_json: Path = SOURCE_CLEARANCE_JSON,
    rulebook_json: Path = RULEBOOK_JSON,
    city_profile_json: Path = CITY_PROFILE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_map = by_icao(read_json(temperature_core_json))
    heat_map = by_icao(read_json(heating_path_json))
    weather_map = by_icao(read_json(weather_impact_json))
    confidence_map = by_icao(read_json(core_confidence_json))
    probability_map_by_icao = by_icao(read_json(bucket_probability_json))
    ladder_payload = read_json(bucket_ladder_health_json)
    ladder_map = ladder_by_icao(ladder_payload)
    ladder_date_map = ladder_by_icao_date(ladder_payload)
    clearance_map = by_icao(read_json(source_clearance_json))
    rulebook_map = rulebook_by_icao(read_json(rulebook_json))
    city_profile_map = by_icao(read_json(city_profile_json))
    all_icaos = sorted(set(temp_map) | set(probability_map_by_icao) | set(confidence_map))

    out_rows: list[dict[str, Any]] = []
    for icao in all_icaos:
        temp = temp_map.get(icao, {})
        heat = heat_map.get(icao, {})
        weather = weather_map.get(icao, {})
        confidence = core_confidence_with_temperature_verdict(confidence_map.get(icao, {}), temp)
        probability = probability_map_by_icao.get(icao, {})
        local_date = str(probability.get("local_date") or temp.get("local_date") or heat.get("local_date") or "")
        ladder = select_ladder_row(icao=icao, local_date=local_date, ladder_map=ladder_map, ladder_date_map=ladder_date_map)
        clearance = clearance_map.get(icao, {})
        city_profile = city_profile_map.get(icao, {})
        probs = probability_map(probability)
        primary = int(round(safe_float(probability.get("best_bucket")))) if safe_float(probability.get("best_bucket")) is not None else None
        roles = role_map(probability)
        ranked = top_buckets(probs, roles=roles, limit=4)
        runners = [item for item in ranked if item.get("bucket") != primary][:3]
        primary_role = dict(roles.get(primary, {})) if primary is not None and roles.get(primary) else {}
        runners, rulebook_context = apply_rulebook_memory(
            icao=icao,
            primary=primary,
            runners=runners,
            rules=rulebook_map.get(icao, []),
            source_response_flags=temp.get("source_response_flags"),
            source_response_issues=temp.get("source_response_issues"),
            heating_path=heat.get("heating_path") or probability.get("heating_path"),
            observed_buckets=[temp.get("current_bucket"), temp.get("day_max_bucket")],
        )
        trust = trust_label(confidence, weather, ladder, clearance, temp)
        risk, risk_notes = bucket_risk(primary, runners, probability, heat, weather)
        score = confidence_score(confidence, probability, trust, risk)
        confidence_cap = safe_float(temp.get("brain_gate_confidence_cap"))
        if confidence_cap is not None:
            score = min(score, int(round(confidence_cap)))
        timing_watch = pre_peak_runner_watch_state(
            trust=trust,
            primary=primary,
            runners=runners,
            heat=heat,
            weather=weather,
            confidence=confidence,
        )
        verdict = brain_verdict(trust, risk, score, primary, str(timing_watch.get("timing_watch_state") or "none"))
        out_rows.append(
            {
                "icao": icao,
                "city": temp.get("city") or probability.get("city") or confidence.get("city"),
                "local_date": temp.get("local_date") or probability.get("local_date"),
                "market_unit": temp.get("market_unit") or probability.get("market_unit"),
                "brain_verdict": verdict,
                "primary_bucket": primary,
                "primary_bucket_role": primary_role,
                "runner_up_buckets": runners,
                "confidence": score,
                "heating_path": heat.get("heating_path") or probability.get("heating_path"),
                "source_trust": trust,
                "source_clearance_verdict": clearance.get("clearance_verdict"),
                "bucket_risk": risk,
                "bucket_risk_notes": risk_notes,
                "why_this_bucket": why_this_bucket(
                    primary=primary,
                    probability=probability,
                    heat=heat,
                    weather=weather,
                    confidence=confidence,
                    risk_notes=risk_notes,
                    city_profile=city_profile,
                ),
                "what_would_change_my_mind": add_city_profile_mind_changers(
                    add_rulebook_mind_changers(
                        mind_changers(trust, risk, heat, weather, probability),
                        rulebook_context,
                    ),
                    city_profile,
                ),
                **timing_watch,
                **rulebook_context,
                "city_profile": {
                    "moisture_profile": city_profile.get("moisture_profile"),
                    "water_proximity": city_profile.get("water_proximity"),
                    "thermal_style": city_profile.get("thermal_style"),
                    "cloud_behavior": city_profile.get("cloud_behavior"),
                    "wind_behavior": city_profile.get("wind_behavior"),
                    "bucket_behavior": city_profile.get("bucket_behavior"),
                    "head_bias": city_profile.get("head_bias"),
                }
                if city_profile
                else {},
                "city_profile_confidence": city_profile.get("profile_confidence"),
                "city_profile_reasons": city_profile.get("profile_reasons") or [],
                "probability_method": probability.get("probability_method"),
                "probability_summary": probability.get("probability_summary"),
                "bucket_roles": probability.get("bucket_roles"),
                "best_probability": probability.get("best_probability"),
                "surface_concentration": probability.get("surface_concentration"),
                "surface_width": probability.get("surface_width"),
                "surface_runner_gap": probability.get("runner_gap"),
                "surface_entropy": probability.get("surface_entropy"),
                "core_confidence": confidence.get("core_confidence") or probability.get("core_confidence"),
                "weather_trust_verdict": weather.get("weather_trust_verdict") or probability.get("weather_trust_verdict"),
                "temperature_core_verdict": temp.get("core_verdict"),
                "temperature_core_source_grade": temp.get("source_grade"),
                "temperature_core_source_response_grade": temp.get("source_response_grade"),
                "temperature_core_source_response_issues": temp.get("source_response_issues"),
                "temperature_core_source_response_flags": temp.get("source_response_flags"),
                "temperature_core_source_role": temp.get("source_role"),
                "temperature_core_primary_observed_source": temp.get("primary_observed_source"),
                "temperature_core_settlement_reference_source": temp.get("settlement_reference_source"),
                "temperature_core_source_conflict_class": temp.get("source_conflict_class"),
                "temperature_core_brain_gate_recommendation": temp.get("brain_gate_recommendation"),
                "temperature_core_brain_gate_confidence_cap": temp.get("brain_gate_confidence_cap"),
                "temperature_core_brain_gate_reason": temp.get("brain_gate_reason"),
                "temperature_core_settlement_detached": temp.get("settlement_detached"),
                "temperature_core_blockers": temp.get("core_blockers") or [],
                "read_only": True,
                "market_inputs_used": False,
                "strategy_inputs_used": False,
                "orders_sent": 0,
            }
        )

    order = {
        "brain_primary_bucket_focus": 0,
        "brain_primary_with_neighbor_watch": 1,
        "brain_bucket_hold_market_catchup": 2,
        "brain_weather_watch": 3,
        "brain_pre_peak_runner_watch": 4,
        "brain_uncertain": 5,
        "brain_bucket_vision_repair": 6,
        "brain_blocked_source": 7,
        "brain_late_context": 8,
        "brain_missing_bucket": 9,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("brain_verdict")), 99), -int(row.get("confidence") or 0), str(row.get("icao"))))
    by_verdict = Counter(str(row.get("brain_verdict")) for row in out_rows)
    by_risk = Counter(str(row.get("bucket_risk")) for row in out_rows)
    by_trust = Counter(str(row.get("source_trust")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_decision_board",
        "read_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_brain_verdict": dict(by_verdict),
            "by_bucket_risk": dict(by_risk),
            "by_source_trust": dict(by_trust),
            "primary_focus": [
                {
                    "icao": row.get("icao"),
                    "bucket": row.get("primary_bucket"),
                    "confidence": row.get("confidence"),
                    "risk": row.get("bucket_risk"),
                }
                for row in out_rows
                if row.get("brain_verdict") == "brain_primary_bucket_focus"
            ][:12],
            "repair_needed": [
                {
                    "icao": row.get("icao"),
                    "verdict": row.get("brain_verdict"),
                    "reason": row.get("source_trust"),
                }
                for row in out_rows
                if row.get("brain_verdict") in {"brain_bucket_vision_repair", "brain_blocked_source", "brain_missing_bucket"}
            ][:12],
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "heating_path_json": str(heating_path_json),
            "weather_impact_json": str(weather_impact_json),
            "core_confidence_json": str(core_confidence_json),
            "bucket_probability_json": str(bucket_probability_json),
            "bucket_ladder_health_json": str(bucket_ladder_health_json),
            "source_clearance_json": str(source_clearance_json),
            "rulebook_json": str(rulebook_json),
            "city_profile_json": str(city_profile_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Decision Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-first brain only**. No market prices, strategy boards, PnL, or execution state are used.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By verdict: `{summary.get('by_brain_verdict')}`",
        f"- By risk: `{summary.get('by_bucket_risk')}`",
        "",
        "| Verdict | ICAO | Primary | Runners | Confidence | Path | Trust | Risk | Why |",
        "|---|---:|---:|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        runners = ", ".join(f"{item.get('bucket')}:{safe_float(item.get('probability'), 0.0) or 0.0:.1%}" for item in row.get("runner_up_buckets") or [])
        lines.append(
            "| {verdict} | `{icao}` | {primary} | {runners} | {confidence} | {path} | {trust} | {risk} | {why} |".format(
                verdict=row.get("brain_verdict"),
                icao=row.get("icao"),
                primary=row.get("primary_bucket"),
                runners=runners,
                confidence=row.get("confidence"),
                path=row.get("heating_path"),
                trust=row.get("source_trust"),
                risk=row.get("bucket_risk"),
                why=row.get("why_this_bucket"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "brain_verdict",
    "primary_bucket",
    "primary_bucket_role",
    "runner_up_buckets",
    "confidence",
    "heating_path",
    "source_trust",
    "source_clearance_verdict",
    "bucket_risk",
    "bucket_risk_notes",
    "why_this_bucket",
    "what_would_change_my_mind",
    "timing_watch_state",
    "timing_watch_reasons",
    "timing_watch_is_signal",
    "timing_watch_paper_lane",
    "city_profile",
    "city_profile_confidence",
    "city_profile_reasons",
    "rulebook_applied",
    "applicable_rule_ids",
    "rulebook_focus_buckets",
    "rulebook_city_lanes",
    "rulebook_reasoning_rules",
    "rulebook_adjustment_notes",
    "probability_method",
    "probability_summary",
    "bucket_roles",
    "best_probability",
    "surface_concentration",
    "surface_width",
    "surface_runner_gap",
    "surface_entropy",
    "core_confidence",
    "weather_trust_verdict",
    "temperature_core_verdict",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["primary_bucket_role"] = json.dumps(row.get("primary_bucket_role") or {}, ensure_ascii=False)
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["bucket_roles"] = json.dumps(row.get("bucket_roles") or {}, ensure_ascii=False)
            flat["bucket_risk_notes"] = ";".join(str(item) for item in row.get("bucket_risk_notes") or [])
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            flat["timing_watch_reasons"] = ";".join(str(item) for item in row.get("timing_watch_reasons") or [])
            flat["city_profile"] = json.dumps(row.get("city_profile") or {}, ensure_ascii=False)
            flat["city_profile_reasons"] = ";".join(str(item) for item in row.get("city_profile_reasons") or [])
            flat["applicable_rule_ids"] = ";".join(str(item) for item in row.get("applicable_rule_ids") or [])
            flat["rulebook_focus_buckets"] = ";".join(str(item) for item in row.get("rulebook_focus_buckets") or [])
            flat["rulebook_city_lanes"] = ";".join(str(item) for item in row.get("rulebook_city_lanes") or [])
            flat["rulebook_reasoning_rules"] = ";".join(str(item) for item in row.get("rulebook_reasoning_rules") or [])
            flat["rulebook_adjustment_notes"] = ";".join(str(item) for item in row.get("rulebook_adjustment_notes") or [])
            writer.writerow(flat)


def run_weather_brain_decision_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_decision_board()
    summary = payload["summary"]
    print(
        "weather_brain_decision_board "
        f"rows={summary['rows']} verdicts={summary['by_brain_verdict']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
