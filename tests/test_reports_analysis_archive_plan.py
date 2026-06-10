from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import reports_analysis_archive_plan as archive_plan


def write_file(path: Path, text: str, *, mtime: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    ts = mtime.timestamp()
    os.utime(path, (ts, ts))


def test_archive_destination_groups_top_level_files_under_root() -> None:
    assert archive_plan.archive_destination("old_report.md") == "archive/root/old_report.md"
    assert archive_plan.archive_destination("city/old_report.md") == "archive/city/city/old_report.md"
    assert archive_plan.archive_destination("") == "archive/unknown"


def test_plan_row_marks_move_ready_only_for_archive_candidates() -> None:
    archive_row = archive_plan.plan_row(
        {
            "path": "old_report.md",
            "size_bytes": 10,
            "age_days": 100,
            "retention_class": "archive",
            "recommended_action": "archive_candidate",
        }
    )
    review_row = archive_plan.plan_row(
        {
            "path": "review_report.json",
            "size_bytes": 20,
            "age_days": 40,
            "retention_class": "90d",
            "recommended_action": "review_for_archive",
        }
    )

    assert archive_row is not None
    assert archive_row.move_ready is True
    assert archive_row.reason == "ready_for_archive_by_retention_policy"
    assert review_row is not None
    assert review_row.move_ready is False
    assert review_row.reason == "operator_review_required_before_archive"
    assert archive_plan.plan_row({"path": "fresh.json", "recommended_action": "retain_recent"}) is None


def test_build_archive_plan_is_dry_run_and_summarizes_actions(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "README.md", "# policy", mtime=now - timedelta(days=200))
    write_file(base / "old_report.md", "# old", mtime=now - timedelta(days=100))
    write_file(base / "review_report.json", "{}", mtime=now - timedelta(days=40))
    write_file(base / "fresh.json", "{}", mtime=now - timedelta(days=1))

    payload = archive_plan.build_archive_plan(tmp_path, now=now)
    summary = payload["summary"]

    assert payload["dry_run"] is True
    assert summary["planned_rows"] == 2
    assert summary["move_ready_rows"] == 1
    assert summary["review_required_rows"] == 1
    assert summary["by_inventory_action"] == {
        "archive_candidate": 1,
        "review_for_archive": 1,
    }
    assert [row["source_path"] for row in payload["rows"]] == [
        "old_report.md",
        "review_report.json",
    ]


def test_write_outputs_creates_plan_artifacts_without_source_mutation(tmp_path: Path) -> None:
    payload = {
        "generated_at_utc": "2026-06-10T00:00:00+00:00",
        "dry_run": True,
        "summary": {
            "planned_rows": 1,
            "move_ready_rows": 1,
            "review_required_rows": 0,
            "planned_size_bytes": 10,
            "by_inventory_action": {"archive_candidate": 1},
            "next_action": "review",
        },
        "rows": [
            {
                "source_path": "old_report.md",
                "proposed_destination": "archive/root/old_report.md",
                "size_bytes": 10,
                "age_days": 100.0,
                "retention_class": "archive",
                "inventory_action": "archive_candidate",
                "move_ready": True,
                "reason": "ready_for_archive_by_retention_policy",
            }
        ],
    }

    archive_plan.write_outputs(payload, output_dir=tmp_path)

    assert (tmp_path / "reports_analysis_archive_plan.json").exists()
    assert (tmp_path / "reports_analysis_archive_plan.csv").exists()
    assert (tmp_path / "reports_analysis_archive_plan.md").exists()


def test_exit_code_can_fail_on_move_ready_rows() -> None:
    clean_payload = {"summary": {"move_ready_rows": 0}}
    dirty_payload = {"summary": {"move_ready_rows": 1}}

    assert archive_plan.exit_code_for(dirty_payload, fail_on_move_ready=False) == 0
    assert archive_plan.exit_code_for(clean_payload, fail_on_move_ready=True) == 0
    assert archive_plan.exit_code_for(dirty_payload, fail_on_move_ready=True) == 1
