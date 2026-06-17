from __future__ import annotations

import json
from pathlib import Path

from scripts.source_runtime_repair_progress import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_progress_tracks_clean_advisory_samples(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["nowcast_conflict_advisory"],
                    "next_action": "validate advisory",
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"KMIA": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 2, "consecutive_fail": 0}}})

    payload = build_payload(worklist_json=worklist, state_json=state, generated_at_utc="2026-06-01T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_counted"] is True
    assert row["duplicate_sample_suppressed"] is False
    assert row["sample_window_state"] == "counted_current_sample"
    assert row["last_counted_at_utc"] == payload["generated_at_utc"]
    assert row["next_sample_eligible_at_utc"] == "2026-06-01T00:15:00+00:00"
    assert row["consecutive_pass"] == 3
    assert row["repair_status"] == "collecting_clean_samples"
    assert payload["summary"]["collecting_clean_samples_icaos"] == ["KMIA"]


def test_progress_does_not_count_duplicate_manual_refresh_as_clean_sample(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 6,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["taf_conflict_advisory"],
                    "next_action": "validate advisory",
                }
            ]
        },
    )
    write_json(
        state,
        {
            "by_icao": {
                "UUWW": {
                    "repair_lane": "advisory_conflict_validation",
                    "consecutive_pass": 3,
                    "consecutive_fail": 0,
                    "last_sample_ok": True,
                    "last_counted_at_utc": "2026-06-01T00:00:00+00:00",
                    "last_seen_at_utc": "2026-06-01T00:00:00+00:00",
                }
            }
        },
    )

    payload = build_payload(
        worklist_json=worklist,
        state_json=state,
        generated_at_utc="2026-06-01T00:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_counted"] is False
    assert row["duplicate_sample_suppressed"] is True
    assert row["sample_window_state"] == "waiting_next_sample_window"
    assert row["last_counted_at_utc"] == "2026-06-01T00:00:00+00:00"
    assert row["next_sample_eligible_at_utc"] == "2026-06-01T00:15:00+00:00"
    assert row["consecutive_pass"] == 3
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_allows_advisory_stale_qc_when_obs_is_fresh(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 58,
                    "hard_source_live_blocked": False,
                    "issues": ["city_qc_stale_advisory_obs_fresh", "nowcast_conflict_advisory"],
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"RPLL": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 0, "consecutive_fail": 4}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []


def test_progress_allows_source_c_evidence_stale_qc_when_obs_is_fresh(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_lane": "source_c_evidence_upgrade",
                    "runtime_source_grade": "C",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "hard_source_live_blocked": False,
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 70,
                    "issues": ["city_qc_stale_advisory_obs_fresh", "closeout_mode_active"],
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state, generated_at_utc="2026-06-01T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["repair_status"] == "collecting_clean_samples"
    assert row["sample_blockers"] == []
    assert row["consecutive_pass"] == 1
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_allows_late_context_source_c_sample_without_closeout_flag(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "repair_lane": "source_c_evidence_upgrade",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "hard_source_live_blocked": False,
                    "fastest_obs_age_min": 4,
                    "city_qc_age_min": 12,
                    "issues": ["medium_source_grade_C_advisory", "late_context_conflict_advisory", "preview_blocked"],
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state, generated_at_utc="2026-06-01T00:00:00+00:00")

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_marks_advisory_ready_after_required_samples(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SAEZ",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 1,
                    "city_qc_age_min": 12,
                    "hard_source_live_blocked": False,
                    "issues": ["nowcast_conflict_advisory"],
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"SAEZ": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 5, "consecutive_fail": 0}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["consecutive_pass"] == 6
    assert row["repair_status"] == "repair_ready_to_clear_to_watch"
    assert payload["summary"]["ready_for_review_icaos"] == ["SAEZ"]


def test_progress_summary_marks_nearly_clear_and_blocked_focus(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 3,
                    "city_qc_age_min": 5,
                    "hard_source_live_blocked": False,
                    "issues": ["preview_blocked"],
                    "next_action": "keep collecting",
                },
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "repair_lane": "weak_runtime_source_repair",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 1,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["weak_source_grade_D_live_block"],
                    "next_action": "repair source/runtime before clearing",
                },
            ]
        },
    )
    write_json(
        state,
        {
            "by_icao": {
                "KBKF": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 4, "consecutive_fail": 0},
                "LLBG": {"repair_lane": "weak_runtime_source_repair", "consecutive_pass": 0, "consecutive_fail": 1},
            }
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state)

    assert payload["summary"]["nearly_clear_icaos"] == ["KBKF"]
    assert payload["summary"]["blocked_focus"][0]["icao"] == "LLBG"


def test_progress_treats_obs_supported_grade_d_as_advisory_sample(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 8,
                    "hard_source_live_blocked": False,
                    "issues": ["weak_source_grade_D_obs_support_advisory", "preview_blocked"],
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_allows_shadow_watch_stale_primary_advisory_sample_when_obs_is_fresh(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "LTAC",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "weather_brain_root_cause": "stale_observation",
                    "shadow_watch_only": True,
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "hard_source_live_blocked": False,
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 4,
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "issues": ["medium_source_grade_C", "preview_blocked"],
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_prefers_effective_brain_grade_and_worklist_conflict_class(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "B",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "brain_gate_recommendation": "advisory_watch",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 3,
                    "city_qc_age_min": 12,
                    "hard_source_live_blocked": False,
                    "issues": ["source_conflict"],
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["effective_brain_grade"] == "B"
    assert row["sample_runtime_grade"] == "B"
    assert row["runtime_grade_policy_note"] == "effective_brain_grade_used_for_sample_gate"
    assert row["source_conflict_class"] == "advisory_nowcast_conflict"
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_exposes_normalized_advisory_grade_when_raw_grade_is_d(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 3,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["weak_source_grade_D_obs_support_advisory"],
                    "next_action": "collect advisory-clean samples",
                }
            ]
        },
    )

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["runtime_source_grade"] == "D"
    assert row["sample_runtime_grade"] == "C"
    assert row["runtime_grade_policy_note"] == "advisory_runtime_grade_normalized_for_sample_gate"


def test_progress_uses_sensitivity_audit_for_advisory_source_conflict(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    source_conflict = tmp_path / "source_conflict.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 1,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["source_conflict"],
                    "next_action": "validate advisory conflict",
                }
            ]
        },
    )
    write_json(source_conflict, {"rows": [{"icao": "FACT", "classification": "advisory_taf_mapping_conflict"}]})

    payload = build_payload(worklist_json=worklist, state_json=state, source_conflict_json=source_conflict)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_keeps_hard_source_conflict_blocked(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    source_conflict = tmp_path / "source_conflict.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P0",
                    "runtime_source_grade": "B",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 1,
                    "city_qc_age_min": 10,
                    "hard_source_live_blocked": False,
                    "issues": ["source_conflict"],
                    "next_action": "repair hard conflict",
                }
            ]
        },
    )
    write_json(source_conflict, {"rows": [{"icao": "KBKF", "classification": "hard_source_conflict"}]})

    payload = build_payload(worklist_json=worklist, state_json=state, source_conflict_json=source_conflict)

    row = payload["rows"][0]
    assert row["sample_ok"] is False
    assert "hard_conflict_not_advisory" in row["sample_blockers"]
    assert row["repair_status"] == "still_blocked"


def test_progress_keeps_stale_actual_blocked(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "stale_actual_repair",
                    "runtime_source_grade": "D",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 1400,
                    "city_qc_age_min": 20,
                    "hard_source_live_blocked": False,
                    "issues": ["shadow_source_repair_obs_signal_stale_over_45m", "shadow_source_repair_weak_source_grade_D"],
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"SBGR": {"repair_lane": "stale_actual_repair", "consecutive_pass": 2, "consecutive_fail": 1}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is False
    assert row["consecutive_pass"] == 0
    assert row["consecutive_fail"] == 2
    assert "runtime_not_fresh_enough" in row["sample_blockers"]
    assert row["repair_status"] == "still_blocked"


def test_progress_blocks_advisory_sample_when_stale_metar_support_remains(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "B",
                    "effective_brain_grade": "C",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 6,
                    "hard_source_live_blocked": False,
                    "issues": ["preview_blocked"],
                    "source_flags": ["stale_metar"],
                    "weather_brain_root_cause": "stale_observation",
                    "next_action": "restore freshness or keep city suppressed",
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"KMIA": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 2, "consecutive_fail": 0}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is False
    assert "runtime_not_fresh_enough" in row["sample_blockers"]
    assert row["consecutive_pass"] == 0
    assert row["repair_status"] == "still_blocked"


def test_progress_allows_fresh_observed_source_preference_advisory_sampling(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 7,
                    "city_qc_age_min": 6,
                    "hard_source_live_blocked": False,
                    "issues": ["preview_blocked", "source_conflict", "weak_source_grade_D_live_block"],
                    "source_flags": ["consensus_sparse_support", "metar_duplicate", "stale_metar", "wu_metar_divergence"],
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "weather_brain_root_cause": "observed_source_preference_conflict",
                    "next_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"KBKF": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 1, "consecutive_fail": 0}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["consecutive_pass"] == 2
    assert row["repair_status"] == "collecting_clean_samples"


def test_progress_keeps_fresh_taf_conflict_advisory_sampling_despite_stale_metar_flag(tmp_path: Path) -> None:
    worklist = tmp_path / "worklist.json"
    state = tmp_path / "state.json"
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "passport_source_status": "contract_ok",
                    "settlement_match_status": "match",
                    "fastest_obs_age_min": 9,
                    "city_qc_age_min": 6,
                    "hard_source_live_blocked": False,
                    "issues": ["late_context_conflict_advisory", "preview_blocked", "taf_conflict_advisory", "weak_source_grade_D_obs_support_advisory"],
                    "source_flags": ["consensus_sparse_support", "nearby_all_stale", "nowcast_conflict", "stale_metar", "taf_conflict"],
                    "source_conflict_class": "advisory_taf_mapping_conflict",
                    "weather_brain_root_cause": "taf_conflict",
                    "next_action": "resolve TAF vs observed heating path before bucket judgment",
                }
            ]
        },
    )
    write_json(state, {"by_icao": {"SBGR": {"repair_lane": "advisory_conflict_validation", "consecutive_pass": 0, "consecutive_fail": 1}}})

    payload = build_payload(worklist_json=worklist, state_json=state)

    row = payload["rows"][0]
    assert row["sample_ok"] is True
    assert row["sample_blockers"] == []
    assert row["consecutive_pass"] == 1
    assert row["repair_status"] == "collecting_clean_samples"
