from __future__ import annotations

from pathlib import Path

from scripts.polymeteo_source_upgrade_package_outputs import write_csv_bundle, write_markdown_bundle


def test_write_markdown_bundle_writes_parent_dirs_and_returns_paths(tmp_path: Path) -> None:
    written = write_markdown_bundle(
        tmp_path,
        [
            (Path("reports/analysis/a.md"), "# A\n"),
            (Path("reports/analysis/nested/b.md"), "# B\n"),
        ],
    )

    assert written["reports/analysis/a.md"] == tmp_path / "reports/analysis/a.md"
    assert written["reports/analysis/nested/b.md"].read_text(encoding="utf-8") == "# B\n"


def test_write_csv_bundle_writes_csv_payloads(tmp_path: Path) -> None:
    write_csv_bundle(
        tmp_path,
        [
            (
                Path("reports/analysis/sample.csv"),
                [{"icao": "KSEA", "score": 1}, {"icao": "KLAX", "score": 2}],
            )
        ],
    )

    text = (tmp_path / "reports/analysis/sample.csv").read_text(encoding="utf-8")
    assert "icao,score" in text
    assert "KSEA,1" in text
