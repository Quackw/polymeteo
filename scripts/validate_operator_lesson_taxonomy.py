#!/usr/bin/env python3
"""Validate Operator Lesson taxonomy coverage against the casebook export."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASEBOOK_JSON = ROOT / "reports" / "analysis" / "operator_lesson_casebook.json"
TAXONOMY_JSON = ROOT / "reports" / "analysis" / "operator_lesson_taxonomy.json"

REQUIRED_FIELDS = {"lesson_id", "primary_class", "segment", "automation_status"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(casebook_path: Path = CASEBOOK_JSON, taxonomy_path: Path = TAXONOMY_JSON) -> list[str]:
    lessons = load_json(casebook_path)
    taxonomy = load_json(taxonomy_path)
    errors: list[str] = []

    lesson_ids = [str(row.get("lesson_id") or "") for row in lessons]
    taxonomy_ids = [str(row.get("lesson_id") or "") for row in taxonomy]

    missing = sorted(set(lesson_ids) - set(taxonomy_ids))
    extra = sorted(set(taxonomy_ids) - set(lesson_ids))
    duplicates = sorted({lesson_id for lesson_id in taxonomy_ids if taxonomy_ids.count(lesson_id) > 1})

    if missing:
        errors.append(f"missing taxonomy rows: {', '.join(missing)}")
    if extra:
        errors.append(f"taxonomy rows without casebook lesson: {', '.join(extra)}")
    if duplicates:
        errors.append(f"duplicate taxonomy lesson_id rows: {', '.join(duplicates)}")

    for idx, row in enumerate(taxonomy, start=1):
        absent = sorted(REQUIRED_FIELDS - set(row))
        if absent:
            errors.append(f"taxonomy row {idx} missing fields: {', '.join(absent)}")
        for field in REQUIRED_FIELDS:
            if not str(row.get(field) or "").strip():
                errors.append(f"taxonomy row {idx} has empty {field}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--casebook-json", type=Path, default=CASEBOOK_JSON)
    parser.add_argument("--taxonomy-json", type=Path, default=TAXONOMY_JSON)
    args = parser.parse_args()

    errors = validate(args.casebook_json, args.taxonomy_json)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    taxonomy = load_json(args.taxonomy_json)
    print(f"OK: {len(taxonomy)} operator lessons have taxonomy coverage")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
