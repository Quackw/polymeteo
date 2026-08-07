from __future__ import annotations

import hashlib
import json
from pathlib import Path

from work.audit_runtime_code_identity import EXPECTED_SAFETY, audit


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(path: Path, entry: dict) -> None:
    path.write_text(json.dumps({
        "schema_version": "runtime_code_identity_manifest_v1",
        "manifest_id": "test",
        "canonical_base_commit": "abc123",
        "mode": "paper_shadow_canary",
        "entries": [entry],
        "safety": EXPECTED_SAFETY,
    }), encoding="utf-8")


def test_matching_source_and_installed_unit_are_proven(tmp_path: Path) -> None:
    project = tmp_path / "project"
    installed = tmp_path / "installed"
    source = project / "deploy/unit.service"
    target = installed / "etc/systemd/system/unit.service"
    source.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True)
    source.write_text("[Service]\nType=oneshot\n", encoding="utf-8")
    target.write_bytes(source.read_bytes())
    expected = digest(source)
    manifest_path = project / "manifest.json"
    manifest(manifest_path, {
        "path": "deploy/unit.service",
        "installed_path": "/etc/systemd/system/unit.service",
        "sha256": expected,
    })

    report = audit(project, manifest_path, installed_root=installed)
    assert report["status"] == "PROVEN"
    assert report["proven_entry_count"] == 1


def test_runtime_drift_is_broken(tmp_path: Path) -> None:
    project = tmp_path / "project"
    installed = tmp_path / "installed"
    source = project / "deploy/unit.service"
    target = installed / "etc/systemd/system/unit.service"
    source.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True)
    source.write_text("expected", encoding="utf-8")
    target.write_text("drifted", encoding="utf-8")
    manifest_path = project / "manifest.json"
    manifest(manifest_path, {
        "path": "deploy/unit.service",
        "installed_path": "/etc/systemd/system/unit.service",
        "sha256": digest(source),
    })

    report = audit(project, manifest_path, installed_root=installed)
    assert report["status"] == "BROKEN"
    assert report["entries"][0]["installed_sha256"] != digest(source)


def test_missing_manifest_is_no_evidence(tmp_path: Path) -> None:
    report = audit(tmp_path, tmp_path / "missing.json")
    assert report["status"] == "NO_EVIDENCE"


def test_safety_contract_change_is_broken(tmp_path: Path) -> None:
    source = tmp_path / "source.py"
    source.write_text("pass\n", encoding="utf-8")
    path = tmp_path / "manifest.json"
    manifest(path, {"path": "source.py", "sha256": digest(source)})
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["safety"]["telegram_sent"] = True
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert audit(tmp_path, path)["status"] == "BROKEN"
