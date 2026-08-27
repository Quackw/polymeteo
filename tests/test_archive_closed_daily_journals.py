from __future__ import annotations

import gzip
import json
import os
import pytest
from unittest.mock import patch
from datetime import date, datetime, timezone
from pathlib import Path

from work.archive_closed_daily_journals import (
    archive_one,
    file_hash_and_lines,
    restore_archive,
    run,
    write_outbox,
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
    sealed = targets["missed_opportunity_sealed_ledgers"]
    assert sealed["glob"] == "ledger.sealed.*.jsonl"
    assert sealed["mode"] == "gzip_in_place"
    assert targets["degree_transition_accounting_sealed_ledgers"]["glob"] == "journal.sealed.*.jsonl"
    assert targets["flip_paper_sealed_ledgers"]["glob"] == "flip_paper_journal.sealed.*.jsonl"
    observations = targets["weather_architecture_repair_observations"]
    assert observations["date_regex"].startswith("observations_")
    assert observations["hot_days"] == 1
    for name in (
        "legacy_degree_transition_fee_v7_prefilter",
        "legacy_degree_transition_accounting_v5_census",
        "legacy_degree_transition_fee_v4_prefilter",
        "legacy_degree_transition_accounting_v2_census",
    ):
        assert targets[name]["mode"] == "gzip_in_place"
        assert targets[name]["preserve_conflicting_source"] is True
    corrupt = targets["flip_paper_20260727_corrupt_state_archive"]
    assert corrupt["directory"].startswith("outputs/archive/")
    assert corrupt["glob"] == "*.json*"
    assert corrupt["mode"] == "gzip_in_place"
    target = targets["degree_transition_fee_v9_census_archive"]
    assert target["directory"] == "outputs/degree_transition_fee_v9/census_archive"
    assert target["glob"] == "prefilter_signals.*.jsonl"
    airport = targets["airport_degree_transition_shadow"]
    assert airport["directory"] == (
        "outputs/airport_degree_transition_shadow_v1/journal"
    )
    assert airport["glob"] == "airport_degree_transition_*.jsonl"
    assert targets["temperature_ladder_books"]["hot_days"] == 1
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


def test_gzip_in_place_never_recompresses_existing_gzip(tmp_path: Path) -> None:
    directory = tmp_path / "outputs/archive/corrupt"
    source = directory / "legacy.json"
    write_old(source, b'{"legacy":true}\n')
    with gzip.open(directory / "already.json.gz", "wb") as stream:
        stream.write(b'{"already":"compressed"}\n')
    cfg = config(tmp_path)
    cfg["targets"] = [{
        "name": "legacy_corrupt",
        "directory": "outputs/archive/corrupt",
        "glob": "*.json*",
        "mode": "gzip_in_place",
        "min_age_hours": 0,
    }]

    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )

    assert report["archived_count"] == 1
    assert (directory / "legacy.json.gz").exists()
    assert (directory / "already.json.gz").exists()
    assert not (directory / "already.json.gz.gz").exists()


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


def test_fair_queue_round_robins_targets_before_using_batch_budget(
    tmp_path: Path,
) -> None:
    atomic_sources = [
        tmp_path / f"outputs/atomic/archive/generation-{index}.json"
        for index in range(3)
    ]
    for source in atomic_sources:
        write_old(source, b'{"capture_generation_id":"generation"}\n')
    books = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(books)
    cfg = config(tmp_path)
    cfg["max_apply_files_per_run"] = 2
    cfg["targets"] = [
        {
            "name": "atomic_generations",
            "directory": "outputs/atomic/archive",
            "glob": "*.json",
            "mode": "gzip_in_place",
            "min_age_hours": 0.25,
        },
        {
            "name": "books",
            "directory": "outputs/books",
            "glob": "books_*.jsonl",
            "date_regex": r"books_(\d{4}-\d{2}-\d{2})\.jsonl$",
        },
    ]

    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )

    assert report["apply_attempt_count"] == 2
    assert report["archived_count"] == 2
    assert report["deferred_count"] == 2
    assert not books.exists()
    assert sum(source.exists() for source in atomic_sources) == 2


def test_persistent_open_source_does_not_consume_budget_or_starve_closed_source(
    tmp_path: Path,
) -> None:
    held = tmp_path / "outputs/atomic/archive/generation-open.json"
    closed = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(held, b'{"capture_generation_id":"held"}\n')
    write_old(closed)
    cfg = config(tmp_path)
    cfg["max_apply_files_per_run"] = 1
    cfg["targets"] = [
        {
            "name": "atomic_generations",
            "directory": "outputs/atomic/archive",
            "glob": "*.json",
            "mode": "gzip_in_place",
            "min_age_hours": 0.25,
        },
        {
            "name": "books",
            "directory": "outputs/books",
            "glob": "books_*.jsonl",
            "date_regex": r"books_(\d{4}-\d{2}-\d{2})\.jsonl$",
        },
    ]

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value={os.path.realpath(held)},
    ) as snapshot:
        report = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert snapshot.call_count == 1
    assert report["initial_open_count"] == 1
    assert report["apply_attempt_count"] == 1
    assert report["archived_count"] == 1
    assert report["deferred_count"] == 0
    assert report["retryable_count"] == 1
    assert held.exists()
    assert not closed.exists()


def test_retry_ledger_deduplicates_same_file_identity_and_clears_on_success(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)
    open_snapshot = {os.path.realpath(source)}

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=open_snapshot,
    ):
        first = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
        second = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert first["retry_new_count"] == 1
    assert first["retry_repeat_suppressed_count"] == 0
    assert second["retry_new_count"] == 0
    assert second["retry_repeat_suppressed_count"] == 1
    assert first["rows"][0]["retry_ledger_key"] == second["rows"][0][
        "retry_ledger_key"
    ]
    assert second["rows"][0]["retry_observation_count"] == 2
    assert second["rows"][0]["retry_repeat_suppressed"] is True
    ledger_path = Path(second["retry_ledger_path"])
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert len(ledger["entries"]) == 1
    entry = next(iter(ledger["entries"].values()))
    stat = source.stat()
    assert entry["source"] == str(source)
    assert entry["device"] == stat.st_dev
    assert entry["inode"] == stat.st_ino
    assert entry["size"] == stat.st_size
    assert entry["mtime_ns"] == stat.st_mtime_ns
    assert entry["observation_count"] == 2

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=set(),
    ):
        third = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert third["archived_count"] == 1
    assert third["retry_ledger_entry_count"] == 0
    assert json.loads(ledger_path.read_text(encoding="utf-8"))["entries"] == {}


def test_persisted_retry_precedes_new_files_under_one_file_cap(
    tmp_path: Path,
) -> None:
    retry = tmp_path / "outputs/atomic/retry.json"
    write_old(retry, b'{"retry":true}\n')
    cfg = config(tmp_path)
    cfg["max_apply_files_per_run"] = 1
    cfg["targets"] = [{
        "name": "atomic",
        "directory": "outputs/atomic",
        "glob": "*.json",
        "mode": "gzip_in_place",
        "min_age_hours": 0,
    }]

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value={os.path.realpath(retry)},
    ):
        first = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert first["retry_new_count"] == 1
    assert retry.exists()

    newcomer = tmp_path / "outputs/atomic/new.json"
    write_old(newcomer, b'{"new":true}\n')
    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=set(),
    ):
        second = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert second["apply_attempt_count"] == 1
    assert second["archived_count"] == 1
    assert second["deferred_count"] == 1
    assert not retry.exists()
    assert retry.with_name("retry.json.gz").exists()
    assert newcomer.exists()


def test_persisted_retry_precedes_unseen_file_in_earlier_target(
    tmp_path: Path,
) -> None:
    retry = tmp_path / "outputs/b/retry.json"
    write_old(retry)
    cfg = config(tmp_path)
    cfg["max_apply_files_per_run"] = 1
    cfg["targets"] = [
        {
            "name": "a",
            "directory": "outputs/a",
            "glob": "*.json",
            "mode": "gzip_in_place",
            "min_age_hours": 0,
        },
        {
            "name": "b",
            "directory": "outputs/b",
            "glob": "*.json",
            "mode": "gzip_in_place",
            "min_age_hours": 0,
        },
    ]
    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value={os.path.realpath(retry)},
    ):
        run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    unseen = tmp_path / "outputs/a/unseen.json"
    write_old(unseen)

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=set(),
    ):
        report = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert report["apply_attempt_count"] == 1
    assert not retry.exists()
    assert unseen.exists()


def test_corrupt_retry_ledger_fails_closed_before_touching_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    ledger = tmp_path / "outputs/JOURNAL_ARCHIVE_RETRY_LEDGER.json"
    ledger.write_text("{not-json\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="retry ledger unreadable"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()
    assert not (tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz").exists()


def test_structurally_corrupt_retry_ledger_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    ledger = tmp_path / "outputs/JOURNAL_ARCHIVE_RETRY_LEDGER.json"
    ledger.write_text(json.dumps({
        "schema_version": "weather_journal_archive_retry_ledger_v1",
        "entries": {"not-an-identity": {"source": str(source)}},
    }), encoding="utf-8")

    with pytest.raises(RuntimeError, match="retry ledger row invalid"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()


def test_retry_ledger_identity_mismatch_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    stat = source.stat()
    invalid_key = "0" * 64
    ledger = tmp_path / "outputs/JOURNAL_ARCHIVE_RETRY_LEDGER.json"
    ledger.write_text(json.dumps({
        "schema_version": "weather_journal_archive_retry_ledger_v1",
        "entries": {
            invalid_key: {
                "key": invalid_key,
                "source": str(source),
                "canonical_source": os.path.realpath(source),
                "device": stat.st_dev,
                "inode": stat.st_ino,
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "observation_count": 1,
            },
        },
    }), encoding="utf-8")

    with pytest.raises(RuntimeError, match="retry ledger identity mismatch"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()
    assert not (
        tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    ).exists()


def test_corrupt_outbox_fails_closed_before_touching_source(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    outbox = tmp_path / "outputs/JOURNAL_ARCHIVE_OUTBOX.json"
    outbox.write_text("[]\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="archive outbox schema mismatch"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()


def test_outbox_recovers_crash_after_unlink_before_manifest_append(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)

    with patch(
        "work.archive_closed_daily_journals.append_manifest_once",
        side_effect=RuntimeError("simulated manifest crash"),
    ):
        crashed = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    archive = tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    outbox = Path(crashed["outbox_path"])
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    assert crashed["error_count"] == 1
    assert crashed["outbox_pending_count"] == 1
    assert not source.exists()
    assert archive.exists()
    assert not manifest.exists()
    assert len(json.loads(outbox.read_text(encoding="utf-8"))["entries"]) == 1

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )

    assert recovered["error_count"] == 0
    assert recovered["outbox_reconciled_count"] == 1
    assert recovered["outbox_pending_count"] == 0
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 1
    assert json.loads(outbox.read_text(encoding="utf-8"))["entries"] == {}


def test_outbox_recovers_crash_after_prepare_before_source_unlink(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)

    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("simulated unlink crash"),
    ):
        crashed = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert crashed["error_count"] == 1
    assert crashed["outbox_pending_count"] == 1
    assert source.exists()

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert recovered["outbox_reconciled_count"] == 1
    assert recovered["outbox_pending_count"] == 0
    assert not source.exists()


def test_pending_open_outbox_source_is_not_attempted_twice(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)

    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("simulated unlink crash"),
    ):
        crashed = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert crashed["outbox_pending_count"] == 1

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value={os.path.realpath(source)},
    ):
        pending = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    source_rows = [
        row for row in pending["rows"] if row.get("source") == str(source)
    ]
    assert [row["status"] for row in source_rows] == [
        "skipped_open_outbox_reconcile"
    ]
    assert pending["apply_attempt_count"] == 0
    assert pending["outbox_pending_count"] == 1
    assert source.exists()


def test_outbox_reconciliation_does_not_duplicate_committed_manifest_row(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)
    calls = 0

    def fail_only_when_clearing(path: Path, entries: dict) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated outbox clear crash")
        write_outbox(path, entries)

    with patch(
        "work.archive_closed_daily_journals.write_outbox",
        side_effect=fail_only_when_clearing,
    ):
        crashed = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    manifest = tmp_path / "archive/cold/manifest.jsonl"
    assert crashed["error_count"] == 1
    assert crashed["outbox_pending_count"] == 1
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 1

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    reconciled = next(
        row for row in recovered["rows"]
        if row.get("status") == "archived_outbox_reconciled"
    )
    assert reconciled["manifest_append_replayed"] is False
    assert recovered["outbox_pending_count"] == 0
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 1


def test_conflicting_committed_manifest_row_blocks_before_source_unlink(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)
    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("leave prepared transaction"),
    ):
        prepared = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert prepared["outbox_pending_count"] == 1
    outbox = json.loads(
        (tmp_path / "outputs/JOURNAL_ARCHIVE_OUTBOX.json").read_text()
    )["entries"]
    transaction_id = next(iter(outbox))
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    manifest.write_text(json.dumps({
        "transaction_id": transaction_id,
        "status": "forged_wrong_row",
    }) + "\n", encoding="utf-8")

    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )

    assert report["error_count"] == 1
    assert report["rows"][0]["status"] == "outbox_manifest_identity_mismatch"
    assert report["outbox_pending_count"] == 1
    assert source.exists()
    assert json.loads(manifest.read_text())["status"] == "forged_wrong_row"


def test_changed_source_supersedes_prepared_snapshot_without_wedging(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original_body = b'{"row":1}\n'
    changed_body = original_body + b'{"late":true}\n'
    write_old(source, original_body)
    cfg = config(tmp_path)
    original_write_outbox = write_outbox
    calls = 0

    def mutate_after_prepare(path: Path, entries: dict) -> None:
        nonlocal calls
        original_write_outbox(path, entries)
        calls += 1
        if calls == 1:
            with source.open("ab") as stream:
                stream.write(b'{"late":true}\n')
                stream.flush()
                os.fsync(stream.fileno())
            old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
            os.utime(source, (old, old))

    with patch(
        "work.archive_closed_daily_journals.write_outbox",
        side_effect=mutate_after_prepare,
    ):
        first = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    canonical = (
        tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    )
    assert first["rows"][0]["status"] == "skipped_source_changed_after_prepare"
    assert first["outbox_pending_count"] == 1
    assert source.read_bytes() == changed_body
    assert canonical.exists()

    second = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    row = next(
        item for item in second["rows"]
        if item["status"] == "superseded_snapshot_preserved_source_deferred"
    )
    superseded = Path(row["archive"])
    assert second["error_count"] == 0
    assert second["archived_count"] == 0
    assert second["saved_bytes"] == 0
    assert second["superseded_preserved_count"] == 1
    assert second["outbox_pending_count"] == 0
    assert second["retryable_count"] == 1
    assert second["apply_attempt_count"] == 0
    assert source.read_bytes() == changed_body
    assert not canonical.exists()
    assert superseded.exists()
    with gzip.open(superseded, "rb") as stream:
        assert stream.read() == original_body
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    first_manifest = json.loads(manifest.read_text(encoding="utf-8"))
    assert first_manifest["status"] == "archived_superseded_snapshot_preserved"
    assert first_manifest["source_retained"] is True
    assert first_manifest["saved_bytes"] == 0
    assert isinstance(first_manifest["prepared_saved_bytes"], int)
    assert first_manifest["prepared_source_bytes"] == len(original_body)

    third = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert third["archived_count"] == 1
    assert third["outbox_pending_count"] == 0
    assert not source.exists()
    assert canonical.exists()
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == changed_body
    manifest_rows = [
        json.loads(line)
        for line in manifest.read_text(encoding="utf-8").splitlines()
    ]
    assert len(manifest_rows) == 2
    assert len({item["transaction_id"] for item in manifest_rows}) == 2

    fourth = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert fourth["archived_count"] == 0
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 2


def test_supersede_recovers_crash_after_move_before_outbox_update(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source, b'{"row":1}\n')
    cfg = config(tmp_path)

    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("leave prepared source"),
    ):
        prepared = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert prepared["outbox_pending_count"] == 1
    with source.open("ab") as stream:
        stream.write(b'{"late":true}\n')
        stream.flush()
        os.fsync(stream.fileno())
    old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
    os.utime(source, (old, old))

    with patch(
        "work.archive_closed_daily_journals.persist_outbox_entry",
        side_effect=OSError("crash after deterministic move"),
    ):
        interrupted = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert interrupted["error_count"] == 1
    assert interrupted["outbox_pending_count"] == 1
    assert source.exists()
    canonical = (
        tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    )
    assert not canonical.exists()
    superseded = list(canonical.parent.glob("*.superseded-*.gz"))
    assert len(superseded) == 1

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert recovered["error_count"] == 0
    assert recovered["outbox_pending_count"] == 0
    assert recovered["superseded_preserved_count"] == 1
    assert source.exists()
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 1


def test_superseded_pending_transaction_never_claims_missing_changed_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)
    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("leave prepared transaction"),
    ):
        run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    with source.open("ab") as stream:
        stream.write(b'{"late":true}\n')
        stream.flush()
        os.fsync(stream.fileno())
    old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
    os.utime(source, (old, old))
    with patch(
        "work.archive_closed_daily_journals.append_manifest_once",
        side_effect=OSError("crash after superseded outbox"),
    ):
        interrupted = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert interrupted["outbox_pending_count"] == 1
    source.unlink()

    report = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert report["error_count"] == 1
    assert report["rows"][0]["status"] == "outbox_superseded_source_missing"
    assert report["outbox_pending_count"] == 1
    assert not (tmp_path / "archive/cold/manifest.jsonl").exists()


def test_reused_committed_canonical_is_copied_not_moved_on_supersede(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original = b'{"row":1}\n'
    changed = original + b'{"late":true}\n'
    write_old(source, original)
    cfg = config(tmp_path)
    first = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert first["archived_count"] == 1
    canonical = Path(first["rows"][0]["archive"])
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    first_manifest = json.loads(manifest.read_text())
    write_old(source, original)
    original_write_outbox = write_outbox
    calls = 0

    def mutate_after_prepare(path: Path, entries: dict) -> None:
        nonlocal calls
        original_write_outbox(path, entries)
        calls += 1
        if calls == 1:
            source.write_bytes(changed)
            old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
            os.utime(source, (old, old))

    with patch(
        "work.archive_closed_daily_journals.write_outbox",
        side_effect=mutate_after_prepare,
    ):
        run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    superseded_cycle = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert superseded_cycle["superseded_preserved_count"] == 1
    assert canonical.exists()
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == original
    later = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    conflict_row = next(
        row for row in later["rows"]
        if row["status"] == "archived_conflict_preserved"
    )
    assert not source.exists()
    with gzip.open(Path(conflict_row["archive"]), "rb") as stream:
        assert stream.read() == changed
    assert first_manifest["archive"] == str(canonical)
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == original
    manifest_rows = [json.loads(line) for line in manifest.read_text().splitlines()]
    assert len(manifest_rows) == 3
    assert len({row["transaction_id"] for row in manifest_rows}) == 3


def test_orphan_canonical_after_outbox_failure_preserves_later_source_version(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original = b'{"row":1}\n'
    changed = original + b'{"late":true}\n'
    write_old(source, original)
    cfg = config(tmp_path)
    with patch(
        "work.archive_closed_daily_journals.write_outbox",
        side_effect=OSError("crash before durable outbox"),
    ):
        interrupted = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert interrupted["error_count"] == 1
    canonical = tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    assert canonical.exists() and source.exists()
    source.write_bytes(changed)
    old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
    os.utime(source, (old, old))

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    row = next(
        item for item in recovered["rows"]
        if item["status"] == "archived_conflict_preserved"
    )
    assert recovered["error_count"] == 0
    assert not source.exists()
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == original
    with gzip.open(Path(row["archive"]), "rb") as stream:
        assert stream.read() == changed
    assert row["conflict_with"] == str(canonical)
    assert row["conflict_with_restore_verified"] is True


def test_append_during_final_open_check_is_retained_for_supersede(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original = b'{"row":1}\n'
    changed = original + b'{"late":true}\n'
    write_old(source, original)
    calls = 0

    def append_then_report_closed(
        path: Path, *, open_paths: set[str] | None = None,
    ) -> bool:
        nonlocal calls
        if open_paths is None and path == source and calls == 0:
            calls += 1
            with source.open("ab") as stream:
                stream.write(b'{"late":true}\n')
                stream.flush()
                os.fsync(stream.fileno())
            old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
            os.utime(source, (old, old))
        return False

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=set(),
    ), patch(
        "work.archive_closed_daily_journals.is_open_by_process",
        side_effect=append_then_report_closed,
    ):
        report = run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert report["archived_count"] == 0
    assert report["retryable_count"] == 1
    assert source.read_bytes() == changed
    assert report["rows"][0]["status"] == "skipped_source_changed_after_claim"
    assert report["outbox_pending_count"] == 1


def test_reconcile_append_during_final_open_check_retains_changed_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original = b'{"row":1}\n'
    changed = original + b'{"late":true}\n'
    write_old(source, original)
    cfg = config(tmp_path)
    with patch(
        "work.archive_closed_daily_journals.unlink_source",
        side_effect=OSError("leave prepared transaction"),
    ):
        prepared = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    assert prepared["outbox_pending_count"] == 1
    calls = 0

    def append_then_report_closed(
        path: Path, *, open_paths: set[str] | None = None,
    ) -> bool:
        nonlocal calls
        if open_paths is None and path == source and calls == 0:
            calls += 1
            with source.open("ab") as stream:
                stream.write(b'{"late":true}\n')
                stream.flush()
                os.fsync(stream.fileno())
            old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
            os.utime(source, (old, old))
        return False

    with patch(
        "work.archive_closed_daily_journals.open_paths_by_process",
        return_value=set(),
    ), patch(
        "work.archive_closed_daily_journals.is_open_by_process",
        side_effect=append_then_report_closed,
    ):
        report = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert report["archived_count"] == 0
    assert report["retryable_count"] == 1
    assert report["outbox_pending_count"] == 1
    assert report["rows"][0]["status"] == "skipped_source_changed_after_claim"
    assert source.read_bytes() == changed


def test_source_recreated_during_claim_replays_committed_row_without_moving_it(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    original = b'{"row":1}\n'
    recreated = b'{"new":true}\n'
    write_old(source, original)
    cfg = config(tmp_path)
    original_replace = os.replace

    def recreate_after_claim(old_path: str | Path, new_path: str | Path) -> None:
        original_replace(old_path, new_path)
        if Path(old_path) == source and ".archive-claim-" in Path(new_path).name:
            source.write_bytes(recreated)
            old = datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() + 1
            os.utime(source, (old, old))

    original_write_outbox = write_outbox

    def fail_clear(path: Path, entries: dict) -> None:
        if not entries:
            raise OSError("crash after committed manifest before outbox clear")
        original_write_outbox(path, entries)

    with patch(
        "work.archive_closed_daily_journals.os.replace",
        side_effect=recreate_after_claim,
    ), patch(
        "work.archive_closed_daily_journals.write_outbox",
        side_effect=fail_clear,
    ):
        interrupted = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    canonical = tmp_path / "archive/cold/books/2026/08/books_2026-08-01.jsonl.gz"
    assert interrupted["error_count"] == 1
    assert interrupted["outbox_pending_count"] == 1
    assert source.read_bytes() == recreated
    assert len(manifest.read_text().splitlines()) == 1
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == original

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert recovered["error_count"] == 0
    assert recovered["outbox_pending_count"] == 0
    assert recovered["retryable_count"] == 1
    assert recovered["rows"][0]["status"] == (
        "archived_outbox_reconciled_source_recreated"
    )
    assert source.read_bytes() == recreated
    assert len(manifest.read_text().splitlines()) == 1
    with gzip.open(canonical, "rb") as stream:
        assert stream.read() == original


def test_torn_final_manifest_row_is_recovered_only_from_durable_outbox(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    cfg = config(tmp_path)

    def write_torn_tail(path: Path, row: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (
            json.dumps(row, ensure_ascii=True, sort_keys=True) + "\n"
        ).encode("utf-8")
        with path.open("ab") as stream:
            stream.write(payload[: len(payload) // 2])
            stream.flush()
            os.fsync(stream.fileno())
        raise OSError("simulated crash during manifest append")

    with patch(
        "work.archive_closed_daily_journals.append_manifest",
        side_effect=write_torn_tail,
    ):
        interrupted = run(
            cfg,
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    torn = manifest.read_bytes()
    assert interrupted["error_count"] == 1
    assert interrupted["outbox_pending_count"] == 1
    assert not source.exists()
    assert torn and not torn.endswith(b"\n")

    recovered = run(
        cfg,
        True,
        today=date(2026, 8, 5),
        now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
    )
    assert recovered["error_count"] == 0
    assert recovered["outbox_reconciled_count"] == 1
    assert recovered["outbox_pending_count"] == 0
    rows = manifest.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 1
    assert json.loads(rows[0])["transaction_id"]
    quarantines = list(manifest.parent.glob("manifest.jsonl.torn-*.quarantine"))
    assert len(quarantines) == 1
    assert quarantines[0].read_bytes() == torn


@pytest.mark.parametrize(
    "manifest_body",
    [
        b'{"valid":true}\nnot-json\n',
        b'{"transaction_id":"not-backed"',
    ],
)
def test_manifest_corruption_without_matching_outbox_fails_closed(
    tmp_path: Path,
    manifest_body: bytes,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(manifest_body)

    with pytest.raises(RuntimeError, match="archive manifest"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert source.exists()
    assert manifest.read_bytes() == manifest_body
    assert not list(manifest.parent.glob("manifest.jsonl.torn-*.quarantine"))


def test_invalid_outbox_cannot_authorize_torn_manifest_truncation(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(b"{")
    outbox = tmp_path / "outputs/JOURNAL_ARCHIVE_OUTBOX.json"
    outbox.write_text(json.dumps({
        "schema_version": "weather_journal_archive_outbox_v1",
        "entries": {
            "not-a-valid-transaction": {
                "transaction_id": "different",
                "source": str(source),
                "archive": "archive.gz",
                "sha256_uncompressed": "0" * 64,
                "line_count": 1,
                "source_bytes": 1,
            },
        },
    }), encoding="utf-8")

    with pytest.raises(RuntimeError, match="final unterminated row"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert manifest.read_bytes() == b"{"
    assert source.exists()
    assert not list(manifest.parent.glob("manifest.jsonl.torn-*.quarantine"))


def test_semantically_invalid_superseded_outbox_cannot_truncate_manifest(
    tmp_path: Path,
) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    digest, lines, size = file_hash_and_lines(source)
    archive = tmp_path / "archive/cold/books/prepared.gz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(archive, "wb") as stream:
        stream.write(source.read_bytes())
    transaction_id = "a" * 64
    prepared = {
        "transaction_id": transaction_id,
        "source": str(source),
        "archive": str(archive),
        "sha256_uncompressed": digest,
        "line_count": lines,
        "source_bytes": size,
        "status": "archived_superseded_snapshot_preserved",
        "source_retained": True,
        # Deliberately missing canonical_archive: reconcile rejects this phase.
    }
    outbox = tmp_path / "outputs/JOURNAL_ARCHIVE_OUTBOX.json"
    write_outbox(outbox, {transaction_id: prepared})
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    payload = (
        json.dumps(prepared, ensure_ascii=True, sort_keys=True) + "\n"
    ).encode("utf-8")
    torn = payload[:31]
    manifest.write_bytes(torn)

    with pytest.raises(RuntimeError, match="final unterminated row"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert manifest.read_bytes() == torn
    assert source.exists()
    assert archive.exists()
    assert not list(manifest.parent.glob("manifest.jsonl.torn-*.quarantine"))


def test_missing_archive_outbox_cannot_truncate_manifest(tmp_path: Path) -> None:
    source = tmp_path / "outputs/books/books_2026-08-01.jsonl"
    write_old(source)
    digest, lines, size = file_hash_and_lines(source)
    transaction_id = "b" * 64
    prepared = {
        "transaction_id": transaction_id,
        "source": str(source),
        "archive": str(tmp_path / "archive/cold/books/missing.gz"),
        "sha256_uncompressed": digest,
        "line_count": lines,
        "source_bytes": size,
        "status": "archived",
    }
    outbox = tmp_path / "outputs/JOURNAL_ARCHIVE_OUTBOX.json"
    write_outbox(outbox, {transaction_id: prepared})
    manifest = tmp_path / "archive/cold/manifest.jsonl"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(prepared, ensure_ascii=True, sort_keys=True) + "\n"
    ).encode("utf-8")
    torn = payload[:31]
    manifest.write_bytes(torn)

    with pytest.raises(RuntimeError, match="final unterminated row"):
        run(
            config(tmp_path),
            True,
            today=date(2026, 8, 5),
            now_timestamp=datetime(2026, 8, 5, tzinfo=timezone.utc).timestamp(),
        )

    assert manifest.read_bytes() == torn
    assert source.exists()
    assert not list(manifest.parent.glob("manifest.jsonl.torn-*.quarantine"))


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

    def opened_only_at_final_check(
        _path: Path, *, open_paths: set[str] | None = None,
    ) -> bool:
        return open_paths is None

    with patch(
        "work.archive_closed_daily_journals.is_open_by_process",
        side_effect=opened_only_at_final_check,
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


def test_source_changed_while_transaction_is_prepared_is_not_removed(
    tmp_path: Path,
) -> None:
    source = tmp_path / "books_2026-08-01.jsonl"
    write_old(source)
    destination = tmp_path / "archive/books_2026-08-01.jsonl.gz"
    prepared: list[dict] = []

    def mutate_after_prepare(row: dict) -> None:
        prepared.append(dict(row))
        with source.open("ab") as stream:
            stream.write(b'{"late":true}\n')
            stream.flush()
            os.fsync(stream.fileno())

    result = archive_one(
        source,
        destination,
        "books",
        date(2026, 8, 1),
        initial_open_paths=set(),
        prepare_transaction=mutate_after_prepare,
    )

    assert len(prepared) == 1
    assert result["status"] == "skipped_source_changed_after_prepare"
    assert source.exists()
    assert destination.exists()


def test_archive_timer_runs_after_rollover_and_retries_through_day() -> None:
    timer = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-journal-archive.timer"
    ).read_text(encoding="utf-8")

    for hour in ("00", "04", "08", "12", "16", "20"):
        assert f"OnCalendar=*-*-* {hour}:10:00 UTC" in timer
    assert "RandomizedDelaySec=10m" in timer
    assert "Persistent=true" in timer
