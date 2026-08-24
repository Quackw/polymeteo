from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from work.reconcile_runtime_hash_manifests import (
    reconcile_canonical_entrypoints,
    reconcile_code_identity,
    reconcile_manifest_overlap,
    register_code_identity_paths,
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_code_identity_reconciles_only_fresh_measured_runtime(tmp_path: Path) -> None:
    source = tmp_path / "work" / "observer.py"
    source.parent.mkdir()
    source.write_text("print('current')\n")
    current = digest(source)
    manifest = {"entries": [{"path": "work/observer.py", "sha256": "0" * 64}]}
    audit = {"entries": [{
        "path": "work/observer.py", "status": "BROKEN",
        "source_sha256": current, "installed_sha256": current,
    }]}
    assert reconcile_code_identity(manifest, audit, tmp_path) == ["work/observer.py"]
    assert manifest["entries"][0]["sha256"] == current


def test_code_identity_refuses_unproven_source_installed_difference(tmp_path: Path) -> None:
    source = tmp_path / "unit.service"
    installed = tmp_path / "installed.service"
    source.write_text("new\n")
    installed.write_text("old\n")
    manifest = {"entries": [{
        "path": "unit.service", "installed_path": str(installed),
        "sha256": "0" * 64,
    }]}
    audit = {"entries": [{
        "path": "unit.service", "status": "BROKEN",
        "source_sha256": digest(source), "installed_sha256": digest(installed),
    }]}
    with pytest.raises(ValueError, match="source/installed identity differs"):
        reconcile_code_identity(manifest, audit, tmp_path)


def test_code_identity_registers_only_existing_source(tmp_path: Path) -> None:
    source = tmp_path / "work" / "observer.py"
    source.parent.mkdir()
    source.write_text("print('observer')\n")
    manifest = {"entries": []}

    assert register_code_identity_paths(
        manifest, ["work/observer.py"], tmp_path,
    ) == ["work/observer.py"]
    assert manifest["entries"][0]["sha256"] == digest(source)
    with pytest.raises(ValueError, match="source is missing"):
        register_code_identity_paths(
            manifest, ["work/missing.py"], tmp_path,
        )


def test_canonical_reconciles_same_runtime_hash_seen_by_multiple_units(tmp_path: Path) -> None:
    source = tmp_path / "work" / "shared.py"
    source.parent.mkdir()
    source.write_text("print('shared')\n")
    current = digest(source)
    identity = {
        "canonical_path": "work/shared.py", "canonical_state": "HASH_MISMATCH",
        "sha256": current,
    }
    audit = {"units": [
        {"entrypoint_identities": [identity]},
        {"entrypoint_identities": [dict(identity)]},
    ]}
    manifest = {"entries": [{"path": "work/shared.py", "sha256": "0" * 64}]}
    assert reconcile_canonical_entrypoints(manifest, audit, tmp_path) == ["work/shared.py"]
    assert manifest["entries"][0]["sha256"] == current


def test_canonical_can_register_fresh_runtime_path(tmp_path: Path) -> None:
    source = tmp_path / "work" / "new_observer.py"
    source.parent.mkdir()
    source.write_text("print('observer')\n")
    current = digest(source)
    audit = {"units": [{"entrypoint_identities": [{
        "canonical_path": "work/new_observer.py",
        "canonical_state": "NOT_REGISTERED",
        "sha256": current,
    }]}]}
    manifest = {"entries": []}

    assert reconcile_canonical_entrypoints(
        manifest, audit, tmp_path, register_missing=True,
    ) == ["work/new_observer.py"]
    assert manifest["entries"] == [{
        "path": "work/new_observer.py", "sha256": current,
    }]


def test_overlap_reconciles_only_fresh_source_installed_identity(tmp_path: Path) -> None:
    source = tmp_path / "work" / "shared.py"
    source.parent.mkdir()
    source.write_text("print('current')\n")
    current = digest(source)
    canonical = {"entries": [{"path": "work/shared.py", "sha256": "0" * 64}]}
    identity = {"entries": [{"path": "work/shared.py", "sha256": current}]}
    audit = {"entries": [{
        "path": "work/shared.py",
        "source_sha256": current,
        "installed_sha256": current,
    }]}

    assert reconcile_manifest_overlap(
        canonical, identity, audit, tmp_path,
    ) == ["work/shared.py"]
    assert canonical["entries"][0]["sha256"] == current


def test_overlap_refuses_identity_without_fresh_runtime_equality(tmp_path: Path) -> None:
    source = tmp_path / "work" / "shared.py"
    source.parent.mkdir()
    source.write_text("print('current')\n")
    current = digest(source)
    canonical = {"entries": [{"path": "work/shared.py", "sha256": "0" * 64}]}
    identity = {"entries": [{"path": "work/shared.py", "sha256": current}]}
    audit = {"entries": [{
        "path": "work/shared.py",
        "source_sha256": current,
        "installed_sha256": "1" * 64,
    }]}

    with pytest.raises(ValueError, match="fresh overlap identity is not proven"):
        reconcile_manifest_overlap(canonical, identity, audit, tmp_path)
