from __future__ import annotations

from pathlib import Path

from scripts import root_doc_stub_reference_audit as audit


def test_extract_canonical_path_from_stub_line() -> None:
    text = "# Moved\n\nCanonical location: `docs/strategy/POLYMARKET_GUIDE.md`.\n"
    assert audit._extract_canonical_path(text) == "docs/strategy/POLYMARKET_GUIDE.md"


def test_extract_canonical_path_from_markdown_link() -> None:
    root = audit.ROOT
    text = (
        "# Moved\n\n"
        f"Canonical location: [docs/archive/root-status/phase3_status_report.md]({root}/docs/archive/root-status/phase3_status_report.md).\n"
    )
    assert audit._extract_canonical_path(text) == "docs/archive/root-status/phase3_status_report.md"


def test_build_rows_marks_stub_without_non_doc_consumers_as_retire_candidate(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "POLYMARKET_GUIDE.md").write_text(
        "# Moved\n\nCanonical location: `docs/strategy/POLYMARKET_GUIDE.md`.\n",
        encoding="utf-8",
    )
    canonical = tmp_path / "docs/strategy/POLYMARKET_GUIDE.md"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    canonical.write_text("# guide\n", encoding="utf-8")
    (tmp_path / "docs/ROOT_SURFACE_STATUS.md").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs/ROOT_SURFACE_STATUS.md").write_text(
        "POLYMARKET_GUIDE.md\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(
        audit,
        "_git_ls_files",
        lambda: [
            "POLYMARKET_GUIDE.md",
            "docs/strategy/POLYMARKET_GUIDE.md",
            "docs/ROOT_SURFACE_STATUS.md",
        ],
    )
    rows = audit.build_rows(tmp_path)
    by_stub = {row.stub_path: row for row in rows}
    row = by_stub["POLYMARKET_GUIDE.md"]
    assert row.canonical_exists
    assert row.non_doc_ref_count == 0
    assert row.status == "retire_review_candidate"


def test_build_rows_has_no_broken_stubs() -> None:
    rows = audit.build_rows()
    assert all(row.status != "broken_stub" for row in rows)


def test_build_rows_can_be_empty_after_stub_retirement(tmp_path: Path) -> None:
    assert audit.build_rows(tmp_path) == []


def test_write_reports_creates_outputs(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(audit, "REPORT_MD", tmp_path / "audit.md")
    monkeypatch.setattr(audit, "REPORT_CSV", tmp_path / "audit.csv")
    monkeypatch.setattr(audit, "REPORT_JSON", tmp_path / "audit.json")
    rows = [
        audit.StubRow(
            stub_path="POLYMARKET_GUIDE.md",
            canonical_path="docs/strategy/POLYMARKET_GUIDE.md",
            canonical_exists=True,
            non_doc_ref_count=0,
            doc_ref_count=2,
            reference_paths=["docs/ROOT_SURFACE_STATUS.md", "docs/repo-layout.md"],
            status="retire_review_candidate",
            next_action="eligible for controlled retirement review after manual link/path audit",
        )
    ]
    audit.write_reports(rows)
    assert (tmp_path / "audit.md").exists()
    assert (tmp_path / "audit.csv").exists()
    assert (tmp_path / "audit.json").exists()
