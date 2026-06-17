"""Candidate collection helpers for the source reliability drilldown board.

These helpers keep the entry script smaller without changing the drilldown
board's runtime behavior, policies, or output contract.
"""

from __future__ import annotations

from typing import Any, Mapping


GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS = {
    "repair source/runtime before clearing",
    "refresh METAR/WU actual fact stream",
}

GENERIC_RUNTIME_PROGRESS_NEXT_ACTIONS = {
    "refresh METAR/WU actual fact stream",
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


def _strip_repair_lane_prefix(text: str) -> str:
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


def _candidate_with_current_response(
    row: Mapping[str, Any],
    response: Mapping[str, Any] | None,
) -> dict[str, Any]:
    merged = dict(row)
    if not response:
        return merged

    response_source = response.get("primary_observed_source") or response.get("fastest_obs_source")
    response_grade = response.get("effective_brain_grade") or response.get("source_grade")
    merged.update(
        {
            "source_name": response_source or merged.get("source_name") or "unknown",
            "brain_gate_recommendation": response.get("brain_gate_recommendation")
            or merged.get("brain_gate_recommendation"),
            "source_conflict_class": response.get("source_conflict_class")
            or merged.get("source_conflict_class"),
            "reliability_score": response.get("source_reliability_score")
            if response.get("source_reliability_score") not in (None, "")
            else merged.get("reliability_score"),
            "effective_grade": response_grade or merged.get("effective_grade"),
            "source_flags": response.get("source_flags") or merged.get("source_flags"),
            "issues": response.get("issues") or merged.get("issues"),
            "freshest_source": response.get("fastest_obs_source") or merged.get("freshest_source"),
            "freshest_age_min": response.get("fastest_obs_age_min")
            if response.get("fastest_obs_age_min") not in (None, "")
            else merged.get("freshest_age_min"),
            "metar_age_min": response.get("metar_age_min")
            if response.get("metar_age_min") not in (None, "")
            else merged.get("metar_age_min"),
            "wu_age_min": response.get("wu_age_min")
            if response.get("wu_age_min") not in (None, "")
            else merged.get("wu_age_min"),
            "pws_age_min": response.get("pws_age_min")
            if response.get("pws_age_min") not in (None, "")
            else merged.get("pws_age_min"),
        }
    )
    return merged


def runtime_repair_next_action_detail(
    *,
    clearance_row: Mapping[str, Any],
    progress_row: Mapping[str, Any],
    worklist_row: Mapping[str, Any],
) -> str:
    clearance_action = _strip_repair_lane_prefix(str(clearance_row.get("next_action") or ""))
    progress_action = _strip_repair_lane_prefix(str(progress_row.get("next_action") or ""))
    worklist_action = _strip_repair_lane_prefix(str(worklist_row.get("next_action") or ""))
    if clearance_action and clearance_action not in GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS:
        return clearance_action
    if (
        progress_action
        and progress_action in GENERIC_RUNTIME_PROGRESS_NEXT_ACTIONS
        and worklist_action
        and worklist_action != progress_action
    ):
        return worklist_action
    return progress_action or worklist_action or clearance_action


def runtime_repair_still_active(
    *,
    progress_row: Mapping[str, Any],
    worklist_row: Mapping[str, Any],
    clearance_row: Mapping[str, Any],
) -> bool:
    clearance_verdict = str(clearance_row.get("clearance_verdict") or "")
    progress_status = str(progress_row.get("repair_status") or "")
    progress_lane = str(progress_row.get("repair_lane") or "")
    worklist_lane = str(worklist_row.get("repair_lane") or "")
    if clearance_verdict in {"hold_repair", "continue_sampling"}:
        return True
    if progress_status in {
        "still_blocked",
        "collecting_clean_samples",
        "repair_ready_to_clear_to_watch",
        "evidence_ready_for_review",
    }:
        return True
    if worklist_lane and worklist_lane != "monitor_ok":
        return True
    if progress_lane and progress_lane != "monitor_ok":
        return True
    return False


def collect_source_candidates(
    *,
    calibration_payload: Mapping[str, Any],
    response_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_progress_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_worklist_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_clearance_by_icao: Mapping[str, Mapping[str, Any]],
    city_trust: Mapping[str, Mapping[str, Any]],
) -> tuple[list[Mapping[str, Any]], set[str]]:
    source_candidates: list[Mapping[str, Any]] = []
    for row in calibration_payload.get("source_scoring_table", []):
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        progress = source_repair_progress_by_icao.get(icao, {})
        worklist = source_repair_worklist_by_icao.get(icao, {})
        clearance = source_repair_clearance_by_icao.get(icao, {})
        if (
            str(clearance.get("clearance_verdict") or "") in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
            and not runtime_repair_still_active(
                progress_row=progress,
                worklist_row=worklist,
                clearance_row=clearance,
            )
        ):
            continue
        source_candidates.append(_candidate_with_current_response(row, response_by_icao.get(icao)))
    candidate_icaos = {
        str(row.get("icao") or "").strip().upper()
        for row in source_candidates
        if str(row.get("operational_status") or "") in {"blocked", "noisy"}
        or str((city_trust.get(str(row.get("icao") or "").strip().upper()) or {}).get("telegram_candidate_risk") or "") == "high"
    }
    for icao, response in response_by_icao.items():
        if icao in candidate_icaos:
            continue
        progress = source_repair_progress_by_icao.get(icao, {})
        worklist = source_repair_worklist_by_icao.get(icao, {})
        clearance = source_repair_clearance_by_icao.get(icao, {})
        if (
            str(clearance.get("clearance_verdict") or "") in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
            and not runtime_repair_still_active(
                progress_row=progress,
                worklist_row=worklist,
                clearance_row=clearance,
            )
        ):
            continue
        if (
            response.get("brain_gate_recommendation") != "source_repair_required"
            and response.get("source_conflict_class") != "hard_source_conflict"
        ):
            continue
        source_candidates.append(
            {
                "icao": icao,
                "city": response.get("city"),
                "source_name": response.get("primary_observed_source") or response.get("fastest_obs_source") or "unknown",
                "operational_status": "blocked",
                "source_conflict_class": response.get("source_conflict_class"),
                "reliability_score": response.get("source_reliability_score"),
                "effective_grade": response.get("effective_brain_grade") or response.get("source_grade"),
                "source_flags": response.get("source_flags"),
                "issues": response.get("issues"),
                "freshest_source": response.get("fastest_obs_source"),
                "freshest_age_min": response.get("fastest_obs_age_min"),
                "metar_age_min": response.get("metar_age_min"),
                "wu_age_min": response.get("wu_age_min"),
                "pws_age_min": response.get("pws_age_min"),
            }
        )
        candidate_icaos.add(icao)
    repair_candidate_icaos = (
        set(source_repair_progress_by_icao)
        | set(source_repair_worklist_by_icao)
        | set(source_repair_clearance_by_icao)
    )
    for icao in sorted(repair_candidate_icaos):
        if icao in candidate_icaos:
            continue
        progress = source_repair_progress_by_icao.get(icao, {})
        worklist = source_repair_worklist_by_icao.get(icao, {})
        clearance = source_repair_clearance_by_icao.get(icao, {})
        clearance_verdict = str(clearance.get("clearance_verdict") or "")
        repair_status = str(progress.get("repair_status") or "")
        if clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
            continue
        if clearance_verdict not in {"hold_repair", "continue_sampling"} and repair_status not in {
            "still_blocked",
            "collecting_clean_samples",
            "repair_ready_to_clear_to_watch",
            "evidence_ready_for_review",
        }:
            continue
        response = response_by_icao.get(icao, {})
        conflict_candidates = [
            str(progress.get("source_conflict_class") or ""),
            str(worklist.get("source_conflict_class") or ""),
            str(response.get("source_conflict_class") or ""),
        ]
        conflict_class = (
            "hard_source_conflict"
            if "hard_source_conflict" in conflict_candidates
            else next((item for item in conflict_candidates if item), "")
        )
        operational_status = (
            "blocked"
            if clearance_verdict == "hold_repair"
            or repair_status == "still_blocked"
            or str(worklist.get("priority") or "").upper() == "P1"
            else "noisy"
        )
        source_candidates.append(
            {
                "icao": icao,
                "city": progress.get("city") or worklist.get("city") or clearance.get("city") or response.get("city"),
                "source_name": response.get("primary_observed_source") or response.get("fastest_obs_source") or "unknown",
                "operational_status": operational_status,
                "brain_gate_recommendation": (
                    worklist.get("brain_gate_recommendation")
                    or progress.get("brain_gate_recommendation")
                    or response.get("brain_gate_recommendation")
                ),
                "source_conflict_class": conflict_class,
                "reliability_score": response.get("source_reliability_score"),
                "effective_grade": (
                    progress.get("effective_brain_grade")
                    or worklist.get("effective_brain_grade")
                    or response.get("effective_brain_grade")
                    or progress.get("runtime_source_grade")
                    or worklist.get("runtime_source_grade")
                ),
                "source_flags": response.get("source_flags"),
                "issues": response.get("issues") or worklist.get("issues"),
                "freshest_source": response.get("fastest_obs_source"),
                "freshest_age_min": (
                    response.get("fastest_obs_age_min")
                    or worklist.get("fastest_obs_age_min")
                    or progress.get("fastest_obs_age_min")
                ),
                "metar_age_min": response.get("metar_age_min"),
                "wu_age_min": response.get("wu_age_min"),
                "pws_age_min": response.get("pws_age_min"),
            }
        )
        candidate_icaos.add(icao)
    return source_candidates, candidate_icaos
