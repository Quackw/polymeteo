from __future__ import annotations

import gzip
from pathlib import Path

from scripts.rotate_polymeteo_runtime_artifacts import run_rotation


def test_rotation_dry_run_reports_without_truncating(monkeypatch, tmp_path: Path) -> None:
    import scripts.rotate_polymeteo_runtime_artifacts as rotation

    monkeypatch.setattr(rotation, "BASE_DIR", tmp_path)
    monkeypatch.setattr(rotation, "ARCHIVE_DIR", tmp_path / "archive" / "runtime_artifacts")
    target = tmp_path / "data" / "big.jsonl"
    target.parent.mkdir()
    target.write_text("x" * 20, encoding="utf-8")

    payload = rotation.run_rotation(
        apply=False,
        targets={str(target.relative_to(tmp_path)): 10},
        output_json=tmp_path / "report.json",
        output_md=tmp_path / "report.md",
    )

    assert payload["summary"]["oversized_files"] == 1
    assert payload["summary"]["rotated_files"] == 0
    assert target.read_text(encoding="utf-8") == "x" * 20


def test_rotation_copy_gzips_and_truncates_jsonl(monkeypatch, tmp_path: Path) -> None:
    import scripts.rotate_polymeteo_runtime_artifacts as rotation

    monkeypatch.setattr(rotation, "BASE_DIR", tmp_path)
    monkeypatch.setattr(rotation, "ARCHIVE_DIR", tmp_path / "archive" / "runtime_artifacts")
    target = tmp_path / "data" / "big.jsonl"
    target.parent.mkdir()
    target.write_text("{\"a\":1}\n{\"b\":2}\n", encoding="utf-8")

    payload = rotation.run_rotation(
        apply=True,
        targets={"data/big.jsonl": 5},
        output_json=tmp_path / "report.json",
        output_md=tmp_path / "report.md",
    )

    row = payload["rows"][0]
    assert row["rotated"] is True
    assert target.read_text(encoding="utf-8") == ""
    archive = tmp_path / row["archive_gz"]
    with gzip.open(archive, "rt", encoding="utf-8") as handle:
        assert handle.read() == "{\"a\":1}\n{\"b\":2}\n"


def test_rotation_copy_to_gzip_is_bounded_for_active_writers(tmp_path: Path) -> None:
    import scripts.rotate_polymeteo_runtime_artifacts as rotation

    source = tmp_path / "active.csv"
    archive = tmp_path / "active.csv.gz"
    source.write_text("header\nold\nnew\n", encoding="utf-8")

    rotation.copy_to_gzip(source, archive, max_bytes_to_copy=len("header\nold\n"))

    with gzip.open(archive, "rt", encoding="utf-8") as handle:
        assert handle.read() == "header\nold\n"


def test_rotation_preserves_csv_header(monkeypatch, tmp_path: Path) -> None:
    import scripts.rotate_polymeteo_runtime_artifacts as rotation

    monkeypatch.setattr(rotation, "BASE_DIR", tmp_path)
    monkeypatch.setattr(rotation, "ARCHIVE_DIR", tmp_path / "archive" / "runtime_artifacts")
    target = tmp_path / "reports" / "analysis" / "big.csv"
    target.parent.mkdir(parents=True)
    target.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")

    payload = rotation.run_rotation(
        apply=True,
        targets={"reports/analysis/big.csv": 5},
        output_json=tmp_path / "report.json",
        output_md=tmp_path / "report.md",
    )

    assert payload["summary"]["rotated_files"] == 1
    assert target.read_text(encoding="utf-8") == "a,b\n"


def test_rotation_expands_glob_targets(monkeypatch, tmp_path: Path) -> None:
    import scripts.rotate_polymeteo_runtime_artifacts as rotation

    monkeypatch.setattr(rotation, "BASE_DIR", tmp_path)
    monkeypatch.setattr(rotation, "ARCHIVE_DIR", tmp_path / "archive" / "runtime_artifacts")
    history = tmp_path / "data" / "polymarket_quote_history"
    history.mkdir(parents=True)
    first = history / "2026-06-01.jsonl"
    second = history / "2026-06-02.jsonl"
    first.write_text("x" * 20, encoding="utf-8")
    second.write_text("y" * 3, encoding="utf-8")

    payload = rotation.run_rotation(
        apply=False,
        targets={"data/polymarket_quote_history/*.jsonl": 10},
        output_json=tmp_path / "report.json",
        output_md=tmp_path / "report.md",
    )

    assert [row["path"] for row in payload["rows"]] == [
        "data/polymarket_quote_history/2026-06-01.jsonl",
        "data/polymarket_quote_history/2026-06-02.jsonl",
    ]
    assert payload["summary"]["oversized_files"] == 1
