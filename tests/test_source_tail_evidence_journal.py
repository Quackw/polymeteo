from __future__ import annotations

import json
from pathlib import Path

from scripts import source_tail_evidence_journal as stej


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_source_tail_evidence_journal_classifies_repair_lanes(tmp_path: Path, monkeypatch) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "repair_status": "still_blocked",
                    "runtime_source_grade": "D",
                    "sample_blockers": ["runtime_grade_not_AB"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 3,
                },
                {
                    "icao": "OEJN",
                    "city": "Jeddah",
                    "repair_status": "still_blocked",
                    "repair_lane": "source_c_evidence_upgrade",
                    "runtime_source_grade": "C",
                    "sample_blockers": ["missing_closeout_evidence_mode"],
                    "consecutive_pass": 1,
                    "required_clean_samples": 8,
                },
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["hard_conflict_not_advisory"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 6,
                },
                {
                    "icao": "RPLL",
                    "city": "Manila",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "sample_ok": True,
                    "sample_blockers": [],
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                },
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {"icao": "KMIA", "issues": ["source_conflict"]},
                {"icao": "FACT", "issues": ["source_conflict"]},
            ]
        },
    )
    write_json(tail, {"rows": [{"icao": "KMIA", "issues": ["weak_source_grade_D_live_block"]}]})
    write_json(source, {"rows": []})
    write_json(plan, {"rows": [{"icao": "KMIA", "action": "repair_source_grade_conflict"}]})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    rows = {row["icao"]: row for row in payload["rows"]}

    assert rows["KMIA"]["evidence_lane"] == "repair_source_grade_conflict"
    assert rows["OEJN"]["evidence_lane"] == "collect_closeout_evidence"
    assert rows["OEJN"]["remaining_clean_samples"] == 7
    assert rows["FACT"]["evidence_lane"] == "resolve_hard_conflict"
    assert rows["RPLL"]["evidence_lane"] == "collect_clean_samples"
    assert all(row["money_allowed_by_this_report"] is False for row in payload["rows"])


def test_source_tail_evidence_journal_exposes_focus_target_groups(tmp_path: Path, monkeypatch) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "sample_ok": True,
                    "sample_blockers": [],
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                },
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_status": "still_blocked",
                    "repair_lane": "advisory_conflict_validation",
                    "sample_ok": False,
                    "sample_blockers": ["hard_conflict_not_advisory"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 6,
                },
                {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "sample_ok": True,
                    "sample_blockers": [],
                    "consecutive_pass": 6,
                    "required_clean_samples": 6,
                },
            ]
        },
    )
    write_json(worklist, {"rows": []})
    write_json(tail, {"rows": []})
    write_json(source, {"rows": []})
    write_json(plan, {"rows": []})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    sample_targets = {row["icao"]: row for row in payload["summary"]["sample_build_targets"]}
    repair_targets = {row["icao"]: row for row in payload["summary"]["repair_hold_targets"]}
    followup_targets = {row["icao"]: row for row in payload["summary"]["followup_targets"]}

    assert sample_targets["SBGR"]["remaining_clean_samples"] == 4
    assert "needs 4 more clean cycles" in sample_targets["SBGR"]["reason"]
    assert repair_targets["KBKF"]["reason"] == "repair hold: hard_conflict_not_advisory"
    assert followup_targets["OPKC"]["status"] == "not_active_in_repair"
    assert followup_targets["SBGR"]["present_in_repair_board"] is True
    assert followup_targets["VILK"]["status"] == "repair_ready_to_clear_to_watch"
    assert followup_targets["VILK"]["clean_samples"] == "6/6"
    assert {row["icao"] for row in payload["rows"]} == {"SBGR", "KBKF", "VILK"}
    assert payload["summary"]["source_tail_rows"] == 3
    assert payload["summary"]["tracked_followup_rows"] == 3


def test_source_tail_evidence_journal_counts_active_followup_tail_in_remaining_summary(
    tmp_path: Path, monkeypatch
) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "VILK",
                    "city": "Lucknow",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "sample_ok": True,
                    "sample_blockers": [],
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                }
            ]
        },
    )
    write_json(worklist, {"rows": []})
    write_json(tail, {"rows": []})
    write_json(source, {"rows": []})
    write_json(plan, {"rows": []})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["source_tail_rows"] == 1
    assert payload["summary"]["tracked_followup_rows"] == 1
    assert payload["summary"]["remaining_source_tails"] == ["VILK"]
    assert {row["icao"] for row in payload["rows"]} == {"VILK"}


def test_source_tail_evidence_journal_counts_active_non_static_runtime_tail_in_remaining_summary(
    tmp_path: Path, monkeypatch
) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "repair_status": "still_blocked",
                    "repair_lane": "source_c_evidence_upgrade",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 8,
                    "runtime_source_grade": "C",
                }
            ]
        },
    )
    write_json(worklist, {"rows": []})
    write_json(tail, {"rows": []})
    write_json(source, {"rows": []})
    write_json(plan, {"rows": []})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["source_tail_rows"] == 1
    assert payload["summary"]["tracked_followup_rows"] == 0
    assert payload["summary"]["remaining_source_tails"] == ["HKO"]
    assert {row["icao"] for row in payload["rows"]} == {"HKO"}


def test_source_tail_evidence_journal_marks_unknown_followup_as_watch_backlog_only(
    tmp_path: Path, monkeypatch
) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(progress, {"rows": []})
    write_json(worklist, {"rows": []})
    write_json(tail, {"rows": []})
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "repair_status": "unknown",
                    "repair_lane": "advisory_conflict_validation",
                    "required_clean_samples": 3,
                    "consecutive_pass": 0,
                    "sample_blockers": [],
                }
            ]
        },
    )
    write_json(plan, {"rows": []})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    followup_targets = {row["icao"]: row for row in payload["summary"]["followup_targets"]}

    assert followup_targets["KMIA"]["present_in_repair_board"] is False
    assert followup_targets["KMIA"]["status"] == "watch_only_followup"
    assert "watch backlog only" in followup_targets["KMIA"]["reason"]


def test_source_tail_evidence_journal_prefers_fresh_progress_blockers(tmp_path: Path, monkeypatch) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    tail = tmp_path / "tail.json"
    source = tmp_path / "source.json"
    plan = tmp_path / "plan.json"

    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_status": "still_blocked",
                    "repair_lane": "source_c_evidence_upgrade",
                    "sample_blockers": ["missing_closeout_evidence_mode"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 8,
                }
            ]
        },
    )
    write_json(worklist, {"rows": [{"icao": "KBKF", "repair_lane": "source_c_evidence_upgrade"}]})
    write_json(tail, {"rows": []})
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "sample_blockers": ["runtime_grade_not_AB", "stale_or_weak_issue_still_present"],
                }
            ]
        },
    )
    write_json(plan, {"rows": []})

    monkeypatch.setattr(stej, "PROGRESS_JSON", progress)
    monkeypatch.setattr(stej, "WORKLIST_JSON", worklist)
    monkeypatch.setattr(stej, "TAIL_JSON", tail)
    monkeypatch.setattr(stej, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(stej, "QUALITY_PLAN_JSON", plan)

    payload = stej.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "KBKF")

    assert row["evidence_lane"] == "collect_closeout_evidence"
    assert row["sample_blockers"] == ["missing_closeout_evidence_mode"]


def test_source_tail_evidence_journal_writes_jsonl_snapshot(tmp_path: Path, monkeypatch) -> None:
    output_json = tmp_path / "board.json"
    output_md = tmp_path / "board.md"
    output_csv = tmp_path / "board.csv"
    journal = tmp_path / "journal.jsonl"

    monkeypatch.setattr(stej, "OUTPUT_JSON", output_json)
    monkeypatch.setattr(stej, "OUTPUT_MD", output_md)
    monkeypatch.setattr(stej, "OUTPUT_CSV", output_csv)
    monkeypatch.setattr(stej, "JOURNAL_JSONL", journal)

    payload = {
        "generated_at_utc": "2026-06-02T00:00:00+00:00",
        "summary": {"rows": 1},
        "rows": [
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "evidence_lane": "collect_closeout_evidence",
                "repair_status": "still_blocked",
                "runtime_source_grade": "C",
                "consecutive_pass": 0,
                "required_clean_samples": 8,
                "sample_blockers": ["missing_closeout_evidence_mode"],
                "issues": [],
            }
        ],
    }

    stej.write_outputs(payload)

    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    lines = journal.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["rows"][0]["icao"] == "SAEZ"
