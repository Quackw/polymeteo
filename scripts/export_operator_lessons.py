#!/usr/bin/env python3
"""Export the operator lesson casebook into structured JSON.

Shadow-only helper: this does not modify live logic or any trading path.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.operator_lessons_parser import CASEBOOK_DEFAULT_PATH, load_operator_lessons, write_operator_lessons_json
from project_paths import BASE_DIR


def main() -> int:
    parser = argparse.ArgumentParser(description="Export operator lesson casebook into JSON.")
    parser.add_argument("--input", type=str, default=str(CASEBOOK_DEFAULT_PATH), help="Path to casebook markdown.")
    parser.add_argument(
        "--output",
        type=str,
        default=str(BASE_DIR / "reports" / "analysis" / "operator_lesson_casebook.json"),
        help="Path to output JSON.",
    )
    args = parser.parse_args()

    in_path = Path(args.input).expanduser()
    out_path = Path(args.output).expanduser()
    lessons = load_operator_lessons(in_path)
    write_operator_lessons_json(lessons, output_path=out_path)
    print(f"Wrote {len(lessons)} lessons to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
