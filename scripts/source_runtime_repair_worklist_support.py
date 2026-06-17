from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ADVISORY_CONFLICT_CLASSES = {
    "advisory_taf_mapping_conflict",
    "advisory_nowcast_conflict",
    "candidate_for_advisory_downgrade",
    "grade_only_watch",
}
NON_HARD_GATES = {"", "advisory_watch", "source_clear"}
STALE_OBSERVATION_ISSUES = {
    "obs_signal_stale_over_25m",
    "obs_signal_stale_over_45m",
    "shadow_source_repair_obs_signal_stale_over_45m",
}
SOURCE_RELIABILITY_WORKLIST_FOLLOWUP_QUEUES = {
    "observed_source_split_replay",
    "post_peak_closeout_replay",
    "nocturnal_daymax_replay",
    "source_preference_review",
}
REPAIR_LANE_PREFIXES = (
    "integrity_critical_repair:",
    "stale_actual_repair:",
    "weak_runtime_source_repair:",
    "brain_source_block_registration:",
    "advisory_conflict_validation:",
    "source_c_evidence_upgrade:",
    "closeout_evidence_only:",
    "monitor_ok:",
)
REPAIR_LANE_PREFIX_VARIANTS = tuple(
    dict.fromkeys(
        prefix
        for raw_prefix in REPAIR_LANE_PREFIXES
        for prefix in (raw_prefix, raw_prefix.replace("_", " "))
    )
)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def artifact_freshness_detail(
    payload: Mapping[str, Any],
    *,
    path: Path,
    now: datetime,
    stale_after_min: float,
) -> dict[str, Any]:
    generated_at = parse_dt(
        payload.get("generated_at_utc") or payload.get("generated_at") or payload.get("updated_at_utc")
    )
    if generated_at is None:
        return {
            "path": str(path),
            "generated_at_utc": None,
            "age_min": None,
            "status": "missing",
        }
    age_min = round(max((now - generated_at).total_seconds(), 0.0) / 60.0, 2)
    status = "stale" if age_min > stale_after_min else "fresh"
    return {
        "path": str(path),
        "generated_at_utc": generated_at.isoformat(),
        "age_min": age_min,
        "status": status,
    }


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").replace(";", "|").split("|") if item}


def merged_flags(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        out |= split_flags(value)
    return out


def is_hard_gate(value: Any) -> bool:
    return str(value or "") == "source_repair_required"


def choose_normalized_source(
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    response_gate = str((source_response or {}).get("brain_gate_recommendation") or "")
    resolution_gate = str((source_resolution or {}).get("brain_gate_recommendation") or "")
    if response_gate in NON_HARD_GATES and is_hard_gate(resolution_gate):
        return source_response
    if resolution_gate in NON_HARD_GATES and is_hard_gate(response_gate):
        return source_resolution
    return source_resolution or source_response


def normalized_conflict_class(
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
) -> str:
    preferred = choose_normalized_source(source_response, source_resolution)
    if preferred is source_resolution:
        return str((source_resolution or {}).get("conflict_class") or (source_response or {}).get("source_conflict_class") or "")
    return str((source_response or {}).get("source_conflict_class") or (source_resolution or {}).get("conflict_class") or "")


def normalized_gate(
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
) -> str:
    preferred = choose_normalized_source(source_response, source_resolution)
    if preferred is source_resolution:
        return str((source_resolution or {}).get("brain_gate_recommendation") or (source_response or {}).get("brain_gate_recommendation") or "")
    return str((source_response or {}).get("brain_gate_recommendation") or (source_resolution or {}).get("brain_gate_recommendation") or "")


def effective_runtime_grade(
    source_response: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
) -> str:
    preferred = choose_normalized_source(source_response, source_resolution)
    normalized = str((preferred or {}).get("effective_brain_grade") or "").upper()
    if normalized in {"A", "B", "C", "D", "F"}:
        return normalized
    normalized = str(
        (source_resolution or {}).get("effective_brain_grade")
        or (source_response or {}).get("effective_brain_grade")
        or ""
    ).upper()
    if normalized in {"A", "B", "C", "D", "F"}:
        return normalized
    issues = split_flags((source_response or {}).get("issues") or (city_passport or {}).get("source_issues"))
    raw_grade = str(
        (source_response or {}).get("source_grade")
        or (city_passport or {}).get("source_grade")
        or ""
    ).upper()
    if "weak_source_grade_D_obs_support_advisory" in issues and "weak_source_grade_D_live_block" not in issues:
        return "C"
    return raw_grade


def hard_icaos(payload: Mapping[str, Any]) -> set[str]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return {str(item).upper() for item in summary.get("hard_source_icaos") or [] if item}


def cleared_to_watch_icaos(payload: Mapping[str, Any]) -> set[str]:
    cleared: set[str] = set()
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        verdict = str(row.get("clearance_verdict") or "")
        if icao and verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
            cleared.add(icao)
    return cleared


def should_keep_cleared_city_active(
    icao: str,
    *,
    cleared: set[str],
    source_response: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
    hard_set: set[str],
) -> bool:
    if icao not in cleared:
        return True
    if icao in hard_set:
        return True
    issues = split_flags((source_response or {}).get("issues") or (city_passport or {}).get("source_issues"))
    status = str((source_response or {}).get("status") or "")
    obs_age = safe_float((source_response or {}).get("fastest_obs_age_min") or (city_passport or {}).get("fastest_obs_age_min"))
    grade = effective_runtime_grade(source_response, city_passport, source_resolution)
    if status == "critical":
        return True
    if obs_age is not None and obs_age >= 45:
        return True
    if grade in {"D", "F"}:
        return True
    if any(
        item in issues
        for item in {
            "city_qc_stale_over_90m",
            "shadow_source_repair_obs_signal_stale_over_45m",
            "shadow_source_repair_weak_source_grade_D",
            "weak_source_grade_D_live_block",
        }
    ):
        return True
    return False


def weather_brain_source_block_rows(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        lane = str(row.get("diagnostic_lane") or "")
        source_trust = str(row.get("source_trust") or "")
        if not icao:
            continue
        if lane == "source_blocks_brain" or source_trust == "source_repair_required":
            out[icao] = row
    return out


def weather_brain_gap_source_block_rows(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        priority = str(row.get("priority") or "").upper()
        gaps = split_flags(row.get("brain_gaps"))
        primary_repair = str(row.get("primary_repair") or "")
        source_trust = str(row.get("source_trust") or "")
        if not icao or priority not in {"P0", "P1"}:
            continue
        if (
            {"source_blocks_brain", "nowcast_or_source_conflict_blocks_brain"} & gaps
            or primary_repair in {
                "repair_or_clear_source_before_model_judgment",
                "resolve_nowcast_or_source_conflict_before_bucket_judgment",
            }
            or source_trust == "source_repair_required"
        ):
            out[icao] = row
    return out


def source_reliability_followup_icaos(payload: Mapping[str, Any]) -> set[str]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    queue = summary.get("source_repair_priority_queue")
    if not isinstance(queue, list):
        return set()
    out: set[str] = set()
    for row in queue:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").upper()
        repair_queue = str(row.get("repair_queue") or "")
        if icao and repair_queue in SOURCE_RELIABILITY_WORKLIST_FOLLOWUP_QUEUES:
            out.add(icao)
    return out


def strip_repair_lane_prefix(text: str) -> str:
    normalized = str(text or "").strip()
    changed = True
    while normalized and changed:
        changed = False
        lowered = normalized.lower()
        for prefix in REPAIR_LANE_PREFIX_VARIANTS:
            if lowered.startswith(prefix):
                normalized = normalized[len(prefix):].strip()
                changed = True
                break
    return normalized


def fresh_observed_source_preference_advisory(
    *,
    reliability_root_cause: str,
    conflict_class: str,
    obs_age: float | None,
    issues: set[str],
) -> bool:
    return (
        reliability_root_cause == "observed_source_preference_conflict"
        and conflict_class in ADVISORY_CONFLICT_CLASSES
        and obs_age is not None
        and obs_age < 20.0
        and "obs_signal_stale_over_25m" not in issues
        and "obs_signal_stale_over_45m" not in issues
        and "shadow_source_repair_obs_signal_stale_over_45m" not in issues
    )


def fresh_stale_primary_advisory_watch(
    *,
    reliability_root_cause: str,
    conflict_class: str,
    gate: str,
    effective_grade: str,
    obs_age: float | None,
    issues: set[str],
    flags: set[str],
    source_reliability: Mapping[str, Any] | None,
) -> bool:
    lane_exposure_state = str((source_reliability or {}).get("current_lane_exposure_state") or "").strip()
    flow_block_type = str((source_reliability or {}).get("current_flow_block_type") or "").strip()
    alert_scope = str((source_reliability or {}).get("source_alert_scope") or "").strip()
    resolution_class = str((source_reliability or {}).get("resolution_class") or "").strip()
    replay_priority = str((source_reliability or {}).get("source_replay_priority") or "").strip()
    return (
        reliability_root_cause == "stale_observation"
        and conflict_class in ADVISORY_CONFLICT_CLASSES
        and gate in NON_HARD_GATES
        and effective_grade == "C"
        and obs_age is not None
        and obs_age < 20.0
        and "stale_metar" in flags
        and not (issues & STALE_OBSERVATION_ISSUES)
        and "weak_source_grade_D_live_block" not in issues
        and "shadow_source_repair_weak_source_grade_D" not in issues
        and flow_block_type in {"bootstrap_or_watch", "source_context_replay", "timing_or_truth_wait"}
        and lane_exposure_state in {"strict_blocked_by_timing", "strict_blocked_by_gate_or_policy", "no_current_lane_exposure"}
        and alert_scope == "watch_or_advisory_no_hard_source"
        and resolution_class == "source_preference_review_ready"
        and replay_priority == "watch"
    )


def should_deweight_stale_observation_issues(
    *,
    source_response: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    conflict_class: str,
    gate: str,
    effective_grade: str,
    reliability_root_cause: str,
) -> bool:
    response_issues = split_flags((source_response or {}).get("issues"))
    obs_age = safe_float((source_response or {}).get("fastest_obs_age_min") or (city_passport or {}).get("fastest_obs_age_min"))
    return (
        reliability_root_cause != "stale_observation"
        and obs_age is not None
        and obs_age < 20.0
        and gate in NON_HARD_GATES
        and conflict_class != "hard_source_conflict"
        and effective_grade in {"A", "B", "C"}
        and not (response_issues & STALE_OBSERVATION_ISSUES)
    )


def repair_lane(
    source_response: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    p0_row: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None = None,
    brain_source_block: Mapping[str, Any] | None = None,
    source_reliability: Mapping[str, Any] | None = None,
) -> str:
    preferred = choose_normalized_source(source_response, source_resolution)
    has_runtime_response = bool(source_response)
    preferred_issues = (preferred or {}).get("issues") if preferred is not None else None
    issues = merged_flags(
        preferred_issues if preferred_issues not in (None, "") else (source_response or {}).get("issues") if preferred is None else (city_passport or {}).get("source_issues"),
        (source_reliability or {}).get("source_issues"),
    )
    flags = merged_flags(
        (source_response or {}).get("source_flags"),
        (source_reliability or {}).get("source_flags"),
    )
    preferred_status = (preferred or {}).get("status") if preferred is not None else None
    status = str(preferred_status if preferred_status not in (None, "") else (source_response or {}).get("status") if preferred is None else "")
    source_grade = effective_runtime_grade(source_response, city_passport, source_resolution)
    conflict_class = normalized_conflict_class(source_response, source_resolution)
    gate = normalized_gate(source_response, source_resolution)
    p0_runtime_grade = str((p0_row or {}).get("runtime_source_grade") or "").upper()
    obs_age = safe_float((source_response or {}).get("fastest_obs_age_min") or (city_passport or {}).get("fastest_obs_age_min"))
    reliability_root_cause = str((source_reliability or {}).get("root_cause") or "")
    if should_deweight_stale_observation_issues(
        source_response=source_response,
        city_passport=city_passport,
        conflict_class=conflict_class,
        gate=gate,
        effective_grade=source_grade,
        reliability_root_cause=reliability_root_cause,
    ):
        issues -= STALE_OBSERVATION_ISSUES
    source_preference_advisory = fresh_observed_source_preference_advisory(
        reliability_root_cause=reliability_root_cause,
        conflict_class=conflict_class,
        obs_age=obs_age,
        issues=issues,
    )
    stale_primary_advisory_watch = fresh_stale_primary_advisory_watch(
        reliability_root_cause=reliability_root_cause,
        conflict_class=conflict_class,
        gate=gate,
        effective_grade=source_grade,
        obs_age=obs_age,
        issues=issues,
        flags=flags,
        source_reliability=source_reliability,
    )
    if status == "critical" or "city_qc_stale_over_90m" in issues:
        return "integrity_critical_repair"
    if obs_age is not None and obs_age >= 45:
        return "stale_actual_repair"
    if (
        (reliability_root_cause == "stale_observation" and not source_preference_advisory and not stale_primary_advisory_watch)
        or (
            not source_preference_advisory
            and not stale_primary_advisory_watch
            and "stale_metar" in flags
            and (
                "obs_signal_stale_over_25m" in issues
                or "obs_signal_stale_over_45m" in issues
                or "shadow_source_repair_obs_signal_stale_over_45m" in issues
            )
        )
    ):
        return "stale_actual_repair"
    if "weak_source_grade_D_obs_support_advisory" in issues and "weak_source_grade_D_live_block" not in issues:
        return "advisory_conflict_validation"
    if (
        reliability_root_cause == "taf_context_bypass_recorded"
        and source_grade == "C"
        and "weak_source_grade_D_live_block" not in issues
        and conflict_class == "hard_source_conflict"
    ):
        return "source_c_evidence_upgrade"
    if conflict_class in ADVISORY_CONFLICT_CLASSES:
        return "advisory_conflict_validation"
    if conflict_class == "late_context_conflict_watch":
        return "monitor_ok"
    if gate == "source_repair_required" or source_grade in {"D", "F"} or "weak_source_grade_D_live_block" in issues or "shadow_source_repair_weak_source_grade_D" in issues:
        return "weak_runtime_source_repair"
    if "source_conflict" in issues or "nowcast_conflict_advisory" in issues or "taf_conflict_advisory" in issues:
        return "advisory_conflict_validation"
    if source_grade == "C" or "medium_source_grade_C" in issues or "medium_source_grade_C_advisory" in issues:
        return "source_c_evidence_upgrade"
    if p0_runtime_grade in {"D", "F"} and not has_runtime_response:
        return "weak_runtime_source_repair"
    if brain_source_block:
        brain_grade = str(brain_source_block.get("source_grade") or "").upper()
        if brain_grade in {"D", "F"}:
            return "weak_runtime_source_repair"
        return "brain_source_block_registration"
    if "closeout_mode_active" in issues:
        return "closeout_evidence_only"
    return "monitor_ok"


def repair_checks(lane: str) -> list[str]:
    if lane == "integrity_critical_repair":
        return [
            "refresh source_response_integrity_audit",
            "verify fastest_obs_age_min < 20m",
            "verify city_qc_age_min < 45m",
            "ensure no critical status for 3 consecutive cycles",
        ]
    if lane == "stale_actual_repair":
        return [
            "refresh METAR/WU actual fact stream",
            "confirm day_max/current actual bucket updates",
            "ensure fastest_obs_age_min < 20m for 3 consecutive cycles",
        ]
    if lane == "weak_runtime_source_repair":
        return [
            "compare WU settlement fact against METAR/nearby source",
            "refresh stale actual feed and remove grade D runtime condition",
            "keep money blocked until runtime source grade is A/B",
        ]
    if lane == "brain_source_block_registration":
        return [
            "register weather brain source block in runtime repair worklist",
            "refresh source_response_integrity_audit for this ICAO",
            "classify the live source grade before clearing brain decisions",
        ]
    if lane == "advisory_conflict_validation":
        return [
            "log advisory conflict for repeated cycles",
            "prove actual bucket and quote ladder remain coherent",
            "downgrade advisory only if it does not alter settlement bucket",
        ]
    if lane == "source_c_evidence_upgrade":
        return [
            "collect closeout/evidence for this city",
            "confirm source C is advisory, not settlement mismatch",
            "promote only after repeated A/B-like behavior or clean closeout",
        ]
    if lane == "closeout_evidence_only":
        return [
            "collect settlement closeout",
            "keep as watch/shadow until closeout proof is written",
        ]
    return ["monitor normally; no source repair action"]


def exit_criteria(lane: str) -> list[str]:
    common = [
        "source passport stays contract_ok",
        "settlement_match_status is match",
        "hard_source_icaos does not contain city",
    ]
    if lane == "integrity_critical_repair":
        return [*common, "source_response status is warning/ok, not critical", "city_qc_age_min < 45m", "fastest_obs_age_min < 20m"]
    if lane == "stale_actual_repair":
        return [*common, "fastest_obs_age_min < 20m", "actual bucket scanned"]
    if lane == "weak_runtime_source_repair":
        return [*common, "runtime/source_response source_grade is A/B", "no stale METAR/obs issue"]
    if lane == "brain_source_block_registration":
        return [*common, "source_response row exists for this ICAO", "brain source_trust no longer requires repair"]
    if lane == "advisory_conflict_validation":
        return [*common, "advisory remains non-hard for repeated cycles", "no bucket/settlement disagreement"]
    if lane == "source_c_evidence_upgrade":
        return [*common, "source grade improves to B or city has clean closeout proof"]
    if lane == "closeout_evidence_only":
        return [*common, "closeout row is written for the current market"]
    return common


def money_policy(lane: str) -> str:
    if lane in {"monitor_ok", "closeout_evidence_only"}:
        return "watch/shadow only until money ladder has forward evidence"
    return "money blocked until repair exit criteria pass"


def advisory_shadow_watch_only(source_reliability: Mapping[str, Any] | None, lane: str) -> bool:
    if lane != "advisory_conflict_validation" or not isinstance(source_reliability, Mapping):
        return False
    flow_block_type = str(source_reliability.get("current_flow_block_type") or "").strip()
    lane_exposure_state = str(source_reliability.get("current_lane_exposure_state") or "").strip()
    replay_priority = str(source_reliability.get("source_replay_priority") or "").strip()
    alert_scope = str(source_reliability.get("source_alert_scope") or "").strip()
    resolution_class = str(source_reliability.get("resolution_class") or "").strip()
    active_lane_exposure = bool(source_reliability.get("active_lane_exposure"))
    return (
        flow_block_type in {"source_context_replay", "timing_or_truth_wait", "bootstrap_or_watch"}
        and lane_exposure_state in {"no_current_lane_exposure", "strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}
        and replay_priority == "watch"
        and alert_scope == "watch_or_advisory_no_hard_source"
        and resolution_class in {"source_preference_review_ready", "timing_wait", "policy_or_shadow_wait", ""}
        and not active_lane_exposure
    )


def preferred_runtime_repair_step(source_reliability: Mapping[str, Any] | None) -> str | None:
    if not isinstance(source_reliability, Mapping):
        return None
    runtime_repair_status = str(source_reliability.get("runtime_repair_status") or "").strip()
    next_action = strip_repair_lane_prefix(str(
        source_reliability.get("runtime_repair_next_action")
        or source_reliability.get("next_action")
        or ""
    ))
    if runtime_repair_status in {
        "collecting_clean_samples",
        "repair_ready_to_clear_to_watch",
        "evidence_ready_for_review",
    } and next_action:
        return next_action.replace("_", " ")
    recommended = strip_repair_lane_prefix(str(source_reliability.get("recommended_action") or ""))
    if recommended:
        return recommended
    if next_action:
        return next_action.replace("_", " ")
    return None


def advisory_shadow_watch_step(source_reliability: Mapping[str, Any] | None) -> str:
    if not isinstance(source_reliability, Mapping):
        return "keep advisory source replay in watch/shadow mode until active money-lane exposure returns"
    lane_exposure_state = str(source_reliability.get("current_lane_exposure_state") or "").strip()
    flow_block_type = str(source_reliability.get("current_flow_block_type") or "").strip()
    if lane_exposure_state == "strict_blocked_by_timing" or flow_block_type == "timing_or_truth_wait":
        return "keep advisory source replay in watch/shadow mode until fresh in-window timing context returns"
    if lane_exposure_state == "strict_blocked_by_gate_or_policy":
        return "keep advisory source replay in watch/shadow mode until gate/policy blockers clear for the active lane"
    return "keep advisory source replay in watch/shadow mode until active money-lane exposure returns"


def effective_repair_checks(lane: str, source_reliability: Mapping[str, Any] | None = None) -> list[str]:
    checks = list(repair_checks(lane))
    preferred = preferred_runtime_repair_step(source_reliability)
    flow_block_type = str((source_reliability or {}).get("current_flow_block_type") or "")
    if preferred and preferred not in checks and (
        lane in {"stale_actual_repair", "weak_runtime_source_repair", "advisory_conflict_validation", "source_c_evidence_upgrade"}
        or (
            lane == "monitor_ok"
            and flow_block_type in {"source_context_replay", "regime_replay_with_timing_context", "closeout_replay", "bootstrap_or_watch"}
        )
    ):
        checks.insert(0, preferred)
    return checks


def normalized_runtime_issues(
    issues: set[str],
    *,
    source_response: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    reliability_root_cause: str,
    lane: str,
    conflict_class: str,
    gate: str,
    effective_grade: str,
) -> set[str]:
    out = set(issues)
    downgraded_conflict = conflict_class in ADVISORY_CONFLICT_CLASSES or conflict_class == "late_context_conflict_watch"
    if lane == "monitor_ok" or downgraded_conflict or gate in NON_HARD_GATES or effective_grade in {"A", "B", "C"}:
        out.discard("weak_source_grade_D_live_block")
        out.discard("shadow_source_repair_weak_source_grade_D")
    if conflict_class != "hard_source_conflict" and gate != "source_repair_required":
        out.discard("source_conflict")
    if should_deweight_stale_observation_issues(
        source_response=source_response,
        city_passport=city_passport,
        conflict_class=conflict_class,
        gate=gate,
        effective_grade=effective_grade,
        reliability_root_cause=reliability_root_cause,
    ):
        out -= STALE_OBSERVATION_ISSUES
    return out


def normalized_runtime_flags(
    flags: set[str],
    *,
    source_response: Mapping[str, Any] | None,
    conflict_class: str,
    gate: str,
    effective_grade: str,
) -> set[str]:
    response_flags = split_flags((source_response or {}).get("source_flags"))
    if response_flags and conflict_class != "hard_source_conflict" and gate in NON_HARD_GATES and effective_grade in {"A", "B", "C"}:
        return response_flags
    return set(flags)


def build_row(
    icao: str,
    source_response: Mapping[str, Any] | None,
    source_passport: Mapping[str, Any] | None,
    city_passport: Mapping[str, Any] | None,
    p0_row: Mapping[str, Any] | None,
    hard_set: set[str],
    source_resolution: Mapping[str, Any] | None = None,
    brain_source_block: Mapping[str, Any] | None = None,
    source_reliability: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    lane = repair_lane(
        source_response,
        city_passport,
        p0_row,
        source_resolution,
        brain_source_block,
        source_reliability,
    )
    checks = effective_repair_checks(lane, source_reliability)
    preferred_brain_next_action = preferred_runtime_repair_step(source_reliability)
    shadow_watch_only = advisory_shadow_watch_only(source_reliability, lane)
    raw_issues = merged_flags(
        (source_response or {}).get("issues") or (city_passport or {}).get("source_issues"),
        (source_reliability or {}).get("source_issues"),
    )
    raw_source_flags = merged_flags(
        (source_response or {}).get("source_flags"),
        (source_reliability or {}).get("source_flags"),
    )
    effective_grade = effective_runtime_grade(source_response, city_passport, source_resolution)
    conflict_class = normalized_conflict_class(source_response, source_resolution)
    gate = normalized_gate(source_response, source_resolution)
    issues = normalized_runtime_issues(
        raw_issues,
        source_response=source_response,
        city_passport=city_passport,
        reliability_root_cause=str((source_reliability or {}).get("root_cause") or ""),
        lane=lane,
        conflict_class=conflict_class,
        gate=gate,
        effective_grade=effective_grade,
    )
    source_flags = normalized_runtime_flags(
        raw_source_flags,
        source_response=source_response,
        conflict_class=conflict_class,
        gate=gate,
        effective_grade=effective_grade,
    )
    city = (
        (city_passport or {}).get("city")
        or (source_response or {}).get("city")
        or (source_passport or {}).get("city")
        or (p0_row or {}).get("city")
        or (brain_source_block or {}).get("city")
        or icao
    )
    inherited_priority = str((brain_source_block or {}).get("priority") or "").upper()
    if lane == "integrity_critical_repair":
        priority = "P0"
    elif lane in {"stale_actual_repair", "weak_runtime_source_repair"}:
        priority = "P1"
    elif inherited_priority in {"P0", "P1"}:
        priority = inherited_priority
    else:
        priority = "P2"
    next_action_text = advisory_shadow_watch_step(source_reliability) if shadow_watch_only else checks[0]
    return {
        "icao": icao,
        "city": city,
        "repair_lane": lane,
        "priority": priority,
        "source_response_status": (source_response or {}).get("status"),
        "runtime_source_grade": (source_response or {}).get("source_grade") or (p0_row or {}).get("runtime_source_grade"),
        "effective_brain_grade": effective_grade,
        "source_conflict_class": conflict_class,
        "brain_gate_recommendation": gate,
        "brain_gate_reason": (source_resolution or {}).get("brain_gate_reason") or (source_response or {}).get("brain_gate_reason"),
        "brain_source_grade": (brain_source_block or {}).get("source_grade"),
        "brain_source_severity": (brain_source_block or {}).get("severity"),
        "passport_source_grade": (source_passport or {}).get("source_grade"),
        "passport_source_status": (source_passport or {}).get("source_status"),
        "settlement_match_status": (source_passport or {}).get("settlement_match_status") or (p0_row or {}).get("settlement_match_status"),
        "fastest_obs_age_min": (source_response or {}).get("fastest_obs_age_min") or (city_passport or {}).get("fastest_obs_age_min"),
        "city_qc_age_min": (source_response or {}).get("city_qc_age_min"),
        "hard_source_live_blocked": icao in hard_set,
        "source_flags": sorted(source_flags),
        "issues": sorted(issues),
        "repair_checks": checks,
        "exit_criteria": exit_criteria(lane),
        "money_policy": (
            "watch/shadow only while source replay stays advisory and inactive for the money lane"
            if shadow_watch_only
            else money_policy(lane)
        ),
        "money_lane_blocked": not shadow_watch_only and money_policy(lane).startswith("money blocked"),
        "shadow_watch_only": shadow_watch_only,
        "next_action": f"{lane}: {next_action_text}",
        "weather_brain_root_cause": (source_reliability or {}).get("root_cause"),
        "weather_brain_diagnostic_class": (source_reliability or {}).get("hard_source_diagnostic_class"),
        "weather_brain_recommended_action": (source_reliability or {}).get("recommended_action"),
        "weather_brain_next_action": preferred_brain_next_action or (source_reliability or {}).get("next_action"),
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_lane = Counter(str(row.get("repair_lane")) for row in out_rows)
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    by_root_cause = Counter(
        str(row.get("weather_brain_root_cause"))
        for row in out_rows
        if str(row.get("weather_brain_root_cause") or "")
    )
    good = [row for row in out_rows if row.get("repair_lane") == "monitor_ok"]
    money_blocked = [row for row in out_rows if bool(row.get("money_lane_blocked"))]
    repair_rows = [row for row in out_rows if row.get("repair_lane") != "monitor_ok"]
    advisory_rows = [row for row in repair_rows if row.get("repair_lane") == "advisory_conflict_validation"]
    advisory_shadow_watch_rows = [
        row
        for row in advisory_rows
        if str(row.get("money_policy") or "").startswith("watch/shadow only while source replay stays advisory")
    ]
    true_runtime_rows = [
        row
        for row in repair_rows
        if row.get("repair_lane") not in {"advisory_conflict_validation", "closeout_evidence_only"}
    ]
    current_priority_focus = [
        {
            "icao": row.get("icao"),
            "repair_lane": row.get("repair_lane"),
            "root_cause": row.get("weather_brain_root_cause"),
            "next_action": row.get("next_action"),
        }
        for row in repair_rows
        if not bool(row.get("shadow_watch_only")) and row.get("repair_lane") != "closeout_evidence_only"
    ][:3]
    if not current_priority_focus:
        current_priority_focus = [
            {
                "icao": row.get("icao"),
                "repair_lane": row.get("repair_lane"),
                "root_cause": row.get("weather_brain_root_cause"),
                "next_action": row.get("next_action"),
            }
            for row in repair_rows[:3]
        ]
    return {
        "rows": len(out_rows),
        "by_repair_lane": dict(by_lane),
        "by_priority": dict(by_priority),
        "by_weather_brain_root_cause": dict(by_root_cause),
        "monitor_ok": len(good),
        "money_blocked_until_repaired": len(money_blocked),
        "repair_icaos": [row.get("icao") for row in out_rows if row.get("repair_lane") != "monitor_ok"],
        "true_runtime_repair_rows": len(true_runtime_rows),
        "true_runtime_repair_icaos": [row.get("icao") for row in true_runtime_rows],
        "advisory_validation_rows": len(advisory_rows),
        "advisory_validation_icaos": [row.get("icao") for row in advisory_rows],
        "advisory_shadow_watch_rows": len(advisory_shadow_watch_rows),
        "advisory_shadow_watch_icaos": [row.get("icao") for row in advisory_shadow_watch_rows],
        "current_priority_focus": current_priority_focus,
    }


def build_payload(
    *,
    source_response_json: Path,
    source_passport_json: Path,
    city_passport_json: Path,
    hard_source_json: Path,
    p0_json: Path,
    clearance_json: Path,
    brain_drilldown_json: Path,
    brain_gap_json: Path,
    source_conflict_resolution_json: Path,
    weather_brain_source_reliability_json: Path,
    watch_icaos: set[str],
    generated_at_utc: str,
    now_utc_fn,
    good_obs_max_min: float,
    good_qc_max_min: float,
) -> dict[str, Any]:
    payload_generated_at = generated_at_utc or now_utc_fn()
    now = parse_dt(payload_generated_at) or datetime.now(timezone.utc)
    source_response_payload = read_json(source_response_json)
    source_passport_payload = read_json(source_passport_json)
    city_passport_payload = read_json(city_passport_json)
    p0_payload = read_json(p0_json)
    source_resolution_payload = read_json(source_conflict_resolution_json)
    source_reliability_payload = read_json(weather_brain_source_reliability_json)
    hard_source_payload = read_json(hard_source_json)
    clearance_payload = read_json(clearance_json)
    brain_drilldown_payload = read_json(brain_drilldown_json)
    brain_gap_payload = read_json(brain_gap_json)

    source_response = by_icao(source_response_payload)
    source_passport = by_icao(source_passport_payload)
    city_passport = by_icao(city_passport_payload)
    p0_rows = by_icao(p0_payload)
    source_resolution = by_icao(source_resolution_payload)
    source_reliability = by_icao(source_reliability_payload)
    source_reliability_followups = source_reliability_followup_icaos(source_reliability_payload)
    hard_set = hard_icaos(hard_source_payload)
    cleared = cleared_to_watch_icaos(clearance_payload)
    brain_source_blocks = weather_brain_source_block_rows(brain_drilldown_payload)
    brain_gap_source_blocks = weather_brain_gap_source_block_rows(brain_gap_payload)
    active_source_repair_icaos: set[str] = set(hard_set)
    for icao in set(source_response) | set(source_resolution):
        gate = normalized_gate(source_response.get(icao), source_resolution.get(icao))
        conflict_class = normalized_conflict_class(source_response.get(icao), source_resolution.get(icao))
        if gate == "source_repair_required" or conflict_class == "hard_source_conflict":
            active_source_repair_icaos.add(icao)
    requested_icaos = sorted(
        set(watch_icaos)
        | set(brain_source_blocks)
        | set(brain_gap_source_blocks)
        | active_source_repair_icaos
        | source_reliability_followups
    )
    icaos: list[str] = []
    for icao in requested_icaos:
        if not should_keep_cleared_city_active(
            icao,
            cleared=cleared,
            source_response=source_response.get(icao),
            city_passport=city_passport.get(icao),
            source_resolution=source_resolution.get(icao),
            hard_set=hard_set,
        ):
            continue
        icaos.append(icao)
    out_rows = [
        build_row(
            icao,
            source_response.get(icao),
            source_passport.get(icao),
            city_passport.get(icao),
            p0_rows.get(icao),
            hard_set,
            source_resolution.get(icao),
            brain_source_blocks.get(icao) or brain_gap_source_blocks.get(icao),
            source_reliability.get(icao)
            if (
                source_response.get(icao) is not None
                or source_resolution.get(icao) is not None
                or (brain_source_blocks.get(icao) or brain_gap_source_blocks.get(icao)) is not None
                or source_reliability.get(icao) is not None
            )
            else None,
        )
        for icao in icaos
    ]
    out_rows.sort(key=lambda row: (str(row.get("priority")), str(row.get("repair_lane")), str(row.get("icao"))))
    artifact_freshness = {
        "source_response_integrity_audit": artifact_freshness_detail(
            source_response_payload,
            path=source_response_json,
            now=now,
            stale_after_min=180.0,
        ),
        "city_passport_matrix": artifact_freshness_detail(
            city_passport_payload,
            path=city_passport_json,
            now=now,
            stale_after_min=240.0,
        ),
        "source_passport_backfill": artifact_freshness_detail(
            source_passport_payload,
            path=source_passport_json,
            now=now,
            stale_after_min=240.0,
        ),
    }
    stale_upstream_inputs = sorted(
        name for name, detail in artifact_freshness.items() if str(detail.get("status") or "") == "stale"
    )
    missing_upstream_inputs = sorted(
        name for name, detail in artifact_freshness.items() if str(detail.get("status") or "") == "missing"
    )
    snapshot_status = "fresh"
    if stale_upstream_inputs:
        snapshot_status = "stale"
    elif missing_upstream_inputs:
        snapshot_status = "incomplete"
    return {
        "schema_version": 1,
        "generated_at_utc": payload_generated_at,
        "mode": "source_runtime_repair_worklist",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            **summarize(out_rows),
            "snapshot_status": snapshot_status,
            "stale_upstream_inputs": stale_upstream_inputs,
            "missing_upstream_inputs": missing_upstream_inputs,
        },
        "rows": out_rows,
        "thresholds": {
            "good_obs_max_min": good_obs_max_min,
            "good_qc_max_min": good_qc_max_min,
            "watch_icaos": sorted(requested_icaos),
            "active_repair_icaos": sorted(icaos),
            "true_runtime_repair_icaos": sorted(
                str(row.get("icao") or "")
                for row in out_rows
                if row.get("repair_lane") not in {"monitor_ok", "advisory_conflict_validation"}
            ),
            "advisory_validation_icaos": sorted(
                str(row.get("icao") or "")
                for row in out_rows
                if row.get("repair_lane") == "advisory_conflict_validation"
            ),
            "source_reliability_followup_icaos": sorted(source_reliability_followups),
            "artifact_freshness": artifact_freshness,
            "cleared_to_watch_icaos": sorted(cleared & set(requested_icaos)),
            "brain_source_block_icaos": sorted(set(brain_source_blocks) | set(brain_gap_source_blocks)),
        },
        "source_paths": {
            "source_response_json": str(source_response_json),
            "source_passport_json": str(source_passport_json),
            "city_passport_json": str(city_passport_json),
            "hard_source_json": str(hard_source_json),
            "p0_json": str(p0_json),
            "clearance_json": str(clearance_json),
            "brain_drilldown_json": str(brain_drilldown_json),
            "brain_gap_json": str(brain_gap_json),
            "source_conflict_resolution_json": str(source_conflict_resolution_json),
            "weather_brain_source_reliability_json": str(weather_brain_source_reliability_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Runtime Repair Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only source repair**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By repair lane: `{s.get('by_repair_lane')}`",
        f"- Money blocked until repaired: **{s.get('money_blocked_until_repaired')}**",
        f"- Upstream snapshot status: **{s.get('snapshot_status')}**",
        f"- Stale upstream inputs: `{s.get('stale_upstream_inputs')}`",
        f"- Repair ICAOs: `{s.get('repair_icaos')}`",
        "",
        "| Priority | ICAO | City | Lane | Runtime grade | Passport | Obs age | QC age | Money policy | Next action |",
        "|---|---:|---|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {city} | {lane} | {runtime_grade} | {passport_grade}/{passport_status}/{settlement} | {obs} | {qc} | {money} | {action} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                city=row.get("city"),
                lane=row.get("repair_lane"),
                runtime_grade=row.get("runtime_source_grade"),
                passport_grade=row.get("passport_source_grade"),
                passport_status=row.get("passport_source_status"),
                settlement=row.get("settlement_match_status"),
                obs=row.get("fastest_obs_age_min"),
                qc=row.get("city_qc_age_min"),
                money=row.get("money_policy"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "priority",
        "icao",
        "city",
        "repair_lane",
        "source_response_status",
        "runtime_source_grade",
        "effective_brain_grade",
        "source_conflict_class",
        "brain_gate_recommendation",
        "brain_gate_reason",
        "brain_source_grade",
        "brain_source_severity",
        "passport_source_grade",
        "passport_source_status",
        "settlement_match_status",
        "fastest_obs_age_min",
        "city_qc_age_min",
        "hard_source_live_blocked",
        "money_policy",
        "next_action",
        "issues",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) if field != "issues" else ";".join(row.get("issues") or []) for field in fields})
