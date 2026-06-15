"""Candidate collection helpers for the source reliability drilldown board.

These helpers keep the entry script smaller without changing the drilldown
board's runtime behavior, policies, or output contract.
"""

from __future__ import annotations

from typing import Any, Mapping


GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS = {
    "repair source/runtime before clearing",
}


def runtime_repair_next_action_detail(
    *,
    clearance_row: Mapping[str, Any],
    progress_row: Mapping[str, Any],
    worklist_row: Mapping[str, Any],
) -> str:
    clearance_action = str(clearance_row.get("next_action") or "").strip()
    progress_action = str(progress_row.get("next_action") or "").strip()
    worklist_action = str(worklist_row.get("next_action") or "").strip()
    if clearance_action and clearance_action not in GENERIC_RUNTIME_CLEARANCE_NEXT_ACTIONS:
        return clearance_action
    return progress_action or worklist_action or clearance_action


def collect_source_candidates(
    *,
    calibration_payload: Mapping[str, Any],
    response_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_progress_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_worklist_by_icao: Mapping[str, Mapping[str, Any]],
    source_repair_clearance_by_icao: Mapping[str, Mapping[str, Any]],
    city_trust: Mapping[str, Mapping[str, Any]],
) -> tuple[list[Mapping[str, Any]], set[str]]:
    source_candidates: list[Mapping[str, Any]] = [
        row for row in calibration_payload.get("source_scoring_table", []) if isinstance(row, Mapping)
    ]
    candidate_icaos = {
        str(row.get("icao") or "").strip().upper()
        for row in source_candidates
        if str(row.get("operational_status") or "") in {"blocked", "noisy"}
        or str((city_trust.get(str(row.get("icao") or "").strip().upper()) or {}).get("telegram_candidate_risk") or "") == "high"
    }
    for icao, response in response_by_icao.items():
        if icao in candidate_icaos:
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
