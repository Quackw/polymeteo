from __future__ import annotations

import json
from pathlib import Path

import pytest

from work.prune_inactive_release_exact_duplicates import apply_audit, atomic_json, audit


def test_audit_and_apply_remove_only_hash_identical_files(tmp_path: Path) -> None:
    source = tmp_path / "releases" / "old"
    active = tmp_path / "releases" / "active"
    retained = tmp_path / "retained"
    for root in (source, active, retained):
        root.mkdir(parents=True)
    (source / "same").write_text("same")
    (source / "unique").write_text("unique")
    (retained / "same").write_text("same")
    audit_path = tmp_path / "audit.json"
    receipt_path = tmp_path / "receipt.json"

    result = audit(source, [retained], active)
    assert result["duplicate_file_count"] == 1
    assert result["unique_file_count"] == 1
    atomic_json(audit_path, result)
    receipt = apply_audit(audit_path, receipt_path)

    assert not (source / "same").exists()
    assert (source / "unique").read_text() == "unique"
    assert (retained / "same").read_text() == "same"
    assert receipt["removed_file_count"] == 1
    assert json.loads(receipt_path.read_text()) == receipt


def test_audit_rejects_active_release(tmp_path: Path) -> None:
    active = tmp_path / "active"
    retained = tmp_path / "retained"
    active.mkdir(); retained.mkdir()
    with pytest.raises(ValueError, match="SOURCE_RELEASE_IS_ACTIVE"):
        audit(active, [retained], active)


def test_apply_fails_closed_when_retained_copy_changes(tmp_path: Path) -> None:
    source = tmp_path / "old"; active = tmp_path / "active"; retained = tmp_path / "retained"
    for root in (source, active, retained): root.mkdir()
    (source / "same").write_text("same")
    (retained / "same").write_text("same")
    audit_path = tmp_path / "audit.json"
    atomic_json(audit_path, audit(source, [retained], active))
    (retained / "same").write_text("nope")

    with pytest.raises(ValueError, match="RETAINED_(COPY|HASH)_CHANGED"):
        apply_audit(audit_path, tmp_path / "receipt.json")
    assert (source / "same").exists()
