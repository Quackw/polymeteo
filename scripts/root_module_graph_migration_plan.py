#!/usr/bin/env python3
"""Dry-run graph migration plan for remaining root project_*.py blockers.

This planner is the Phase 3 gate: it groups root/script blockers by dependency
graph and blast radius before any additional module moves are attempted.
It never edits imports, moves files, or deletes wrappers.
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

from scripts import root_module_dependency_migration_plan as dependency_plan
from scripts import root_module_usage_audit as usage_audit


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "root_module_graph_migration_plan.json"
OUTPUT_CSV = REPORT_DIR / "root_module_graph_migration_plan.csv"
OUTPUT_MD = REPORT_DIR / "root_module_graph_migration_plan.md"


@dataclass(frozen=True)
class GraphMigrationRow:
    group_id: str
    module_path: str
    module_name: str
    proposed_home: str
    graph_role: str
    blast_radius: str
    production_importers: str
    script_importers: str
    relocated_internal_importers: str
    direct_dependent_modules: str
    migration_order: int
    required_tests: str
    next_safe_step: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def group_id_for(module_path: str, production_importers: Sequence[str], script_importers: Sequence[str]) -> str:
    refs = set(production_importers) | set(script_importers) | {module_path}
    if any("paris_tmin" in ref for ref in refs):
        return "paris_tmin_chain"
    if module_path == "project_moscow_live_archive.py" or "polymeteo_unified.py" in refs:
        return "unified_runtime_chain"
    if module_path == "project_fix_next_cities.py" or "project_trade_feed.py" in refs:
        return "trade_feed_repair_chain"
    return Path(module_path).stem.replace("project_", "")


def blast_radius_for(production_importers: Sequence[str], script_importers: Sequence[str]) -> str:
    if "polymeteo_unified.py" in production_importers:
        return "high_unified_runtime_import"
    if production_importers and script_importers:
        return "medium_root_and_script_imports"
    if production_importers:
        return "medium_root_imports"
    if script_importers:
        return "low_script_only"
    return "low_internal"


def graph_role(module_path: str, importer_modules: Sequence[str], dependent_modules: Sequence[str]) -> str:
    if dependent_modules and importer_modules:
        return "middle_node"
    if dependent_modules:
        return "dependency_root"
    if importer_modules:
        return "leaf_imported_by_root"
    return "isolated"


def required_tests_for(module_path: str, production_importers: Sequence[str], script_importers: Sequence[str]) -> str:
    tests = [f"tests/test_{Path(module_path).stem.removeprefix('project_')}.py"]
    if "polymeteo_unified.py" in production_importers:
        tests.append("tests/test_unified_root_import_compatibility.py")
    if "project_trade_feed.py" in production_importers:
        tests.append("trade feed focused tests")
    if script_importers:
        tests.append("script py_compile and source package focused checks")
    tests.append("money_weather_brain_smoke.sh")
    tests.append("runner_safety_smoke.sh")
    return "; ".join(dict.fromkeys(tests))


def next_safe_step(row: Mapping[str, object], *, group_size: int, unified_guard_present: bool = False) -> str:
    production = str(row.get("production_importers") or "")
    script = str(row.get("script_importers") or "")
    module_path = str(row.get("module_path") or "")
    if "polymeteo_unified.py" in production:
        if unified_guard_present:
            return "compatibility guard present; move implementation behind a root wrapper only with unified import tests and smokes"
        return "do not move yet; first add focused compatibility tests around unified importer and wrapper behavior"
    if group_size > 1 and "paris_tmin" in module_path:
        return "migrate Paris chain as an ordered graph: market helper before telegram wrapper, then script imports"
    if production and script:
        return "split batch: update root importer compatibility first, script importer second, smokes after each"
    if production:
        return "prepare root importer test before moving implementation behind wrapper"
    if script:
        return "prepare script-focused import migration with py_compile and smoke"
    return "verify wrapper compatibility"


def build_graph_migration_plan(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    payload = dependency_plan.build_dependency_migration_plan(root, tracked_files=tracked_files)
    dep_rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    module_paths = [str(row.get("module_path") or "") for row in dep_rows]
    tracked = list(tracked_files) if tracked_files is not None else usage_audit.git_ls_files(root=root)
    all_root_module_paths = usage_audit.tracked_root_project_modules(root, tracked_files=tracked)
    all_root_module_names = [Path(path).stem for path in all_root_module_paths]
    module_names = [Path(path).stem for path in module_paths if path]
    import_refs, _text_refs = usage_audit.reference_maps(root, tracked_files=tracked, module_names=module_names)
    unified_guard_present = (root / "tests" / "test_unified_root_import_compatibility.py").exists()

    grouped: dict[str, list[Mapping[str, object]]] = {}
    for row in dep_rows:
        production = [item.strip() for item in str(row.get("production_importers") or "").split(",") if item.strip()]
        script = [item.strip() for item in str(row.get("script_importers") or "").split(",") if item.strip()]
        group_id = group_id_for(str(row.get("module_path") or ""), production, script)
        grouped.setdefault(group_id, []).append(row)

    output_rows: list[GraphMigrationRow] = []
    for group_id, rows in sorted(grouped.items()):
        ordered_rows = sorted(rows, key=lambda row: str(row.get("module_path") or ""))
        for index, row in enumerate(ordered_rows, start=1):
            module_path = str(row.get("module_path") or "")
            module_name = Path(module_path).stem
            production = [item.strip() for item in str(row.get("production_importers") or "").split(",") if item.strip()]
            script = [item.strip() for item in str(row.get("script_importers") or "").split(",") if item.strip()]
            internal = [
                item.strip()
                for item in str(row.get("relocated_internal_importers") or "").split(",")
                if item.strip()
            ]
            importers = sorted(set(import_refs.get(module_name, [])))
            importer_modules = [Path(path).stem for path in importers if Path(path).stem in all_root_module_names]
            dependent_modules = [
                other
                for other in sorted(all_root_module_names)
                if other != module_name and f"from {module_name} import" in (root / f"{other}.py").read_text(encoding="utf-8", errors="ignore")
            ]
            output_rows.append(
                GraphMigrationRow(
                    group_id=group_id,
                    module_path=module_path,
                    module_name=module_name,
                    proposed_home=str(row.get("proposed_home") or ""),
                    graph_role=graph_role(module_path, importer_modules, dependent_modules),
                    blast_radius=blast_radius_for(production, script),
                    production_importers=", ".join(production),
                    script_importers=", ".join(script),
                    relocated_internal_importers=", ".join(internal),
                    direct_dependent_modules=", ".join(dependent_modules),
                    migration_order=index,
                    required_tests=required_tests_for(module_path, production, script),
                    next_safe_step=next_safe_step(
                        row,
                        group_size=len(rows),
                        unified_guard_present=unified_guard_present,
                    ),
                )
            )

    by_group = Counter(row.group_id for row in output_rows)
    by_blast = Counter(row.blast_radius for row in output_rows)
    has_lower_blast_row = any(row.blast_radius != "high_unified_runtime_import" for row in output_rows)
    if unified_guard_present and has_lower_blast_row and by_group.get("paris_tmin_chain"):
        next_action = "migrate Paris Tmin market helper behind a root wrapper before high-blast unified modules"
    elif unified_guard_present and output_rows:
        next_action = "only high-blast unified import wrappers remain; migrate one implementation behind a stable root wrapper with focused smokes"
    elif unified_guard_present:
        next_action = "compatibility guard present; no graph migration rows remain"
    else:
        next_action = "add focused compatibility tests for the highest-blast group before moving Phase 3 modules"
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "root_module_graph_migration_plan",
        "dry_run": True,
        "summary": {
            "planned_modules": len(output_rows),
            "groups": len(by_group),
            "by_group": dict(sorted(by_group.items())),
            "by_blast_radius": dict(sorted(by_blast.items())),
            "next_action": next_action,
        },
        "rows": [asdict(row) for row in output_rows],
    }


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
                "group_id",
                "module_path",
                "module_name",
                "proposed_home",
                "graph_role",
                "blast_radius",
                "production_importers",
                "script_importers",
                "relocated_internal_importers",
                "direct_dependent_modules",
                "migration_order",
                "required_tests",
                "next_safe_step",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Root Module Graph Migration Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Planned modules: `{summary_map.get('planned_modules')}`",
        f"- Groups: `{summary_map.get('groups')}`",
        f"- By group: `{summary_map.get('by_group')}`",
        f"- By blast radius: `{summary_map.get('by_blast_radius')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Graph Rows",
        "",
    ]
    for row in rows[:200]:
        lines.append(
            f"- `{row.get('group_id')}` `{row.get('module_path')}` "
            f"role={row.get('graph_role')} blast={row.get('blast_radius')} "
            f"next={row.get('next_safe_step')}"
        )
    if not rows:
        lines.append("- No graph migration rows detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing plan outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_graph_migration_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "root_module_graph_migration_plan "
        f"planned_modules={summary['planned_modules']} "
        f"groups={summary['groups']} "
        f"by_blast_radius={summary['by_blast_radius']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
