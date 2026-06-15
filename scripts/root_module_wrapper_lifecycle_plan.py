#!/usr/bin/env python3
"""Dry-run lifecycle plan for relocated root compatibility wrappers.

The plan is intentionally conservative. It does not delete wrappers; it
classifies whether a wrapper is still blocked by Python imports, guarded as a
compatibility API, or potentially eligible for future retirement.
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

from scripts import root_module_relocation_plan as relocation_plan
from scripts import root_module_usage_audit as usage_audit


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "root_module_wrapper_lifecycle_plan.json"
OUTPUT_CSV = REPORT_DIR / "root_module_wrapper_lifecycle_plan.csv"
OUTPUT_MD = REPORT_DIR / "root_module_wrapper_lifecycle_plan.md"


@dataclass(frozen=True)
class WrapperLifecycleRow:
    module_path: str
    module_name: str
    documented_status: str
    wrapper_target: str
    wrapper_target_exists: bool
    python_import_count: int
    text_reference_count: int
    compatibility_guard_present: bool
    lifecycle_state: str
    recommended_action: str
    import_samples: str
    text_reference_samples: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compatibility_guard_text(root: Path) -> str:
    path = root / "tests" / "test_root_compatibility_wrappers.py"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def guard_covers_module(module_name: str, *, guard_text: str) -> bool:
    text = guard_text
    return bool(text and re.search(rf'["\']{re.escape(module_name)}["\']', text))


def lifecycle_state_for(
    *,
    wrapper_target_exists: bool,
    python_import_count: int,
    text_reference_count: int,
    compatibility_guard_present: bool,
) -> tuple[str, str]:
    if not wrapper_target_exists:
        return ("broken_wrapper_target", "restore target or remove stale wrapper only after review")
    if python_import_count:
        return ("python_import_blocked", "migrate remaining Python importers to canonical target before retirement review")
    if not compatibility_guard_present:
        return ("missing_compatibility_guard", "add wrapper compatibility guard before changing wrapper lifecycle")
    if text_reference_count:
        return ("guarded_docs_only", "keep wrapper as documented compatibility surface; update docs before retirement")
    return ("retirement_candidate", "candidate for future removal after operator approval and final smoke")


def build_wrapper_lifecycle_plan(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else usage_audit.git_ls_files(root=root)
    relocation = relocation_plan.build_relocation_plan(root, tracked_files=tracked)
    relocation_rows = [row for row in relocation.get("rows", []) if isinstance(row, Mapping)]
    wrapper_rows = [row for row in relocation_rows if row.get("wrapper_target")]
    guard_text = compatibility_guard_text(root)

    module_names = [str(row.get("module_name") or "") for row in wrapper_rows]
    import_refs, text_refs = usage_audit.reference_maps(root, tracked_files=tracked, module_names=module_names)
    rows: list[WrapperLifecycleRow] = []
    for row in wrapper_rows:
        module_path = str(row.get("module_path") or "")
        module_name = str(row.get("module_name") or Path(module_path).stem)
        imports = sorted(set(import_refs.get(module_name, [])))
        texts = sorted(set(text_refs.get(module_name, [])))
        target_exists = bool(row.get("wrapper_target_exists"))
        guard_present = guard_covers_module(module_name, guard_text=guard_text)
        state, action = lifecycle_state_for(
            wrapper_target_exists=target_exists,
            python_import_count=len(imports),
            text_reference_count=len(texts),
            compatibility_guard_present=guard_present,
        )
        rows.append(
            WrapperLifecycleRow(
                module_path=module_path,
                module_name=module_name,
                documented_status=str(row.get("documented_status") or ""),
                wrapper_target=str(row.get("wrapper_target") or ""),
                wrapper_target_exists=target_exists,
                python_import_count=len(imports),
                text_reference_count=len(texts),
                compatibility_guard_present=guard_present,
                lifecycle_state=state,
                recommended_action=action,
                import_samples=", ".join(imports[:8]),
                text_reference_samples=", ".join(texts[:8]),
            )
        )

    by_state = Counter(row.lifecycle_state for row in rows)
    by_status = Counter(row.documented_status for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "root_module_wrapper_lifecycle_plan",
        "dry_run": True,
        "summary": {
            "wrapper_rows": len(rows),
            "python_import_blocked_rows": int(by_state.get("python_import_blocked") or 0),
            "guarded_docs_only_rows": int(by_state.get("guarded_docs_only") or 0),
            "retirement_candidate_rows": int(by_state.get("retirement_candidate") or 0),
            "missing_compatibility_guard_rows": int(by_state.get("missing_compatibility_guard") or 0),
            "broken_wrapper_target_rows": int(by_state.get("broken_wrapper_target") or 0),
            "by_lifecycle_state": dict(sorted(by_state.items())),
            "by_documented_status": dict(sorted(by_status.items())),
            "next_action": next_action(by_state),
        },
        "rows": [asdict(row) for row in rows],
    }


def next_action(by_state: Counter[str]) -> str:
    if by_state.get("broken_wrapper_target"):
        return "fix broken wrapper targets before any lifecycle changes"
    if by_state.get("python_import_blocked"):
        return "migrate remaining Python importers to canonical modules"
    if by_state.get("missing_compatibility_guard"):
        return "add compatibility guard coverage for unguarded wrappers"
    if by_state.get("retirement_candidate"):
        return "review retirement candidates manually; do not remove wrappers automatically"
    if by_state.get("guarded_docs_only"):
        return "wrappers are guarded docs-only compatibility surfaces; update docs before any retirement"
    return "no relocated root wrappers detected"


def exit_code_for(payload: Mapping[str, object], *, fail_on_missing_guard: bool) -> int:
    if not fail_on_missing_guard:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("missing_compatibility_guard_rows") or 0) else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "module_path",
        "module_name",
        "documented_status",
        "wrapper_target",
        "wrapper_target_exists",
        "python_import_count",
        "text_reference_count",
        "compatibility_guard_present",
        "lifecycle_state",
        "recommended_action",
        "import_samples",
        "text_reference_samples",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Root Module Wrapper Lifecycle Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Wrapper rows: `{summary_map.get('wrapper_rows')}`",
        f"- Python-import-blocked rows: `{summary_map.get('python_import_blocked_rows')}`",
        f"- Guarded docs-only rows: `{summary_map.get('guarded_docs_only_rows')}`",
        f"- Retirement candidate rows: `{summary_map.get('retirement_candidate_rows')}`",
        f"- Missing guard rows: `{summary_map.get('missing_compatibility_guard_rows')}`",
        f"- Broken target rows: `{summary_map.get('broken_wrapper_target_rows')}`",
        f"- By lifecycle state: `{summary_map.get('by_lifecycle_state')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Wrapper Rows",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- `{row.get('module_path')}` target=`{row.get('wrapper_target')}` "
                f"state={row.get('lifecycle_state')} imports={row.get('python_import_count')} "
                f"text_refs={row.get('text_reference_count')} guard={row.get('compatibility_guard_present')}"
            )
    else:
        lines.append("- No wrapper rows detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing plan outputs.")
    parser.add_argument(
        "--fail-on-missing-guard",
        action="store_true",
        help="Return non-zero when wrapper rows are not covered by compatibility tests.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_wrapper_lifecycle_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "root_module_wrapper_lifecycle_plan "
        f"wrapper_rows={summary['wrapper_rows']} "
        f"python_import_blocked_rows={summary['python_import_blocked_rows']} "
        f"guarded_docs_only_rows={summary['guarded_docs_only_rows']} "
        f"retirement_candidate_rows={summary['retirement_candidate_rows']} "
        f"missing_compatibility_guard_rows={summary['missing_compatibility_guard_rows']} "
        f"broken_wrapper_target_rows={summary['broken_wrapper_target_rows']}"
    )
    return exit_code_for(payload, fail_on_missing_guard=args.fail_on_missing_guard)


if __name__ == "__main__":
    raise SystemExit(main())
