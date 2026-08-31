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
from collections import OrderedDict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


RETRY_LEDGER_SCHEMA_VERSION = "weather_journal_archive_retry_ledger_v1"
OUTBOX_SCHEMA_VERSION = "weather_journal_archive_outbox_v1"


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
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_manifest(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(manifest_line(row))
        stream.flush()
        os.fsync(stream.fileno())
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def manifest_line(row: Mapping[str, Any]) -> str:
    return json.dumps(dict(row), ensure_ascii=True, sort_keys=True) + "\n"


def atomic_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def recoverable_manifest_tail_transaction(
    tail: bytes,
    outbox_entries: Mapping[str, Mapping[str, Any]],
) -> str | None:
    """Identify one torn final row as a prefix of a durable outbox row."""

    matches: set[str] = set()
    for transaction_id, prepared in outbox_entries.items():
        if not outbox_transaction_can_authorize_manifest_tail(
            str(transaction_id), prepared,
        ):
            continue
        variants = [dict(prepared)]
        if "prepared_at_utc" in prepared:
            without_prepare_time = dict(prepared)
            without_prepare_time.pop("prepared_at_utc", None)
            variants.append(without_prepare_time)
        for variant in variants:
            expected = manifest_line(variant).encode("utf-8")
            if expected.startswith(tail):
                matches.add(str(transaction_id))
                break
    if len(matches) != 1:
        return None
    return next(iter(matches))


def quarantine_and_truncate_manifest_tail(
    path: Path,
    *,
    valid_prefix_bytes: int,
    tail: bytes,
    transaction_id: str,
) -> Path:
    """Durably quarantine one recognized torn tail before truncating it."""

    tail_digest = hashlib.sha256(tail).hexdigest()
    quarantine = path.with_name(
        f"{path.name}.torn-{transaction_id[:12]}-{tail_digest[:12]}.quarantine"
    )
    if quarantine.exists():
        if quarantine.read_bytes() != tail:
            raise RuntimeError(
                f"archive manifest torn-tail quarantine conflict: {quarantine}"
            )
    else:
        atomic_bytes(quarantine, tail)
    with path.open("r+b") as stream:
        stream.truncate(valid_prefix_bytes)
        stream.flush()
        os.fsync(stream.fileno())
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    return quarantine


def manifest_transaction_ids(
    path: Path,
    *,
    recoverable_outbox_entries: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, str]:
    """Load committed transaction identities and repair one recognized tail."""

    if not path.exists():
        return {}
    result: dict[str, str] = {}
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RuntimeError(f"archive manifest unreadable: {path}: {exc}") from exc
    valid_prefix_bytes = raw.rfind(b"\n") + 1
    complete = raw[:valid_prefix_bytes]
    tail = raw[valid_prefix_bytes:]
    for line_number, line in enumerate(complete.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError(
                f"archive manifest corrupt at line {line_number}: {exc}"
            ) from exc
        if not isinstance(row, dict):
            raise RuntimeError(
                f"archive manifest row invalid at line {line_number}"
            )
        transaction_id = str(row.get("transaction_id") or "")
        if transaction_id:
            identity = manifest_row_identity(row)
            previous = result.get(transaction_id)
            if previous is not None and previous != identity:
                raise RuntimeError(
                    "archive manifest transaction identity conflict at line "
                    f"{line_number}: {transaction_id}"
                )
            result[transaction_id] = identity
    if tail:
        transaction_id = recoverable_manifest_tail_transaction(
            tail, recoverable_outbox_entries or {},
        )
        if not transaction_id:
            raise RuntimeError(
                "archive manifest corrupt at final unterminated row: "
                "tail is not uniquely backed by durable outbox"
            )
        quarantine_and_truncate_manifest_tail(
            path,
            valid_prefix_bytes=valid_prefix_bytes,
            tail=tail,
            transaction_id=transaction_id,
        )
    return result


def manifest_row_identity(row: Mapping[str, Any]) -> str:
    """Canonical identity shared by direct and outbox-replayed manifest rows."""

    canonical = dict(row)
    canonical.pop("prepared_at_utc", None)
    return hashlib.sha256(
        json.dumps(
            canonical,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def assert_manifest_transaction_compatible(
    row: Mapping[str, Any], committed: Mapping[str, str],
) -> None:
    transaction_id = str(row.get("transaction_id") or "")
    if not transaction_id:
        raise RuntimeError("archive transaction id missing")
    previous = committed.get(transaction_id)
    if previous is not None and previous != manifest_row_identity(row):
        raise RuntimeError(
            f"archive manifest transaction identity mismatch: {transaction_id}"
        )


def append_manifest_once(
    path: Path, row: dict[str, Any], committed_ids: dict[str, str],
) -> bool:
    """Append a prepared transaction exactly once."""

    transaction_id = str(row.get("transaction_id") or "")
    if not transaction_id:
        raise RuntimeError("archive transaction id missing")
    assert_manifest_transaction_compatible(row, committed_ids)
    if transaction_id in committed_ids:
        return False
    append_manifest(path, row)
    committed_ids[transaction_id] = manifest_row_identity(row)
    return True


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


def open_paths_by_process() -> set[str]:
    """Return one point-in-time snapshot of paths held open by processes."""

    proc = Path("/proc")
    if not proc.exists():
        return set()
    result: set[str] = set()
    for fd_dir in proc.glob("[0-9]*/fd"):
        try:
            descriptors = list(fd_dir.iterdir())
        except (OSError, PermissionError):
            continue
        for descriptor in descriptors:
            try:
                resolved = os.path.realpath(descriptor)
            except OSError:
                continue
            if resolved:
                result.add(resolved)
    return result


def is_open_by_process(
    path: Path, *, open_paths: set[str] | None = None,
) -> bool:
    """Check an optional snapshot, or probe one path freshly when omitted."""

    wanted = os.path.realpath(path)
    if open_paths is not None:
        return wanted in open_paths
    proc = Path("/proc")
    if not proc.exists():
        return False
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


def archive_transaction_id(
    source: Path,
    destination: Path,
    before: os.stat_result,
    source_sha256: str,
) -> str:
    raw = "\0".join((
        os.path.realpath(source),
        os.path.realpath(destination),
        str(before.st_dev),
        str(before.st_ino),
        str(before.st_size),
        str(before.st_mtime_ns),
        source_sha256,
    )).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def unlink_source(source: Path) -> None:
    """Small injectable boundary used only after all safety checks pass."""

    source.unlink()


def source_claim_path(source: Path, transaction_id: str) -> Path:
    return source.with_name(
        f".{source.name}.archive-claim-{transaction_id[:16]}"
    )


def restore_source_claim(claim: Path, source: Path) -> bool:
    """Restore a claimed inode only when no newer source path exists."""

    if source.exists():
        return False
    os.replace(claim, source)
    fsync_directory(source.parent)
    return True


def claim_and_unlink_verified_source(
    source: Path,
    *,
    transaction_id: str,
    before: os.stat_result,
    expected: tuple[str, int, int],
) -> tuple[dict[str, Any] | None, bool]:
    """Atomically isolate the source inode, then verify it before unlink."""

    claim = source_claim_path(source, transaction_id)
    if claim.exists():
        raise RuntimeError(f"archive source claim already exists: {claim}")
    try:
        os.replace(source, claim)
    except FileNotFoundError:
        return retryable_row(source, "skipped_source_disappeared_before_claim"), False
    fsync_directory(source.parent)

    def retained(status: str) -> dict[str, Any]:
        if restore_source_claim(claim, source):
            row = retryable_row(source, status)
            row["source_claim_restored"] = True
            return row
        return {
            "source": str(source),
            "source_claim": str(claim),
            "source_bytes": safe_file_size(claim),
            "status": "source_claim_conflict",
            "error": "new source appeared while changed claim was retained",
        }

    try:
        claim_before = claim.stat()
        claim_identity = file_hash_and_lines(claim)
        claim_after = claim.stat()
    except OSError:
        return retained("skipped_source_claim_read_error"), False
    if (
        not same_file_snapshot(before, claim_before)
        or not same_file_snapshot(claim_before, claim_after)
        or claim_identity != expected
    ):
        return retained("skipped_source_changed_after_claim"), False
    if is_open_by_process(claim):
        return retained("skipped_open_after_claim"), False
    # A pre-rename writer can close during the open-FD scan. Re-read the
    # isolated inode after that scan; no new writer can discover the hidden
    # claim through the canonical source path.
    try:
        final_before = claim.stat()
        final_identity = file_hash_and_lines(claim)
        final_after = claim.stat()
    except OSError:
        return retained("skipped_source_claim_final_read_error"), False
    if (
        not same_file_snapshot(before, final_before)
        or not same_file_snapshot(final_before, final_after)
        or final_identity != expected
    ):
        return retained("skipped_source_changed_during_final_open_check"), False
    try:
        unlink_source(claim)
    except OSError:
        restore_source_claim(claim, source)
        raise
    fsync_directory(source.parent)
    return None, source.exists()


def retry_identity_key(
    canonical_source: str,
    device: int,
    inode: int,
    size: int,
    mtime_ns: int,
) -> str:
    raw_key = "\0".join((
        canonical_source,
        str(device),
        str(inode),
        str(size),
        str(mtime_ns),
    )).encode("utf-8")
    return hashlib.sha256(raw_key).hexdigest()


def retry_identity(source: Path) -> dict[str, Any] | None:
    """Return the immutable identity used to deduplicate safe retries."""

    try:
        stat = source.stat()
    except OSError:
        return None
    canonical = os.path.realpath(source)
    return {
        "key": retry_identity_key(
            canonical,
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
        ),
        "source": str(source),
        "canonical_source": canonical,
        "device": stat.st_dev,
        "inode": stat.st_ino,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def load_retry_ledger(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"retry ledger unreadable: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"retry ledger schema mismatch: {path}")
    if payload.get("schema_version") != RETRY_LEDGER_SCHEMA_VERSION:
        raise RuntimeError(f"retry ledger schema mismatch: {path}")
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        raise RuntimeError(f"retry ledger entries invalid: {path}")
    for key, value in entries.items():
        numeric_fields = ("device", "inode", "size", "mtime_ns")
        if (
            not isinstance(key, str)
            or re.fullmatch(r"[0-9a-f]{64}", key) is None
            or not isinstance(value, dict)
            or value.get("key") != key
            or not isinstance(value.get("source"), str)
            or not value.get("source")
            or not isinstance(value.get("canonical_source"), str)
            or not value.get("canonical_source")
            or any(
                not isinstance(value.get(field), int)
                or isinstance(value.get(field), bool)
                or value[field] < 0
                for field in numeric_fields
            )
            or not isinstance(value.get("observation_count"), int)
            or isinstance(value.get("observation_count"), bool)
            or value["observation_count"] < 1
        ):
            raise RuntimeError(f"retry ledger row invalid: {path}")
        expected_key = retry_identity_key(
            str(value["canonical_source"]),
            int(value["device"]),
            int(value["inode"]),
            int(value["size"]),
            int(value["mtime_ns"]),
        )
        if key != expected_key:
            raise RuntimeError(f"retry ledger identity mismatch: {path}")
        if os.path.realpath(str(value["source"])) != str(
            value["canonical_source"]
        ):
            raise RuntimeError(f"retry ledger source path mismatch: {path}")
    return {str(key): dict(value) for key, value in entries.items()}


def valid_outbox_transaction_contract(
    transaction_id: str,
    prepared: Mapping[str, Any],
) -> bool:
    numeric_fields = ("line_count", "source_bytes")
    return bool(
        re.fullmatch(r"[0-9a-f]{64}", transaction_id)
        and prepared.get("transaction_id") == transaction_id
        and isinstance(prepared.get("source"), str)
        and prepared.get("source")
        and isinstance(prepared.get("archive"), str)
        and prepared.get("archive")
        and isinstance(prepared.get("sha256_uncompressed"), str)
        and re.fullmatch(
            r"[0-9a-f]{64}", str(prepared["sha256_uncompressed"])
        )
        and all(
            isinstance(prepared.get(field), int)
            and not isinstance(prepared.get(field), bool)
            and int(prepared[field]) >= 0
            for field in numeric_fields
        )
    )


def outbox_transaction_can_authorize_manifest_tail(
    transaction_id: str,
    prepared: Mapping[str, Any],
) -> bool:
    """Require a fully recoverable transaction before mutating a manifest.

    A merely well-shaped outbox row is not enough authority to quarantine and
    truncate durable evidence.  The archive itself must restore to the exact
    recorded source identity, and transaction phases that promise a retained
    source must still have it.  Reconciliation repeats these checks after the
    tail repair; this preflight exists solely to keep invalid outbox state from
    authorizing a destructive manifest mutation.
    """

    if not valid_outbox_transaction_contract(transaction_id, prepared):
        return False
    source = Path(str(prepared["source"]))
    archive = Path(str(prepared["archive"]))
    if os.path.realpath(source) == os.path.realpath(archive):
        return False
    prepared_is_superseded = (
        prepared.get("status") == SUPERSEDED_ARCHIVE_STATUS
    )
    if prepared_is_superseded:
        canonical_value = prepared.get("canonical_archive")
        if (
            not isinstance(canonical_value, str)
            or not canonical_value
            or os.path.realpath(canonical_value) == os.path.realpath(archive)
            or prepared.get("source_retained") is not True
            or not source.exists()
        ):
            return False
    if (
        prepared.get("source_recreated_after_claim") is True
        and not source.exists()
    ):
        return False
    expected = (
        str(prepared["sha256_uncompressed"]),
        int(prepared["line_count"]),
        int(prepared["source_bytes"]),
    )
    try:
        return gzip_hash_and_lines(archive) == expected
    except (OSError, EOFError, gzip.BadGzipFile):
        return False


def load_outbox(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"archive outbox unreadable: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"archive outbox schema mismatch: {path}")
    if payload.get("schema_version") != OUTBOX_SCHEMA_VERSION:
        raise RuntimeError(f"archive outbox schema mismatch: {path}")
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        raise RuntimeError(f"archive outbox entries invalid: {path}")
    if any(not isinstance(value, dict) for value in entries.values()):
        raise RuntimeError(f"archive outbox row invalid: {path}")
    return {str(key): dict(value) for key, value in entries.items()}


def write_outbox(path: Path, entries: Mapping[str, Mapping[str, Any]]) -> None:
    atomic_json(path, {
        "schema_version": OUTBOX_SCHEMA_VERSION,
        "updated_at_utc": now_utc(),
        "entries": {str(key): dict(value) for key, value in entries.items()},
    })


def retry_entry_still_matches(entry: Mapping[str, Any]) -> bool:
    source = Path(str(entry.get("source") or ""))
    identity = retry_identity(source)
    return bool(identity and identity["key"] == entry.get("key"))


def retry_sort_key(
    source: Path, retry_entries: Mapping[str, Mapping[str, Any]],
) -> tuple[int, str, str]:
    """Prioritize durable retries, then oldest retry, then unseen files."""

    identity = retry_identity(source)
    previous = retry_entries.get(str((identity or {}).get("key") or ""), {})
    if previous:
        return 0, str(previous.get("last_seen_at_utc") or ""), str(source)
    return 1, "", str(source)


def fair_candidate_queue(
    candidates: list[dict[str, Any]],
    retry_entries: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Run durable retries first, round-robinning targets within each class."""

    def is_retry(candidate: Mapping[str, Any]) -> bool:
        identity = retry_identity(Path(candidate["source"]))
        return str((identity or {}).get("key") or "") in retry_entries

    def round_robin(group: list[dict[str, Any]]) -> list[dict[str, Any]]:
        buckets: OrderedDict[str, deque[dict[str, Any]]] = OrderedDict()
        for candidate in group:
            key = str(candidate["target_key"])
            buckets.setdefault(key, deque()).append(candidate)
        for key, bucket in buckets.items():
            buckets[key] = deque(sorted(
                bucket,
                key=lambda row: retry_sort_key(row["source"], retry_entries),
            ))
        ordered: list[dict[str, Any]] = []
        while buckets:
            empty: list[str] = []
            for key, bucket in buckets.items():
                if bucket:
                    ordered.append(bucket.popleft())
                if not bucket:
                    empty.append(key)
            for key in empty:
                buckets.pop(key, None)
        return ordered

    retries: list[dict[str, Any]] = []
    unseen: list[dict[str, Any]] = []
    for candidate in candidates:
        (retries if is_retry(candidate) else unseen).append(candidate)
    return round_robin(retries) + round_robin(unseen)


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
                # A broad evidence glob may also match the archive produced by
                # the previous pass (for example ``*.json*`` matches
                # ``state.json.gz``).  Treat gzip output as terminal: wrapping
                # it in another gzip layer wastes space and eventually creates
                # unbounded ``.gz.gz...`` chains.
                if path.name.endswith(".gz"):
                    continue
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
    initial_open_paths: set[str] | None = None,
    prepare_transaction: Callable[[dict[str, Any]], None] | None = None,
    result_status: str | None = None,
    conflict_with: Path | None = None,
    conflict_with_identity: tuple[str, int, int] | None = None,
) -> dict[str, Any]:
    before = source.stat()
    if is_open_by_process(source, open_paths=initial_open_paths):
        return retryable_row(source, "skipped_open")

    source_identity = file_hash_and_lines(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        existing_identity = verified_identity(destination, compressed=True)
        if existing_identity != source_identity:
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
                    initial_open_paths=initial_open_paths,
                    prepare_transaction=prepare_transaction,
                    result_status="archived_conflict_preserved",
                    conflict_with=destination,
                    conflict_with_identity=existing_identity,
                )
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
        row = {
            "archived_at_utc": now_utc(),
            "transaction_id": archive_transaction_id(
                source, destination, before, source_identity[0]
            ),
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
            "archive_materialization": "reused",
            "status": result_status or "archived_existing_verified",
        }
        if conflict_with is not None:
            row["conflict_with"] = str(conflict_with)
        if conflict_with_identity is not None:
            row.update({
                "conflict_with_sha256_uncompressed": conflict_with_identity[0],
                "conflict_with_line_count": conflict_with_identity[1],
                "conflict_with_source_bytes": conflict_with_identity[2],
                "conflict_with_restore_verified": True,
            })
        if prepare_transaction is not None:
            prepare_transaction(row)
        try:
            final_source = source.stat()
        except FileNotFoundError:
            return retryable_row(
                source, "skipped_source_disappeared_after_prepare"
            )
        if not same_file_snapshot(before, final_source):
            return retryable_row(source, "skipped_source_changed_after_prepare")
        if is_open_by_process(source):
            return retryable_row(source, "skipped_open_after_verify")
        if prepare_transaction is not None:
            claim_result, source_recreated = claim_and_unlink_verified_source(
                source,
                transaction_id=str(row["transaction_id"]),
                before=before,
                expected=source_identity,
            )
            if claim_result is not None:
                return claim_result
            if source_recreated:
                row.update({
                    "source_recreated_after_claim": True,
                    "current_source_bytes": safe_file_size(source),
                    "retryable": True,
                    "defer_source_until_next_cycle": True,
                })
        else:
            unlink_source(source)
        return row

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

        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        compressed_bytes = destination.stat().st_size
        row = {
            "archived_at_utc": now_utc(),
            "transaction_id": archive_transaction_id(
                source, destination, before, source_identity[0]
            ),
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
            "archive_materialization": "created",
            "status": result_status or "archived",
        }
        if conflict_with is not None:
            row["conflict_with"] = str(conflict_with)
        if conflict_with_identity is not None:
            row.update({
                "conflict_with_sha256_uncompressed": conflict_with_identity[0],
                "conflict_with_line_count": conflict_with_identity[1],
                "conflict_with_source_bytes": conflict_with_identity[2],
                "conflict_with_restore_verified": True,
            })
        if prepare_transaction is not None:
            prepare_transaction(row)
        try:
            final_source = source.stat()
        except FileNotFoundError:
            return retryable_row(
                source, "skipped_source_disappeared_after_prepare"
            )
        if not same_file_snapshot(before, final_source):
            return retryable_row(source, "skipped_source_changed_after_prepare")
        if is_open_by_process(source):
            return retryable_row(source, "skipped_open_after_verify")
        if prepare_transaction is not None:
            claim_result, source_recreated = claim_and_unlink_verified_source(
                source,
                transaction_id=str(row["transaction_id"]),
                before=before,
                expected=source_identity,
            )
            if claim_result is not None:
                return claim_result
            if source_recreated:
                row.update({
                    "source_recreated_after_claim": True,
                    "current_source_bytes": safe_file_size(source),
                    "retryable": True,
                    "defer_source_until_next_cycle": True,
                })
        else:
            unlink_source(source)
        return row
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


SUPERSEDED_ARCHIVE_STATUS = "archived_superseded_snapshot_preserved"


def superseded_archive_path(archive: Path, transaction_id: str) -> Path:
    name = archive.name[:-3] if archive.name.endswith(".gz") else archive.name
    return archive.with_name(
        f"{name}.superseded-{transaction_id[:16]}.gz"
    )


def fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def preserve_superseded_archive(
    canonical_archive: Path,
    superseded_archive: Path,
    expected: tuple[str, int, int],
    *,
    retain_canonical: bool,
) -> None:
    """Preserve one prepared snapshot without breaking an older manifest."""

    if superseded_archive.exists():
        if gzip_hash_and_lines(superseded_archive) != expected:
            raise RuntimeError(
                "superseded archive conflicts with prepared source identity"
            )
        if canonical_archive.exists():
            if gzip_hash_and_lines(canonical_archive) != expected:
                raise RuntimeError(
                    "canonical archive changed while superseded copy exists"
                )
            if not retain_canonical:
                canonical_archive.unlink()
                fsync_directory(canonical_archive.parent)
        return
    if not canonical_archive.exists():
        raise RuntimeError("prepared archive missing before supersede")
    if gzip_hash_and_lines(canonical_archive) != expected:
        raise RuntimeError("prepared archive identity changed before supersede")
    if retain_canonical:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{superseded_archive.name}.",
            dir=superseded_archive.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            with canonical_archive.open("rb") as source, temporary.open("wb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            if gzip_hash_and_lines(temporary) != expected:
                raise RuntimeError("superseded archive copy verification failed")
            os.replace(temporary, superseded_archive)
            fsync_directory(superseded_archive.parent)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        os.replace(canonical_archive, superseded_archive)
        fsync_directory(canonical_archive.parent)
    if gzip_hash_and_lines(superseded_archive) != expected:
        raise RuntimeError("superseded archive verification failed")


def superseded_manifest_row(
    prepared: Mapping[str, Any],
    *,
    canonical_archive: Path,
    superseded_archive: Path,
    retain_canonical: bool,
) -> dict[str, Any]:
    previous_time = prepared.get("superseded_at_utc")
    prepared_saved_bytes = int(prepared.get("prepared_saved_bytes") or 0)
    if "prepared_saved_bytes" not in prepared:
        prepared_saved_bytes = int(prepared.get("saved_bytes") or 0)
    return {
        **dict(prepared),
        "archive": str(superseded_archive),
        "canonical_archive": str(canonical_archive),
        "canonical_archive_retained": retain_canonical,
        "prepared_source_bytes": int(
            prepared.get("prepared_source_bytes")
            or prepared.get("source_bytes")
            or 0
        ),
        "prepared_saved_bytes": prepared_saved_bytes,
        "saved_bytes": 0,
        "status": SUPERSEDED_ARCHIVE_STATUS,
        "source_retained": True,
        "superseded_reason": "source_identity_changed_after_prepare",
        "superseded_at_utc": previous_time or now_utc(),
    }


def persist_outbox_entry(
    entries: dict[str, dict[str, Any]],
    *,
    outbox_path: Path,
    transaction_id: str,
    row: Mapping[str, Any],
) -> None:
    next_entries = dict(entries)
    next_entries[transaction_id] = dict(row)
    write_outbox(outbox_path, next_entries)
    entries.clear()
    entries.update(next_entries)


def finalize_outbox_entry(
    entries: dict[str, dict[str, Any]],
    *,
    outbox_path: Path,
    manifest_path: Path,
    committed_ids: dict[str, str],
    transaction_id: str,
    manifest_row: dict[str, Any],
) -> bool:
    appended = append_manifest_once(manifest_path, manifest_row, committed_ids)
    next_entries = dict(entries)
    next_entries.pop(transaction_id, None)
    write_outbox(outbox_path, next_entries)
    entries.clear()
    entries.update(next_entries)
    return appended


def reconcile_outbox(
    entries: dict[str, dict[str, Any]],
    *,
    outbox_path: Path,
    manifest_path: Path,
    committed_ids: dict[str, str],
    initial_open_paths: set[str],
) -> list[dict[str, Any]]:
    """Finish prepared archive transactions after any prior process crash."""

    rows: list[dict[str, Any]] = []
    for transaction_id in sorted(list(entries)):
        prepared = entries[transaction_id]
        source_value = str(prepared.get("source") or "")
        archive_value = str(prepared.get("archive") or "")
        source = Path(source_value)
        archive = Path(archive_value)
        if not valid_outbox_transaction_contract(transaction_id, prepared):
            rows.append({
                "source": str(source),
                "archive": str(archive),
                "transaction_id": transaction_id,
                "status": "outbox_transaction_invalid",
                "error": "prepared archive transaction contract invalid",
            })
            continue
        expected = (
            str(prepared["sha256_uncompressed"]),
            int(prepared["line_count"]),
            int(prepared["source_bytes"]),
        )
        prepared_is_superseded = (
            prepared.get("status") == SUPERSEDED_ARCHIVE_STATUS
        )
        if prepared_is_superseded and (
            not prepared.get("canonical_archive")
            or os.path.realpath(str(prepared.get("canonical_archive")))
            == os.path.realpath(archive)
        ):
            rows.append({
                "source": str(source),
                "archive": str(archive),
                "transaction_id": transaction_id,
                "status": "outbox_transaction_invalid",
                "error": "superseded transaction paths are invalid",
            })
            continue
        canonical_archive = Path(
            str(prepared.get("canonical_archive") or archive_value)
        )
        retain_canonical = bool(
            prepared.get("canonical_archive_retained")
            if prepared_is_superseded
            else (
                prepared.get("archive_materialization") == "reused"
                or prepared.get("status") == "archived_existing_verified"
            )
        )
        superseded_archive = (
            archive
            if prepared_is_superseded
            else superseded_archive_path(canonical_archive, transaction_id)
        )
        superseded_phase = prepared_is_superseded or superseded_archive.exists()
        active_archive = superseded_archive if superseded_phase else archive
        try:
            archive_identity = gzip_hash_and_lines(active_archive)
        except (OSError, EOFError, gzip.BadGzipFile) as exc:
            rows.append({
                "source": str(source),
                "archive": str(active_archive),
                "transaction_id": transaction_id,
                "status": "outbox_archive_invalid",
                "error": f"{type(exc).__name__}:{exc}",
            })
            continue
        if archive_identity != expected:
            rows.append({
                "source": str(source),
                "archive": str(active_archive),
                "transaction_id": transaction_id,
                "status": "outbox_archive_identity_mismatch",
                "error": "prepared archive does not restore to recorded source identity",
            })
            continue
        source_recreated_phase = (
            prepared.get("source_recreated_after_claim") is True
        )
        if transaction_id in committed_ids or source_recreated_phase:
            try:
                assert_manifest_transaction_compatible(
                    prepared, committed_ids,
                )
                if (
                    (prepared_is_superseded or source_recreated_phase)
                    and not source.exists()
                ):
                    raise RuntimeError(
                        "committed transaction lost its retained recreated source"
                    )
                appended = finalize_outbox_entry(
                    entries,
                    outbox_path=outbox_path,
                    manifest_path=manifest_path,
                    committed_ids=committed_ids,
                    transaction_id=transaction_id,
                    manifest_row=prepared,
                )
            except (OSError, RuntimeError) as exc:
                status = (
                    "outbox_manifest_identity_mismatch"
                    if "manifest transaction identity mismatch" in str(exc)
                    else "outbox_committed_finalize_error"
                )
                rows.append({
                    "source": str(source),
                    "archive": str(active_archive),
                    "transaction_id": transaction_id,
                    "status": status,
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            reconciled = dict(prepared)
            reconciled.update({
                "original_status": prepared.get("status"),
                "status": "archived_outbox_reconciled",
                "manifest_append_replayed": appended,
                "outbox_reconciled": True,
                "source_was_present": source.exists(),
            })
            if source.exists():
                current_source_bytes = safe_file_size(source)
                reconciled.update({
                    "status": (
                        "superseded_snapshot_preserved_source_deferred"
                        if prepared_is_superseded
                        else "archived_outbox_reconciled_source_recreated"
                    ),
                    "source_bytes": current_source_bytes,
                    "current_source_bytes": current_source_bytes,
                    "retryable": True,
                    "defer_source_until_next_cycle": True,
                })
            rows.append(reconciled)
            continue
        claim = source_claim_path(source, transaction_id)
        claimed_source_recreated = False
        if claim.exists():
            if is_open_by_process(claim, open_paths=initial_open_paths):
                row = retryable_row(claim, "skipped_open_source_claim_reconcile")
                row.update({
                    "source": str(source),
                    "source_claim": str(claim),
                    "archive": str(active_archive),
                    "transaction_id": transaction_id,
                })
                rows.append(row)
                continue
            try:
                claim_before = claim.stat()
                claim_identity = file_hash_and_lines(claim)
                claim_after = claim.stat()
            except OSError as exc:
                rows.append({
                    "source": str(source),
                    "source_claim": str(claim),
                    "archive": str(active_archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_source_claim_read_error",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            claim_matches = (
                same_file_snapshot(claim_before, claim_after)
                and claim_identity == expected
            )
            if is_open_by_process(claim):
                claim_matches = False
            if claim_matches:
                final_before = claim.stat()
                final_identity = file_hash_and_lines(claim)
                final_after = claim.stat()
                claim_matches = (
                    same_file_snapshot(final_before, final_after)
                    and final_identity == expected
                )
            if not claim_matches:
                if not source.exists() and restore_source_claim(claim, source):
                    row = retryable_row(
                        source, "skipped_changed_source_claim_restored"
                    )
                    row.update({
                        "archive": str(active_archive),
                        "transaction_id": transaction_id,
                        "source_claim_restored": True,
                    })
                    rows.append(row)
                else:
                    rows.append({
                        "source": str(source),
                        "source_claim": str(claim),
                        "archive": str(active_archive),
                        "transaction_id": transaction_id,
                        "status": "outbox_source_claim_conflict",
                        "error": (
                            "claimed source changed while a newer source path exists"
                        ),
                    })
                continue
            try:
                assert_manifest_transaction_compatible(
                    prepared, committed_ids,
                )
                unlink_source(claim)
                fsync_directory(source.parent)
            except (OSError, RuntimeError) as exc:
                rows.append({
                    "source": str(source),
                    "source_claim": str(claim),
                    "archive": str(active_archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_source_claim_finalize_error",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            claimed_source_recreated = source.exists()
        source_was_present = source.exists()
        if superseded_phase:
            if not source_was_present:
                rows.append({
                    "source": str(source),
                    "archive": str(superseded_archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_superseded_source_missing",
                    "error": (
                        "changed source disappeared before superseded "
                        "transaction was committed"
                    ),
                })
                continue
            try:
                durable_row = superseded_manifest_row(
                    prepared,
                    canonical_archive=canonical_archive,
                    superseded_archive=superseded_archive,
                    retain_canonical=retain_canonical,
                )
                assert_manifest_transaction_compatible(
                    durable_row, committed_ids,
                )
                preserve_superseded_archive(
                    canonical_archive,
                    superseded_archive,
                    expected,
                    retain_canonical=retain_canonical,
                )
                if prepared != durable_row:
                    persist_outbox_entry(
                        entries,
                        outbox_path=outbox_path,
                        transaction_id=transaction_id,
                        row=durable_row,
                    )
                appended = finalize_outbox_entry(
                    entries,
                    outbox_path=outbox_path,
                    manifest_path=manifest_path,
                    committed_ids=committed_ids,
                    transaction_id=transaction_id,
                    manifest_row=durable_row,
                )
            except (OSError, RuntimeError) as exc:
                rows.append({
                    "source": str(source),
                    "archive": str(superseded_archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_supersede_finalize_error",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            reconciled = dict(durable_row)
            reconciled.update({
                "manifest_append_replayed": appended,
                "outbox_reconciled": True,
                "source_was_present": source_was_present,
                "defer_source_until_next_cycle": source_was_present,
            })
            if source_was_present:
                current_source_bytes = safe_file_size(source)
                reconciled.update({
                    "retryable": True,
                    "current_source_bytes": current_source_bytes,
                    "source_bytes": current_source_bytes,
                    "status": "superseded_snapshot_preserved_source_deferred",
                })
            rows.append(reconciled)
            continue
        if source_was_present and not claimed_source_recreated:
            if is_open_by_process(source, open_paths=initial_open_paths):
                row = retryable_row(source, "skipped_open_outbox_reconcile")
                row.update({
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                })
                rows.append(row)
                continue
            try:
                before = source.stat()
                source_identity = file_hash_and_lines(source)
                after = source.stat()
            except OSError as exc:
                rows.append({
                    "source": str(source),
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_source_read_error",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            if not same_file_snapshot(before, after):
                row = retryable_row(
                    source, "skipped_source_changed_outbox_reconcile"
                )
                row.update({
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                })
                rows.append(row)
                continue
            if is_open_by_process(source):
                row = retryable_row(
                    source, "skipped_open_after_outbox_verify"
                )
                row.update({
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                })
                rows.append(row)
                continue
            source_identity_matches = (
                source_identity == expected
                and archive_transaction_id(
                    source, archive, before, source_identity[0]
                ) == transaction_id
            )
            if not source_identity_matches:
                superseded_archive = superseded_archive_path(
                    archive, transaction_id,
                )
                try:
                    durable_row = superseded_manifest_row(
                        prepared,
                        canonical_archive=archive,
                        superseded_archive=superseded_archive,
                        retain_canonical=retain_canonical,
                    )
                    assert_manifest_transaction_compatible(
                        durable_row, committed_ids,
                    )
                    preserve_superseded_archive(
                        archive,
                        superseded_archive,
                        expected,
                        retain_canonical=retain_canonical,
                    )
                    persist_outbox_entry(
                        entries,
                        outbox_path=outbox_path,
                        transaction_id=transaction_id,
                        row=durable_row,
                    )
                    appended = finalize_outbox_entry(
                        entries,
                        outbox_path=outbox_path,
                        manifest_path=manifest_path,
                        committed_ids=committed_ids,
                        transaction_id=transaction_id,
                        manifest_row=durable_row,
                    )
                except (OSError, RuntimeError) as exc:
                    rows.append({
                        "source": str(source),
                        "archive": str(superseded_archive),
                        "transaction_id": transaction_id,
                        "status": "outbox_supersede_finalize_error",
                        "error": f"{type(exc).__name__}:{exc}",
                    })
                    continue
                reconciled = dict(durable_row)
                current_source_bytes = safe_file_size(source)
                reconciled.update({
                    "status": "superseded_snapshot_preserved_source_deferred",
                    "manifest_append_replayed": appended,
                    "outbox_reconciled": True,
                    "source_was_present": True,
                    "current_source_bytes": current_source_bytes,
                    "source_bytes": current_source_bytes,
                    "source_retained": True,
                    "defer_source_until_next_cycle": True,
                    "retryable": True,
                })
                rows.append(reconciled)
                continue
            try:
                assert_manifest_transaction_compatible(
                    prepared, committed_ids,
                )
            except RuntimeError as exc:
                rows.append({
                    "source": str(source),
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_manifest_identity_mismatch",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            try:
                claim_result, recreated_after_claim = (
                    claim_and_unlink_verified_source(
                        source,
                        transaction_id=transaction_id,
                        before=before,
                        expected=expected,
                    )
                )
            except (OSError, RuntimeError) as exc:
                rows.append({
                    "source": str(source),
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                    "status": "outbox_source_unlink_error",
                    "error": f"{type(exc).__name__}:{exc}",
                })
                continue
            if claim_result is not None:
                claim_result.update({
                    "archive": str(archive),
                    "transaction_id": transaction_id,
                })
                rows.append(claim_result)
                continue
            claimed_source_recreated = recreated_after_claim
            source_was_present = source.exists()
        try:
            appended = finalize_outbox_entry(
                entries,
                outbox_path=outbox_path,
                manifest_path=manifest_path,
                committed_ids=committed_ids,
                transaction_id=transaction_id,
                manifest_row=prepared,
            )
        except (OSError, RuntimeError) as exc:
            rows.append({
                "source": str(source),
                "archive": str(archive),
                "transaction_id": transaction_id,
                "status": "outbox_finalize_error",
                "error": f"{type(exc).__name__}:{exc}",
            })
            continue
        reconciled = dict(prepared)
        reconciled.update({
            "original_status": prepared.get("status"),
            "status": "archived_outbox_reconciled",
            "manifest_append_replayed": appended,
            "source_was_present": source_was_present,
        })
        if claimed_source_recreated:
            current_source_bytes = safe_file_size(source)
            reconciled.update({
                "status": "archived_outbox_reconciled_source_recreated",
                "outbox_reconciled": True,
                "original_source_claim_removed": True,
                "source_bytes": current_source_bytes,
                "current_source_bytes": current_source_bytes,
                "retryable": True,
                "defer_source_until_next_cycle": True,
            })
        rows.append(reconciled)
    return rows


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
    retry_ledger_path = Path(
        config.get("retry_ledger_path")
        or root / "outputs" / "JOURNAL_ARCHIVE_RETRY_LEDGER.json"
    )
    retry_entries = load_retry_ledger(retry_ledger_path)
    outbox_path = Path(
        config.get("outbox_path")
        or root / "outputs" / "JOURNAL_ARCHIVE_OUTBOX.json"
    )
    outbox_entries = load_outbox(outbox_path)
    manifest_path = archive_root / "manifest.jsonl"
    committed_transaction_ids = manifest_transaction_ids(
        manifest_path,
        recoverable_outbox_entries=outbox_entries if apply else None,
    )
    initial_open_paths = open_paths_by_process() if apply else set()
    outbox_rows = (
        reconcile_outbox(
            outbox_entries,
            outbox_path=outbox_path,
            manifest_path=manifest_path,
            committed_ids=committed_transaction_ids,
            initial_open_paths=initial_open_paths,
        )
        if apply else []
    )
    rows.extend(outbox_rows)
    pending_outbox_sources = {
        os.path.realpath(str(entry.get("source") or ""))
        for entry in outbox_entries.values()
        if str(entry.get("source") or "")
    }
    deferred_superseded_sources = {
        os.path.realpath(str(row.get("source") or ""))
        for row in outbox_rows
        if row.get("defer_source_until_next_cycle") is True
        and str(row.get("source") or "")
    }
    candidates: list[dict[str, Any]] = []
    target_sequence: dict[int, str] = {}

    for target_index, (target, source, day) in enumerate(
        eligible_files(config, today)
    ):
        # A durable prepared transaction exclusively owns this source until
        # reconciliation succeeds. Do not try the same source a second time
        # in this run while the transaction is safely pending.
        if apply and os.path.realpath(source) in (
            pending_outbox_sources | deferred_superseded_sources
        ):
            continue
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
        target_identity = id(target)
        target_key = target_sequence.setdefault(
            target_identity,
            f"{len(target_sequence):06d}:{target.get('name') or target_index}",
        )
        candidates.append({
            "target": target,
            "target_key": target_key,
            "source": source,
            "day": day,
            "destination": destination,
        })

    ready_candidates: list[dict[str, Any]] = []
    for candidate in candidates:
        source = candidate["source"]
        if is_open_by_process(source, open_paths=initial_open_paths):
            rows.append(retryable_row(source, "skipped_open"))
        else:
            ready_candidates.append(candidate)

    processed_sources: set[str] = {
        str(row.get("source") or "")
        for row in outbox_rows
        if row.get("status") == "archived_outbox_reconciled"
    }

    def prepare_transaction(row: dict[str, Any]) -> None:
        transaction_id = str(row.get("transaction_id") or "")
        if not transaction_id:
            raise RuntimeError("archive transaction id missing before unlink")
        previous = outbox_entries.get(transaction_id)
        outbox_entries[transaction_id] = {
            **row,
            "prepared_at_utc": (
                previous.get("prepared_at_utc")
                if isinstance(previous, dict)
                else now_utc()
            ),
        }
        write_outbox(outbox_path, outbox_entries)

    for candidate in fair_candidate_queue(ready_candidates, retry_entries):
        target = candidate["target"]
        source = candidate["source"]
        day = candidate["day"]
        destination = candidate["destination"]
        if max_apply_files and apply_attempts >= max_apply_files:
            deferred_count += 1
            continue
        apply_attempts += 1
        processed_sources.add(str(source))
        try:
            row = archive_one(
                source,
                destination,
                target["name"],
                day,
                # A delayed writer can recreate a closed-day source after an
                # older verified archive already owns the canonical path.
                # Preserve both identities under a deterministic versioned
                # name instead of wedging or overwriting historical evidence.
                preserve_conflict=(
                    bool(target.get("preserve_conflicting_source", False))
                    or destination.exists()
                ),
                initial_open_paths=initial_open_paths,
                prepare_transaction=prepare_transaction,
            )
            if row.get("status") in {
                "archived",
                "archived_existing_verified",
                "archived_conflict_preserved",
            }:
                transaction_id = str(row.get("transaction_id") or "")
                prepared_entry = outbox_entries.get(transaction_id)
                if (
                    isinstance(prepared_entry, dict)
                    and manifest_row_identity(prepared_entry)
                    != manifest_row_identity(row)
                ):
                    persist_outbox_entry(
                        outbox_entries,
                        outbox_path=outbox_path,
                        transaction_id=transaction_id,
                        row={
                            **row,
                            "prepared_at_utc": prepared_entry.get(
                                "prepared_at_utc"
                            ) or now_utc(),
                        },
                    )
                append_manifest_once(
                    manifest_path, row, committed_transaction_ids,
                )
                next_outbox_entries = dict(outbox_entries)
                next_outbox_entries.pop(
                    transaction_id, None
                )
                write_outbox(outbox_path, next_outbox_entries)
                outbox_entries.clear()
                outbox_entries.update(next_outbox_entries)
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
            # The public manifest and durable outbox were finalized in the
            # protected transaction above.  Never append a second copy here.
            pass

    generated_at = now_utc()
    retained_retry_entries = {
        key: entry
        for key, entry in retry_entries.items()
        if str(entry.get("source") or "") not in processed_sources
        and retry_entry_still_matches(entry)
    }
    retry_new_count = 0
    retry_repeat_suppressed_count = 0
    for row in rows:
        if row.get("retryable") is not True:
            continue
        identity = retry_identity(Path(str(row.get("source") or "")))
        if not identity:
            row["retry_ledger_key"] = None
            row["retry_repeat_suppressed"] = False
            continue
        key = str(identity["key"])
        previous = retry_entries.get(key)
        repeated = isinstance(previous, dict)
        first_seen = (
            previous.get("first_seen_at_utc") if repeated else generated_at
        )
        observation_count = int(
            (previous or {}).get("observation_count") or 0
        ) + 1
        entry = {
            **identity,
            "first_seen_at_utc": first_seen,
            "last_seen_at_utc": generated_at,
            "last_status": row.get("status"),
            "observation_count": observation_count,
        }
        retained_retry_entries[key] = entry
        row.update({
            "retry_ledger_key": key,
            "retry_first_seen_at_utc": first_seen,
            "retry_observation_count": observation_count,
            "retry_repeat_suppressed": repeated,
        })
        if repeated:
            retry_repeat_suppressed_count += 1
        else:
            retry_new_count += 1

    if apply:
        atomic_json(retry_ledger_path, {
            "schema_version": RETRY_LEDGER_SCHEMA_VERSION,
            "updated_at_utc": generated_at,
            "entries": retained_retry_entries,
        })

    error_statuses = {
        "archive_conflict",
        "archive_error",
        "source_claim_conflict",
        "outbox_transaction_invalid",
        "outbox_archive_invalid",
        "outbox_archive_identity_mismatch",
        "outbox_source_read_error",
        "outbox_source_identity_mismatch",
        "outbox_source_unlink_error",
        "outbox_finalize_error",
        "outbox_supersede_finalize_error",
        "outbox_superseded_source_missing",
        "outbox_manifest_identity_mismatch",
        "outbox_source_claim_read_error",
        "outbox_source_claim_conflict",
        "outbox_source_claim_finalize_error",
        "outbox_committed_finalize_error",
    }
    error_count = sum(row.get("status") in error_statuses for row in rows)
    retryable_rows = [row for row in rows if row.get("retryable") is True]
    report = {
        "generated_at_utc": generated_at,
        "mode": "apply" if apply else "dry_run",
        "root": str(root),
        "archive_root": str(archive_root),
        "hot_days": max(1, int(config.get("hot_days", 3))),
        "max_apply_files_per_run": max_apply_files,
        "apply_attempt_count": apply_attempts,
        "deferred_count": deferred_count,
        "fair_queue_candidate_count": len(ready_candidates),
        "initial_open_count": len(candidates) - len(ready_candidates),
        "candidate_count": sum(row.get("status") == "dry_run_candidate" for row in rows),
        "archived_count": sum(
            row.get("status")
            in {
                "archived",
                "archived_existing_verified",
                "archived_conflict_preserved",
                "archived_outbox_reconciled",
                "archived_outbox_reconciled_source_recreated",
            }
            for row in rows
        ),
        "skipped_count": sum(str(row.get("status") or "").startswith("skipped") for row in rows),
        "retryable_count": len(retryable_rows),
        "retryable_bytes": sum(
            int(row.get("current_source_bytes") or row.get("source_bytes") or 0)
            for row in retryable_rows
        ),
        "retry_ledger_path": str(retry_ledger_path),
        "retry_ledger_entry_count": len(retained_retry_entries),
        "retry_new_count": retry_new_count,
        "retry_repeat_suppressed_count": retry_repeat_suppressed_count,
        "outbox_path": str(outbox_path),
        "outbox_reconciled_count": sum(
            row.get("status") == "archived_outbox_reconciled"
            or row.get("outbox_reconciled") is True
            for row in outbox_rows
        ),
        "superseded_preserved_count": sum(
            row.get("status")
            == "superseded_snapshot_preserved_source_deferred"
            or row.get("status") == SUPERSEDED_ARCHIVE_STATUS
            for row in outbox_rows
        ),
        "outbox_pending_count": len(outbox_entries),
        "outbox_error_count": sum(
            row.get("status") in error_statuses for row in outbox_rows
        ),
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
