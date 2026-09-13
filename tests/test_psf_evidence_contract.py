from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_psf_evidence_contract import (
    DEFAULT_CONTRACT,
    REPO_ROOT,
    load_and_validate,
    validate_contract,
)


def test_repository_psf_contract_has_all_required_surfaces() -> None:
    result = load_and_validate(DEFAULT_CONTRACT, root=REPO_ROOT)
    assert result["status"] in {"COMPATIBLE", "PARTIAL"}
    assert result["valid"] is True
    assert result["required_missing"] == []


def test_missing_required_surface_is_incompatible(tmp_path: Path) -> None:
    payload = {
        "schema_version": "psf_evidence_contract_v1",
        "surfaces": [
            {
                "id": "missing_required",
                "role": "test",
                "kind": "file",
                "path": "missing.json",
                "availability": "required",
                "authority": "test",
            }
        ],
    }
    result = validate_contract(payload, root=tmp_path)
    assert result["status"] == "INCOMPATIBLE"
    assert result["valid"] is False
    assert result["required_missing"] == ["missing_required"]


def test_missing_conditional_surface_is_partial(tmp_path: Path) -> None:
    required = tmp_path / "required.json"
    required.write_text(json.dumps({"ok": True}))
    payload = {
        "schema_version": "psf_evidence_contract_v1",
        "surfaces": [
            {
                "id": "required",
                "role": "test",
                "kind": "file",
                "path": "required.json",
                "availability": "required",
                "authority": "test",
            },
            {
                "id": "optional_runtime",
                "role": "test",
                "kind": "glob",
                "path": "runtime/*.json",
                "availability": "conditional",
                "min_matches": 1,
                "authority": "test",
            },
        ],
    }
    result = validate_contract(payload, root=tmp_path)
    assert result["status"] == "PARTIAL"
    assert result["valid"] is True
    assert result["conditional_missing"] == ["optional_runtime"]
