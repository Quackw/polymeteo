#!/usr/bin/env python3
"""Archive immutable satellite PNG evidence; dry-run unless --apply is used.

Keep seven complete UTC days hot. Archives preserve every byte, original
relative path, permissions and timestamp. Use --restore to reopen a day.
Only world_cloud_shadow/patches and himawari_cloud_shadow/patches are eligible.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile

FAMILIES = ("world_cloud_shadow", "himawari_cloud_shadow")
STAMP = re.compile(r"^\d{8}T\d{4}Z$")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dated_folders(base, cutoff):
    groups = {}
    if not base.exists():
        return groups
    for folder in sorted(base.iterdir()):
        if folder.is_symlink() or not folder.is_dir() or not STAMP.fullmatch(folder.name):
            continue
        day = datetime.strptime(folder.name[:8], "%Y%m%d").replace(tzinfo=timezone.utc)
        if day >= cutoff:
            continue
        groups.setdefault(folder.name[:8], []).append(folder)
    return groups


def eligible_files(folders, cutoff):
    result = []
    for folder in folders:
        files = list(folder.iterdir())
        if any(p.is_symlink() or not p.is_file() or p.suffix != ".png" or
               p.stat().st_mtime >= cutoff.timestamp() for p in files):
            continue
        result.extend(sorted(files))
    return result


def inventory(base, cutoff):
    return {day: files for day, folders in dated_folders(base, cutoff).items()
            if (files := eligible_files(folders, cutoff))}


def verify(archive, manifest):
    remaining = dict(manifest["files"])
    with tarfile.open(archive, "r|gz") as packed:
        for member in packed:
            expected = remaining.pop(member.name, None)
            if expected is None or not member.isfile() or member.size != expected["size"]:
                raise ValueError("archive member mismatch")
            stream = packed.extractfile(member)
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected["sha256"]:
                raise ValueError("archive content mismatch")
    if remaining:
        raise ValueError("archive missing members")


def archive_day(base, files, archive, *, apply=False):
    manifest_path = archive.with_suffix(archive.suffix + ".manifest.json")
    if archive.exists() != manifest_path.exists():
        raise ValueError("incomplete prior archive; inspect before retrying")
    if archive.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest["source_root"] != str(base.resolve()):
            raise ValueError("archive source mismatch")
        if not set(manifest["files"]).issuperset(str(p.relative_to(base)) for p in files):
            raise ValueError("new files appeared in an archived day")
    else:
        entries = {}
        for p in files:
            if p.is_symlink():
                raise ValueError("symlink is not immutable patch evidence")
            st = p.stat()
            entries[str(p.relative_to(base))] = dict(size=st.st_size, mtime_ns=st.st_mtime_ns,
                mode=st.st_mode & 0o777, sha256=digest(p), allocated=st.st_blocks * 512)
        manifest = {"schema_version": "satellite_patch_archive_v1", "source_root": str(base.resolve()),
                    "files": entries}
    result = {"archive": str(archive), "files": len(manifest["files"]),
              "content_bytes": sum(v["size"] for v in manifest["files"].values()),
              "allocated_before": sum(v["allocated"] for v in manifest["files"].values()),
              "applied": False}
    if not apply:
        return result
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        temporary = archive.with_suffix(archive.suffix + ".partial")
        if temporary.exists():
            raise ValueError("partial archive already exists")
        with tarfile.open(temporary, "w:gz", compresslevel=6) as packed:
            for name in manifest["files"]:
                packed.add(base / name, arcname=name, recursive=False)
        verify(temporary, manifest)
        manifest_tmp = manifest_path.with_suffix(".partial")
        manifest_tmp.write_text(json.dumps(manifest, sort_keys=True) + "\n")
        for path in [temporary, manifest_tmp]:
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        os.replace(temporary, archive)
        os.replace(manifest_tmp, manifest_path)
        directory_fd = os.open(archive.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    else:
        verify(archive, manifest)
    # Check every remaining original before removing any of them.
    originals = []
    for name, record in manifest["files"].items():
        p = base / name
        if not p.exists():
            continue
        st = p.stat()
        if p.is_symlink() or st.st_size != record["size"] or st.st_mtime_ns != record["mtime_ns"] or digest(p) != record["sha256"]:
            raise ValueError("original changed; retain all remaining files")
        originals.append(p)
    for p in originals:
        p.unlink()
    for folder in {p.parent for p in originals}:
        try:
            folder.rmdir()
        except OSError:
            pass
    result.update(applied=True, removed_files=len(originals), archive_bytes=archive.stat().st_size,
                  allocated_after=(archive.stat().st_blocks + manifest_path.stat().st_blocks) * 512)
    return result


def restore(archive, destination):
    manifest = json.loads(archive.with_suffix(archive.suffix + ".manifest.json").read_text())
    verify(archive, manifest)
    destination = destination.resolve()
    with tarfile.open(archive, "r|gz") as packed:
        for member in packed:
            target = destination / member.name
            if not target.resolve().is_relative_to(destination) or target.is_symlink():
                raise ValueError("unsafe restore path")
            record = manifest["files"][member.name]
            if target.exists():
                if digest(target) != record["sha256"]:
                    raise ValueError("restore would overwrite different content")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".restore")
            with temporary.open("xb") as out, packed.extractfile(member) as inp:
                while chunk := inp.read(1024 * 1024):
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if digest(temporary) != record["sha256"]:
                raise ValueError("restore digest mismatch")
            os.chmod(temporary, record["mode"])
            os.utime(temporary, ns=(record["mtime_ns"], record["mtime_ns"]))
            os.replace(temporary, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--keep-days", type=int, default=7)
    parser.add_argument("--max-days", type=int, default=2, help="Bound archive days per invocation, across both families")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.restore:
        if not args.destination:
            parser.error("--restore requires --destination")
        restore(args.restore, args.destination)
        return
    if args.keep_days < 7 or args.max_days < 1:
        parser.error("keep at least seven full days; max-days must be positive")
    cutoff = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=args.keep_days)
    candidates = []
    for family in FAMILIES:
        base = args.outputs / family / "patches"
        # Index only timestamp directories; do not retain 200,000 Path objects.
        for day, folders in dated_folders(base, cutoff).items():
            candidates.append((day, family, base, folders))
    for day, family, base, folders in sorted(candidates)[:args.max_days]:
        files = eligible_files(folders, cutoff)
        if not files:
            continue
        archive = args.outputs / "source_evidence_archive_v1" / family / (day + ".tar.gz")
        print(json.dumps(archive_day(base, files, archive, apply=args.apply)), flush=True)


if __name__ == "__main__":
    main()
