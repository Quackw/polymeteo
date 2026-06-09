#!/usr/bin/env python3
"""Repair worklist for the weather brain.

This board stays strictly on model quality. It joins the weather-brain decision
board, truth audit, bucket-ladder health, and weather-variable impact to answer:
where can the brain not think clearly, why, and what should be repaired first?

It does not read market prices, strategy boards, PnL, execution state, or order
journals.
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
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
BUCKET_LADDER_HEALTH_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
SOURCE_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_gap_repair_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_gap_repair_board.csv"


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


def latest_truth_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        key = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_key = str((out.get(icao) or {}).get("detected_at_utc") or (out.get(icao) or {}).get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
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


def runner_gap(row: Mapping[str, Any]) -> float | None:
    best = safe_float(row.get("best_probability"))
    runners = row.get("runner_up_buckets")
    if best is None or not isinstance(runners, list) or not runners:
        return None
    runner = safe_float((runners[0] if isinstance(runners[0], Mapping) else {}).get("probability"))
    return None if runner is None else round(best - runner, 6)


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def visible_buckets(row: Mapping[str, Any]) -> set[int]:
    out: set[int] = set()
    primary = bucket_int(row.get("primary_bucket"))
    if primary is not None:
        out.add(primary)
    runners = row.get("runner_up_buckets")
    if isinstance(runners, list):
        for runner in runners:
            if not isinstance(runner, Mapping):
                continue
            bucket = bucket_int(runner.get("bucket"))
            if bucket is not None:
                out.add(bucket)
    return out


def market_gap_visible_in_brain(brain: Mapping[str, Any], ladder: Mapping[str, Any]) -> bool:
    gap_buckets = {bucket for item in listify(ladder.get("market_gap_buckets")) if (bucket := bucket_int(item)) is not None}
    if not gap_buckets:
        return False
    return gap_buckets.issubset(visible_buckets(brain))


def taf_conflict_mitigated_by_rule(brain: Mapping[str, Any], weather_trust: str, heating_path: str) -> bool:
    if weather_trust == "insufficient_weather_variables":
        return False
    if heating_path not in {"accelerating", "building"}:
        return False
    applied = set(listify(brain.get("applicable_rule_ids"))) | set(listify(brain.get("rulebook_reasoning_rules")))
    if "taf_vs_observed_heating_path" not in applied:
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list):
        return False
    for runner in runners:
        if not isinstance(runner, Mapping):
            continue
        if runner.get("source") == "observed_heating_path" and runner.get("rule_id") == "taf_vs_observed_heating_path":
            return True
    return False


def role_explained_surface(brain: Mapping[str, Any], gap_to_runner: float | None) -> bool:
    surface = str(brain.get("surface_concentration") or "")
    if surface not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.11:
        return False
    primary_role = brain.get("primary_bucket_role")
    if not isinstance(primary_role, Mapping):
        return False
    primary_support = set(listify(primary_role.get("support")))
    if not primary_support.intersection({"temperature_trace", "model_tmax"}):
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list) or not runners:
        return False
    explained_roles = {
        "next_threshold",
        "neighbor_noise",
        "tail_noise",
        "forecast_target",
        "current_trace",
    }
    for runner in runners[:3]:
        if not isinstance(runner, Mapping):
            return False
        roles = set(listify(runner.get("roles")))
        if not roles or not roles.intersection(explained_roles):
            return False
    return True


def weather_suppression_explained(brain: Mapping[str, Any], gap_to_runner: float | None) -> bool:
    surface = str(brain.get("surface_concentration") or "")
    if surface not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    primary_role = brain.get("primary_bucket_role")
    if not isinstance(primary_role, Mapping):
        return False
    primary_roles = set(listify(primary_role.get("roles")))
    primary_support = set(listify(primary_role.get("support")))
    if not primary_roles.intersection({"current_trace", "observed_day_max"}):
        return False
    if "temperature_trace" not in primary_support:
        return False
    runners = brain.get("runner_up_buckets")
    if not isinstance(runners, list) or not runners:
        return False
    for runner in runners[:2]:
        if not isinstance(runner, Mapping):
            continue
        support = set(listify(runner.get("support")))
        roles = set(listify(runner.get("roles")))
        if "weather_suppression_caution" in support or roles.intersection({"neighbor_noise", "tail_noise"}):
            return True
    return False


def fast_heating_cloud_cap_explained(
    *,
    brain: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    gap_to_runner: float | None,
) -> bool:
    """Treat a single cloud cap as caution, not P1, when fast heating dominates."""

    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    if str(brain.get("surface_concentration") or "") not in {"surface_watchable", "surface_concentrated"}:
        return False
    if str(heat.get("heating_path") or brain.get("heating_path") or "") not in {"building", "accelerating"}:
        return False
    profile = brain.get("city_profile")
    profile = profile if isinstance(profile, Mapping) else {}
    if str(profile.get("head_bias") or "") != "do_not_overweight_single_cloud_cap_against_fast_heating":
        return False
    if str(weather.get("cloud_signal") or "") != "cloud_suppression":
        return False
    if str(weather.get("wind_signal") or "") != "calm_heating_support":
        return False
    if str(weather.get("precip_signal") or "") not in {"", "no_precip_signal"}:
        return False
    if str(weather.get("moisture_signal") or "") == "humid_heating_suppression":
        return False
    return True


def preheat_trace_collection_wait(
    *,
    brain: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    heating_path: str,
    weather_trust: str,
) -> bool:
    if heating_path != "preheat":
        return False
    if str(brain.get("brain_verdict") or "") != "brain_uncertain":
        return False
    if weather_trust not in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"}:
        return False
    if str(weather.get("weather_impact") or "") not in {"weather_suppresses_heating", "weather_neutral_or_mixed"}:
        return False
    blockers = set(listify(heat.get("blockers")))
    if "missing_temperature_trace" not in blockers:
        return False
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    if hours_to_peak is None or hours_to_peak < 4.0:
        return False
    if safe_float(heat.get("current_temp_c")) is None:
        return False
    return True


def weak_neutral_weather_caution(
    *,
    weather: Mapping[str, Any],
    heating_path: str,
    weather_trust: str,
    surface_concentration: str,
    gap_to_runner: float | None,
) -> bool:
    if weather_trust != "fragile_heating_path_weather_risk":
        return False
    if heating_path not in {"building", "accelerating"}:
        return False
    if surface_concentration not in {"surface_watchable", "surface_concentrated"}:
        return False
    if gap_to_runner is None or gap_to_runner < 0.10:
        return False
    if str(weather.get("weather_impact") or "") != "weather_neutral_or_mixed":
        return False
    impact_score = safe_float(weather.get("weather_impact_score"))
    if impact_score is None or impact_score <= -0.5:
        return False
    if str(weather.get("cloud_signal") or "") not in {"", "clear_heating_support", "cloud_neutral"}:
        return False
    if str(weather.get("precip_signal") or "") not in {"", "no_precip_signal"}:
        return False
    return True


def watch_only_forward_evidence(
    *,
    brain: Mapping[str, Any],
    weather_trust: str,
    heating_path: str,
    audit_verdict: str,
    source_trust: str,
) -> bool:
    if str(brain.get("brain_verdict") or "") != "brain_weather_watch":
        return False
    if weather_trust not in {"weather_context_watch", "forward_evidence"}:
        return False
    if heating_path not in {"building", "accelerating", "preheat"}:
        return False
    if audit_verdict not in {"", "pending_truth"}:
        return False
    if source_trust == "source_repair_required":
        return False
    if str(brain.get("timing_watch_is_signal") or "").lower() == "true":
        return False
    if str(brain.get("timing_watch_state") or "") not in {"", "none"}:
        return False
    return True


def watchable_surface_validation_only(
    *,
    brain: Mapping[str, Any],
    weather_trust: str,
    heating_path: str,
    audit_verdict: str,
    source_trust: str,
    surface_concentration: str,
    gap_to_runner: float | None,
) -> bool:
    if str(brain.get("brain_verdict") or "") != "brain_weather_watch":
        return False
    if str(brain.get("bucket_risk") or "") != "broad_bucket_risk":
        return False
    if surface_concentration != "surface_watchable":
        return False
    if gap_to_runner is None or gap_to_runner < 0.18:
        return False
    if audit_verdict not in {"", "pending_truth"}:
        return False
    if source_trust == "source_repair_required":
        return False
    if heating_path not in {"building", "accelerating"}:
        return False
    if weather_trust not in {"supports_early_heating_path", "weather_context_watch", "forward_evidence"}:
        return False
    return True


def add_gap(gaps: list[str], repairs: list[str], priorities: list[str], *, gap: str, repair: str, priority: str) -> None:
    gaps.append(gap)
    repairs.append(repair)
    priorities.append(priority)


def classify(
    *,
    brain: Mapping[str, Any],
    truth: Mapping[str, Any],
    ladder: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    clearance: Mapping[str, Any] | None = None,
) -> tuple[str, str, list[str], list[str], str, int]:
    gaps: list[str] = []
    repairs: list[str] = []
    priorities: list[str] = []
    brain_verdict = str(brain.get("brain_verdict") or "")
    active_brain = brain_verdict in {
        "brain_primary_bucket_focus",
        "brain_primary_with_neighbor_watch",
        "brain_weather_watch",
        "brain_uncertain",
    }
    source_trust = str(brain.get("source_trust") or "")
    core_confidence = str(brain.get("core_confidence") or "")
    temperature_core_verdict = str(brain.get("temperature_core_verdict") or "")
    source_issues = set(listify(brain.get("temperature_core_source_response_issues")))
    source_flags = set(listify(brain.get("temperature_core_source_response_flags")))
    source_conflict_class = str(brain.get("temperature_core_source_conflict_class") or "")
    clearance_verdict = str((clearance or {}).get("clearance_verdict") or "")
    bucket_risk = str(brain.get("bucket_risk") or "")
    surface_concentration = str(brain.get("surface_concentration") or "")
    audit_verdict = str(truth.get("audit_verdict") or "")
    ladder_action = str(ladder.get("action") or "")
    ladder_source_status = str(ladder.get("source_status") or "")
    source_cleared = (
        clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
        and ladder_action != "collect_source_evidence"
        and ladder_source_status != "source_evidence_watch"
    )
    if source_trust == "source_repair_required" and source_cleared:
        source_trust = "source_clearance_synced"
    surface_status = str(ladder.get("surface_status") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    weather_source = str(weather.get("weather_source") or "")
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    confidence = safe_float(brain.get("confidence"), 0.0) or 0.0
    gap_to_runner = runner_gap(brain)
    late_or_spent = brain_verdict == "brain_late_context" or heating_path == "peak_locked" or source_trust == "late_context_only"
    not_active_source_window = late_or_spent or heating_path == "preheat"
    explained_surface = role_explained_surface(brain, gap_to_runner)
    explained_weather_suppression = weather_suppression_explained(brain, gap_to_runner) or fast_heating_cloud_cap_explained(
        brain=brain,
        weather=weather,
        heat=heat,
        gap_to_runner=gap_to_runner,
    )
    weak_weather_caution = weak_neutral_weather_caution(
        weather=weather,
        heating_path=heating_path,
        weather_trust=weather_trust,
        surface_concentration=surface_concentration,
        gap_to_runner=gap_to_runner,
    )
    forward_watch_only = watch_only_forward_evidence(
        brain=brain,
        weather_trust=weather_trust,
        heating_path=heating_path,
        audit_verdict=audit_verdict,
        source_trust=source_trust,
    )
    watchable_surface_validation = watchable_surface_validation_only(
        brain=brain,
        weather_trust=weather_trust,
        heating_path=heating_path,
        audit_verdict=audit_verdict,
        source_trust=source_trust,
        surface_concentration=surface_concentration,
        gap_to_runner=gap_to_runner,
    )
    late_context_uncertainty_only = (
        brain_verdict == "brain_uncertain"
        and weather_trust == "late_weather_context_only"
        and heating_path in {"stalling", "peak_locked"}
        and source_trust in {"medium_weather_trust", "low_or_watch_weather_trust", "bucket_hold_watch"}
    )
    late_context_source_watch = late_or_spent and (
        source_conflict_class in {"late_context_conflict_watch", "grade_only_watch"}
        or (
            "late_context_conflict_advisory" in source_issues
            and ("closeout_mode_active" in source_issues or "forecast_above_daymax_post_peak_edge" in source_issues)
        )
    )
    advisory_source_watch = (
        temperature_core_verdict == "watch"
        and source_trust != "source_repair_required"
        and source_conflict_class
        in {
            "advisory_nowcast_conflict",
            "candidate_for_advisory_downgrade",
            "advisory_taf_mapping_conflict",
            "late_context_conflict_watch",
            "grade_only_watch",
        }
    )
    late_bucket_hold_surface_ok = (
        brain_verdict == "brain_bucket_hold_market_catchup"
        and heating_path == "peak_locked"
        and surface_concentration == "surface_concentrated"
        and gap_to_runner is not None
        and gap_to_runner >= 0.10
    )

    explicit_source_repair = source_trust == "source_repair_required" or (brain_verdict == "brain_blocked_source" and not source_cleared)
    core_confidence_source_block = core_confidence == "core_blocked_source" and not source_cleared
    if advisory_source_watch:
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="source_advisory_watch",
            repair="validate_source_advisory_against_next_truth",
            priority="P2",
        )
    elif (explicit_source_repair or core_confidence_source_block) and not late_context_source_watch:
        source_priority = "P1" if late_or_spent else "P0"
        if core_confidence_source_block and not explicit_source_repair:
            source_priority = "P2" if not_active_source_window else "P1"
        source_gap = "source_blocks_brain"
        source_repair = "repair_or_clear_source_before_model_judgment"
        if (
            ("taf_conflict" in source_flags or "taf_conflict_advisory" in source_issues)
            and ("wu_metar_divergence" in source_flags or "pws_metar_divergence" in source_flags)
        ):
            source_gap = "taf_observed_source_divergence_blocks_brain"
            source_repair = "reconcile_taf_metar_wu_pws_against_active_bucket_truth"
        elif source_conflict_class == "advisory_taf_mapping_conflict" or (
            "source_conflict" in source_issues and ("taf_conflict_advisory" in source_issues or "taf_conflict" in source_flags)
        ):
            source_gap = "taf_conflict_blocks_brain"
            source_repair = "resolve_taf_conflict_against_observed_heating_path"
        elif "taf_missing" in source_flags or "taf_missing" in source_issues:
            source_gap = "taf_context_missing_blocks_brain"
            source_repair = "restore_taf_or_record_city_level_multisource_bypass"
        elif source_conflict_class in {"hard_source_conflict", "advisory_nowcast_conflict", "candidate_for_advisory_downgrade"} or "source_conflict" in source_issues:
            source_gap = "nowcast_or_source_conflict_blocks_brain"
            source_repair = "resolve_nowcast_or_source_conflict_before_bucket_judgment"
        if source_gap == "taf_conflict_blocks_brain" and taf_conflict_mitigated_by_rule(brain, weather_trust, heating_path):
            add_gap(
                gaps,
                repairs,
                priorities,
                gap="taf_conflict_mitigated_by_observed_heating_rule",
                repair="validate_taf_rule_against_next_truth",
                priority="P2",
            )
        else:
            add_gap(
                gaps,
                repairs,
                priorities,
                gap=source_gap,
                repair=source_repair,
                priority=source_priority,
            )
    if temperature_core_verdict == "blocked_missing_trace":
        if preheat_trace_collection_wait(
            brain=brain,
            weather=weather,
            heat=heat,
            heating_path=heating_path,
            weather_trust=weather_trust,
        ):
            add_gap(
                gaps,
                repairs,
                priorities,
                gap="preheat_temperature_trace_wait",
                repair="collect_preheat_temperature_trace_before_scoring",
                priority="P2",
            )
        else:
            add_gap(
                gaps,
                repairs,
                priorities,
                gap="temperature_trace_missing",
                repair="restore_temperature_trace_before_bucket_judgment",
                priority="P2" if late_or_spent else "P1",
            )
    if source_trust == "bucket_vision_incomplete" or ladder_action in {
        "repair_quote_coverage",
        "repair_partial_quote_coverage",
        "repair_market_bucket_coverage",
        "verify_quote_coverage",
    }:
        if ladder_action == "repair_market_bucket_coverage":
            vision_priority = "P2" if market_gap_visible_in_brain(brain, ladder) else "P0"
        elif late_or_spent:
            vision_priority = "P2"
        elif ladder_action == "verify_quote_coverage":
            vision_priority = "P1"
        else:
            vision_priority = "P0"
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="bucket_vision_incomplete",
            repair="repair_bucket_surface_or_ladder_coverage",
            priority=vision_priority,
        )
    if surface_status in {"surface_missing", "surface_narrow"} or brain_verdict == "brain_missing_bucket":
        surface_priority = "P0" if active_brain else "P1"
        if late_or_spent:
            surface_priority = "P2"
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="probability_surface_weak",
            repair="repair_probability_surface",
            priority=surface_priority,
        )
    if (
        not late_context_uncertainty_only
        and not late_bucket_hold_surface_ok
        and ((bucket_risk == "broad_bucket_risk" and not explained_surface) or surface_concentration in {"surface_broad", "surface_neighbor_blur"})
    ):
        repair = "improve_surface_concentration_or_keep_uncertain"
        surface_priority = "P1"
        if surface_concentration == "surface_neighbor_blur":
            repair = "tighten_primary_vs_runner_weather_separation"
        if watchable_surface_validation:
            repair = "validate_watchable_surface_against_next_truth"
            surface_priority = "P2"
        if forward_watch_only:
            repair = "validate_watch_only_surface_blur_against_next_truth"
            surface_priority = "P2"
        if brain_verdict == "brain_uncertain" and surface_concentration in {"surface_broad", "surface_watchable", "surface_neighbor_blur"}:
            surface_priority = "P2"
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="surface_too_broad",
            repair=repair,
            priority=surface_priority,
        )
    if not late_context_uncertainty_only and gap_to_runner is not None and gap_to_runner <= 0.08:
        runner_priority = "P2" if brain_verdict == "brain_uncertain" or forward_watch_only else "P1"
        runner_repair = (
            "validate_watch_only_runner_distance_against_next_truth"
            if forward_watch_only
            else "keep_neighbor_bucket_watch_and_explain_risk"
        )
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="runner_up_too_close",
            repair=runner_repair,
            priority=runner_priority,
        )
    if not late_context_uncertainty_only and weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"} and not explained_weather_suppression:
        repair = "repair_weather_variable_weighting_or_heating_path"
        weather_priority = "P1"
        gap = "weather_variables_disagree_with_heating"
        if surface_concentration in {"surface_broad", "surface_neighbor_blur"}:
            repair = "separate_weather_variables_from_neighbor_surface"
        if brain_verdict == "brain_uncertain":
            weather_priority = "P2"
        elif weak_weather_caution:
            gap = "weather_caution_watch"
            repair = "validate_weather_caution_against_next_truth"
            weather_priority = "P2"
        add_gap(
            gaps,
            repairs,
            priorities,
            gap=gap,
            repair=repair,
            priority=weather_priority,
        )
    if weather_trust == "insufficient_weather_variables" and weather_source == "hourly_archive_date_gap":
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="weather_archive_date_gap",
            repair="backfill_or_refresh_hourly_weather_archive_for_brain_date",
            priority="P2" if late_or_spent else "P1",
        )
    elif weather_trust == "insufficient_weather_variables":
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="weather_variables_incomplete",
            repair="collect_missing_weather_variables",
            priority="P2" if late_or_spent else "P1",
        )
    if audit_verdict in {"neighbor_miss", "wrong_bucket"}:
        add_gap(
            gaps,
            repairs,
            priorities,
            gap=f"truth_miss:{audit_verdict}",
            repair="open_brain_lesson_and_repair_surface_heating_reason",
            priority="P0" if audit_verdict == "wrong_bucket" else "P1",
        )
    if audit_verdict == "runner_up_hit":
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="truth_was_runner_up",
            repair="tighten_primary_vs_runner_selection",
            priority="P1",
        )
    if brain_verdict == "brain_late_context" and heating_path == "peak_locked":
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="late_context_only",
            repair="wait_for_next_active_window",
            priority="P2",
        )
    if audit_verdict == "pending_truth":
        add_gap(
            gaps,
            repairs,
            priorities,
            gap="pending_truth",
            repair="wait_for_truth_before_scoring",
            priority="P2",
        )

    if not gaps:
        gaps = ["brain_clear_watch"]
        repairs = ["no_repair_now_keep_collecting_truth"]
        priorities = ["P2"]

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    priority = sorted(priorities, key=lambda item: priority_order.get(item, 9))[0]
    score_base = {"P0": 100, "P1": 65, "P2": 25}.get(priority, 10)
    score = score_base + max(0, len([gap for gap in gaps if gap not in {"pending_truth", "late_context_only"}]) - 1) * 5
    if confidence < 25 and priority != "P2":
        score += 8
    score = max(0, min(100, score))
    primary_repair = repairs[0]
    if "reconcile_taf_metar_wu_pws_against_active_bucket_truth" in repairs:
        primary_repair = "reconcile_taf_metar_wu_pws_against_active_bucket_truth"
    elif "resolve_taf_conflict_against_observed_heating_path" in repairs:
        primary_repair = "resolve_taf_conflict_against_observed_heating_path"
    elif "restore_taf_or_record_city_level_multisource_bypass" in repairs:
        primary_repair = "restore_taf_or_record_city_level_multisource_bypass"
    elif "resolve_nowcast_or_source_conflict_before_bucket_judgment" in repairs:
        primary_repair = "resolve_nowcast_or_source_conflict_before_bucket_judgment"
    elif "repair_or_clear_source_before_model_judgment" in repairs:
        primary_repair = "repair_or_clear_source_before_model_judgment"
    elif weather_trust == "fragile_heating_path_weather_risk" and "repair_weather_variable_weighting_or_heating_path" in repairs:
        primary_repair = "repair_weather_variable_weighting_or_heating_path"
    elif weather_trust == "fragile_heating_path_weather_risk" and "separate_weather_variables_from_neighbor_surface" in repairs:
        primary_repair = "separate_weather_variables_from_neighbor_surface"
    return priority, primary_repair, sorted(set(gaps)), sorted(set(repairs)), source_trust or "unknown", score


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    bucket_ladder_health_json: Path = BUCKET_LADDER_HEALTH_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    source_clearance_json: Path = SOURCE_CLEARANCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_rows = rows(read_json(brain_json))
    truth_by_icao = latest_truth_by_icao(read_json(truth_audit_json))
    ladder_payload = read_json(bucket_ladder_health_json)
    ladder_map = ladder_by_icao(ladder_payload)
    ladder_date_map = ladder_by_icao_date(ladder_payload)
    weather_by_icao = by_icao(read_json(weather_impact_json))
    heat_by_icao = by_icao(read_json(heating_path_json))
    clearance_by_icao = by_icao(read_json(source_clearance_json))

    out_rows: list[dict[str, Any]] = []
    for brain in brain_rows:
        icao = str(brain.get("icao") or "").upper()
        if not icao:
            continue
        truth = truth_by_icao.get(icao, {})
        local_date = str(brain.get("local_date") or "")
        ladder = select_ladder_row(icao=icao, local_date=local_date, ladder_map=ladder_map, ladder_date_map=ladder_date_map)
        weather = weather_by_icao.get(icao, {})
        heat = heat_by_icao.get(icao, {})
        clearance = clearance_by_icao.get(icao, {})
        priority, primary_repair, gaps, repairs, source_trust, score = classify(
            brain=brain,
            truth=truth,
            ladder=ladder,
            weather=weather,
            heat=heat,
            clearance=clearance,
        )
        out_rows.append(
            {
                "priority": priority,
                "repair_score": score,
                "score": score,
                "icao": icao,
                "city": brain.get("city"),
                "local_date": brain.get("local_date"),
                "brain_verdict": brain.get("brain_verdict"),
                "primary_bucket": brain.get("primary_bucket"),
                "runner_up_buckets": brain.get("runner_up_buckets"),
                "runner_gap": runner_gap(brain),
                "confidence": brain.get("confidence"),
                "core_confidence": brain.get("core_confidence"),
                "heating_path": brain.get("heating_path"),
                "source_trust": source_trust,
                "source_clearance_verdict": clearance.get("clearance_verdict"),
                "bucket_risk": brain.get("bucket_risk"),
                "surface_concentration": brain.get("surface_concentration"),
                "surface_width": brain.get("surface_width"),
                "surface_runner_gap": brain.get("surface_runner_gap"),
                "surface_entropy": brain.get("surface_entropy"),
                "truth_audit_verdict": truth.get("audit_verdict"),
                "truth_bucket": truth.get("truth_bucket"),
                "bucket_error": truth.get("bucket_error"),
                "ladder_action": ladder.get("action"),
                "surface_status": ladder.get("surface_status"),
                "quote_status": ladder.get("quote_status"),
                "market_gap_buckets": ladder.get("market_gap_buckets") or [],
                "weather_trust_verdict": weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict"),
                "weather_source": weather.get("weather_source"),
                "weather_impact": weather.get("weather_impact"),
                "weather_impact_score": weather.get("weather_impact_score"),
                "cloud_signal": weather.get("cloud_signal"),
                "moisture_signal": weather.get("moisture_signal"),
                "wind_signal": weather.get("wind_signal"),
                "precip_signal": weather.get("precip_signal"),
                "brain_gaps": gaps,
                "primary_repair": primary_repair,
                "repair_actions": repairs,
                "why_this_bucket": brain.get("why_this_bucket"),
                "model_quality_only": True,
                "market_inputs_used": False,
                "strategy_inputs_used": False,
                "orders_sent": 0,
            }
        )

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(key=lambda row: (priority_order.get(str(row.get("priority")), 9), -int(row.get("repair_score") or 0), str(row.get("icao"))))
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    by_gap = Counter(gap for row in out_rows for gap in row.get("brain_gaps") or [])
    by_repair = Counter(str(row.get("primary_repair")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_gap_repair_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_priority": dict(by_priority),
            "by_brain_gap": dict(by_gap),
            "by_primary_repair": dict(by_repair),
            "p0_icaos": [row["icao"] for row in out_rows if row.get("priority") == "P0"],
            "p1_icaos": [row["icao"] for row in out_rows if row.get("priority") == "P1"],
            "top_repairs": [
                {
                    "priority": row.get("priority"),
                    "icao": row.get("icao"),
                    "repair": row.get("primary_repair"),
                    "gaps": row.get("brain_gaps"),
                    "score": row.get("repair_score"),
                }
                for row in out_rows[:12]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "brain_json": str(brain_json),
            "truth_audit_json": str(truth_audit_json),
            "bucket_ladder_health_json": str(bucket_ladder_health_json),
            "weather_impact_json": str(weather_impact_json),
            "heating_path_json": str(heating_path_json),
            "source_clearance_json": str(source_clearance_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Gap Repair Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **model-quality repair only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By priority: `{summary.get('by_priority')}`",
        f"- By gap: `{summary.get('by_brain_gap')}`",
        "",
        "| Priority | ICAO | Verdict | Primary | Confidence | Gaps | Repair |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {verdict} | {primary} | {confidence} | {gaps} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                verdict=row.get("brain_verdict"),
                primary=row.get("primary_bucket"),
                confidence=row.get("confidence"),
                gaps=", ".join(str(item) for item in row.get("brain_gaps") or []),
                repair=row.get("primary_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "repair_score",
    "icao",
    "city",
    "local_date",
    "brain_verdict",
    "primary_bucket",
    "runner_up_buckets",
    "runner_gap",
    "confidence",
    "core_confidence",
    "heating_path",
    "source_trust",
    "source_clearance_verdict",
    "bucket_risk",
    "surface_concentration",
    "surface_width",
    "surface_runner_gap",
    "surface_entropy",
    "truth_audit_verdict",
    "truth_bucket",
    "bucket_error",
    "ladder_action",
    "surface_status",
    "quote_status",
    "market_gap_buckets",
    "weather_trust_verdict",
    "weather_impact",
    "weather_impact_score",
    "cloud_signal",
    "moisture_signal",
    "wind_signal",
    "precip_signal",
    "brain_gaps",
    "primary_repair",
    "repair_actions",
    "why_this_bucket",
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
            flat["market_gap_buckets"] = ";".join(str(item) for item in row.get("market_gap_buckets") or [])
            flat["brain_gaps"] = ";".join(str(item) for item in row.get("brain_gaps") or [])
            flat["repair_actions"] = ";".join(str(item) for item in row.get("repair_actions") or [])
            writer.writerow(flat)


def run_weather_brain_gap_repair_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_gap_repair_board()
    summary = payload["summary"]
    print(
        "weather_brain_gap_repair_board "
        f"rows={summary['rows']} priorities={summary['by_priority']} "
        f"top={summary['top_repairs'][:3]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
