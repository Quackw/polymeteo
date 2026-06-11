from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import reports_analysis_inventory as inventory


def write_file(path: Path, text: str, *, mtime: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    ts = mtime.timestamp()
    os.utime(path, (ts, ts))


def test_retention_for_governance_and_generated_files() -> None:
    assert inventory.retention_for("README.md", age_days=200, size_bytes=1) == (
        "keep",
        "keep_in_place",
        "tracked governance file",
    )
    assert inventory.retention_for("metoffice_quota_assessment.md", age_days=200, size_bytes=1) == (
        "keep",
        "keep_in_place",
        "tracked governance file",
    )
    assert inventory.retention_for("source_repair_status_2026-04-28.md", age_days=200, size_bytes=1) == (
        "keep",
        "keep_in_place",
        "tracked governance file",
    )
    assert inventory.retention_for("old_report.md", age_days=100, size_bytes=1)[1] == "archive_candidate"
    assert inventory.retention_for("fresh_report.json", age_days=2, size_bytes=1)[1] == "retain_recent"
    assert inventory.retention_for("huge.csv", age_days=2, size_bytes=60 * 1024 * 1024)[1] == "retain_recent_large"
    assert inventory.retention_for("aged_huge.csv", age_days=20, size_bytes=60 * 1024 * 1024)[1] == "review_large_file"


def test_build_inventory_classifies_reports(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "README.md", "# policy", mtime=now - timedelta(days=200))
    write_file(base / "metoffice_quota_assessment.md", "# curated", mtime=now - timedelta(days=200))
    write_file(base / "old_report.md", "# old", mtime=now - timedelta(days=100))
    write_file(base / "fresh.json", "{}", mtime=now - timedelta(days=1))

    payload = inventory.build_inventory(tmp_path, now=now)
    summary = payload["summary"]

    assert summary["files"] == 4
    assert summary["large_file_review_rows"] == 0
    assert summary["largest_files"][0]["path"] == "metoffice_quota_assessment.md"
    assert summary["largest_files"][0]["recommended_action"] == "keep_in_place"
    assert summary["by_recommended_action"]["keep_in_place"] == 2
    assert summary["by_recommended_action"]["archive_candidate"] == 1
    assert summary["by_recommended_action"]["retain_recent"] == 1
    assert summary["governance_missing"] == [
        "archive/.gitkeep",
        "current/.gitkeep",
        "manifest.csv",
    ]


def test_manifest_keep_overrides_age_based_archive_candidate(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "README.md", "# policy", mtime=now)
    write_file(base / "manifest.csv", "filename,retention_class\nold_report.md,keep\n", mtime=now)
    write_file(base / "old_report.md", "# old", mtime=now - timedelta(days=120))

    payload = inventory.build_inventory(tmp_path, now=now)
    row = next(row for row in payload["rows"] if row["path"] == "old_report.md")

    assert row["retention_class"] == "keep"
    assert row["recommended_action"] == "keep_in_place"
    assert row["note"] == "manifest retention keep"
    assert payload["summary"]["archive_candidates"] == 0


def test_build_inventory_surfaces_large_file_bloat_summary(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    write_file(base / "small.json", "{}", mtime=now - timedelta(days=1))
    write_file(base / "recent_huge.csv", "x" * (50 * 1024 * 1024 + 1), mtime=now - timedelta(days=1))
    write_file(base / "aged_huge.csv", "x" * (50 * 1024 * 1024 + 2), mtime=now - timedelta(days=20))

    payload = inventory.build_inventory(tmp_path, now=now)
    summary = payload["summary"]

    assert summary["large_file_review_rows"] == 1
    assert summary["large_recent_rows"] == 1
    assert summary["largest_files"][0] == {
        "path": "aged_huge.csv",
        "size_bytes": 50 * 1024 * 1024 + 2,
        "retention_class": "30d",
        "recommended_action": "review_large_file",
    }
    assert summary["largest_files"][1]["path"] == "recent_huge.csv"


def test_exit_code_can_fail_on_governance_gap() -> None:
    clean_payload = {"summary": {"governance_missing": []}}
    dirty_payload = {"summary": {"governance_missing": ["manifest.csv"]}}

    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=False) == 0
    assert inventory.exit_code_for(clean_payload, fail_on_governance_gap=True) == 0
    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=True) == 1
