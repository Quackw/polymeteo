#!/usr/bin/env python3
"""Lesson engine for the weather brain.

This report turns truth-audit hits and misses into model lessons. It is
weather/core QA only: no prices, strategy boards, execution state, PnL, or
order journals are read.

Core rule enforced here:
temperature = heating path = time of day.

The brain should choose a bucket from the physical day first: current/expected
temperature, remaining heating time, peak state, source trust, and weather
variables. Other systems can read this output later, but they must not drive it.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
CITY_LESSON_QUEUE_JSON = ANALYSIS_DIR / "weather_brain_city_lesson_queue.json"
SIGNAL_TIMING_JSON = ANALYSIS_DIR / "weather_brain_signal_timing_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_lesson_engine.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_lesson_engine.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_lesson_engine.csv"
RULEBOOK_JSON = ANALYSIS_DIR / "weather_brain_rulebook.json"
RULEBOOK_MD = ANALYSIS_DIR / "weather_brain_rulebook.md"
RULEBOOK_CSV = ANALYSIS_DIR / "weather_brain_rulebook.csv"

MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
CLAIM_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}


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


def by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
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
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def runner_bucket_values(value: Any) -> list[int]:
    out: list[int] = []
    if not isinstance(value, list):
        return out
    for item in value:
        if not isinstance(item, Mapping):
            continue
        parsed = safe_float(item.get("bucket"))
        if parsed is not None:
            out.append(int(round(parsed)))
    return out


def pattern_key(row: Mapping[str, Any], weather: Mapping[str, Any], heat: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("heating_path") or heat.get("heating_path") or "unknown_heating"),
            str(row.get("source_trust") or "unknown_source"),
            str(row.get("bucket_risk") or "unknown_bucket_risk"),
            str(weather.get("weather_trust_verdict") or "unknown_weather_variables"),
        ]
    )


def time_heating_problem(row: Mapping[str, Any], weather: Mapping[str, Any], heat: Mapping[str, Any]) -> bool:
    heating_path = str(row.get("heating_path") or heat.get("heating_path") or "")
    brain_verdict = str(row.get("brain_verdict") or "")
    audit_verdict = str(row.get("audit_verdict") or "")
    heat_blockers = set(listify(heat.get("blockers")))
    hours_to_peak = safe_float(heat.get("hours_to_peak") or weather.get("hours_to_peak"))
    warm_60 = safe_float(heat.get("warm_rate_60m_c_h") or weather.get("warm_rate_60m_c_h"))
    required_rate = safe_float(heat.get("required_rate_to_next_bucket"))
    distance = safe_float(heat.get("distance_to_next_bucket") or weather.get("distance_to_next_bucket"))

    if "after_peak_or_closeout" in heat_blockers and audit_verdict in MISS_VERDICTS:
        return True
    if brain_verdict == "brain_late_context" and heating_path == "peak_locked":
        return True
    if audit_verdict in MISS_VERDICTS and heating_path in {"accelerating", "fragile", "peak_locked"}:
        return True
    if hours_to_peak is None and audit_verdict in MISS_VERDICTS:
        return True
    if required_rate is not None and warm_60 is not None and distance is not None and required_rate > warm_60 * 1.35:
        return True
    return False


def diagnose_layer(
    row: Mapping[str, Any],
    gap: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    timing: Mapping[str, Any] | None = None,
) -> str:
    audit_verdict = str(row.get("audit_verdict") or "")
    timing = timing or {}
    timing_class = str(timing.get("timing_class") or "")
    timing_learning = bool(timing.get("timing_learning_candidate"))
    if timing_learning and timing_class in {"after_fact", "late_context"}:
        return "timing_detection"
    source_trust = str(row.get("source_trust") or "")
    brain_gaps = set(listify(gap.get("brain_gaps")))
    weather_trust = str(weather.get("weather_trust_verdict") or "")

    if "taf_conflict_blocks_brain" in brain_gaps:
        return "taf_vs_observed_heating_path"
    if "nowcast_or_source_conflict_blocks_brain" in brain_gaps:
        return "source_trust"
    if "bucket_vision_incomplete" in brain_gaps or "probability_surface_weak" in brain_gaps:
        return "bucket_vision_or_surface"
    if audit_verdict == "pending_truth" and "source_blocks_brain" not in brain_gaps:
        return "truth_pending"
    if source_trust == "source_repair_required" or "source_blocks_brain" in brain_gaps:
        return "source_trust"
    if audit_verdict == "pending_truth":
        return "truth_pending"
    if audit_verdict == "context_only_not_claimed":
        return "context_not_claimed"
    if time_heating_problem(row, weather, heat):
        return "time_heating_bucket_alignment"
    if weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk", "insufficient_weather_variables"}:
        return "weather_variable_reasoning"
    if audit_verdict == "runner_up_hit":
        return "primary_vs_runner_up_selection"
    if audit_verdict == "exact_hit":
        return "reinforce_weather_reasoning"
    if audit_verdict in MISS_VERDICTS:
        return "bucket_selection"
    return "observe_more_truth"


def lesson_type_for(audit_verdict: str, layer: str) -> str:
    if layer == "timing_detection":
        return "repair_late_timing_detection"
    if audit_verdict == "exact_hit":
        return "reinforce_primary_bucket_reasoning"
    if audit_verdict == "runner_up_hit":
        return "promote_runner_up_hypothesis"
    if audit_verdict == "neighbor_miss" and layer == "time_heating_bucket_alignment":
        return "repair_time_heating_neighbor_selection"
    if audit_verdict == "wrong_bucket" and layer == "time_heating_bucket_alignment":
        return "repair_time_heating_bucket_alignment"
    if layer == "source_trust":
        return "repair_source_before_bucket_lesson"
    if layer == "taf_vs_observed_heating_path":
        return "repair_taf_vs_observed_heating_path"
    if layer == "weather_variable_reasoning":
        return "repair_weather_variable_bucket_reasoning"
    if layer == "bucket_vision_or_surface":
        return "repair_bucket_surface_coverage"
    if audit_verdict in MISS_VERDICTS:
        return "repair_primary_bucket_selection"
    if audit_verdict == "context_only_not_claimed":
        return "context_only_no_claim"
    if audit_verdict == "pending_truth":
        return "wait_for_truth_before_lesson"
    return "collect_more_brain_truth"


def priority_for(audit_verdict: str, layer: str, confidence: float | None, gap_priority: str = "") -> str:
    if layer == "timing_detection":
        return "P1"
    if layer == "bucket_vision_or_surface" and gap_priority == "P0":
        return "P0"
    if audit_verdict == "pending_truth" and gap_priority not in {"P0", "P1"}:
        return "P2"
    if audit_verdict == "wrong_bucket":
        return "P0"
    if audit_verdict == "neighbor_miss":
        return "P0" if layer == "time_heating_bucket_alignment" and (confidence or 0) >= 65 else "P1"
    if audit_verdict == "runner_up_hit":
        return "P1"
    if layer in {"source_trust", "bucket_vision_or_surface", "weather_variable_reasoning"}:
        return "P1"
    if layer == "taf_vs_observed_heating_path":
        return "P1"
    return "P2"


def brain_rule_for(row: Mapping[str, Any], layer: str, lesson_type: str) -> str:
    primary = row.get("primary_bucket")
    truth = row.get("truth_bucket")
    runners = runner_bucket_values(row.get("runner_up_buckets"))
    heating = row.get("heating_path")

    if layer == "time_heating_bucket_alignment":
        return (
            "Before choosing a primary bucket, verify time-of-day heating: current temperature, warm rate, "
            "hours left to peak, and peak/spent state must all support the bucket. "
            f"Do not lock `{primary}` when the heating path says the day can still migrate toward `{truth}`."
        )
    if lesson_type == "promote_runner_up_hypothesis":
        return (
            f"Truth landed in runner-up {truth}. Keep primary `{primary}` and runner-ups `{runners}` as one "
            "explicit hypothesis set when heating/time evidence has not separated them."
        )
    if lesson_type == "reinforce_primary_bucket_reasoning":
        return f"Pattern worked: heating `{heating}` and source/weather context supported primary `{primary}`; preserve this rule."
    if layer == "source_trust":
        return "Do not learn a bucket rule from this row until source/runtime trust is repaired or explicitly cleared."
    if layer == "taf_vs_observed_heating_path":
        return (
            "When observed heating is fast and fresh corroborating observations support the current bucket, "
            "do not let a stale/contradictory TAF veto the weather brain by itself. Treat TAF as a caution "
            "and require observed heating path, current temperature, hours-to-peak, and neighbor bucket separation."
        )
    if layer == "timing_detection":
        return (
            "After-fact or late-context rows must become timing repairs: identify why the head saw the bucket late, "
            "then define the earlier weather-only signal that should have appeared from temperature phase, heating path, "
            "runner/neighbor surface, and remaining time before peak lock."
        )
    if layer == "weather_variable_reasoning":
        return "Bucket choice must explain cloud, wind, moisture, precipitation, and observed heating impact before becoming primary."
    if layer == "bucket_vision_or_surface":
        return "Do not claim a primary bucket until surface and quote/coverage vision include the local neighbor ladder."
    if lesson_type == "context_only_no_claim":
        return "No bucket lesson: the brain did not make an active weather claim, so this row is context only."
    if lesson_type == "wait_for_truth_before_lesson":
        return "Wait for settled truth before changing core rules."
    return f"Repair primary bucket selection: primary `{primary}` missed truth `{truth}`; inspect heating/time and runner-up explanation first."


def repair_action_for(layer: str, lesson_type: str) -> str:
    if layer == "time_heating_bucket_alignment":
        return "add_or_tighten_time_heating_bucket_gate"
    if layer == "primary_vs_runner_up_selection":
        return "tighten_primary_vs_runner_up_weather_separation"
    if layer == "source_trust":
        return "repair_source_runtime_before_learning_bucket_rule"
    if layer == "timing_detection":
        return "add_timing_learning_loop_for_late_or_after_fact_signal"
    if layer == "taf_vs_observed_heating_path":
        return "add_taf_vs_observed_heating_rule"
    if layer == "weather_variable_reasoning":
        return "add_weather_variable_explanation_to_bucket_verdict"
    if layer == "bucket_vision_or_surface":
        return "repair_bucket_surface_and_neighbor_coverage"
    if lesson_type == "reinforce_primary_bucket_reasoning":
        return "keep_rule_and_collect_more_truth"
    if lesson_type == "context_only_no_claim":
        return "do_not_train_from_context_only_row"
    if lesson_type == "wait_for_truth_before_lesson":
        return "wait_for_truth"
    return "open_core_bucket_reasoning_repair"


def lesson_row(
    row: Mapping[str, Any],
    gap: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    timing: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    audit_verdict = str(row.get("audit_verdict") or "unknown")
    confidence = safe_float(row.get("confidence"), 0.0)
    timing = timing or {}
    layer = diagnose_layer(row, gap, weather, heat, timing)
    lesson_type = lesson_type_for(audit_verdict, layer)
    priority = priority_for(audit_verdict, layer, confidence, str(gap.get("priority") or ""))
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    primary = row.get("primary_bucket")
    truth = row.get("truth_bucket")
    lesson_id = "|".join([icao, local_date, audit_verdict, str(primary), str(truth), lesson_type])
    return {
        "lesson_id": lesson_id,
        "priority": priority,
        "icao": icao,
        "city": row.get("city"),
        "local_date": local_date,
        "audit_verdict": audit_verdict,
        "lesson_type": lesson_type,
        "diagnosis_layer": layer,
        "primary_bucket": primary,
        "runner_up_buckets": row.get("runner_up_buckets") or [],
        "truth_bucket": truth,
        "bucket_error": row.get("bucket_error"),
        "confidence": row.get("confidence"),
        "brain_verdict": row.get("brain_verdict"),
        "heating_path": row.get("heating_path") or heat.get("heating_path"),
        "current_temp_c": heat.get("current_temp_c") or weather.get("current_temp_c"),
        "day_max_c": heat.get("day_max_c"),
        "hours_to_peak": heat.get("hours_to_peak") or weather.get("hours_to_peak"),
        "warm_rate_60m_c_h": heat.get("warm_rate_60m_c_h") or weather.get("warm_rate_60m_c_h"),
        "required_rate_to_next_bucket": heat.get("required_rate_to_next_bucket"),
        "temperature_phase": heat.get("temperature_phase"),
        "source_trust": row.get("source_trust"),
        "bucket_risk": row.get("bucket_risk"),
        "weather_trust_verdict": weather.get("weather_trust_verdict"),
        "weather_impact": weather.get("weather_impact"),
        "gap_board_priority": gap.get("priority"),
        "gap_board_gaps": gap.get("brain_gaps") or [],
        "market_gap_buckets": gap.get("market_gap_buckets") or [],
        "pattern_key": pattern_key(row, weather, heat),
        "brain_rule": brain_rule_for(row, layer, lesson_type),
        "repair_action": repair_action_for(layer, lesson_type),
        "why_this_bucket": row.get("why_this_bucket"),
        "what_would_change_my_mind": row.get("what_would_change_my_mind") or [],
        "timing_class": timing.get("timing_class"),
        "late_detection_reason": timing.get("late_detection_reason"),
        "expected_early_signal": timing.get("expected_early_signal"),
        "timing_repair_action": timing.get("timing_repair_action"),
        "timing_learning_candidate": bool(timing.get("timing_learning_candidate")),
        "core_law": "temperature=heating_path=time_of_day",
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
    }


def group_lessons(lesson_rows: Sequence[Mapping[str, Any]], field: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in lesson_rows:
        grouped[str(row.get(field) or "unknown")].append(row)
    out: list[dict[str, Any]] = []
    for key, values in grouped.items():
        by_priority = Counter(str(row.get("priority")) for row in values)
        by_type = Counter(str(row.get("lesson_type")) for row in values)
        out.append(
            {
                field: key,
                "rows": len(values),
                "by_priority": dict(by_priority),
                "by_lesson_type": dict(by_type),
                "top_rule": values[0].get("brain_rule"),
                "top_repair": values[0].get("repair_action"),
            }
        )
    return sorted(out, key=lambda item: (-int(item["rows"]), str(item.get(field))))


def active_repairs(lesson_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for row in lesson_rows:
        if row.get("priority") not in {"P0", "P1"}:
            continue
        key = (
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("lesson_type") or ""),
            str(row.get("repair_action") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "priority": row.get("priority"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "lesson_type": row.get("lesson_type"),
                "diagnosis_layer": row.get("diagnosis_layer"),
                "repair_action": row.get("repair_action"),
            }
        )
    return out


def rule_for_lesson_type(lesson_type: str, diagnosis_layer: str) -> dict[str, Any]:
    if diagnosis_layer == "time_heating_bucket_alignment":
        return {
            "rule_id": "time_heating_bucket_alignment",
            "priority": "P0",
            "rule_type": "core_law",
            "rule": "Choose bucket only after aligning temperature, heating path, and time of day.",
            "trigger": "truth miss, neighbor miss, or unstable bucket choice while heating phase/peak timing is unclear",
            "required_inputs": [
                "current_temp_c",
                "warm_rate_60m_c_h",
                "hours_to_peak",
                "temperature_phase",
                "heating_path",
                "day_max_c",
            ],
            "core_action": "keep primary and runner-up as joint hypothesis until heating/time separates them",
            "what_would_change_my_mind": "fresh heating trace proves peak is locked or required rate is physically reachable",
        }
    if diagnosis_layer == "timing_detection":
        return {
            "rule_id": "timing_learning_late_or_after_fact",
            "priority": "P1",
            "rule_type": "timing_learning",
            "rule": "Late-context and after-fact rows must create a repair that names the missed earlier weather signal.",
            "trigger": "signal timing audit marks after_fact or late_context while truth/repair flow has a claimed row",
            "required_inputs": [
                "timing_class",
                "late_detection_reason",
                "expected_early_signal",
                "heating_path",
                "temperature_phase",
                "hours_to_peak",
                "runner_up_buckets",
            ],
            "core_action": "add the expected early signal to the next decision explanation before peak lock or market after-fact context",
            "what_would_change_my_mind": "timing audit shows live_window/early_value_watch or the row was correctly blocked before any model claim",
        }
    if diagnosis_layer == "source_trust":
        return {
            "rule_id": "source_trust_before_bucket_learning",
            "priority": "P1",
            "rule_type": "quality_gate",
            "rule": "Do not train a bucket lesson from a city while current source/runtime trust blocks the brain.",
            "trigger": "gap board confirms source_blocks_brain or a non-pending truth row was blocked by source repair",
            "required_inputs": ["source_trust", "source_clearance_verdict", "runtime_source_grade", "fastest_obs_age_min"],
            "core_action": "repair or clear source first; then allow bucket lesson",
            "what_would_change_my_mind": "source clearance review returns clear_to_watch or clear_to_watch_with_evidence_note",
        }
    if diagnosis_layer == "taf_vs_observed_heating_path":
        return {
            "rule_id": "taf_vs_observed_heating_path",
            "priority": "P1",
            "rule_type": "source_weather_reasoning",
            "rule": "A TAF conflict should not veto the bucket brain when fresh observed heating and corroborating observations support the current heating path.",
            "trigger": "gap board reports taf_conflict_blocks_brain during accelerating/pre-peak heating",
            "required_inputs": [
                "current_temp_c",
                "warm_rate_60m_c_h",
                "hours_to_peak",
                "heating_path",
                "taf_conflict",
                "fastest_obs_age_min",
                "corroborating_observation_source",
                "runner_up_buckets",
            ],
            "core_action": "treat TAF as caution; keep primary/runner-up weather hypothesis alive until observed heating slows, peak locks, or truth settles",
            "what_would_change_my_mind": "observed heating stalls, corroborating observations disappear, or TAF aligns with a physically lower bucket before peak",
        }
    if diagnosis_layer == "primary_vs_runner_up_selection" or lesson_type == "promote_runner_up_hypothesis":
        return {
            "rule_id": "primary_runner_up_joint_hypothesis",
            "priority": "P1",
            "rule_type": "bucket_selection",
            "rule": "When truth repeatedly lands in runner-up, the brain must keep primary and runner-up together until weather separates them.",
            "trigger": "truth audit verdict runner_up_hit",
            "required_inputs": ["primary_bucket", "runner_up_buckets", "confidence", "bucket_risk", "heating_path"],
            "core_action": "lower confidence and explain both buckets as competing hypotheses",
            "what_would_change_my_mind": "runner-up probability separates or heating path makes one bucket physically implausible",
        }
    if diagnosis_layer == "weather_variable_reasoning":
        return {
            "rule_id": "weather_variables_explain_bucket",
            "priority": "P1",
            "rule_type": "weather_reasoning",
            "rule": "A primary bucket must explain cloud, wind, moisture, precipitation, and observed heating impact.",
            "trigger": "weather variables warn against bucket chase or are incomplete during active brain claim",
            "required_inputs": ["cloud_signal", "wind_signal", "moisture_signal", "precip_signal", "warm_rate_60m_c_h"],
            "core_action": "keep uncertain or reduce confidence until variables support the bucket",
            "what_would_change_my_mind": "variables become complete and support the observed heating path",
        }
    if diagnosis_layer == "bucket_vision_or_surface":
        return {
            "rule_id": "complete_bucket_vision_before_claim",
            "priority": "P1",
            "rule_type": "vision_gate",
            "rule": "Do not claim a primary bucket unless probability surface and neighbor bucket coverage are present.",
            "trigger": "bucket_vision_incomplete or probability_surface_weak",
            "required_inputs": ["primary_bucket", "runner_up_buckets", "surface_status", "quote_status", "evidence_status", "market_gap_buckets"],
            "core_action": "route market-gap buckets into evidence and keep bucket_vision_repair until the local ladder is complete",
            "what_would_change_my_mind": "surface/evidence routing covers primary, local neighbors, and any market-gap buckets for the city/date",
        }
    return {
        "rule_id": "collect_more_truth",
        "priority": "P2",
        "rule_type": "observation",
        "rule": "Wait for settled truth before changing core rules.",
        "trigger": "pending_truth or context-only row",
        "required_inputs": ["truth_bucket", "audit_verdict"],
        "core_action": "keep collecting observations",
        "what_would_change_my_mind": "truth audit produces exact_hit, runner_up_hit, neighbor_miss, or wrong_bucket",
    }


def rule_for_city_lesson(row: Mapping[str, Any]) -> dict[str, Any] | None:
    lane = str(row.get("lesson_lane") or "")
    icao = str(row.get("icao") or "").strip().upper()
    if not lane or not icao:
        return None

    focus = row.get("focus_bucket")
    rule_id = f"city_{icao.lower()}_{lane}"
    common = {
        "rule_id": rule_id,
        "priority": row.get("priority") or "P2",
        "rule_type": "city_weather_brain_rule",
        "affected_icaos": [icao],
        "lesson_count": 1,
        "example_lesson_ids": [row.get("lesson_id")],
        "model_quality_only": True,
        "market_inputs_used": False,
        "market_evidence_used_for_lesson": bool(row.get("market_evidence_used_for_lesson")),
        "market_inputs_used_for_core_decision": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "source_lesson_lane": lane,
        "focus_bucket": focus,
        "historical_gap_buckets": row.get("historical_gap_buckets") or [],
    }

    if lane == "time_heating_early_detection":
        common.update(
            {
                "rule": f"For {icao}, keep bucket {focus} in the brain before peak lock when temperature, heating path, and remaining local time can still migrate there.",
                "trigger": "city lesson queue marks repeated early-detection miss for this bucket",
                "required_inputs": ["current_temp_c", "warm_rate_60m_c_h", "hours_to_peak", "heating_path", "local_time_phase", "primary_bucket", "runner_up_buckets"],
                "core_action": f"promote {focus} into primary/runner-up hypothesis before after-fact confirmation when heating path supports it",
                "what_would_change_my_mind": "fresh local heating trace proves peak_locked or required rate to the bucket is physically implausible",
            }
        )
    elif lane == "runner_up_heating_rule":
        runners = row.get("runner_up_buckets") or []
        common.update(
            {
                "rule": f"For {icao}, keep focus bucket {focus} and runner-up buckets {runners} as a joint heating hypothesis until time-of-day separates them.",
                "trigger": "city lesson queue marks primary-vs-runner-up heating ambiguity",
                "required_inputs": ["primary_bucket", "runner_up_buckets", "dry_air_signal", "warm_rate_60m_c_h", "hours_to_peak", "heating_path"],
                "core_action": "lower false certainty and explain why the upper/lower neighbor remains physically alive",
                "what_would_change_my_mind": "dry-air/heating support weakens or peak lock makes the runner-up physically unreachable",
            }
        )
    elif lane == "tropical_humidity_heating_rule":
        common.update(
            {
                "rule": f"For {icao}, humidity cannot demote bucket {focus} by itself; balance it against baseline temperature, cloud breaks, wind, and remaining heating time.",
                "trigger": "city lesson queue marks repeated tropical humidity bucket gap",
                "required_inputs": ["moisture_signal", "cloud_signal", "wind_signal", "current_temp_c", "warm_rate_60m_c_h", "hours_to_peak"],
                "core_action": "explain humidity as one variable inside the heating path, not as a standalone bucket veto",
                "what_would_change_my_mind": "cloud/rain/wind evidence clearly suppresses heating before the local peak window",
            }
        )
    elif lane == "us_timing_history_pattern":
        common.update(
            {
                "rule": f"For {icao}, seed the brain with local US heating-window memory and recent bucket gaps before the global cycle sees the day as late context.",
                "trigger": "city lesson queue marks repeating US local-timing bucket gaps",
                "required_inputs": ["local_time_phase", "station_timezone", "historical_gap_buckets", "current_temp_c", "heating_path"],
                "core_action": "run earlier local-window bucket checks and keep historical neighbor buckets visible",
                "what_would_change_my_mind": "fresh local day has no matching historical neighbor bucket and heating path is already peak_locked",
            }
        )
    elif lane == "historical_market_gap_pattern":
        common.update(
            {
                "rule": f"For {icao}, keep historical neighbor buckets {row.get('historical_gap_buckets') or []} visible in the daily brain until local heating disproves them.",
                "trigger": "city lesson queue marks repeating historical neighbor bucket gaps",
                "required_inputs": ["historical_gap_buckets", "current_temp_c", "warm_rate_60m_c_h", "hours_to_peak", "heating_path"],
                "core_action": "use city memory to prevent bucket vision from narrowing too early",
                "what_would_change_my_mind": "surface and heating path separate the historical neighbors before peak",
            }
        )
    else:
        return None

    return common


def city_lesson_rules(city_lesson_queue_json: Path | None) -> list[dict[str, Any]]:
    if city_lesson_queue_json is None:
        return []
    payload = read_json(city_lesson_queue_json)
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        rule = rule_for_city_lesson(row)
        if rule:
            out.append(rule)
    return out


def build_rulebook(payload: Mapping[str, Any], *, city_lesson_queue_json: Path | None = None) -> dict[str, Any]:
    lesson_rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    active = [row for row in lesson_rows if row.get("priority") in {"P0", "P1"}]
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in active:
        rule = rule_for_lesson_type(str(row.get("lesson_type") or ""), str(row.get("diagnosis_layer") or ""))
        grouped[str(rule["rule_id"])].append(row)

    rule_rows: list[dict[str, Any]] = []
    for rule_id, values in grouped.items():
        template = rule_for_lesson_type(str(values[0].get("lesson_type") or ""), str(values[0].get("diagnosis_layer") or ""))
        priority_order = {"P0": 0, "P1": 1, "P2": 2}
        highest_priority = sorted(
            {str(row.get("priority") or "P2") for row in values},
            key=lambda item: priority_order.get(item, 9),
        )[0]
        affected = sorted({str(row.get("icao")) for row in values if row.get("icao")})
        template.update(
            {
                "rule_id": rule_id,
                "priority": highest_priority,
                "affected_icaos": affected,
                "lesson_count": len(values),
                "example_lesson_ids": [row.get("lesson_id") for row in values[:5]],
                "model_quality_only": True,
                "market_inputs_used": False,
                "strategy_inputs_used": False,
                "orders_sent": 0,
            }
        )
        rule_rows.append(template)

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    rule_rows.extend(city_lesson_rules(city_lesson_queue_json))
    rule_rows.sort(key=lambda row: (priority_order.get(str(row.get("priority")), 9), str(row.get("rule_id"))))
    by_type = Counter(str(row.get("rule_type")) for row in rule_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": payload.get("generated_at_utc") or now_utc(),
        "mode": "weather_brain_rulebook",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "core_law": "temperature=heating_path=time_of_day",
        "summary": {
            "rules": len(rule_rows),
            "by_rule_type": dict(by_type),
            "p0_rules": [row.get("rule_id") for row in rule_rows if row.get("priority") == "P0"],
            "p1_rules": [row.get("rule_id") for row in rule_rows if row.get("priority") == "P1"],
            "affected_icaos": sorted({icao for row in rule_rows for icao in row.get("affected_icaos") or []}),
        },
        "rows": rule_rows,
        "source_paths": {
            "lesson_engine_json": str(OUTPUT_JSON),
            "city_lesson_queue_json": str(city_lesson_queue_json) if city_lesson_queue_json else None,
        },
    }


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    signal_timing_json: Path = SIGNAL_TIMING_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_audit_json)
    gap_by_key = by_icao_date(read_json(gap_repair_json))
    weather_by_key = by_icao_date(read_json(weather_impact_json))
    heat_by_key = by_icao_date(read_json(heating_path_json))
    timing_by_key = by_icao_date(read_json(signal_timing_json))
    weather_latest = latest_by_icao(read_json(weather_impact_json))
    heat_latest = latest_by_icao(read_json(heating_path_json))

    out_rows: list[dict[str, Any]] = []
    timing_repair_keys: set[tuple[str, str]] = set()
    for truth_row in rows(truth_payload):
        icao = str(truth_row.get("icao") or "").upper()
        local_date = str(truth_row.get("local_date") or "")
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        gap = gap_by_key.get(key, {})
        weather = weather_by_key.get(key, weather_latest.get(icao, {}))
        heat = heat_by_key.get(key, heat_latest.get(icao, {}))
        timing = timing_by_key.get(key, {})
        if timing.get("timing_learning_candidate") and str(timing.get("timing_class") or "") in {"after_fact", "late_context"}:
            if key in timing_repair_keys:
                timing = {}
            else:
                timing_repair_keys.add(key)
        out_rows.append(lesson_row(truth_row, gap, weather, heat, timing))

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(
        key=lambda row: (
            priority_order.get(str(row.get("priority")), 9),
            str(row.get("diagnosis_layer")),
            str(row.get("icao")),
            str(row.get("local_date")),
        )
    )
    claimed = [row for row in out_rows if row.get("audit_verdict") in CLAIM_VERDICTS]
    misses = [row for row in out_rows if row.get("audit_verdict") in MISS_VERDICTS]
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    by_type = Counter(str(row.get("lesson_type")) for row in out_rows)
    by_layer = Counter(str(row.get("diagnosis_layer")) for row in out_rows)
    repairs = active_repairs(out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_lesson_engine",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "core_law": "temperature=heating_path=time_of_day",
        "summary": {
            "rows": len(out_rows),
            "claimed_rows": len(claimed),
            "miss_rows": len(misses),
            "by_priority": dict(by_priority),
            "by_lesson_type": dict(by_type),
            "by_diagnosis_layer": dict(by_layer),
            "active_repairs": repairs[:20],
            "active_repair_icaos": sorted({str(row.get("icao")) for row in repairs}),
        },
        "by_icao": group_lessons(out_rows, "icao"),
        "by_pattern": group_lessons(out_rows, "pattern_key"),
        "rows": out_rows,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "gap_repair_json": str(gap_repair_json),
            "weather_impact_json": str(weather_impact_json),
            "heating_path_json": str(heating_path_json),
            "signal_timing_json": str(signal_timing_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Lesson Engine",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather/core lessons only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Claimed rows: **{summary.get('claimed_rows')}**",
        f"- Miss rows: **{summary.get('miss_rows')}**",
        f"- By priority: `{summary.get('by_priority')}`",
        f"- By lesson type: `{summary.get('by_lesson_type')}`",
        f"- By diagnosis layer: `{summary.get('by_diagnosis_layer')}`",
        "",
        "| Priority | ICAO | Date | Verdict | Primary | Truth | Layer | Lesson | Repair |",
        "|---|---:|---:|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {date} | {verdict} | {primary} | {truth} | {layer} | {lesson} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                verdict=row.get("audit_verdict"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                layer=row.get("diagnosis_layer"),
                lesson=row.get("lesson_type"),
                repair=row.get("repair_action"),
            )
        )
    return "\n".join(lines) + "\n"


def render_rulebook_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Rulebook",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **core model rules only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rules: **{summary.get('rules')}**",
        f"- By type: `{summary.get('by_rule_type')}`",
        f"- Affected ICAOs: `{summary.get('affected_icaos')}`",
        "",
        "| Priority | Rule | Type | Affected | Core action |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{rule_id}` | {rule_type} | {affected} | {action} |".format(
                priority=row.get("priority"),
                rule_id=row.get("rule_id"),
                rule_type=row.get("rule_type"),
                affected=", ".join(str(item) for item in row.get("affected_icaos") or []),
                action=row.get("core_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lesson_id",
    "priority",
    "icao",
    "city",
    "local_date",
    "audit_verdict",
    "lesson_type",
    "diagnosis_layer",
    "primary_bucket",
    "runner_up_buckets",
    "truth_bucket",
    "bucket_error",
    "confidence",
    "brain_verdict",
    "heating_path",
    "current_temp_c",
    "day_max_c",
    "hours_to_peak",
    "warm_rate_60m_c_h",
    "required_rate_to_next_bucket",
    "temperature_phase",
    "source_trust",
    "bucket_risk",
    "weather_trust_verdict",
    "weather_impact",
        "gap_board_priority",
        "gap_board_gaps",
        "market_gap_buckets",
        "pattern_key",
    "brain_rule",
    "repair_action",
    "timing_class",
    "late_detection_reason",
    "expected_early_signal",
    "timing_repair_action",
    "timing_learning_candidate",
    "why_this_bucket",
    "what_would_change_my_mind",
    "core_law",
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
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["gap_board_gaps"] = ";".join(str(item) for item in row.get("gap_board_gaps") or [])
            flat["market_gap_buckets"] = ";".join(str(item) for item in row.get("market_gap_buckets") or [])
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            writer.writerow(flat)


def write_rulebook_outputs(payload: Mapping[str, Any]) -> None:
    RULEBOOK_JSON.parent.mkdir(parents=True, exist_ok=True)
    RULEBOOK_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    RULEBOOK_MD.write_text(render_rulebook_markdown(payload), encoding="utf-8")
    fields = [
        "rule_id",
        "priority",
        "rule_type",
        "rule",
        "trigger",
        "required_inputs",
        "core_action",
        "what_would_change_my_mind",
        "affected_icaos",
        "lesson_count",
        "example_lesson_ids",
        "core_law",
    ]
    with RULEBOOK_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["required_inputs"] = ";".join(str(item) for item in row.get("required_inputs") or [])
            flat["affected_icaos"] = ";".join(str(item) for item in row.get("affected_icaos") or [])
            flat["example_lesson_ids"] = ";".join(str(item) for item in row.get("example_lesson_ids") or [])
            writer.writerow(flat)


def run_weather_brain_lesson_engine() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    write_rulebook_outputs(build_rulebook(payload, city_lesson_queue_json=CITY_LESSON_QUEUE_JSON))
    return payload


def main() -> int:
    payload = run_weather_brain_lesson_engine()
    summary = payload["summary"]
    print(
        "weather_brain_lesson_engine "
        f"rows={summary['rows']} priorities={summary['by_priority']} "
        f"layers={summary['by_diagnosis_layer']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
