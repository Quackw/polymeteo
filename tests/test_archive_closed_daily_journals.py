from __future__ import annotations

import gzip
import json
import os
from unittest.mock import patch
from datetime import date, datetime, timezone
from pathlib import Path

from work.archive_closed_daily_journals import (
    archive_one,
    file_hash_and_lines,
    restore_archive,
    run,
)


def test_server68_config_archives_current_fee_v9_census() -> None:
    config_path = (
        Path(__file__).resolve().parents[1]
        / "config"
        / "weather_journal_archive.server68.json"
    )
    config = json.loads(config_path.read_text(encoding="utf-8"))

    # Runtime readers consume current + previous day; the third uncompressed
    # day would add roughly one full daily capture volume without improving
    # their evidence window.  Older observations remain restorable in the
    # verified gzip archive.
    assert config["hot_days"] == 2
    assert config["max_apply_files_per_run"] == 150

    targets = {row["name"]: row for row in config["targets"]}
    atomic = targets["atomic_probability_passport_generations"]
    assert atomic["directory"] == "outputs/atomic_probability_passport/archive"
    assert atomic["glob"] == "*.json"
    assert atomic["mode"] == "gzip_in_place"
    assert atomic["preserve_conflicting_source"] is True
    assert atomic["min_age_hours"] == 0.25
    target = targets["degree_transition_fee_v9_census_archive"]
    assert target["directory"] == "outputs/degree_transition_fee_v9/census_archive"
    assert target["glob"] == "prefilter_signals.*.jsonl"
    airport = targets["airport_degree_transition_shadow"]
    assert airport["directory"] == (
        "outputs/airport_degree_transition_shadow_v1/journal"
    )
    assert airport["glob"] == "airport_degree_transition_*.jsonl"
    assert targets["temperature_ladder_books"].get("hot_days") is None
    assert targets["us_temperature_ladder_books"]["hot_days"] == 1


def config(root: Path) -> dict:
    return {
        "root": str(root),
        "archive_root": str(root / "archive/cold"),
        "report_path": str(root / "outputs/JOURNAL_ARCHIVE_REPORT.json"),
        "hot_days": 3,
        "min_age_hours": 6,
        "targets": [{
            "name": "books",
            "directory": "outputs/books",
            "glob": "books_*.jsonl",
            "date_regex": r"books_(\d{4}-\d{2}-\d{2})\.jsonl$",
        }],
    }


def write_old(path: Path, body: bytes = b'{"row":1}\n{"row":2}\n') -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp()
    os.utime(path, (old, old))


def test_apply_verifies_archive_before_removing_hot_copy_and_can_restore(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    expected = file_hash_and_lines(source)
    report = run(
        config(tmp_path),
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    row = report["rows"][0]
    archive = Path(row["archive"])
    assert report["archived_count"] == 1
    assert row["restore_verified"] is True
    assert not source.exists()
    assert archive.exists()
    with gzip.open(archive, "rb") as stream:
        assert stream.read() == b'{"row":1}\n{"row":2}\n'
    restored = tmp_path / "restored/books_2026-08-01.jsonl"
    result = restore_archive(archive, restored)
    assert result["status"] == "restored"
    assert file_hash_and_lines(restored) == expected
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    assert json.loads(manifest.read_text().splitlines()[0])["sha256_uncompressed"] == expected[0]


def test_dry_run_and_hot_window_do_not_remove_observations(tmp_path: Path) -> None:
    old = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    hot = tmp_path / "outputs/books/books_2026-08-04.jsonl"
    write_old(old)
    write_old(hot)
    report = run(
        config(tmp_path),
        False,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert report["candidate_count"] == 1
    assert old.exists() and hot.exists()
    assert report["rows"][0]["source"].endswith("books_2026-08-01.jsonl")


def test_target_hot_window_can_archive_redundant_journal_earlier(
    tmp_path: Path,
) -> None:
    main = tmp_path / "outputs/main/books_2026-08-04.jsonl"
    redundant = tmp_path / "outputs/redundant/books_2026-08-04.jsonl"
    write_old(main)
    write_old(redundant)
    cfg = config(tmp_path)
    cfg["hot_days"] = 2
    cfg["targets"] = [
        {
            "name": "main",
            "directory": "outputs/main",
            "glob": "books_*.jsonl",
            "date_regex": r"books_(\d{4}-\d{2}-\d{2})\.jsonl$",
        },
        {
            "name": "redundant",
            "directory": "outputs/redundant",
            "glob": "books_*.jsonl",
            "date_regex": r"books_(\d{4}-\d{2}-\d{2})\.jsonl$",
            "hot_days": 1,
        },
    ]
    report = run(
        cfg,
        False,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert report["candidate_count"] == 1
    assert report["rows"][0]["source"] == str(redundant)
    assert main.exists() and redundant.exists()


def test_existing_identical_archive_recovers_interrupted_manifest_window(tmp_path: Path) -> None:
    source = tmp_path / "books_2026-08-01.jsonl"
    write_old(source)
    destination = tmp_path / "archive/books_2026-08-01.jsonl.gz"
    first = archive_one(source, destination, "books", date(2026, 8, 1))
    assert first["status"] == "archived"
    write_old(source)
    second = archive_one(source, destination, "books", date(2026, 8, 1))
    assert second["status"] == "archived_existing_verified"
    assert second["restore_verified"] is True
    assert not source.exists()


def test_existing_conflicting_archive_keeps_hot_source(tmp_path: Path) -> None:
    source = tmp_path / "books_2026-08-01.jsonl"
    write_old(source)
    destination = tmp_path / "archive/books_2026-08-01.jsonl.gz"
    destination.parent.mkdir(parents=True)
    with gzip.open(destination, "wb") as stream:
        stream.write(b"different\n")
    result = archive_one(source, destination, "books", date(2026, 8, 1))
    assert result["status"] == "archive_conflict"
    assert source.exists()


def test_conflicting_generation_can_preserve_both_verified_versions(tmp_path: Path) -> None:
    source = tmp_path / "generation.json"
    write_old(source, b'{"builder":"old","generation":"same"}\n')
    destination = tmp_path / "generation.json.gz"
    with gzip.open(destination, "wb") as stream:
        stream.write(b'{"builder":"new","generation":"same"}\n')

    result = archive_one(
        source,
        destination,
        "atomic_generations",
        date(2026, 8, 1),
        preserve_conflict=True,
    )

    conflict = Path(result["archive"])
    assert result["status"] == "archived_conflict_preserved"
    assert result["conflict_with"] == str(destination)
    assert result["restore_verified"] is True
    assert not source.exists()
    assert destination.exists() and conflict.exists()
    with gzip.open(conflict, "rb") as stream:
        assert stream.read() == b'{"builder":"old","generation":"same"}\n'


def test_gzip_in_place_preserves_generation_and_manifest(tmp_path: Path) -> None:
    source = tmp_path / "outputs/atomic/archive/generation.json"
    write_old(source, b'{"capture_generation_id":"generation"}\n')
    cfg = config(tmp_path)
    cfg["targets"] = [{
        "name": "atomic_generations",
        "directory": "outputs/atomic/archive",
        "glob": "*.json",
        "mode": "gzip_in_place",
        "min_age_hours": 0.25,
    }]
    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    compressed = source.with_name("generation.json.gz")
    assert report["archived_count"] == 1
    assert not source.exists()
    assert compressed.exists()
    with gzip.open(compressed, "rb") as stream:
        assert stream.read() == b'{"capture_generation_id":"generation"}\n'
    row = json.loads((tmp_path / "archive/cold/manifest.jsonl").read_text())
    assert row["restore_verified"] is True
    assert row["archive"] == str(compressed)


def test_apply_batch_limit_defers_without_dropping_sources(tmp_path: Path) -> None:
    sources = [tmp_path / f"outputs/atomic/archive/generation-{i}.json" for i in range(3)]
    for source in sources:
        write_old(source, b'{"capture_generation_id":"generation"}\n')
    cfg = config(tmp_path)
    cfg["max_apply_files_per_run"] = 2
    cfg["targets"] = [{
        "name": "atomic_generations",
        "directory": "outputs/atomic/archive",
        "glob": "*.json",
        "mode": "gzip_in_place",
        "min_age_hours": 0.25,
    }]

    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )

    assert report["apply_attempt_count"] == 2
    assert report["archived_count"] == 2
    assert report["deferred_count"] == 1
    assert sum(source.exists() for source in sources) == 1
    assert sum(source.with_name(f"{source.name}.gz").exists() for source in sources) == 2


def test_open_source_is_retained_and_reported_as_retryable(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)

    with patch(
        "work.archive_closed_daily_journals.is_open_by_process",
        return_value=True,
    ):
        report = run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()
    assert report["archived_count"] == 0
    assert report["retryable_count"] == 1
    assert report["retryable_bytes"] == source.stat().st_size
    assert report["rows"][0]["status"] == "skipped_open"


def test_source_opened_after_restore_verification_is_not_removed(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)

    with patch(
        "work.archive_closed_daily_journals.is_open_by_process",
        side_effect=[False, True],
    ):
        report = run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()
    assert report["archived_count"] == 0
    assert report["retryable_count"] == 1
    assert report["rows"][0]["status"] == "skipped_open_after_verify"
    assert not Path(report["rows"][0].get("archive", "missing")).exists()


def test_archive_timer_runs_after_rollover_and_retries_through_day() -> None:
    timer = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-journal-archive.timer"
    ).read_text(encoding="utf-8")

    for hour in ("00", "04", "08", "12", "16", "20"):
        assert f"OnCalendar=*-*-* {hour}:10:00 UTC" in timer
    assert "RandomizedDelaySec=10m" in timer
    assert "Persistent=true" in timer
