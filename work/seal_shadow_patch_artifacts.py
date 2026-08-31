#!/usr/bin/env python3
"""Seal immutable shadow-image directories into verified tar.gz archives.

The command is dry-run by default.  In apply mode it creates and verifies an
archive plus a member manifest before atomically moving the source directory
to a quarantine tree.  Nothing is deleted.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STAMP_RE = re.compile(r"^\d{8}T\d{4}Z$")
SCHEMA = "shadow_patch_artifact_seal_v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def members(source: Path) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(source.rglob("*")):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            if path.is_symlink():
                raise RuntimeError(f"symlink is not allowed: {path}")
            continue
        relative = path.relative_to(source).as_posix()
        rows.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha256(path)})
    if not rows:
        raise RuntimeError(f"empty artifact directory: {source}")
    return rows


def open_under(source: Path, proc_root: Path = Path("/proc")) -> bool:
    prefix = str(source.resolve()) + os.sep
    if not proc_root.exists():
        return False
    for fd_dir in proc_root.glob("[0-9]*/fd"):
        try:
            descriptors = list(fd_dir.iterdir())
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                target = os.path.realpath(descriptor)
            except OSError:
                continue
            if target.startswith(prefix):
                return True
    return False


def write_archive(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        with temporary.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) as gz:
                with tarfile.open(fileobj=gz, mode="w|") as archive:
                    for path in sorted(source.rglob("*")):
                        if path.is_file() and not path.is_symlink():
                            info = archive.gettarinfo(str(path), arcname=path.relative_to(source).as_posix())
                            info.uid = info.gid = 0
                            info.uname = info.gname = ""
                            info.mtime = 0
                            with path.open("rb") as stream:
                                archive.addfile(info, stream)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(temporary, destination)
        fsync_dir(destination.parent)
    finally:
        temporary.unlink(missing_ok=True)


def verify_archive(archive: Path, expected: list[dict[str, Any]]) -> None:
    actual: list[dict[str, Any]] = []
    with tarfile.open(archive, "r:gz") as stream:
        for item in stream:
            if not item.isfile() or item.name.startswith("/") or ".." in Path(item.name).parts:
                raise RuntimeError(f"unsafe archive member: {item.name}")
            extracted = stream.extractfile(item)
            if extracted is None:
                raise RuntimeError(f"unreadable archive member: {item.name}")
            digest = hashlib.sha256()
            size = 0
            for chunk in iter(lambda: extracted.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
            actual.append({"path": item.name, "bytes": size, "sha256": digest.hexdigest()})
    if actual != expected:
        raise RuntimeError("archive member verification failed")


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        fsync_dir(path.parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def eligible(source_root: Path, min_age_hours: float, now: datetime) -> list[Path]:
    cutoff = now.timestamp() - min_age_hours * 3600
    return [
        path for path in sorted(source_root.iterdir())
        if path.is_dir() and STAMP_RE.fullmatch(path.name) and path.stat().st_mtime <= cutoff
    ]


def seal_one(source: Path, archive_root: Path, quarantine_root: Path) -> dict[str, Any]:
    if open_under(source):
        return {"source": str(source), "status": "skipped_open"}
    expected = members(source)
    day = source.name[:8]
    archive = archive_root / day[:4] / day[4:6] / day[6:8] / f"{source.name}.tar.gz"
    manifest = archive.with_suffix(".manifest.json")
    quarantine = quarantine_root / source.name
    if archive.exists() or manifest.exists() or quarantine.exists():
        raise RuntimeError(f"destination conflict for {source.name}")
    write_archive(source, archive)
    verify_archive(archive, expected)
    payload = {
        "schema_version": SCHEMA,
        "sealed_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "archive": str(archive),
        "archive_bytes": archive.stat().st_size,
        "archive_sha256": sha256(archive),
        "source_bytes": sum(row["bytes"] for row in expected),
        "member_count": len(expected),
        "members": expected,
        "restore_verified": True,
    }
    atomic_json(manifest, payload)
    if open_under(source):
        raise RuntimeError(f"source became open after archive verification: {source}")
    quarantine.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, quarantine)
    fsync_dir(source.parent)
    fsync_dir(quarantine.parent)
    payload.update({"quarantine": str(quarantine), "status": "sealed_quarantined"})
    atomic_json(manifest, payload)
    return payload


def restore(manifest_path: Path, destination: Path) -> dict[str, Any]:
    payload = json.loads(manifest_path.read_text())
    expected = payload["members"]
    archive = Path(payload["archive"])
    if destination.exists():
        raise FileExistsError(destination)
    verify_archive(archive, expected)
    destination.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as stream:
        for item in stream:
            target = destination / item.name
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = stream.extractfile(item)
            if extracted is None:
                raise RuntimeError(f"unreadable archive member: {item.name}")
            with target.open("wb") as output:
                shutil.copyfileobj(extracted, output)
    if members(destination) != expected:
        raise RuntimeError("restored directory verification failed")
    return {"status": "restored", "destination": str(destination), "member_count": len(expected)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--archive-root", type=Path)
    parser.add_argument("--quarantine-root", type=Path)
    parser.add_argument("--min-age-hours", type=float, default=168.0)
    parser.add_argument("--max-directories", type=int, default=1)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--restore-manifest", type=Path)
    parser.add_argument("--restore-destination", type=Path)
    args = parser.parse_args()
    if args.restore_manifest:
        if not args.restore_destination:
            parser.error("--restore-destination is required with --restore-manifest")
        print(json.dumps(restore(args.restore_manifest, args.restore_destination), sort_keys=True))
        return 0
    if not all((args.source_root, args.archive_root, args.quarantine_root)):
        parser.error("source, archive and quarantine roots are required")
    candidates = eligible(args.source_root, args.min_age_hours, datetime.now(timezone.utc))
    selected = candidates[: max(0, args.max_directories)]
    if not args.apply:
        print(json.dumps({"status": "dry_run", "eligible": len(candidates), "selected": [str(p) for p in selected]}, sort_keys=True))
        return 0
    rows = [seal_one(path, args.archive_root, args.quarantine_root) for path in selected]
    print(json.dumps({"status": "applied", "eligible": len(candidates), "rows": rows}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
