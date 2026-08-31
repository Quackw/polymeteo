#!/usr/bin/env python3
"""Audit and optionally prune hash-identical files from an inactive release."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


AUDIT_SCHEMA = "inactive_release_exact_duplicate_audit_v1"
RECEIPT_SCHEMA = "inactive_release_exact_duplicate_prune_v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as target:
        json.dump(value, target, indent=2, sort_keys=True)
        target.write("\n")
        target.flush()
        os.fsync(target.fileno())
    temporary.replace(path)


def regular_file(path: Path) -> bool:
    return path.exists() and path.is_file() and not path.is_symlink()


def audit(
    source_release: Path, retained_roots: list[Path], active_release: Path,
) -> dict[str, Any]:
    source = source_release.resolve(strict=True)
    active = active_release.resolve(strict=True)
    if source == active:
        raise ValueError("SOURCE_RELEASE_IS_ACTIVE")
    roots = [path.resolve(strict=True) for path in retained_roots]
    if source in roots:
        raise ValueError("SOURCE_RELEASE_IS_RETAINED_ROOT")

    duplicates: list[dict[str, Any]] = []
    unique_file_count = 0
    unique_bytes = 0
    source_file_count = 0
    source_bytes = 0
    for path in sorted(source.rglob("*")):
        if not regular_file(path):
            continue
        relative = path.relative_to(source)
        size = path.stat().st_size
        source_file_count += 1
        source_bytes += size
        candidates = []
        for root in roots:
            candidate = root / relative
            if regular_file(candidate) and candidate.stat().st_size == size:
                candidates.append(candidate)
        source_sha = None
        retained = None
        for candidate in candidates:
            if source_sha is None:
                source_sha = sha256(path)
            if sha256(candidate) == source_sha:
                retained = candidate
                break
        if retained is None:
            unique_file_count += 1
            unique_bytes += size
            continue
        duplicates.append({
            "bytes": size,
            "source_path": str(path),
            "retained_path": str(retained),
            "sha256": source_sha,
        })
    return {
        "schema_version": AUDIT_SCHEMA,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_release": str(source),
        "active_release": str(active),
        "retained_roots": [str(path) for path in roots],
        "source_file_count": source_file_count,
        "source_bytes": source_bytes,
        "duplicate_file_count": len(duplicates),
        "duplicate_bytes": sum(int(row["bytes"]) for row in duplicates),
        "unique_file_count": unique_file_count,
        "unique_bytes": unique_bytes,
        "duplicates": duplicates,
    }


def apply_audit(audit_path: Path, receipt_path: Path) -> dict[str, Any]:
    raw = audit_path.read_bytes()
    record = json.loads(raw)
    if record.get("schema_version") != AUDIT_SCHEMA:
        raise ValueError("AUDIT_SCHEMA_INVALID")
    active = Path(str(record["active_release"])).resolve(strict=True)
    source = Path(str(record["source_release"])).resolve(strict=True)
    if source == active:
        raise ValueError("SOURCE_RELEASE_IS_ACTIVE")

    removed_count = 0
    removed_bytes = 0
    for row in record.get("duplicates") or []:
        source_path = Path(str(row["source_path"]))
        retained_path = Path(str(row["retained_path"]))
        expected_sha = str(row["sha256"])
        expected_bytes = int(row["bytes"])
        if source_path.resolve().is_relative_to(source) is False:
            raise ValueError("SOURCE_PATH_OUTSIDE_RELEASE")
        if not regular_file(source_path) or source_path.stat().st_size != expected_bytes:
            raise ValueError(f"SOURCE_CHANGED:{source_path}")
        if not regular_file(retained_path) or retained_path.stat().st_size != expected_bytes:
            raise ValueError(f"RETAINED_COPY_CHANGED:{retained_path}")
        if sha256(source_path) != expected_sha:
            raise ValueError(f"SOURCE_HASH_CHANGED:{source_path}")
        if sha256(retained_path) != expected_sha:
            raise ValueError(f"RETAINED_HASH_CHANGED:{retained_path}")
        source_path.unlink()
        removed_count += 1
        removed_bytes += expected_bytes

    receipt = {
        "schema_version": RECEIPT_SCHEMA,
        "pruned_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_release": str(source),
        "active_release": str(active),
        "audit_path": str(audit_path.resolve()),
        "audit_sha256": hashlib.sha256(raw).hexdigest(),
        "removed_file_count": removed_count,
        "removed_bytes": removed_bytes,
        "unique_file_count_retained": int(record.get("unique_file_count") or 0),
        "unique_bytes_retained": int(record.get("unique_bytes") or 0),
        "recoverable_from_retained_copy": True,
    }
    atomic_json(receipt_path, receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-release", type=Path, required=True)
    parser.add_argument("--retained-root", type=Path, action="append", required=True)
    parser.add_argument("--active-release", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = audit(args.source_release, args.retained_root, args.active_release)
    atomic_json(args.audit, result)
    output: dict[str, Any] = result
    if args.apply:
        if args.receipt is None:
            parser.error("--receipt is required with --apply")
        output = apply_audit(args.audit, args.receipt)
    print(json.dumps(output, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
