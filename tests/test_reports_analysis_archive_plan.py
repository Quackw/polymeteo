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
    root = Path("/tmp/nonexistent-polymeteo-archive-plan-test-root")
    archive_row = archive_plan.plan_row(
        {
            "path": "old_report.md",
            "size_bytes": 10,
            "age_days": 100,
            "retention_class": "archive",
            "recommended_action": "archive_candidate",
        },
        root=root,
        reference_files=[],
    )
    review_row = archive_plan.plan_row(
        {
            "path": "review_report.json",
            "size_bytes": 20,
            "age_days": 40,
            "retention_class": "90d",
            "recommended_action": "review_for_archive",
        },
        root=root,
        reference_files=[],
    )

    assert archive_row is not None
    assert archive_row.move_ready is True
    assert archive_row.archive_risk == "unreferenced_generated_artifact"
    assert archive_row.review_category == "move_ready_unreferenced"
    assert archive_row.retention_decision == "archive_ready_now"
    assert archive_row.days_until_archive_candidate == 0.0
    assert archive_row.reason == "ready_for_archive_by_retention_policy"
    assert review_row is not None
    assert review_row.move_ready is False
    assert review_row.archive_risk == "unreferenced_generated_artifact"
    assert review_row.review_category == "time_retention_review_unreferenced"
    assert review_row.retention_decision == "hold_until_90d_then_archive"
    assert review_row.days_until_archive_candidate == 50.0
    assert review_row.reason == "operator_review_required_before_archive"
    assert archive_plan.plan_row({"path": "fresh.json", "recommended_action": "retain_recent"}, root=root, reference_files=[]) is None


def test_plan_row_blocks_move_ready_when_report_has_tracked_consumer(tmp_path: Path) -> None:
    consumer = tmp_path / "scripts" / "consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text('REPORT = "reports/analysis/old_report.md"\n', encoding="utf-8")

    archive_row = archive_plan.plan_row(
        {
            "path": "old_report.md",
            "size_bytes": 10,
            "age_days": 100,
            "retention_class": "archive",
            "recommended_action": "archive_candidate",
        },
        root=tmp_path,
        reference_files=["scripts/consumer.py"],
    )

    assert archive_row is not None
    assert archive_row.move_ready is False
    assert archive_row.consumer_reference_count == 1
    assert archive_row.consumer_reference_samples == "scripts/consumer.py"
    assert archive_row.archive_risk == "referenced_active_consumer"
    assert archive_row.review_category == "consumer_reference_review_required"
    assert archive_row.retention_decision == "keep_until_consumer_reference_review"
    assert archive_row.days_until_archive_candidate is None
    assert archive_row.reason == "tracked code/docs reference this report path"


def test_plan_row_detects_top_level_analysis_file_referenced_by_basename(tmp_path: Path) -> None:
    consumer = tmp_path / "scripts" / "consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text('REPORT = ANALYSIS_DIR / "old_report.md"\n', encoding="utf-8")

    archive_row = archive_plan.plan_row(
        {
            "path": "old_report.md",
            "size_bytes": 10,
            "age_days": 100,
            "retention_class": "archive",
            "recommended_action": "archive_candidate",
        },
        root=tmp_path,
        reference_files=["scripts/consumer.py"],
    )

    assert archive_row is not None
    assert archive_row.move_ready is False
    assert archive_row.consumer_reference_count == 1
    assert archive_row.consumer_reference_samples == "scripts/consumer.py"


def test_report_reference_samples_uses_cached_reference_texts(tmp_path: Path) -> None:
    consumer = tmp_path / "scripts" / "consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text('REPORT = "reports/analysis/old_report.md"\n', encoding="utf-8")
    reference_files = ["scripts/consumer.py"]
    cached_texts = archive_plan.reference_file_texts(tmp_path, reference_files)
    consumer.write_text("REPORT = None\n", encoding="utf-8")

    assert archive_plan.report_reference_samples(
        tmp_path,
        "old_report.md",
        files=reference_files,
        file_texts=cached_texts,
    ) == ["scripts/consumer.py"]
    assert archive_plan.report_reference_samples(
        tmp_path,
        "old_report.md",
        files=reference_files,
    ) == []


def test_plan_row_ignores_reports_audit_references_for_archive_pressure(tmp_path: Path) -> None:
    audit_doc = tmp_path / "reports" / "audit" / "01_file_inventory.md"
    audit_doc.parent.mkdir(parents=True)
    audit_doc.write_text("See reports/analysis/old_report.md\n", encoding="utf-8")

    archive_row = archive_plan.plan_row(
        {
            "path": "old_report.md",
            "size_bytes": 10,
            "age_days": 100,
            "retention_class": "archive",
            "recommended_action": "archive_candidate",
        },
        root=tmp_path,
        reference_files=["reports/audit/01_file_inventory.md"],
    )

    assert archive_row is not None
    assert archive_row.move_ready is True
    assert archive_row.consumer_reference_count == 0


def test_plan_row_can_archive_large_backtest_json_when_csv_companion_exists(tmp_path: Path) -> None:
    base = tmp_path / "reports" / "analysis"
    base.mkdir(parents=True)
    (base / "thermal_core_historical_backtest.csv").write_text("date,value\n", encoding="utf-8")

    review_row = archive_plan.plan_row(
        {
            "path": "thermal_core_historical_backtest.json",
            "size_bytes": 60 * 1024 * 1024,
            "age_days": 21,
            "retention_class": "30d",
            "recommended_action": "review_large_file",
        },
        root=tmp_path,
        reference_files=[],
    )

    assert review_row is not None
    assert review_row.move_ready is True
    assert review_row.review_category == "move_ready_large_companion_archival"
    assert review_row.retention_decision == "archive_ready_now"
    assert review_row.reason == "bulky raw artifact has retained CSV companion and no active consumers"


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
    assert summary["consumer_referenced_rows"] == 0
    assert summary["unreferenced_rows"] == 2
    assert summary["unreferenced_review_rows"] == 1
    assert summary["referenced_review_rows"] == 0
    assert summary["scheduled_unreferenced_review_rows"] == 1
    assert summary["next_unreferenced_archive_candidate_days"] == 50.0
    assert summary["next_unreferenced_archive_candidate_paths"] == ["review_report.json"]
    assert summary["unreferenced_review_due_within_7d_rows"] == 0
    assert summary["unreferenced_review_due_within_7d_paths"] == []
    assert summary["first_unreferenced_review_paths"] == ["review_report.json"]
    assert summary["by_inventory_action"] == {
        "archive_candidate": 1,
        "review_for_archive": 1,
    }
    assert summary["by_archive_risk"] == {
        "unreferenced_generated_artifact": 2,
    }
    assert summary["by_review_category"] == {
        "move_ready_unreferenced": 1,
        "time_retention_review_unreferenced": 1,
    }
    assert summary["by_retention_decision"] == {
        "archive_ready_now": 1,
        "hold_until_90d_then_archive": 1,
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
            "consumer_referenced_rows": 0,
            "unreferenced_rows": 1,
            "unreferenced_review_rows": 0,
            "referenced_review_rows": 0,
            "first_unreferenced_review_paths": [],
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
                "consumer_reference_count": 0,
                "consumer_reference_samples": "",
                "archive_risk": "unreferenced_generated_artifact",
                "review_category": "move_ready_unreferenced",
                "move_ready": True,
                "retention_decision": "archive_ready_now",
                "days_until_archive_candidate": 0.0,
                "reason": "ready_for_archive_by_retention_policy",
            }
        ],
    }

    archive_plan.write_outputs(payload, output_dir=tmp_path)

    assert (tmp_path / "reports_analysis_archive_plan.json").exists()
    assert (tmp_path / "reports_analysis_archive_plan.csv").exists()
    md = (tmp_path / "reports_analysis_archive_plan.md")
    assert md.exists()
    assert "Unreferenced Review Candidates" in md.read_text(encoding="utf-8")


def test_build_archive_plan_splits_referenced_and_unref_review_rows(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "unref_review.md", "# review", mtime=now - timedelta(days=40))
    write_file(base / "referenced_review.md", "# referenced", mtime=now - timedelta(days=40))
    write_file(tmp_path / "docs" / "consumer.md", "See reports/analysis/referenced_review.md\n", mtime=now)

    payload = archive_plan.build_archive_plan(tmp_path, now=now)
    summary = payload["summary"]

    assert summary["planned_rows"] == 2
    assert summary["move_ready_rows"] == 0
    assert summary["review_required_rows"] == 2
    assert summary["consumer_referenced_rows"] == 1
    assert summary["unreferenced_rows"] == 1
    assert summary["unreferenced_review_rows"] == 1
    assert summary["referenced_review_rows"] == 1
    assert summary["scheduled_unreferenced_review_rows"] == 1
    assert summary["next_unreferenced_archive_candidate_days"] == 50.0
    assert summary["next_unreferenced_archive_candidate_paths"] == ["unref_review.md"]
    assert summary["unreferenced_review_due_within_7d_rows"] == 0
    assert summary["unreferenced_review_due_within_7d_paths"] == []
    assert summary["first_unreferenced_review_paths"] == ["unref_review.md"]
    assert summary["by_retention_decision"] == {
        "hold_until_90d_then_archive": 1,
        "keep_until_consumer_reference_review": 1,
    }


def test_build_archive_plan_surfaces_unref_review_rows_due_soon(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "soon.md", "# soon", mtime=now - timedelta(days=86))
    write_file(base / "later.md", "# later", mtime=now - timedelta(days=40))

    payload = archive_plan.build_archive_plan(tmp_path, now=now)
    summary = payload["summary"]

    assert summary["scheduled_unreferenced_review_rows"] == 2
    assert summary["next_unreferenced_archive_candidate_days"] == 4.0
    assert summary["next_unreferenced_archive_candidate_paths"] == ["soon.md", "later.md"]
    assert summary["unreferenced_review_due_within_7d_rows"] == 1
    assert summary["unreferenced_review_due_within_7d_paths"] == ["soon.md"]


def test_exit_code_can_fail_on_move_ready_rows() -> None:
    clean_payload = {"summary": {"move_ready_rows": 0}}
    dirty_payload = {"summary": {"move_ready_rows": 1}}

    assert archive_plan.exit_code_for(dirty_payload, fail_on_move_ready=False) == 0
    assert archive_plan.exit_code_for(clean_payload, fail_on_move_ready=True) == 0
    assert archive_plan.exit_code_for(dirty_payload, fail_on_move_ready=True) == 1
