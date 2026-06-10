from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import reports_analysis_archive_apply as archive_apply


def write_file(path: Path, text: str, *, mtime: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    ts = mtime.timestamp()
    os.utime(path, (ts, ts))


def test_dry_run_does_not_move_move_ready_rows(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    source = base / "old_report.md"
    write_file(source, "# old", mtime=now - timedelta(days=100))

    payload = archive_apply.build_apply_rows(tmp_path, execute=False, now=now)
    summary = payload["summary"]

    assert summary["move_ready_rows"] == 1
    assert summary["dry_run_ready_rows"] == 1
    assert summary["applied_rows"] == 0
    assert source.exists()
    assert not (base / "archive" / "root" / "old_report.md").exists()
    assert payload["rows"][0]["status"] == "dry_run_ready"


def test_execute_moves_only_move_ready_rows(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    move_ready = base / "old_report.md"
    review_only = base / "review_report.md"
    write_file(move_ready, "# old", mtime=now - timedelta(days=100))
    write_file(review_only, "# review", mtime=now - timedelta(days=40))

    payload = archive_apply.build_apply_rows(tmp_path, execute=True, now=now)
    rows_by_source = {row["source_path"]: row for row in payload["rows"]}

    assert payload["summary"]["move_ready_rows"] == 1
    assert payload["summary"]["applied_rows"] == 1
    assert rows_by_source["old_report.md"]["status"] == "moved"
    assert rows_by_source["review_report.md"]["status"] == "skipped_not_move_ready"
    assert not move_ready.exists()
    assert (base / "archive" / "root" / "old_report.md").read_text(encoding="utf-8") == "# old"
    assert review_only.exists()


def test_execute_refuses_to_overwrite_existing_destination(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    source = base / "old_report.md"
    destination = base / "archive" / "root" / "old_report.md"
    write_file(source, "# old", mtime=now - timedelta(days=100))
    write_file(destination, "# existing", mtime=now - timedelta(days=1))

    payload = archive_apply.build_apply_rows(tmp_path, execute=True, now=now)

    assert payload["summary"]["applied_rows"] == 0
    assert payload["rows"][0]["status"] == "skipped_destination_exists"
    assert source.exists()
    assert destination.read_text(encoding="utf-8") == "# existing"


def test_referenced_archive_candidate_is_not_move_ready(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    base = tmp_path / "reports" / "analysis"
    source = base / "old_report.md"
    write_file(source, "# old", mtime=now - timedelta(days=100))
    write_file(tmp_path / "scripts" / "consumer.py", 'REPORT = "reports/analysis/old_report.md"\n', mtime=now)

    payload = archive_apply.build_apply_rows(tmp_path, execute=True, now=now)

    assert payload["summary"]["move_ready_rows"] == 0
    assert payload["summary"]["applied_rows"] == 0
    assert payload["rows"][0]["status"] == "skipped_not_move_ready"
    assert source.exists()


def test_safe_report_path_rejects_escape(tmp_path: Path) -> None:
    try:
        archive_apply.safe_report_path(tmp_path, Path("../../outside.md"))
    except ValueError as exc:
        assert "escapes reports/analysis" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_exit_code_can_fail_on_ready_rows() -> None:
    clean_payload = {"summary": {"dry_run_ready_rows": 0}}
    dirty_payload = {"summary": {"dry_run_ready_rows": 1}}

    assert archive_apply.exit_code_for(dirty_payload, fail_on_ready=False) == 0
    assert archive_apply.exit_code_for(clean_payload, fail_on_ready=True) == 0
    assert archive_apply.exit_code_for(dirty_payload, fail_on_ready=True) == 1
