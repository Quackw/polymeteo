#!/usr/bin/env python3
"""Dry-run dependency migration plan for blocked root project_*.py modules.

The plan turns relocation blockers into importer-specific migration work. It is
read-only and never edits imports, moves files, or deletes wrappers.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import root_module_relocation_plan as relocation_plan
from scripts import root_module_usage_audit as usage_audit


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "root_module_dependency_migration_plan.json"
OUTPUT_CSV = REPORT_DIR / "root_module_dependency_migration_plan.csv"
OUTPUT_WORKLIST_CSV = REPORT_DIR / "root_module_dependency_migration_worklist.csv"
OUTPUT_MD = REPORT_DIR / "root_module_dependency_migration_plan.md"


@dataclass(frozen=True)
class DependencyMigrationRow:
    module_path: str
    module_name: str
    documented_status: str
    proposed_home: str
    migration_phase: str
    recommended_action: str
    wrapper_required: bool
    wrapper_target: str
    wrapper_target_exists: bool
    production_importers: str
    script_importers: str
    relocated_internal_importers: str
    test_importers: str
    importer_count: int
    blocking_importer_count: int
    next_safe_step: str


@dataclass(frozen=True)
class DependencyImporterWorkRow:
    module_path: str
    module_name: str
    wrapper_target: str
    migration_phase: str
    importer_path: str
    importer_bucket: str
    recommended_action: str
    safe_test_scope: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def split_importers(importers: Sequence[str]) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {
        "production": [],
        "script": [],
        "relocated_internal": [],
        "test": [],
        "doc": [],
    }
    for importer in sorted(set(importers)):
        bucket = relocation_plan.ref_bucket(importer)
        buckets.setdefault(bucket, []).append(importer)
    return buckets


def migration_phase(*, production: Sequence[str], script: Sequence[str], relocated_internal: Sequence[str]) -> str:
    if production and script:
        return "phase_3_root_and_script_dependency_migration"
    if production:
        return "phase_3_root_dependency_migration"
    if script:
        return "phase_2_script_import_migration"
    if relocated_internal:
        return "phase_2_relocated_internal_import_migration"
    return "phase_2_wrapper_verification"


def next_safe_step_for_phase(phase: str) -> str:
    if phase == "phase_2_relocated_internal_import_migration":
        return "update relocated implementation imports to target legacy/experiments module, keep root wrapper, run focused tests"
    if phase == "phase_2_script_import_migration":
        return "add or update script imports behind wrappers only after script-focused tests identify safe target"
    if phase == "phase_3_root_dependency_migration":
        return "migrate dependent root modules as a graph with wrappers; do not move leaf alone"
    if phase == "phase_3_root_and_script_dependency_migration":
        return "split into graph migration plan: root importers first, script importers last, smokes after each batch"
    return "verify wrapper import compatibility and keep old path"


def safe_test_scope_for_importer(importer_bucket: str, importer_path: str) -> str:
    if importer_bucket == "production":
        return f"focused tests covering {importer_path}; then project_quality_gate quick"
    if importer_bucket == "script":
        return f"script-focused tests for {importer_path}; then runner_safety_smoke if runner/TG-adjacent"
    if importer_bucket == "relocated_internal":
        return f"legacy/experiment import compatibility tests for {importer_path}"
    if importer_bucket == "test":
        return f"update affected test import {importer_path}; run that test file"
    return f"review {importer_path} reference manually before import changes"


def worklist_rows_for_row(row: DependencyMigrationRow) -> list[DependencyImporterWorkRow]:
    importer_groups = {
        "production": [item.strip() for item in row.production_importers.split(",") if item.strip()],
        "script": [item.strip() for item in row.script_importers.split(",") if item.strip()],
        "relocated_internal": [
            item.strip() for item in row.relocated_internal_importers.split(",") if item.strip()
        ],
        "test": [item.strip() for item in row.test_importers.split(",") if item.strip()],
    }
    work_rows: list[DependencyImporterWorkRow] = []
    for bucket, importers in importer_groups.items():
        for importer in importers:
            work_rows.append(
                DependencyImporterWorkRow(
                    module_path=row.module_path,
                    module_name=row.module_name,
                    wrapper_target=row.wrapper_target,
                    migration_phase=row.migration_phase,
                    importer_path=importer,
                    importer_bucket=bucket,
                    recommended_action=row.recommended_action,
                    safe_test_scope=safe_test_scope_for_importer(bucket, importer),
                )
            )
    return work_rows


def next_action_for_phases(by_phase: Counter[str]) -> str:
    if by_phase.get("phase_2_relocated_internal_import_migration"):
        return "start with phase_2_relocated_internal_import_migration before root/script graph moves"
    if by_phase.get("phase_2_script_import_migration"):
        return "review script-only import migrations next; keep wrappers and run script-focused tests"
    if by_phase.get("phase_3_root_dependency_migration") or by_phase.get("phase_3_root_and_script_dependency_migration"):
        return "prepare root dependency graph migration plan before moving additional root modules"
    return "no dependency migration rows remain"


def build_dependency_migration_plan(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else usage_audit.git_ls_files(root=root)
    module_paths = usage_audit.tracked_root_project_modules(root, tracked_files=tracked)
    module_status = usage_audit.parse_module_status(root / "docs" / "module-status.md")
    module_names = [Path(path).stem for path in module_paths]
    import_refs, _text_refs = usage_audit.reference_maps(root, tracked_files=tracked, module_names=module_names)

    rows: list[DependencyMigrationRow] = []
    for module_path in module_paths:
        status = module_status.get(module_path, "")
        if status not in relocation_plan.RELOCATION_STATUSES:
            continue
        module_name = Path(module_path).stem
        target = relocation_plan.wrapper_target(root / module_path)
        target_exists = relocation_plan.wrapper_target_exists(root, target)
        buckets = split_importers(import_refs.get(module_name, []))
        production = buckets.get("production", [])
        script = buckets.get("script", [])
        relocated_internal = buckets.get("relocated_internal", [])
        tests = buckets.get("test", [])
        if not (production or script or relocated_internal):
            continue
        phase = migration_phase(
            production=production,
            script=script,
            relocated_internal=relocated_internal,
        )
        rows.append(
            DependencyMigrationRow(
                module_path=module_path,
                module_name=module_name,
                documented_status=status,
                proposed_home=relocation_plan.proposed_home(status),
                migration_phase=phase,
                recommended_action=(
                    "wrapper_import_migration_required" if target else "dependency_migration_required"
                ),
                wrapper_required=True,
                wrapper_target=target,
                wrapper_target_exists=target_exists,
                production_importers=", ".join(production),
                script_importers=", ".join(script),
                relocated_internal_importers=", ".join(relocated_internal),
                test_importers=", ".join(tests),
                importer_count=sum(len(items) for items in buckets.values()),
                blocking_importer_count=len(production) + len(script) + len(relocated_internal),
                next_safe_step=next_safe_step_for_phase(phase),
            )
        )

    by_phase = Counter(row.migration_phase for row in rows)
    by_status = Counter(row.documented_status for row in rows)
    importer_work_rows = [work_row for row in rows for work_row in worklist_rows_for_row(row)]
    blocking_work_rows = [
        row for row in importer_work_rows if row.importer_bucket in {"production", "script", "relocated_internal"}
    ]
    by_importer_bucket = Counter(row.importer_bucket for row in importer_work_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "root_module_dependency_migration_plan",
        "dry_run": True,
        "summary": {
            "planned_modules": len(rows),
            "wrapper_required_rows": sum(1 for row in rows if row.wrapper_required),
            "wrapper_in_place_rows": sum(1 for row in rows if row.wrapper_target),
            "broken_wrapper_target_rows": sum(
                1 for row in rows if row.wrapper_target and not row.wrapper_target_exists
            ),
            "blocking_importer_count": sum(row.blocking_importer_count for row in rows),
            "worklist_rows": len(importer_work_rows),
            "blocking_worklist_rows": len(blocking_work_rows),
            "by_importer_bucket": dict(sorted(by_importer_bucket.items())),
            "by_migration_phase": dict(sorted(by_phase.items())),
            "by_documented_status": dict(sorted(by_status.items())),
            "next_action": next_action_for_phases(by_phase),
        },
        "rows": [asdict(row) for row in rows],
        "worklist_rows": [asdict(row) for row in importer_work_rows],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    worklist_csv_path = output_dir / OUTPUT_WORKLIST_CSV.name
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
                "migration_phase",
                "recommended_action",
                "wrapper_required",
                "wrapper_target",
                "wrapper_target_exists",
                "production_importers",
                "script_importers",
                "relocated_internal_importers",
                "test_importers",
                "importer_count",
                "blocking_importer_count",
                "next_safe_step",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    worklist_rows = [row for row in payload.get("worklist_rows", []) if isinstance(row, Mapping)]
    with worklist_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "module_path",
                "module_name",
                "wrapper_target",
                "migration_phase",
                "importer_path",
                "importer_bucket",
                "recommended_action",
                "safe_test_scope",
            ],
        )
        writer.writeheader()
        for row in worklist_rows:
            writer.writerow(dict(row))

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Root Module Dependency Migration Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Planned modules: `{summary_map.get('planned_modules')}`",
        f"- Wrapper-required rows: `{summary_map.get('wrapper_required_rows')}`",
        f"- Wrapper-in-place rows: `{summary_map.get('wrapper_in_place_rows')}`",
        f"- Broken wrapper target rows: `{summary_map.get('broken_wrapper_target_rows')}`",
        f"- Blocking importer count: `{summary_map.get('blocking_importer_count')}`",
        f"- Worklist rows: `{summary_map.get('worklist_rows')}`",
        f"- Blocking worklist rows: `{summary_map.get('blocking_worklist_rows')}`",
        f"- By importer bucket: `{summary_map.get('by_importer_bucket')}`",
        f"- By migration phase: `{summary_map.get('by_migration_phase')}`",
        f"- By documented status: `{summary_map.get('by_documented_status')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Migration Rows",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- `{row.get('module_path')}` phase={row.get('migration_phase')} "
                f"target={row.get('wrapper_target')} "
                f"prod=[{row.get('production_importers')}] script=[{row.get('script_importers')}] "
                f"internal=[{row.get('relocated_internal_importers')}]"
            )
    else:
        lines.append("- No dependency migration rows detected.")
    lines.extend(["", "## Importer Worklist", ""])
    if worklist_rows:
        for row in worklist_rows[:200]:
            lines.append(
                f"- `{row.get('importer_path')}` bucket={row.get('importer_bucket')} "
                f"module=`{row.get('module_path')}` target=`{row.get('wrapper_target')}` "
                f"test={row.get('safe_test_scope')}"
            )
    else:
        lines.append("- No importer worklist rows detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing plan outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_dependency_migration_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "root_module_dependency_migration_plan "
        f"planned_modules={summary['planned_modules']} "
        f"blocking_importer_count={summary['blocking_importer_count']} "
        f"blocking_worklist_rows={summary['blocking_worklist_rows']} "
        f"worklist_rows={summary['worklist_rows']} "
        f"by_migration_phase={summary['by_migration_phase']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
