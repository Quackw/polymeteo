"""Reconcile runtime hash manifests from fresh audit evidence.

This tool is deliberately narrow: it only copies hashes that an audit has
just measured from the active runtime.  It never installs code, changes a
unit, or treats a missing/mismatched installed copy as acceptable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def reconcile_code_identity(
    manifest: dict[str, Any], audit: dict[str, Any], project_root: Path,
) -> list[str]:
    measured = {
        str(row.get("path") or ""): row
        for row in audit.get("entries") or []
        if isinstance(row, dict) and row.get("path")
    }
    changed: list[str] = []
    for entry in manifest.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "")
        row = measured.get(path)
        if not row or row.get("status") == "PROVEN":
            continue
        source_hash = str(row.get("source_sha256") or "")
        installed_hash = str(row.get("installed_sha256") or "")
        source = project_root / path
        if len(source_hash) != 64 or not source.is_file() or sha256(source) != source_hash:
            raise ValueError(f"fresh source hash is not proven for {path}")
        installed_path = entry.get("installed_path")
        if installed_path:
            installed = Path(str(installed_path))
            if (
                len(installed_hash) != 64
                or not installed.is_file()
                or sha256(installed) != installed_hash
                or installed_hash != source_hash
            ):
                raise ValueError(f"source/installed identity differs for {path}")
        entry["sha256"] = source_hash
        changed.append(path)
    return changed


def register_code_identity_paths(
    manifest: dict[str, Any], paths: list[str], project_root: Path,
) -> list[str]:
    entries = manifest.setdefault("entries", [])
    registered = {str(row.get("path") or "") for row in entries if isinstance(row, dict)}
    changed: list[str] = []
    for path in sorted(set(paths)):
        if path in registered:
            continue
        source = project_root / path
        if not source.is_file():
            raise ValueError(f"code identity source is missing for {path}")
        entries.append({"path": path, "sha256": sha256(source)})
        changed.append(path)
    entries.sort(key=lambda row: str(row.get("path") or ""))
    return changed


def reconcile_canonical_entrypoints(
    manifest: dict[str, Any], audit: dict[str, Any], project_root: Path,
    *, register_missing: bool = False,
) -> list[str]:
    measured: dict[str, str] = {}
    for unit in audit.get("units") or []:
        if not isinstance(unit, dict):
            continue
        for identity in unit.get("entrypoint_identities") or []:
            if not isinstance(identity, dict):
                continue
            if identity.get("canonical_state") not in {
                "HASH_MISMATCH", "NOT_REGISTERED",
            }:
                continue
            path = str(identity.get("canonical_path") or "")
            digest = str(identity.get("sha256") or "")
            previous = measured.setdefault(path, digest)
            if previous != digest:
                raise ValueError(f"conflicting runtime hashes for {path}")
    changed: list[str] = []
    for entry in manifest.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "")
        digest = measured.get(path)
        if not digest:
            continue
        source = project_root / path
        if len(digest) != 64 or not source.is_file() or sha256(source) != digest:
            raise ValueError(f"fresh canonical hash is not proven for {path}")
        entry["sha256"] = digest
        changed.append(path)
    missing = sorted(set(measured) - set(changed))
    if register_missing:
        entries = manifest.setdefault("entries", [])
        for path in missing:
            digest = measured[path]
            source = project_root / path
            if len(digest) != 64 or not source.is_file() or sha256(source) != digest:
                raise ValueError(f"fresh canonical hash is not proven for {path}")
            entries.append({"path": path, "sha256": digest})
            changed.append(path)
        entries.sort(key=lambda row: str(row.get("path") or ""))
        missing = []
    if missing:
        raise ValueError(f"canonical paths absent from manifest: {missing}")
    return changed


def reconcile_manifest_overlap(
    canonical: dict[str, Any],
    identity: dict[str, Any],
    audit: dict[str, Any],
    project_root: Path,
) -> list[str]:
    """Freeze overlapping paths to one freshly measured runtime identity."""
    identity_entries = {
        str(row.get("path") or ""): row
        for row in identity.get("entries") or []
        if isinstance(row, dict) and row.get("path")
    }
    measured = {
        str(row.get("path") or ""): row
        for row in audit.get("entries") or []
        if isinstance(row, dict) and row.get("path")
    }
    changed: list[str] = []
    for entry in canonical.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "")
        peer = identity_entries.get(path)
        if not peer or entry.get("sha256") == peer.get("sha256"):
            continue
        row = measured.get(path)
        source_hash = str((row or {}).get("source_sha256") or "")
        installed_hash = str((row or {}).get("installed_sha256") or "")
        source = project_root / path
        if (
            len(source_hash) != 64
            or source_hash != installed_hash
            or str(peer.get("sha256") or "") != source_hash
            or not source.is_file()
            or sha256(source) != source_hash
        ):
            raise ValueError(f"fresh overlap identity is not proven for {path}")
        entry["sha256"] = source_hash
        changed.append(path)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--kind", choices=("code_identity", "canonical", "overlap"), required=True,
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--register-missing", action="store_true")
    parser.add_argument("--register-path", action="append", default=[])
    parser.add_argument("--peer-manifest", type=Path)
    args = parser.parse_args()
    manifest = read_json(args.manifest)
    audit = read_json(args.audit)
    if args.kind == "code_identity":
        changed = reconcile_code_identity(manifest, audit, args.project_root)
        changed.extend(register_code_identity_paths(
            manifest, args.register_path, args.project_root,
        ))
    elif args.kind == "canonical":
        changed = reconcile_canonical_entrypoints(
            manifest,
            audit,
            args.project_root,
            register_missing=args.register_missing,
        )
    else:
        if args.peer_manifest is None:
            parser.error("--peer-manifest is required for overlap reconciliation")
        peer = read_json(args.peer_manifest)
        changed = reconcile_manifest_overlap(
            manifest, peer, audit, args.project_root,
        )
    atomic_json(args.manifest, manifest)
    print(json.dumps({"status": "PROVEN", "changed": changed}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
