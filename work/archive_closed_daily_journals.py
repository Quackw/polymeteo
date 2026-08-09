#!/usr/bin/env python3
"""Archive closed daily JSONL journals with verified, reversible gzip copies."""

from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=True, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_manifest(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=True, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def file_hash_and_lines(path: Path) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    lines = 0
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            lines += chunk.count(b"\n")
            size += len(chunk)
    return digest.hexdigest(), lines, size


def gzip_hash_and_lines(path: Path) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    lines = 0
    size = 0
    with gzip.open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            lines += chunk.count(b"\n")
            size += len(chunk)
    return digest.hexdigest(), lines, size


def is_open_by_process(path: Path) -> bool:
    proc = Path("/proc")
    if not proc.exists():
        return False
    wanted = str(path.resolve())
    for fd_dir in proc.glob("[0-9]*/fd"):
        try:
            descriptors = list(fd_dir.iterdir())
        except (OSError, PermissionError):
            continue
        for descriptor in descriptors:
            try:
                if os.path.realpath(descriptor) == wanted:
                    return True
            except OSError:
                continue
    return False


def retryable_row(source: Path, status: str) -> dict[str, Any]:
    """Describe a safe retry without claiming that the source was archived."""

    try:
        source_bytes = source.stat().st_size
    except OSError:
        source_bytes = 0
    return {
        "source": str(source),
        "source_bytes": source_bytes,
        "retryable": True,
        "status": status,
    }


def safe_file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def same_file_snapshot(before: os.stat_result, after: os.stat_result) -> bool:
    return bool(
        before.st_dev == after.st_dev
        and before.st_ino == after.st_ino
        and before.st_size == after.st_size
        and before.st_mtime_ns == after.st_mtime_ns
    )


def archive_destination(
    archive_root: Path, target_name: str, source: Path, day: date
) -> Path:
    return archive_root / target_name / f"{day:%Y}" / f"{day:%m}" / f"{source.name}.gz"


def eligible_files(
    config: dict[str, Any], today: date
) -> Iterable[tuple[dict[str, Any], Path, date]]:
    root = Path(config["root"])
    for target in config.get("targets", []):
        directory = root / target["directory"]
        if target.get("mode") == "gzip_in_place":
            for path in sorted(directory.glob(target.get("glob", "*.json"))):
                modified_day = datetime.fromtimestamp(
                    path.stat().st_mtime, tz=timezone.utc
                ).date()
                yield target, path, modified_day
            continue
        pattern = re.compile(target["date_regex"])
        hot_days = max(1, int(target.get("hot_days", config.get("hot_days", 3))))
        first_hot_day = today - timedelta(days=hot_days - 1)
        for path in sorted(directory.glob(target.get("glob", "*.jsonl"))):
            match = pattern.search(path.name)
            if not match:
                continue
            try:
                day = date.fromisoformat(match.group(1))
            except (ValueError, IndexError):
                continue
            if day < first_hot_day:
                yield target, path, day


def verified_identity(path: Path, *, compressed: bool) -> tuple[str, int, int]:
    return gzip_hash_and_lines(path) if compressed else file_hash_and_lines(path)


def archive_one(
    source: Path,
    destination: Path,
    target_name: str,
    day: date,
    *,
    preserve_conflict: bool = False,
) -> dict[str, Any]:
    before = source.stat()
    if is_open_by_process(source):
        return retryable_row(source, "skipped_open")

    source_identity = file_hash_and_lines(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if verified_identity(destination, compressed=True) != source_identity:
            if preserve_conflict:
                conflict_destination = destination.with_name(
                    f"{destination.stem}.conflict-{source_identity[0][:12]}.gz"
                )
                row = archive_one(
                    source,
                    conflict_destination,
                    target_name,
                    day,
                    preserve_conflict=False,
                )
                if row.get("status") in {"archived", "archived_existing_verified"}:
                    row["status"] = "archived_conflict_preserved"
                    row["conflict_with"] = str(destination)
                return row
            return {
                "source": str(source),
                "archive": str(destination),
                "status": "archive_conflict",
            }
        try:
            after = source.stat()
        except FileNotFoundError:
            return retryable_row(source, "skipped_source_disappeared")
        if not same_file_snapshot(before, after):
            return retryable_row(source, "skipped_source_changed")
        if is_open_by_process(source):
            return retryable_row(source, "skipped_open_after_verify")
        source.unlink()
        return {
            "archived_at_utc": now_utc(),
            "target": target_name,
            "date": day.isoformat(),
            "source": str(source),
            "archive": str(destination),
            "source_bytes": source_identity[2],
            "compressed_bytes": destination.stat().st_size,
            "saved_bytes": source_identity[2] - destination.stat().st_size,
            "line_count": source_identity[1],
            "sha256_uncompressed": source_identity[0],
            "restore_verified": True,
            "status": "archived_existing_verified",
        }

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with source.open("rb") as src, temporary.open("wb") as raw_output:
            with gzip.GzipFile(
                filename="", mode="wb", fileobj=raw_output, compresslevel=6, mtime=0
            ) as compressed:
                shutil.copyfileobj(src, compressed, length=1024 * 1024)
            raw_output.flush()
            os.fsync(raw_output.fileno())

        try:
            after = source.stat()
        except FileNotFoundError:
            return retryable_row(source, "skipped_source_disappeared")
        if not same_file_snapshot(before, after):
            return retryable_row(source, "skipped_source_changed")
        if gzip_hash_and_lines(temporary) != source_identity:
            raise RuntimeError("archive restore verification failed")
        if is_open_by_process(source):
            return retryable_row(source, "skipped_open_after_verify")

        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        compressed_bytes = destination.stat().st_size
        source.unlink()
        return {
            "archived_at_utc": now_utc(),
            "target": target_name,
            "date": day.isoformat(),
            "source": str(source),
            "archive": str(destination),
            "source_bytes": source_identity[2],
            "compressed_bytes": compressed_bytes,
            "saved_bytes": source_identity[2] - compressed_bytes,
            "line_count": source_identity[1],
            "sha256_uncompressed": source_identity[0],
            "restore_verified": True,
            "status": "archived",
        }
    finally:
        temporary.unlink(missing_ok=True)


def restore_archive(archive: Path, destination: Path) -> dict[str, Any]:
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with gzip.open(archive, "rb") as src, temporary.open("wb") as output:
            shutil.copyfileobj(src, output, length=1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        if gzip_hash_and_lines(archive) != file_hash_and_lines(temporary):
            raise RuntimeError("restored file does not match archive")
        os.replace(temporary, destination)
        digest, lines, size = file_hash_and_lines(destination)
        return {
            "archive": str(archive),
            "destination": str(destination),
            "bytes": size,
            "line_count": lines,
            "sha256": digest,
            "status": "restored",
        }
    finally:
        temporary.unlink(missing_ok=True)


def run(
    config: dict[str, Any], apply: bool, *, today: date | None = None,
    now_timestamp: float | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(timezone.utc).date()
    root = Path(config["root"])
    archive_root = Path(config.get("archive_root") or root / "archive" / "cold")
    observed_now = now_timestamp or datetime.now(timezone.utc).timestamp()
    rows: list[dict[str, Any]] = []
    max_apply_files = max(0, int(config.get("max_apply_files_per_run", 0)))
    apply_attempts = 0
    deferred_count = 0

    for target, source, day in eligible_files(config, today):
        if target.get("mode") == "gzip_in_place":
            destination = source.with_name(f"{source.name}.gz")
        else:
            destination = archive_destination(archive_root, target["name"], source, day)
        target_minimum_age = float(
            target.get("min_age_hours", config.get("min_age_hours", 6))
        ) * 3600
        if observed_now - source.stat().st_mtime < target_minimum_age:
            rows.append({"source": str(source), "status": "skipped_too_fresh"})
            continue
        if not apply:
            rows.append({
                "source": str(source),
                "archive": str(destination),
                "source_bytes": source.stat().st_size,
                "status": "dry_run_candidate",
            })
            continue
        if max_apply_files and apply_attempts >= max_apply_files:
            deferred_count += 1
            continue
        apply_attempts += 1
        try:
            row = archive_one(
                source,
                destination,
                target["name"],
                day,
                preserve_conflict=bool(target.get("preserve_conflicting_source", False)),
            )
        except (OSError, RuntimeError) as exc:
            row = {
                "source": str(source),
                "source_bytes": safe_file_size(source),
                "status": "archive_error",
                "error": f"{type(exc).__name__}:{exc}",
            }
        rows.append(row)
        if row.get("status") in {
            "archived",
            "archived_existing_verified",
            "archived_conflict_preserved",
        }:
            append_manifest(archive_root / "manifest.jsonl", row)

    error_count = sum(
        row.get("status") in {"archive_conflict", "archive_error"}
        for row in rows
    )
    retryable_rows = [row for row in rows if row.get("retryable") is True]
    report = {
        "generated_at_utc": now_utc(),
        "mode": "apply" if apply else "dry_run",
        "root": str(root),
        "archive_root": str(archive_root),
        "hot_days": max(1, int(config.get("hot_days", 3))),
        "max_apply_files_per_run": max_apply_files,
        "apply_attempt_count": apply_attempts,
        "deferred_count": deferred_count,
        "candidate_count": sum(row.get("status") == "dry_run_candidate" for row in rows),
        "archived_count": sum(
            row.get("status")
            in {
                "archived",
                "archived_existing_verified",
                "archived_conflict_preserved",
            }
            for row in rows
        ),
        "skipped_count": sum(str(row.get("status") or "").startswith("skipped") for row in rows),
        "retryable_count": len(retryable_rows),
        "retryable_bytes": sum(int(row.get("source_bytes") or 0) for row in retryable_rows),
        "error_count": error_count,
        "source_bytes": sum(int(row.get("source_bytes") or 0) for row in rows),
        "saved_bytes": sum(int(row.get("saved_bytes") or 0) for row in rows),
        "rows": rows,
    }
    report_path = Path(
        config.get("report_path") or root / "outputs" / "JOURNAL_ARCHIVE_REPORT.json"
    )
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.restore:
        if not args.destination:
            raise SystemExit("--destination is required with --restore")
        print(json.dumps(restore_archive(args.restore, args.destination), indent=2))
        return 0
    if not args.config:
        raise SystemExit("--config is required")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    lock_path = Path(config.get("lock_path", "/run/lock/weather-journal-archive.lock"))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = run(config, args.apply)
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, indent=2))
    return 0 if report["error_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
