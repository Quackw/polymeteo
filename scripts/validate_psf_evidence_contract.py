#!/usr/bin/env python3
"""Validate the PSF evidence-discovery contract without changing project state."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = REPO_ROOT / "config" / "psf_evidence_contract.json"
SCHEMA_VERSION = "psf_evidence_contract_v1"
VALID_KINDS = {"file", "glob"}
VALID_AVAILABILITY = {"required", "conditional"}
REQUIRED_SURFACE_FIELDS = {"id", "role", "kind", "path", "availability", "authority"}


def _relative_matches(root: Path, pattern: str) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.glob(pattern)
        if path.is_file()
    )


def validate_contract(payload: Mapping[str, Any], *, root: Path) -> dict[str, Any]:
    errors: list[str] = []
    required_missing: list[str] = []
    conditional_missing: list[str] = []
    matches: dict[str, list[str]] = {}

    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")

    surfaces = payload.get("surfaces")
    if not isinstance(surfaces, list) or not surfaces:
        errors.append("surfaces must be a non-empty list")
        surfaces = []

    seen_ids: set[str] = set()
    for index, raw_surface in enumerate(surfaces):
        prefix = f"surfaces[{index}]"
        if not isinstance(raw_surface, Mapping):
            errors.append(f"{prefix} must be an object")
            continue

        missing_fields = REQUIRED_SURFACE_FIELDS - set(raw_surface)
        if missing_fields:
            errors.append(f"{prefix} missing fields: {sorted(missing_fields)}")
            continue

        surface_id = str(raw_surface["id"])
        if not surface_id:
            errors.append(f"{prefix}.id must not be empty")
            continue
        if surface_id in seen_ids:
            errors.append(f"duplicate surface id: {surface_id}")
        seen_ids.add(surface_id)

        kind = str(raw_surface["kind"])
        availability = str(raw_surface["availability"])
        pattern = str(raw_surface["path"])
        if kind not in VALID_KINDS:
            errors.append(f"{surface_id}.kind must be one of {sorted(VALID_KINDS)}")
            continue
        if availability not in VALID_AVAILABILITY:
            errors.append(
                f"{surface_id}.availability must be one of {sorted(VALID_AVAILABILITY)}"
            )
            continue
        if not pattern or Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            errors.append(f"{surface_id}.path must be a safe repository-relative path")
            continue

        if kind == "file":
            found = (
                [(root / pattern).relative_to(root).as_posix()]
                if (root / pattern).is_file()
                else []
            )
            minimum = 1
        else:
            try:
                minimum = int(raw_surface.get("min_matches", 1))
            except (TypeError, ValueError):
                errors.append(f"{surface_id}.min_matches must be a positive integer")
                continue
            if minimum < 1:
                errors.append(f"{surface_id}.min_matches must be a positive integer")
                continue
            found = _relative_matches(root, pattern)

        matches[surface_id] = found
        if len(found) < minimum:
            target = (
                required_missing
                if availability == "required"
                else conditional_missing
            )
            target.append(surface_id)

    if errors or required_missing:
        status = "INCOMPATIBLE"
    elif conditional_missing:
        status = "PARTIAL"
    else:
        status = "COMPATIBLE"

    return {
        "schema_version": payload.get("schema_version"),
        "status": status,
        "valid": not errors and not required_missing,
        "errors": errors,
        "required_missing": sorted(required_missing),
        "conditional_missing": sorted(conditional_missing),
        "surface_matches": matches,
    }


def load_and_validate(contract_path: Path, *, root: Path) -> dict[str, Any]:
    try:
        raw = contract_path.read_bytes()
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "schema_version": None,
            "status": "UNKNOWN",
            "valid": False,
            "errors": [str(exc)],
            "required_missing": [],
            "conditional_missing": [],
            "surface_matches": {},
            "contract_sha256": None,
        }
    if not isinstance(payload, Mapping):
        return {
            "schema_version": None,
            "status": "INCOMPATIBLE",
            "valid": False,
            "errors": ["contract root must be an object"],
            "required_missing": [],
            "conditional_missing": [],
            "surface_matches": {},
            "contract_sha256": hashlib.sha256(raw).hexdigest(),
        }
    result = validate_contract(payload, root=root)
    result["contract_sha256"] = hashlib.sha256(raw).hexdigest()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="?", default=DEFAULT_CONTRACT)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    result = load_and_validate(args.path, root=args.root.resolve())
    output = dict(result)
    output["surface_match_counts"] = {
        surface_id: len(paths)
        for surface_id, paths in result.get("surface_matches", {}).items()
    }
    if not args.verbose:
        output.pop("surface_matches", None)
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
