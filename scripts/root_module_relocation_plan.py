#!/usr/bin/env python3
"""Dry-run relocation plan for non-active root project_*.py modules.

This plan is intentionally conservative. It proposes review buckets and wrapper
requirements, but never moves, deletes, or rewrites modules.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import root_module_usage_audit as usage_audit


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "root_module_relocation_plan.json"
OUTPUT_CSV = REPORT_DIR / "root_module_relocation_plan.csv"
OUTPUT_MD = REPORT_DIR / "root_module_relocation_plan.md"

RELOCATION_STATUSES = {"experiment", "legacy_referenced", "legacy_unused"}


@dataclass(frozen=True)
class RelocationPlanRow:
    module_path: str
    module_name: str
    documented_status: str
    proposed_home: str
    recommended_action: str
    wrapper_required: bool
    move_ready: bool
    production_import_count: int
    relocated_internal_import_count: int
    test_import_count: int
    script_import_count: int
    text_reference_count: int
    blockers: str
    wrapper_target: str
    wrapper_target_exists: bool
    import_samples: str
    text_reference_samples: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ref_bucket(relative_path: str) -> str:
    if relative_path.startswith("tests/"):
        return "test"
    if relative_path.startswith("docs/") or relative_path.endswith(".md"):
        return "doc"
    if relative_path.startswith(("legacy/", "experiments/")):
        return "relocated_internal"
    if relative_path.startswith("scripts/"):
        return "script"
    return "production"


def proposed_home(status: str) -> str:
    if status == "experiment":
        return "experiments/"
    if status in {"legacy_referenced", "legacy_unused"}:
        return "legacy/"
    return "root/"


def recommended_action(
    status: str,
    *,
    production_refs: int,
    script_refs: int,
    relocated_internal_refs: int,
    test_refs: int,
) -> tuple[str, bool, str]:
    if status not in RELOCATION_STATUSES:
        return ("keep_root_active_status", False, "active_or_unknown_status")
    if production_refs or script_refs:
        return (
            "defer_dependency_migration_required",
            False,
            "production_or_script_import_refs_present",
        )
    if relocated_internal_refs:
        return (
            "wrapper_candidate_relocated_internal_refs",
            False,
            "relocated_internal_imports_require_wrapper_or_import_migration",
        )
    if test_refs:
        return (
            "wrapper_candidate_test_only_refs",
            False,
            "test_imports_require_wrapper_or_test_migration",
        )
    return (
        "wrapper_candidate_no_import_refs",
        False,
        "manual_review_before_move",
    )


def wrapper_target(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ""
    match = re.search(r"^from\s+((?:experiments|legacy)\.[A-Za-z0-9_\.]+)\s+import\s+", text, re.MULTILINE)
    if match:
        return match.group(1).replace(".", "/") + ".py"
    package_match = re.search(
        r"^from\s+(experiments|legacy)\s+import\s+([A-Za-z0-9_]+)(?:\s+as\s+[A-Za-z0-9_]+)?",
        text,
        re.MULTILINE,
    )
    if package_match:
        return f"{package_match.group(1)}/{package_match.group(2)}.py"
    return ""


def wrapper_target_exists(root: Path, target: str) -> bool:
    if not target:
        return False
    return (root / target).is_file()


def next_action_for_summary(*, test_only: int, relocated_internal_only: int, production_blocked: int) -> str:
    if test_only:
        return "review test-only candidates first; migrate with wrappers and smoke tests only"
    if relocated_internal_only:
        return "migrate relocated-internal import candidates with wrappers before root/script blockers"
    if production_blocked:
        return "use root_module_dependency_migration_plan for remaining root/script blockers"
    return "no root relocation candidates remain"


def build_relocation_plan(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else usage_audit.git_ls_files(root=root)
    module_paths = usage_audit.tracked_root_project_modules(root, tracked_files=tracked)
    module_status = usage_audit.parse_module_status(root / "docs" / "module-status.md")
    module_names = [Path(path).stem for path in module_paths]
    import_refs, text_refs = usage_audit.reference_maps(root, tracked_files=tracked, module_names=module_names)

    rows: list[RelocationPlanRow] = []
    for module_path in module_paths:
        status = module_status.get(module_path, "")
        if status not in RELOCATION_STATUSES:
            continue
        module_name = Path(module_path).stem
        imports = sorted(set(import_refs.get(module_name, [])))
        text_matches = sorted(set(text_refs.get(module_name, [])))
        import_buckets = Counter(ref_bucket(ref) for ref in imports)
        action, move_ready, blockers = recommended_action(
            status,
            production_refs=int(import_buckets.get("production") or 0),
            script_refs=int(import_buckets.get("script") or 0),
            relocated_internal_refs=int(import_buckets.get("relocated_internal") or 0),
            test_refs=int(import_buckets.get("test") or 0),
        )
        target = wrapper_target(root / module_path)
        target_exists = wrapper_target_exists(root, target)
        if target:
            action = "wrapper_in_place_verify_and_keep"
            move_ready = False
            blockers = (
                "implementation_already_relocated_keep_compat_path"
                if target_exists
                else "broken_wrapper_target_missing"
            )
        rows.append(
            RelocationPlanRow(
                module_path=module_path,
                module_name=module_name,
                documented_status=status,
                proposed_home=proposed_home(status),
                recommended_action=action,
                wrapper_required=True,
                move_ready=move_ready,
                production_import_count=int(import_buckets.get("production") or 0),
                relocated_internal_import_count=int(import_buckets.get("relocated_internal") or 0),
                test_import_count=int(import_buckets.get("test") or 0),
                script_import_count=int(import_buckets.get("script") or 0),
                text_reference_count=len(text_matches),
                blockers=blockers,
                wrapper_target=target,
                wrapper_target_exists=target_exists,
                import_samples=", ".join(imports[:8]),
                text_reference_samples=", ".join(text_matches[:8]),
            )
        )

    by_status = Counter(row.documented_status for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    production_blocked_rows = sum(1 for row in rows if row.production_import_count or row.script_import_count)
    relocated_internal_only_rows = sum(
        1
        for row in rows
        if row.relocated_internal_import_count
        and not row.production_import_count
        and not row.script_import_count
        and not row.wrapper_target
    )
    test_only_candidate_rows = sum(
        1
        for row in rows
        if row.recommended_action == "wrapper_candidate_test_only_refs"
    )
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "root_module_relocation_plan",
        "dry_run": True,
        "summary": {
            "planned_modules": len(rows),
            "move_ready_rows": sum(1 for row in rows if row.move_ready),
            "wrapper_required_rows": sum(1 for row in rows if row.wrapper_required),
            "production_blocked_rows": production_blocked_rows,
            "relocated_internal_only_rows": relocated_internal_only_rows,
            "relocated_wrapper_rows": sum(1 for row in rows if row.wrapper_target),
            "broken_wrapper_target_rows": sum(
                1 for row in rows if row.wrapper_target and not row.wrapper_target_exists
            ),
            "test_only_candidate_rows": test_only_candidate_rows,
            "by_documented_status": dict(sorted(by_status.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "next_action": next_action_for_summary(
                test_only=test_only_candidate_rows,
                relocated_internal_only=relocated_internal_only_rows,
                production_blocked=production_blocked_rows,
            ),
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_broken_wrapper_targets: bool) -> int:
    if not fail_on_broken_wrapper_targets:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("broken_wrapper_target_rows") or 0) else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "module_path",
                "module_name",
                "documented_status",
                "proposed_home",
                "recommended_action",
                "wrapper_required",
                "move_ready",
                "production_import_count",
                "relocated_internal_import_count",
                "test_import_count",
                "script_import_count",
                "text_reference_count",
                "blockers",
                "wrapper_target",
                "wrapper_target_exists",
                "import_samples",
                "text_reference_samples",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Root Module Relocation Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Planned modules: `{summary_map.get('planned_modules')}`",
        f"- Move-ready rows: `{summary_map.get('move_ready_rows')}`",
        f"- Wrapper-required rows: `{summary_map.get('wrapper_required_rows')}`",
        f"- Production-blocked rows: `{summary_map.get('production_blocked_rows')}`",
        f"- Relocated-internal-only rows: `{summary_map.get('relocated_internal_only_rows')}`",
        f"- Relocated wrapper rows: `{summary_map.get('relocated_wrapper_rows')}`",
        f"- Broken wrapper target rows: `{summary_map.get('broken_wrapper_target_rows')}`",
        f"- Test-only candidate rows: `{summary_map.get('test_only_candidate_rows')}`",
        f"- By documented status: `{summary_map.get('by_documented_status')}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Candidate Rows",
        "",
    ]
    for row in rows[:200]:
        lines.append(
            f"- `{row.get('module_path')}` -> `{row.get('proposed_home')}` "
            f"action={row.get('recommended_action')} prod={row.get('production_import_count')} "
            f"internal={row.get('relocated_internal_import_count')} "
            f"script={row.get('script_import_count')} test={row.get('test_import_count')} "
            f"wrapper_target={row.get('wrapper_target')} target_exists={row.get('wrapper_target_exists')}"
        )
    if not rows:
        lines.append("- No relocation candidates detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing plan outputs.")
    parser.add_argument(
        "--fail-on-broken-wrapper-targets",
        action="store_true",
        help="Return non-zero when a root compatibility wrapper points at a missing legacy/experiment target.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_relocation_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "root_module_relocation_plan "
        f"planned_modules={summary['planned_modules']} "
        f"production_blocked_rows={summary['production_blocked_rows']} "
        f"broken_wrapper_target_rows={summary['broken_wrapper_target_rows']} "
        f"test_only_candidate_rows={summary['test_only_candidate_rows']}"
    )
    return exit_code_for(payload, fail_on_broken_wrapper_targets=args.fail_on_broken_wrapper_targets)


if __name__ == "__main__":
    raise SystemExit(main())
