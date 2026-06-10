from __future__ import annotations

from pathlib import Path

from legacy.project_ankara_recent_archive_repair import build_casebook


def test_casebook_records_only_missing_or_mismatched_rows(tmp_path: Path) -> None:
    path = tmp_path / "reports/analysis/ankara_settlement_verification.csv"
    path.parent.mkdir(parents=True)
    path.write_text(
        "date,event_slug,our_tmax_ltac,our_bucket,market_bucket_won,match,local_archive_status,resolution_source\n"
        "2026-04-16,ok,21.00,21,21,yes,found,LTAC\n"
        "2026-04-17,missing,,,,,missing_for_date,LTAC\n"
        "2026-04-18,mismatch,14.00,14,15,no,found,LTAC\n",
        encoding="utf-8",
    )

    rows = build_casebook(tmp_path)

    assert [row["date"] for row in rows] == ["2026-04-17", "2026-04-18"]
    assert rows[0]["issue_type"] == "missing_local_archive"
    assert rows[1]["issue_type"] == "bucket_mismatch"
