#!/usr/bin/env python3
"""Weather-first bucket probability core board.

This layer turns core weather state into neighboring market-bucket
probabilities. It joins Herbie probability surfaces, temperature/heating path,
weather variables, and core confidence. It does not use market price to approve
money; it only describes the weather-first bucket surface.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import c_to_f, market_bucket_for_c, safe_float  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
CORE_CONFIDENCE_JSON = ANALYSIS_DIR / "core_confidence_board.json"
HERBIE_PROB_JSON = ANALYSIS_DIR / "polymeteo_2_0_herbie_bucket_probabilities_latest.json"

OUTPUT_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
OUTPUT_MD = ANALYSIS_DIR / "bucket_probability_core_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "bucket_probability_core_board.csv"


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


def herbie_surfaces(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    surfaces = payload.get("surfaces")
    return [surface for surface in surfaces if isinstance(surface, Mapping)] if isinstance(surfaces, list) else []


def latest_surface(first: Mapping[str, Any] | None, second: Mapping[str, Any]) -> Mapping[str, Any]:
    if first is None:
        return second
    first_key = str(first.get("generated_at_utc") or first.get("cycle_utc") or "")
    second_key = str(second.get("generated_at_utc") or second.get("cycle_utc") or "")
    return second if second_key >= first_key else first


def herbie_surface_indexes(
    payload: Mapping[str, Any],
) -> tuple[dict[tuple[str, str], Mapping[str, Any]], dict[str, Mapping[str, Any]], set[str], dict[str, str]]:
    by_icao_date: dict[tuple[str, str], Mapping[str, Any]] = {}
    undated_by_icao: dict[str, Mapping[str, Any]] = {}
    available_icaos: set[str] = set()
    latest_local_date_by_icao: dict[str, str] = {}
    for surface in herbie_surfaces(payload):
        icao = str(surface.get("icao") or surface.get("station") or "").strip().upper()
        if not icao:
            continue
        available_icaos.add(icao)
        local_date = str(surface.get("local_date") or "").strip()
        if local_date:
            latest_local_date_by_icao[icao] = max(latest_local_date_by_icao.get(icao, ""), local_date)
            key = (icao, local_date)
            by_icao_date[key] = latest_surface(by_icao_date.get(key), surface)
            continue
        undated_by_icao[icao] = latest_surface(undated_by_icao.get(icao), surface)
    return by_icao_date, undated_by_icao, available_icaos, latest_local_date_by_icao


def herbie_surface_for_row(
    icao: str,
    local_date: str,
    by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    undated_by_icao: Mapping[str, Mapping[str, Any]],
    available_icaos: set[str],
    *,
    active_subset: bool = False,
) -> tuple[Mapping[str, Any], str]:
    dated = by_icao_date.get((icao, local_date))
    if isinstance(dated, Mapping):
        return dated, "matched_current_local_date"
    undated = undated_by_icao.get(icao)
    if isinstance(undated, Mapping):
        return undated, "matched_undated_surface"
    if icao in available_icaos:
        return {}, "stale_local_date_available"
    if active_subset:
        return {}, "not_requested_in_active_subset"
    return {}, "missing_surface"


def herbie_surface_issue(status: str, method: str) -> str:
    if status == "matched_current_local_date":
        return "current_surface_ready"
    if status == "matched_undated_surface":
        return "undated_surface_used"
    if status == "stale_local_date_available":
        return "current_local_date_surface_missing_stale_available"
    if status == "not_requested_in_active_subset":
        return "surface_not_requested_in_active_subset"
    if status == "missing_surface":
        return "surface_missing_for_icao"
    if method == "fallback_forecast_bucket_normal":
        return "fallback_probability_surface"
    return "surface_status_unknown"


def herbie_surface_repair_lane(issue: str) -> str:
    if issue == "current_local_date_surface_missing_stale_available":
        return "refresh_current_local_date_herbie_surface"
    if issue == "surface_missing_for_icao":
        return "build_or_restore_herbie_surface_for_icao"
    if issue == "surface_not_requested_in_active_subset":
        return "active_subset_not_a_repair"
    if issue == "undated_surface_used":
        return "stamp_surface_with_local_date_before_promotion"
    if issue == "fallback_probability_surface":
        return "replace_fallback_probability_surface"
    return "surface_ready_or_watch"


def local_date_gap_days(target_local_date: str, latest_available_local_date: str) -> int | None:
    if not target_local_date or not latest_available_local_date:
        return None
    try:
        target = datetime.fromisoformat(target_local_date).date()
        latest = datetime.fromisoformat(latest_available_local_date).date()
    except ValueError:
        return None
    return (target - latest).days


def normalize_probabilities(probabilities: Mapping[Any, Any]) -> dict[int, float]:
    out: dict[int, float] = {}
    for key, value in probabilities.items():
        bucket = safe_float(key)
        prob = safe_float(value)
        if bucket is None or prob is None or prob <= 0:
            continue
        out[int(round(bucket))] = out.get(int(round(bucket)), 0.0) + float(prob)
    total = sum(out.values())
    if total <= 0:
        return {}
    return {bucket: prob / total for bucket, prob in sorted(out.items())}


def c_probabilities_to_market(probabilities_c: Mapping[Any, Any], unit: str) -> dict[int, float]:
    normalized = normalize_probabilities(probabilities_c)
    if unit != "F":
        return normalized
    out: dict[int, float] = defaultdict(float)
    for bucket_c, prob in normalized.items():
        bucket_f = market_bucket_for_c(float(bucket_c), "F")
        if bucket_f is not None:
            out[bucket_f] += prob
    total = sum(out.values())
    return {bucket: prob / total for bucket, prob in sorted(out.items())} if total > 0 else {}


def fallback_probabilities(temp: Mapping[str, Any]) -> dict[int, float]:
    forecast_bucket = safe_float(temp.get("forecast_bucket") or temp.get("day_max_bucket") or temp.get("current_bucket"))
    current_bucket = safe_float(temp.get("current_bucket") or temp.get("day_max_bucket"))
    if forecast_bucket is None and current_bucket is None:
        return {}
    center = int(round(forecast_bucket if forecast_bucket is not None else current_bucket))
    spread = 1.15
    values = {}
    for bucket in range(center - 2, center + 3):
        values[bucket] = math.exp(-0.5 * ((bucket - center) / spread) ** 2)
    return normalize_probabilities(values)


def adjust_for_core(probabilities: dict[int, float], temp: Mapping[str, Any], heat: Mapping[str, Any], weather: Mapping[str, Any], confidence: Mapping[str, Any]) -> tuple[dict[int, float], list[str]]:
    if not probabilities:
        return {}, ["missing_probability_surface"]
    adjusted = dict(probabilities)
    notes: list[str] = []
    current_bucket = safe_float(temp.get("day_max_bucket") or temp.get("current_bucket"))
    next_bucket = safe_float(temp.get("next_bucket"))
    heating_path = str(heat.get("heating_path") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    core_conf = str(confidence.get("core_confidence") or "")
    weather_score = safe_float(weather.get("weather_impact_score")) or 0.0

    if next_bucket is not None and heating_path in {"accelerating", "building"}:
        factor = 1.18 if heating_path == "accelerating" else 1.08
        adjusted[int(round(next_bucket))] = adjusted.get(int(round(next_bucket)), 0.0) * factor
        notes.append(f"heating_path_boost:{heating_path}")
    if current_bucket is not None and heating_path in {"peak_locked", "stalling"}:
        current = int(round(current_bucket))
        next_value = int(round(next_bucket)) if next_bucket is not None else current + 1
        peak_mass = max(adjusted.values()) if adjusted else 0.0
        previous_value = current - 1
        if heating_path == "peak_locked":
            adjusted[previous_value] = max(adjusted.get(previous_value, 0.0), peak_mass * 0.35)
        current_floor = 1.65 if heating_path == "peak_locked" else 1.25
        next_floor = 0.55 if heating_path == "peak_locked" else 0.68
        adjusted[current] = max(adjusted.get(current, 0.0), peak_mass * current_floor)
        adjusted[next_value] = min(
            max(adjusted.get(next_value, 0.0), peak_mass * next_floor),
            peak_mass * next_floor,
        )
        if heating_path == "peak_locked":
            for bucket in list(adjusted):
                if bucket < current - 2:
                    adjusted[bucket] = 0.0
                    continue
                if bucket < current - 1:
                    adjusted[bucket] = min(
                        adjusted.get(bucket, 0.0) * (0.20 ** (current - bucket - 1)),
                        peak_mass * 0.12,
                    )
                    continue
                if bucket <= current + 1:
                    continue
                adjusted[bucket] = adjusted[bucket] * (0.35 ** (bucket - current - 1))
        notes.append(f"peak_lock_current_bucket:{current}")
        if heating_path == "peak_locked":
            notes.append(f"peak_lock_runner_caution:{next_value}")
    if weather_trust == "supports_early_heating_path" and next_bucket is not None:
        adjusted[int(round(next_bucket))] = adjusted.get(int(round(next_bucket)), 0.0) * 1.15
        notes.append("weather_support_next_bucket")
    if weather_trust == "weather_warns_against_bucket_chase" and next_bucket is not None:
        adjusted[int(round(next_bucket))] = adjusted.get(int(round(next_bucket)), 0.0) * 0.72
        notes.append("weather_warns_reduce_next_bucket")
    if weather_trust == "weather_warns_against_bucket_chase" and current_bucket is not None and weather_score <= -0.75:
        current = int(round(current_bucket))
        next_value = int(round(next_bucket)) if next_bucket is not None else current + 1
        upper_anchor = max(current, next_value)
        peak_mass = max(adjusted.values()) if adjusted else 0.0
        distance_to_next = safe_float(temp.get("distance_to_next_bucket"))
        humid_cloud_cap = (
            weather_score <= -1.5
            and str(weather.get("cloud_signal") or "") == "cloud_suppression"
            and str(weather.get("moisture_signal") or "") == "humid_heating_suppression"
        )
        strong_weather_cap = humid_cloud_cap and (distance_to_next is None or distance_to_next >= 1.0)
        current_floor = 1.55 if humid_cloud_cap else 1.05
        next_floor = 0.58 if strong_weather_cap else 0.78
        adjusted[current] = max(adjusted.get(current, 0.0), peak_mass * current_floor)
        if strong_weather_cap:
            adjusted[next_value] = min(
                max(adjusted.get(next_value, 0.0), peak_mass * next_floor),
                peak_mass * next_floor,
            )
        else:
            adjusted[next_value] = max(adjusted.get(next_value, 0.0), peak_mass * next_floor)
        for bucket in list(adjusted):
            if bucket <= upper_anchor:
                continue
            distance = bucket - upper_anchor
            adjusted[bucket] = adjusted[bucket] * (0.45 ** distance)
        notes.append(f"weather_suppresses_upper_buckets_above:{upper_anchor}")
        notes.append(f"weather_pull_to_current_bucket:{current}")
        if humid_cloud_cap:
            notes.append(f"humid_cloud_cap_anchors_primary:{current}")
        if strong_weather_cap:
            notes.append(f"humid_cloud_cap_separates_primary:{current}")
    if core_conf in {"core_blocked_late", "core_blocked_source"}:
        notes.append(f"confidence_block:{core_conf}")
    if weather_score < 0:
        notes.append(f"negative_weather_score:{weather_score:.3f}")

    total = sum(value for value in adjusted.values() if value > 0)
    if total <= 0:
        return {}, notes + ["empty_after_adjustment"]
    return {bucket: prob / total for bucket, prob in sorted(adjusted.items()) if prob > 0}, notes


def neighbor_window(probabilities: Mapping[int, float], temp: Mapping[str, Any]) -> dict[int, float]:
    if not probabilities:
        return {}
    anchors = [
        safe_float(temp.get("current_bucket")),
        safe_float(temp.get("day_max_bucket")),
        safe_float(temp.get("forecast_bucket")),
        safe_float(temp.get("next_bucket")),
    ]
    present = [int(round(value)) for value in anchors if value is not None]
    if not present:
        best = max(probabilities, key=lambda bucket: probabilities[bucket])
        present = [best]
    lo = min(present) - 2
    hi = max(present) + 2
    selected = {bucket: prob for bucket, prob in probabilities.items() if lo <= bucket <= hi}
    return selected or dict(probabilities)


def compact(probabilities: Mapping[int, float], limit: int = 7) -> str:
    items = sorted(probabilities.items(), key=lambda item: (-item[1], item[0]))[:limit]
    items.sort(key=lambda item: item[0])
    return " / ".join(f"{bucket}:{prob*100:.1f}%" for bucket, prob in items)


def bucket_roles(probabilities: Mapping[int, float], temp: Mapping[str, Any], heat: Mapping[str, Any], weather: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    if not probabilities:
        return {}
    current = safe_float(temp.get("current_bucket"))
    day_max = safe_float(temp.get("day_max_bucket"))
    forecast = safe_float(temp.get("forecast_bucket"))
    next_bucket = safe_float(temp.get("next_bucket"))
    heating_path = str(heat.get("heating_path") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    anchors = {
        "current_trace": int(round(current)) if current is not None else None,
        "observed_day_max": int(round(day_max)) if day_max is not None else None,
        "forecast_target": int(round(forecast)) if forecast is not None else None,
        "next_threshold": int(round(next_bucket)) if next_bucket is not None else None,
    }
    best_bucket = max(probabilities, key=lambda bucket: probabilities[bucket])
    out: dict[str, dict[str, Any]] = {}
    for bucket, probability in sorted(probabilities.items()):
        roles = [name for name, anchor in anchors.items() if anchor == bucket]
        if not roles and abs(bucket - best_bucket) <= 1:
            roles.append("neighbor_noise")
        if not roles:
            roles.append("tail_noise")
        support: list[str] = []
        if "observed_day_max" in roles or "current_trace" in roles:
            support.append("temperature_trace")
        if "forecast_target" in roles:
            support.append("model_tmax")
        if "next_threshold" in roles:
            support.append("heating_path_threshold")
        if "neighbor_noise" in roles or "tail_noise" in roles:
            support.append("surface_shape")
        if heating_path in {"peak_locked", "stalling"} and "next_threshold" in roles:
            support.append("late_upper_neighbor_caution")
        if weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"} and bucket > (anchors.get("observed_day_max") or anchors.get("current_trace") or bucket):
            support.append("weather_suppression_caution")
        out[str(bucket)] = {
            "bucket": bucket,
            "probability": round(probability, 6),
            "roles": roles,
            "support": support,
        }
    return out


def surface_diagnostics(probabilities: Mapping[int, float]) -> dict[str, Any]:
    if not probabilities:
        return {
            "surface_concentration": "surface_missing",
            "surface_width": 0,
            "runner_gap": None,
            "surface_entropy": None,
        }
    ranked = sorted(probabilities.items(), key=lambda item: (-item[1], item[0]))
    best_prob = ranked[0][1]
    runner_prob = ranked[1][1] if len(ranked) > 1 else 0.0
    active = [(bucket, prob) for bucket, prob in probabilities.items() if prob >= 0.05]
    entropy = -sum(prob * math.log(prob, 2) for prob in probabilities.values() if prob > 0)
    max_entropy = math.log(max(1, len(probabilities)), 2)
    normalized_entropy = entropy / max_entropy if max_entropy > 0 else 0.0
    runner_gap_value = best_prob - runner_prob
    if best_prob >= 0.45 and runner_gap_value >= 0.12:
        concentration = "surface_concentrated"
    elif runner_gap_value <= 0.08:
        concentration = "surface_neighbor_blur"
    elif len(active) >= 4 and best_prob < 0.35:
        concentration = "surface_broad"
    else:
        concentration = "surface_watchable"
    return {
        "surface_concentration": concentration,
        "surface_width": len(active),
        "runner_gap": round(runner_gap_value, 6),
        "surface_entropy": round(normalized_entropy, 6),
    }


def bucket_posture(temp: Mapping[str, Any], confidence: Mapping[str, Any], probabilities: Mapping[int, float]) -> tuple[str, list[str]]:
    notes: list[str] = []
    core_conf = str(confidence.get("core_confidence") or "")
    next_bucket = safe_float(temp.get("next_bucket"))
    if not probabilities:
        return "probability_missing", ["missing_probability_surface"]
    best_bucket = max(probabilities, key=lambda bucket: probabilities[bucket])
    best_prob = probabilities[best_bucket]
    next_prob = probabilities.get(int(round(next_bucket)), 0.0) if next_bucket is not None else 0.0
    day_max_bucket = safe_float(temp.get("day_max_bucket") or temp.get("current_bucket"))
    runner_prob = sorted(probabilities.values(), reverse=True)[1] if len(probabilities) > 1 else 0.0
    if core_conf == "core_bucket_hold_watch":
        if day_max_bucket is not None and best_bucket == int(round(day_max_bucket)) and best_prob >= 0.45 and (best_prob - runner_prob) >= 0.15:
            notes.append(f"bucket_hold_primary:{best_bucket}")
            notes.append(f"runner_gap:{best_prob - runner_prob:.3f}")
            return "bucket_hold_watch", notes
        return "weather_context_only", [f"blocked:{core_conf}", "hold_surface_not_separated"]
    if core_conf in {"core_blocked_source", "core_blocked_late"}:
        return "weather_context_only", [f"blocked:{core_conf}"]
    if best_prob >= 0.45 and core_conf == "core_confidence_high":
        return "strong_bucket_focus", notes
    if next_prob >= 0.25 and core_conf in {"core_confidence_high", "core_confidence_medium"}:
        return "next_bucket_watch", notes
    if best_prob >= 0.30 and core_conf in {"core_confidence_medium", "core_confidence_low"}:
        return "best_bucket_watch", notes
    return "broad_or_uncertain", notes


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    core_confidence_json: Path = CORE_CONFIDENCE_JSON,
    herbie_prob_json: Path = HERBIE_PROB_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_map = by_icao(read_json(temperature_core_json))
    heat_map = by_icao(read_json(heating_path_json))
    weather_map = by_icao(read_json(weather_impact_json))
    confidence_map = by_icao(read_json(core_confidence_json))
    herbie_payload = read_json(herbie_prob_json)
    (
        herbie_by_icao_date,
        herbie_undated_by_icao,
        herbie_available_icaos,
        herbie_latest_local_date_by_icao,
    ) = herbie_surface_indexes(herbie_payload)
    herbie_surface_count = len(herbie_surfaces(herbie_payload))
    herbie_coverage_mode = (
        "active_subset"
        if 0 < len(herbie_available_icaos) < len(temp_map)
        else "full_or_unknown"
    )
    out_rows: list[dict[str, Any]] = []

    for icao, temp in sorted(temp_map.items()):
        heat = heat_map.get(icao, {})
        weather = weather_map.get(icao, {})
        confidence = confidence_map.get(icao, {})
        local_date = str(temp.get("local_date") or "")
        unit = str(temp.get("market_unit") or "C").upper()
        herbie, herbie_surface_status = herbie_surface_for_row(
            icao,
            local_date,
            herbie_by_icao_date,
            herbie_undated_by_icao,
            herbie_available_icaos,
            active_subset=herbie_coverage_mode == "active_subset",
        )
        herbie_probs = c_probabilities_to_market(herbie.get("probabilities") or {}, unit)
        raw_probs = herbie_probs or fallback_probabilities(temp)
        method = "herbie_probability_surface" if herbie_probs else "fallback_forecast_bucket_normal"
        surface_issue = herbie_surface_issue(herbie_surface_status, method)
        latest_available_local_date = herbie_latest_local_date_by_icao.get(icao)
        adjusted, adjustment_notes = adjust_for_core(raw_probs, temp, heat, weather, confidence)
        window_probs = neighbor_window(adjusted, temp)
        diagnostics = surface_diagnostics(window_probs)
        roles = bucket_roles(window_probs, temp, heat, weather)
        posture, posture_notes = bucket_posture(temp, confidence, window_probs)
        best_bucket = max(window_probs, key=lambda bucket: window_probs[bucket]) if window_probs else None
        best_probability = window_probs.get(best_bucket) if best_bucket is not None else None
        next_bucket = safe_float(temp.get("next_bucket"))
        next_probability = window_probs.get(int(round(next_bucket)), 0.0) if next_bucket is not None else None
        out_rows.append(
            {
                "icao": icao,
                "city": temp.get("city"),
                "local_date": local_date,
                "market_unit": unit,
                "probability_method": method,
                "herbie_surface_status": herbie_surface_status,
                "herbie_surface_issue": surface_issue,
                "herbie_surface_repair_lane": herbie_surface_repair_lane(surface_issue),
                "herbie_surface_local_date": herbie.get("local_date"),
                "herbie_latest_available_local_date": latest_available_local_date,
                "herbie_target_local_date": local_date,
                "herbie_local_date_gap_days": local_date_gap_days(local_date, latest_available_local_date or ""),
                "herbie_payload_generated_at_utc": herbie_payload.get("generated_at_utc"),
                "herbie_payload_source_path": herbie_payload.get("source_path"),
                "herbie_payload_surface_count": herbie_surface_count,
                "herbie_payload_coverage_mode": herbie_coverage_mode,
                "bucket_posture": posture,
                "best_bucket": best_bucket,
                "best_probability": None if best_probability is None else round(best_probability, 6),
                "next_bucket": temp.get("next_bucket"),
                "next_bucket_probability": None if next_probability is None else round(next_probability, 6),
                "current_bucket": temp.get("current_bucket"),
                "day_max_bucket": temp.get("day_max_bucket"),
                "forecast_bucket": temp.get("forecast_bucket"),
                "distance_to_next_bucket": temp.get("distance_to_next_bucket"),
                "core_confidence": confidence.get("core_confidence"),
                "core_confidence_score": confidence.get("core_confidence_score"),
                "heating_path": heat.get("heating_path"),
                "weather_trust_verdict": weather.get("weather_trust_verdict"),
                "weather_impact_score": weather.get("weather_impact_score"),
                "probabilities": {str(bucket): round(prob, 6) for bucket, prob in window_probs.items()},
                "bucket_roles": roles,
                "probability_summary": compact(window_probs),
                **diagnostics,
                "adjustment_notes": adjustment_notes + posture_notes,
                "herbie_best_bucket_c": herbie.get("best_bucket_c"),
                "herbie_best_probability": herbie.get("best_probability"),
                "money_allowed_by_this_report": False,
            }
        )

    order = {
        "strong_bucket_focus": 0,
        "next_bucket_watch": 1,
        "bucket_hold_watch": 2,
        "best_bucket_watch": 3,
        "broad_or_uncertain": 4,
        "weather_context_only": 4,
        "probability_missing": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("bucket_posture")), 9), -(safe_float(row.get("best_probability")) or 0.0), str(row.get("icao"))))
    by_posture = Counter(str(row.get("bucket_posture")) for row in out_rows)
    by_method = Counter(str(row.get("probability_method")) for row in out_rows)
    by_herbie_status = Counter(str(row.get("herbie_surface_status")) for row in out_rows)
    by_herbie_issue = Counter(str(row.get("herbie_surface_issue")) for row in out_rows)
    by_herbie_repair = Counter(str(row.get("herbie_surface_repair_lane")) for row in out_rows)
    by_herbie_gap = Counter(str(row.get("herbie_local_date_gap_days")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "bucket_probability_core_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_bucket_posture": dict(by_posture),
            "by_probability_method": dict(by_method),
            "by_herbie_surface_status": dict(by_herbie_status),
            "by_herbie_surface_issue": dict(by_herbie_issue),
            "by_herbie_surface_repair_lane": dict(by_herbie_repair),
            "by_herbie_local_date_gap_days": dict(by_herbie_gap),
            "herbie_payload_generated_at_utc": herbie_payload.get("generated_at_utc"),
            "herbie_payload_source_path": herbie_payload.get("source_path"),
            "herbie_payload_surface_count": herbie_surface_count,
            "herbie_payload_coverage_mode": herbie_coverage_mode,
            "herbie_available_icaos": sorted(herbie_available_icaos),
            "next_bucket_watch_icaos": [row["icao"] for row in out_rows if row.get("bucket_posture") == "next_bucket_watch"],
            "bucket_hold_watch_icaos": [row["icao"] for row in out_rows if row.get("bucket_posture") == "bucket_hold_watch"],
            "best_bucket_watch_icaos": [row["icao"] for row in out_rows if row.get("bucket_posture") == "best_bucket_watch"],
            "strong_bucket_focus_icaos": [row["icao"] for row in out_rows if row.get("bucket_posture") == "strong_bucket_focus"],
            "top_probability_focus": [
                {
                    "icao": row.get("icao"),
                    "posture": row.get("bucket_posture"),
                    "best_bucket": row.get("best_bucket"),
                    "best_probability": row.get("best_probability"),
                    "next_bucket_probability": row.get("next_bucket_probability"),
                }
                for row in out_rows[:8]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "heating_path_json": str(heating_path_json),
            "weather_impact_json": str(weather_impact_json),
            "core_confidence_json": str(core_confidence_json),
            "herbie_prob_json": str(herbie_prob_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Bucket Probability Core Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-first bucket probability**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By posture: `{summary.get('by_bucket_posture')}`",
        f"- By method: `{summary.get('by_probability_method')}`",
        f"- By Herbie issue: `{summary.get('by_herbie_surface_issue')}`",
        "",
        "| Posture | ICAO | City | Unit | Best | Next | Core | Path | Weather | Probabilities |",
        "|---|---:|---|---:|---:|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {posture} | `{icao}` | {city} | {unit} | {best} ({best_p}) | {next_bucket} ({next_p}) | {core} | {path} | {weather} | {summary} |".format(
                posture=row.get("bucket_posture"),
                icao=row.get("icao"),
                city=row.get("city"),
                unit=row.get("market_unit"),
                best=row.get("best_bucket"),
                best_p=row.get("best_probability"),
                next_bucket=row.get("next_bucket"),
                next_p=row.get("next_bucket_probability"),
                core=row.get("core_confidence"),
                path=row.get("heating_path"),
                weather=row.get("weather_trust_verdict"),
                summary=row.get("probability_summary"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "probability_method",
    "herbie_surface_status",
    "herbie_surface_issue",
    "herbie_surface_repair_lane",
    "herbie_latest_available_local_date",
    "herbie_target_local_date",
    "herbie_local_date_gap_days",
    "bucket_posture",
    "best_bucket",
    "best_probability",
    "next_bucket",
    "next_bucket_probability",
    "current_bucket",
    "day_max_bucket",
    "forecast_bucket",
    "distance_to_next_bucket",
    "core_confidence",
    "core_confidence_score",
    "heating_path",
    "weather_trust_verdict",
    "weather_impact_score",
    "probability_summary",
    "adjustment_notes",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["adjustment_notes"] = ";".join(str(item) for item in row.get("adjustment_notes") or [])
                writer.writerow(flat)


def run_bucket_probability_core_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_bucket_probability_core_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
