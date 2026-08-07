#!/usr/bin/env python3
"""Verify the exact paper/shadow runtime overlay installed on a server.

The production-like server intentionally carries a narrow canary overlay on
top of an older, dirty runtime checkout.  Git HEAD alone therefore cannot
prove which code is actually executing.  This audit makes that boundary
explicit: every critical source file and installed systemd unit must match a
frozen SHA-256 manifest.  It is read-only and has no trading side effects.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any


EXPECTED_SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def audit(
    project_root: Path,
    manifest_path: Path,
    *,
    installed_root: Path = Path("/"),
) -> dict[str, Any]:
    manifest = read_json(manifest_path)
    entries = manifest.get("entries")
    if not manifest or not isinstance(entries, list):
        return {
            "schema_version": "runtime_code_identity_audit_v1",
            "status": "NO_EVIDENCE",
            "reason": "runtime_code_identity_manifest_missing_or_invalid",
            "manifest_path": str(manifest_path),
            "entries": [],
            "safety": EXPECTED_SAFETY,
        }

    results: list[dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            results.append({"status": "BROKEN", "reason": "entry_not_object"})
            continue
        relative = str(item.get("path") or "")
        expected = str(item.get("sha256") or "")
        source_path = project_root / relative
        deployed_value = str(item.get("installed_path") or "")
        deployed_path = (
            installed_root / deployed_value.lstrip("/")
            if deployed_value else source_path
        )
        source_hash = sha256(source_path)
        deployed_hash = sha256(deployed_path)
        status = (
            "PROVEN"
            if relative and len(expected) == 64
            and source_hash == expected and deployed_hash == expected
            else "BROKEN"
        )
        reason = (
            "source_and_installed_hash_match_manifest"
            if status == "PROVEN" else
            "runtime_source_or_installed_hash_mismatch"
        )
        results.append({
            "path": relative or None,
            "installed_path": deployed_value or None,
            "expected_sha256": expected or None,
            "source_sha256": source_hash,
            "installed_sha256": deployed_hash,
            "status": status,
            "reason": reason,
        })

    safety = manifest.get("safety")
    contract_valid = bool(
        manifest.get("schema_version") == "runtime_code_identity_manifest_v1"
        and manifest.get("mode") == "paper_shadow_canary"
        and safety == EXPECTED_SAFETY
        and manifest.get("canonical_base_commit")
    )
    broken = not contract_valid or any(row.get("status") != "PROVEN" for row in results)
    return {
        "schema_version": "runtime_code_identity_audit_v1",
        "status": "BROKEN" if broken else "PROVEN",
        "reason": (
            "manifest_contract_or_runtime_hash_mismatch"
            if broken else "all_runtime_hashes_match_frozen_manifest"
        ),
        "canonical_base_commit": manifest.get("canonical_base_commit"),
        "manifest_id": manifest.get("manifest_id"),
        "manifest_path": str(manifest_path),
        "entry_count": len(results),
        "proven_entry_count": sum(row.get("status") == "PROVEN" for row in results),
        "entries": results,
        "safety": safety if isinstance(safety, dict) else {},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--installed-root", type=Path, default=Path("/"))
    args = parser.parse_args()
    report = audit(
        args.project_root,
        args.manifest,
        installed_root=args.installed_root,
    )
    atomic_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 1 if report["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
