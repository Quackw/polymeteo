#!/usr/bin/env python3
"""Read-only inventory for tracked pytest files.

This tool makes test-suite bloat and governance coverage visible without
rewriting, deleting, or relocating tests.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "tests_inventory.json"
OUTPUT_CSV = REPORT_DIR / "tests_inventory.csv"
OUTPUT_MD = REPORT_DIR / "tests_inventory.md"

REQUIRED_GOVERNANCE_TESTS = {
    "tests/test_project_quality_gate.py",
    "tests/test_repo_hygiene_audit.py",
    "tests/test_script_catalog_inventory.py",
    "tests/test_docs_inventory.py",
    "tests/test_reports_analysis_inventory.py",
    "tests/test_reports_analysis_archive_plan.py",
    "tests/test_reports_analysis_consumer_reference_review.py",
    "tests/test_reports_analysis_script_consumer_review.py",
}
LARGE_TEST_LINES = 800
HUGE_TEST_LINES = 1500
REVIEWED_LARGE_TEST_FILES = {
    "tests/test_quality_execution_smoke_boards.py",
    "tests/test_source_runtime_repair_worklist_weather_brain.py",
    "tests/test_source_runtime_tail_drilldown.py",
    "tests/test_vps_health_board.py",
    "tests/test_weather_brain_paper_trade_simulator_runtime_focus_diagnostics.py",
    "tests/test_weather_brain_quality_repair_action_board_source_focus.py",
    "tests/test_weather_brain_soft_support_control_board_upstream_focus.py",
}


@dataclass(frozen=True)
class TestInventoryRow:
    path: str
    category: str
    size_bytes: int
    loc: int
    test_functions: int
    test_classes: int
    recommended_action: str
    note: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def git_ls_files(*, root: Path = ROOT) -> list[str]:
    result = subprocess.run(["git", "ls-files"], cwd=root, check=True, text=True, capture_output=True)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def tracked_test_paths(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    tracked = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    return sorted(
        path
        for path in tracked
        if path.startswith("tests/") and Path(path).name.startswith("test_") and Path(path).suffix == ".py"
    )


def category_for(path: str) -> str:
    name = Path(path).name.lower()
    if path in REQUIRED_GOVERNANCE_TESTS:
        return "governance"
    if "weather_brain" in name:
        return "weather_brain"
    if "thermal_core" in name:
        return "thermal_core"
    if "polymarket" in name or "trading" in name or "trade" in name:
        return "market_trading"
    if "root_module" in name or "package_" in name or "structure" in name:
        return "repo_structure"
    if "inventory" in name or "hygiene" in name or "quality_gate" in name:
        return "hygiene"
    if "source" in name or "truth" in name or "settlement" in name:
        return "source_truth"
    if "city" in name or "station" in name:
        return "city_station"
    return "general"


def parse_test_counts(path: Path) -> tuple[int, int]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return 0, 0
    test_functions = sum(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        for node in ast.walk(tree)
    )
    test_classes = sum(isinstance(node, ast.ClassDef) and node.name.startswith("Test") for node in ast.walk(tree))
    return test_functions, test_classes


def recommended_action_for(*, path: str, category: str, loc: int) -> tuple[str, str]:
    if category == "governance":
        return ("keep_governance_test", "required hygiene/governance test")
    if loc >= LARGE_TEST_LINES and path in REVIEWED_LARGE_TEST_FILES:
        return (
            "keep_reviewed_large_test_file",
            "large test file already reviewed; keep until a dedicated behavior-preserving split",
        )
    if loc >= HUGE_TEST_LINES:
        return ("review_huge_test_file", "huge test file; consider split only after coverage review")
    if loc >= LARGE_TEST_LINES:
        return ("review_large_test_file", "large test file; consider split only after coverage review")
    return ("keep_test", "tracked test coverage")


def iter_tests(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> Iterable[TestInventoryRow]:
    rows: list[TestInventoryRow] = []
    for path in tracked_test_paths(root, tracked_files=tracked_files):
        file_path = root / path
        try:
            stat = file_path.stat()
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        loc = len(text.splitlines())
        test_functions, test_classes = parse_test_counts(file_path)
        category = category_for(path)
        action, note = recommended_action_for(path=path, category=category, loc=loc)
        rows.append(
            TestInventoryRow(
                path=path,
                category=category,
                size_bytes=stat.st_size,
                loc=loc,
                test_functions=test_functions,
                test_classes=test_classes,
                recommended_action=action,
                note=note,
            )
        )
    return rows


def build_inventory(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    rows = list(iter_tests(root, tracked_files=tracked_files))
    present_paths = {row.path for row in rows}
    missing_governance = sorted(REQUIRED_GOVERNANCE_TESTS - present_paths)
    by_category = Counter(row.category for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    largest_tests = sorted(rows, key=lambda row: (row.loc, row.size_bytes, row.path), reverse=True)[:20]
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "tests_inventory",
        "read_only": True,
        "summary": {
            "tests": len(rows),
            "total_test_loc": sum(row.loc for row in rows),
            "total_test_size_bytes": sum(row.size_bytes for row in rows),
            "total_test_functions": sum(row.test_functions for row in rows),
            "total_test_classes": sum(row.test_classes for row in rows),
            "governance_missing": missing_governance,
            "large_test_review_rows": int(by_action.get("review_large_test_file") or 0),
            "huge_test_review_rows": int(by_action.get("review_huge_test_file") or 0),
            "reviewed_large_test_rows": int(by_action.get("keep_reviewed_large_test_file") or 0),
            "by_category": dict(sorted(by_category.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "largest_tests": [
                {
                    "path": row.path,
                    "loc": row.loc,
                    "size_bytes": row.size_bytes,
                    "category": row.category,
                    "recommended_action": row.recommended_action,
                }
                for row in largest_tests
            ],
            "next_action": (
                "restore required governance tests"
                if missing_governance
                else "review large test files in small batches; do not delete from inventory alone"
            ),
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_governance_gap: bool) -> int:
    if not fail_on_governance_gap:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if summary_map.get("governance_missing") else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "path",
        "category",
        "size_bytes",
        "loc",
        "test_functions",
        "test_classes",
        "recommended_action",
        "note",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Tests Inventory",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Tests: `{summary_map.get('tests')}`",
        f"- Total test LOC: `{summary_map.get('total_test_loc')}`",
        f"- Total test functions: `{summary_map.get('total_test_functions')}`",
        f"- Governance missing: `{summary_map.get('governance_missing')}`",
        f"- Large test review rows: `{summary_map.get('large_test_review_rows')}`",
        f"- Huge test review rows: `{summary_map.get('huge_test_review_rows')}`",
        f"- Reviewed large test rows: `{summary_map.get('reviewed_large_test_rows')}`",
        f"- By category: `{summary_map.get('by_category')}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Largest Tests",
        "",
    ]
    largest_tests = [row for row in summary_map.get("largest_tests", []) if isinstance(row, Mapping)]
    if largest_tests:
        for row in largest_tests:
            lines.append(
                f"- `{row.get('path')}` loc={row.get('loc')} size={row.get('size_bytes')} "
                f"category={row.get('category')} action={row.get('recommended_action')}"
            )
    else:
        lines.append("- No tests detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-governance-gap",
        action="store_true",
        help="Return non-zero when required governance tests are missing.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_inventory()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "tests_inventory "
        f"tests={summary['tests']} "
        f"total_test_loc={summary['total_test_loc']} "
        f"total_test_functions={summary['total_test_functions']} "
        f"large_test_review_rows={summary['large_test_review_rows']} "
        f"huge_test_review_rows={summary['huge_test_review_rows']} "
        f"reviewed_large_test_rows={summary['reviewed_large_test_rows']} "
        f"governance_missing={summary['governance_missing']}"
    )
    return exit_code_for(payload, fail_on_governance_gap=args.fail_on_governance_gap)


if __name__ == "__main__":
    raise SystemExit(main())
