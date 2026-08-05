#!/usr/bin/env python3
"""Create a bounded-cache snapshot of a published census/manifest pair.

The producer appends to the live census and publishes its manifest last.  The
accountant must not read a moving file, but a normal ``cp`` of a large census
can fill the service cgroup with page cache.  This helper copies in bounded
chunks, drops clean cache pages, and only publishes the snapshot when the
source manifest and source file metadata stayed stable for the whole copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


def _advice(fd: int, offset: int, length: int, advice_name: str) -> None:
    try:
        advice = getattr(os, advice_name)
        os.posix_fadvise(fd, offset, length, advice)
    except (AttributeError, OSError):
        pass


def _write_all(fd: int, payload: bytes) -> None:
    offset = 0
    while offset < len(payload):
        written = os.write(fd, payload[offset:])
        if written <= 0:
            raise OSError("snapshot copy made no progress")
        offset += written


def _copy_bounded(source: Path, target: Path, *, chunk_bytes: int) -> int:
    source_fd = os.open(source, os.O_RDONLY)
    target_fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    copied = 0
    dropped = 0
    drop_interval = max(chunk_bytes, 8 * 1024 * 1024)
    try:
        _advice(source_fd, 0, 0, "POSIX_FADV_SEQUENTIAL")
        while True:
            payload = os.read(source_fd, chunk_bytes)
            if not payload:
                break
            _write_all(target_fd, payload)
            copied += len(payload)
            if copied - dropped >= drop_interval:
                os.fsync(target_fd)
                _advice(source_fd, dropped, copied - dropped, "POSIX_FADV_DONTNEED")
                _advice(target_fd, dropped, copied - dropped, "POSIX_FADV_DONTNEED")
                dropped = copied
        os.fsync(target_fd)
        if copied > dropped:
            _advice(source_fd, dropped, copied - dropped, "POSIX_FADV_DONTNEED")
            _advice(target_fd, dropped, copied - dropped, "POSIX_FADV_DONTNEED")
        return copied
    finally:
        os.close(target_fd)
        os.close(source_fd)


def _manifest_bytes(path: Path) -> tuple[bytes, dict[str, Any]]:
    raw = path.read_bytes()
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("census manifest must be an object")
    if not payload.get("signals_sha256") or payload.get("emitted_rows") is None:
        raise ValueError("census manifest lacks signals_sha256 or emitted_rows")
    return raw, payload


def _atomic_bytes(path: Path, payload: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def snapshot(
    signals: Path,
    manifest: Path,
    snapshot_dir: Path,
    *,
    retries: int = 3,
    chunk_bytes: int = 1024 * 1024,
) -> dict[str, Any]:
    if retries <= 0 or chunk_bytes <= 0:
        raise ValueError("retries and chunk_bytes must be positive")
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    target_signals = snapshot_dir / "prefilter_signals.jsonl"
    target_manifest = snapshot_dir / "prefilter_manifest.json"

    source_manifest_raw, source_manifest = _manifest_bytes(manifest)
    if (
        target_signals.exists()
        and target_manifest.exists()
        and target_manifest.read_bytes() == source_manifest_raw
    ):
        return {
            "status": "PROVEN",
            "mode": "reused_published_snapshot",
            "bytes": target_signals.stat().st_size,
            "cohort_id": source_manifest.get("cohort_id"),
            "signals_sha256": source_manifest["signals_sha256"],
        }

    for attempt in range(1, retries + 1):
        manifest_before, payload = _manifest_bytes(manifest)
        stat_before = signals.stat()
        descriptor, temporary = tempfile.mkstemp(
            prefix=".prefilter_signals.", dir=snapshot_dir
        )
        os.close(descriptor)
        os.unlink(temporary)
        temporary_path = Path(temporary)
        try:
            copied = _copy_bounded(signals, temporary_path, chunk_bytes=chunk_bytes)
            stat_after = signals.stat()
            manifest_after, _ = _manifest_bytes(manifest)
            stable = (
                manifest_before == manifest_after
                and stat_before.st_dev == stat_after.st_dev
                and stat_before.st_ino == stat_after.st_ino
                and stat_before.st_size == stat_after.st_size
                and stat_before.st_mtime_ns == stat_after.st_mtime_ns
                and copied == stat_after.st_size
            )
            if not stable:
                continue
            os.replace(temporary_path, target_signals)
            _atomic_bytes(target_manifest, manifest_after)
            directory_fd = os.open(snapshot_dir, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            return {
                "status": "PROVEN",
                "mode": "copied_stable_published_snapshot",
                "attempt": attempt,
                "bytes": copied,
                "cohort_id": payload.get("cohort_id"),
                "signals_sha256": payload["signals_sha256"],
                "manifest_sha256": hashlib.sha256(manifest_after).hexdigest(),
            }
        finally:
            temporary_path.unlink(missing_ok=True)
    raise RuntimeError("source census or manifest changed during every snapshot attempt")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--signals", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path, required=True)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--chunk-bytes", type=int, default=1024 * 1024)
    args = parser.parse_args()
    print(json.dumps(snapshot(
        args.signals,
        args.manifest,
        args.snapshot_dir,
        retries=args.retries,
        chunk_bytes=args.chunk_bytes,
    ), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
