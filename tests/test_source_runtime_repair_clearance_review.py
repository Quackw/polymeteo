from __future__ import annotations

import json
from pathlib import Path

from scripts.source_runtime_repair_clearance_review import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_clearance_review_clears_ready_advisory_city(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "consecutive_pass": 6,
                    "required_clean_samples": 6,
                    "runtime_source_grade": "C",
                    "fastest_obs_age_min": 0,
                }
            ]
        },
    )
    write_json(worklist, {"rows": [{"icao": "OPKC", "hard_source_live_blocked": False}]})

    payload = build_payload(progress_json=progress, worklist_json=worklist, city_board_json=e)

    row = payload["rows"][0]
    assert row["clearance_verdict"] == "clear_to_watch"
    assert payload["summary"]["clear_to_watch_icaos"] == ["OPKC"]
    assert row["money_allowed_by_this_report"] is False


def test_clearance_review_holds_stale_actual_until_grade_and_freshness_repair(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "stale_actual_repair",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "consecutive_pass": 3,
                    "required_clean_samples": 3,
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 1436,
                }
            ]
        },
    )
    write_json(worklist, {"rows": [{"icao": "SBGR", "hard_source_live_blocked": False}]})

    payload = build_payload(progress_json=progress, worklist_json=worklist, city_board_json=e)

    row = payload["rows"][0]
    assert row["clearance_verdict"] == "hold_repair"
    assert "runtime_not_fresh_at_review" in row["clearance_blockers"]
    assert payload["summary"]["hold_repair_icaos"] == ["SBGR"]


def test_clearance_review_marks_source_c_as_watch_with_evidence_note(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_lane": "source_c_evidence_upgrade",
                    "repair_status": "evidence_ready_for_review",
                    "consecutive_pass": 8,
                    "required_clean_samples": 8,
                    "runtime_source_grade": "C",
                    "fastest_obs_age_min": 5,
                }
            ]
        },
    )

    payload = build_payload(progress_json=progress, worklist_json=e, city_board_json=e)

    row = payload["rows"][0]
    assert row["clearance_verdict"] == "clear_to_watch_with_evidence_note"
    assert payload["summary"]["clear_to_watch_with_evidence_note_icaos"] == ["FACT"]


def test_clearance_review_summary_marks_continue_sampling_near_clear_and_hold_focus(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "consecutive_pass": 5,
                    "required_clean_samples": 6,
                    "runtime_source_grade": "C",
                    "fastest_obs_age_min": 3,
                },
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "repair_lane": "weak_runtime_source_repair",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["runtime_grade_not_AB"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 3,
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 1,
                },
            ]
        },
    )
    write_json(worklist, {"rows": [{"icao": "KBKF", "hard_source_live_blocked": False}, {"icao": "LLBG", "hard_source_live_blocked": False}]})

    payload = build_payload(progress_json=progress, worklist_json=worklist, city_board_json=e)

    assert payload["summary"]["continue_sampling_near_clear_icaos"] == ["KBKF"]
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["KBKF"]["sample_runtime_grade"] == "C"
    assert payload["summary"]["hold_repair_focus"][0]["icao"] == "LLBG"


def test_clearance_review_prefers_specific_next_action_for_blocked_source_c_upgrade(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "repair_lane": "source_c_evidence_upgrade",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "runtime_source_grade": "C",
                    "fastest_obs_age_min": 28,
                    "next_action": "source_c_evidence_upgrade: use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
                }
            ]
        },
    )
    write_json(worklist, {"rows": []})

    payload = build_payload(progress_json=progress, worklist_json=worklist, city_board_json=e)

    row = payload["rows"][0]
    assert row["clearance_verdict"] == "hold_repair"
    assert row["clearance_blockers"] == ["runtime_not_fresh_enough"]
    assert row["next_action"] == "source_c_evidence_upgrade: use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"


def test_clearance_review_persists_cleared_city_after_it_leaves_progress(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    state = tmp_path / "state.json"
    write_json(
        state,
        {
            "cleared_by_icao": {
                "VILK": {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_lane": "advisory_conflict_validation",
                    "clearance_verdict": "clear_to_watch",
                    "consecutive_pass": 6,
                    "required_clean_samples": 6,
                    "runtime_source_grade": "B",
                    "fastest_obs_age_min": 2,
                    "cleared_at_utc": "2026-06-03T08:00:00+00:00",
                }
            }
        },
    )
    write_json(progress, {"rows": []})

    payload = build_payload(
        progress_json=progress,
        worklist_json=e,
        city_board_json=e,
        clearance_state_json=state,
        generated_at_utc="2026-06-03T09:00:00+00:00",
    )

    assert payload["summary"]["clear_to_watch_icaos"] == ["VILK"]
    assert payload["summary"]["active_rows"] == 0
    assert payload["summary"]["persisted_cleared_rows"] == 1
    assert payload["summary"]["persisted_cleared_icaos"] == ["VILK"]
    row = payload["rows"][0]
    assert row["repair_status"] == "cleared_persisted"
    assert row["clearance_verdict"] == "clear_to_watch"
    assert row["row_scope"] == "persisted_cleared_watch_history"
    assert row["next_action"] == "already cleared from source repair; keep normal watch/shadow only"
    assert payload["state"]["cleared_by_icao"]["VILK"]["cleared_at_utc"] == "2026-06-03T08:00:00+00:00"


def test_clearance_review_does_not_persist_clearance_when_city_reappears_blocked(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    state = tmp_path / "state.json"
    write_json(
        state,
        {
            "cleared_by_icao": {
                "VILK": {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_lane": "advisory_conflict_validation",
                    "clearance_verdict": "clear_to_watch",
                    "cleared_at_utc": "2026-06-03T08:00:00+00:00",
                }
            }
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["source_conflict"],
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 50,
                }
            ]
        },
    )
    write_json(worklist, {"rows": [{"icao": "VILK", "hard_source_live_blocked": True}]})

    payload = build_payload(
        progress_json=progress,
        worklist_json=worklist,
        city_board_json=e,
        clearance_state_json=state,
    )

    assert payload["summary"]["clear_to_watch_icaos"] == []
    assert payload["summary"]["hold_repair_icaos"] == ["VILK"]
    assert payload["summary"]["active_hold_repair_icaos"] == ["VILK"]
    assert "VILK" not in payload["state"]["cleared_by_icao"]


def test_clearance_review_drops_persisted_clearance_when_worklist_reopens_runtime_tail(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    state = tmp_path / "state.json"
    write_json(progress, {"rows": []})
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_lane": "stale_actual_repair",
                    "money_lane_blocked": True,
                    "next_action": "stale_actual_repair: refresh METAR/WU actual fact stream",
                }
            ]
        },
    )
    write_json(
        state,
        {
            "cleared_by_icao": {
                "FACT": {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_lane": "advisory_conflict_validation",
                    "clearance_verdict": "clear_to_watch",
                    "cleared_at_utc": "2026-06-03T08:00:00+00:00",
                }
            }
        },
    )

    payload = build_payload(
        progress_json=progress,
        worklist_json=worklist,
        city_board_json=e,
        clearance_state_json=state,
    )

    assert payload["rows"] == []
    assert payload["summary"]["persisted_cleared_rows"] == 0
    assert payload["summary"]["clear_to_watch_icaos"] == []
    assert "FACT" not in payload["state"]["cleared_by_icao"]


def test_clearance_review_ignores_stale_progress_row_missing_from_current_nonempty_worklist(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_lane": "closeout_evidence_only",
                    "repair_status": "evidence_ready_for_review",
                    "consecutive_pass": 1,
                    "required_clean_samples": 1,
                    "runtime_source_grade": "B",
                    "fastest_obs_age_min": 5,
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "hard_source_live_blocked": False,
                }
            ]
        },
    )

    payload = build_payload(progress_json=progress, worklist_json=worklist, city_board_json=e)

    assert payload["rows"] == []
    assert payload["summary"]["active_rows"] == 0
    assert payload["summary"]["clear_to_watch_with_evidence_note_icaos"] == []


def test_clearance_review_separates_active_and_persisted_rows_in_summary(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    state = tmp_path / "state.json"
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "repair_lane": "source_c_evidence_upgrade",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "runtime_source_grade": "C",
                    "fastest_obs_age_min": 28,
                }
            ]
        },
    )
    write_json(worklist, {"rows": []})
    write_json(
        state,
        {
            "cleared_by_icao": {
                "VILK": {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_lane": "advisory_conflict_validation",
                    "clearance_verdict": "clear_to_watch",
                    "cleared_at_utc": "2026-06-03T08:00:00+00:00",
                }
            }
        },
    )

    payload = build_payload(
        progress_json=progress,
        worklist_json=worklist,
        city_board_json=e,
        clearance_state_json=state,
    )

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["active_rows"] == 1
    assert payload["summary"]["persisted_cleared_rows"] == 1
    assert payload["summary"]["active_hold_repair_icaos"] == ["HKO"]
    assert payload["summary"]["persisted_cleared_icaos"] == ["VILK"]
    assert payload["summary"]["active_by_clearance_verdict"] == {"hold_repair": 1}
    assert payload["rows"][0]["row_scope"] == "active_repair_review"
    assert payload["rows"][1]["row_scope"] == "persisted_cleared_watch_history"
