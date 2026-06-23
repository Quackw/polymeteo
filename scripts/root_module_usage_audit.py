#!/usr/bin/env python3
"""Read-only usage audit for root project_*.py modules.

The audit maps documented module status to observed import/text references. It
does not move, delete, rewrite, or reclassify modules automatically.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "root_module_usage_audit.json"
OUTPUT_CSV = REPORT_DIR / "root_module_usage_audit.csv"
OUTPUT_MD = REPORT_DIR / "root_module_usage_audit.md"
MODULE_STATUS = ROOT / "docs" / "module-status.md"

TEXT_EXTENSIONS = {
    ".cfg",
    ".ini",
    ".json",
    ".md",
    ".py",
    ".sh",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}

PROJECT_TOKEN_PATTERN = re.compile(r"\b(project_[A-Za-z0-9_]+)(?:\.py)?\b")
PROJECT_IMPORT_HINTS = ("import project_", "from project_")


@dataclass(frozen=True)
class RootModuleUsageRow:
    module_path: str
    module_name: str
    documented_status: str
    has_module_status: bool
    python_import_count: int
    text_reference_count: int
    has_main_guard: bool
    classification_signal: str
    import_samples: str
    text_reference_samples: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_git(args: Sequence[str], *, root: Path = ROOT) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        text=True,
        capture_output=True,
    )
    return result.stdout


def git_ls_files(*, root: Path = ROOT) -> list[str]:
    return [line.strip() for line in run_git(["ls-files"], root=root).splitlines() if line.strip()]


def parse_module_status(path: Path = MODULE_STATUS) -> dict[str, str]:
    if not path.exists():
        return {}
    statuses: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\|\s*`(?P<module>project_[^`]+\.py)`\s*\|\s*(?P<status>[^|]+?)\s*\|", line)
        if match:
            statuses[match.group("module")] = match.group("status").strip()
    return statuses


def tracked_root_project_modules(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    files = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    return sorted(path for path in files if re.match(r"^project_[^/]+\.py$", path))


@lru_cache(maxsize=None)
def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


@lru_cache(maxsize=None)
def imported_modules_from_python(path: Path) -> set[str]:
    text = _read_text(path)
    if not text or not any(token in text for token in PROJECT_IMPORT_HINTS):
        return set()
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return set()
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    return imported


def has_main_guard(path: Path) -> bool:
    text = _read_text(path)
    if text is None:
        return False
    return 'if __name__ == "__main__"' in text or "if __name__ == '__main__'" in text


def is_text_scannable(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS


def reference_maps(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
    module_names: Sequence[str],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    files = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    import_refs: dict[str, list[str]] = {name: [] for name in module_names}
    text_refs: dict[str, list[str]] = {name: [] for name in module_names}
    module_name_set = set(module_names)

    for relative_path in files:
        path = root / relative_path
        if not path.is_file():
            continue
        if path.suffix == ".py":
            for imported in imported_modules_from_python(path):
                if imported in module_name_set and relative_path != f"{imported}.py":
                    import_refs[imported].append(relative_path)
        if not is_text_scannable(path):
            continue
        if path.suffix == ".py" or relative_path == "docs/module-status.md":
            continue
        text = _read_text(path)
        if text is None:
            continue
        if "project_" not in text:
            continue
        text_names = {match.group(1) for match in PROJECT_TOKEN_PATTERN.finditer(text)}
        for name in sorted(text_names & module_name_set):
            if relative_path != f"{name}.py":
                text_refs[name].append(relative_path)
    return import_refs, text_refs


def classification_signal(status: str, *, import_count: int, text_count: int, has_status: bool) -> str:
    if not has_status:
        return "missing_module_status"
    has_refs = import_count > 0 or text_count > 0
    if status in {"active_entrypoint", "active_helper"}:
        return "active_documented_with_refs" if has_refs else "active_documented_no_observed_refs"
    if status == "legacy_referenced":
        return "legacy_referenced_with_refs" if has_refs else "legacy_referenced_no_observed_refs"
    if status == "legacy_unused":
        return "legacy_unused_has_refs" if has_refs else "legacy_unused_candidate"
    if status == "experiment":
        return "experiment_with_refs" if has_refs else "experiment_no_observed_refs"
    return "unknown_documented_status"


def build_usage_audit(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    module_paths = tracked_root_project_modules(root, tracked_files=tracked)
    module_status = parse_module_status(root / "docs" / "module-status.md")
    module_names = [Path(path).stem for path in module_paths]
    import_refs, text_refs = reference_maps(root, tracked_files=tracked, module_names=module_names)

    rows: list[RootModuleUsageRow] = []
    for module_path in module_paths:
        module_name = Path(module_path).stem
        status = module_status.get(module_path, "")
        imports = sorted(set(import_refs.get(module_name, [])))
        text_matches = sorted(set(text_refs.get(module_name, [])))
        signal = classification_signal(
            status,
            import_count=len(imports),
            text_count=len(text_matches),
            has_status=bool(status),
        )
        rows.append(
            RootModuleUsageRow(
                module_path=module_path,
                module_name=module_name,
                documented_status=status or "<missing>",
                has_module_status=bool(status),
                python_import_count=len(imports),
                text_reference_count=len(text_matches),
                has_main_guard=has_main_guard(root / module_path),
                classification_signal=signal,
                import_samples=", ".join(imports[:8]),
                text_reference_samples=", ".join(text_matches[:8]),
            )
        )

    by_status = Counter(row.documented_status for row in rows)
    by_signal = Counter(row.classification_signal for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "root_module_usage_audit",
        "read_only": True,
        "summary": {
            "root_project_modules": len(rows),
            "module_status_entries": len(module_status),
            "missing_module_status_rows": int(by_signal.get("missing_module_status") or 0),
            "modules_with_python_import_refs": sum(1 for row in rows if row.python_import_count > 0),
            "modules_with_text_refs": sum(1 for row in rows if row.text_reference_count > 0),
            "by_documented_status": dict(sorted(by_status.items())),
            "by_classification_signal": dict(sorted(by_signal.items())),
            "next_action": "review no-observed-ref and experiment rows before any relocation; keep wrappers for moved modules",
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_missing_status: bool) -> int:
    if not fail_on_missing_status:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("missing_module_status_rows") or 0) else 0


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
                "has_module_status",
                "python_import_count",
                "text_reference_count",
                "has_main_guard",
                "classification_signal",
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
        "# Root Module Usage Audit",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Root project modules: `{summary_map.get('root_project_modules')}`",
        f"- Missing module status rows: `{summary_map.get('missing_module_status_rows')}`",
        f"- Modules with Python import refs: `{summary_map.get('modules_with_python_import_refs')}`",
        f"- Modules with text refs: `{summary_map.get('modules_with_text_refs')}`",
        f"- By documented status: `{summary_map.get('by_documented_status')}`",
        f"- By classification signal: `{summary_map.get('by_classification_signal')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Review First",
        "",
    ]
    review_rows = [
        row
        for row in rows
        if row.get("classification_signal")
        in {
            "active_documented_no_observed_refs",
            "experiment_with_refs",
            "legacy_referenced_no_observed_refs",
            "legacy_unused_has_refs",
            "legacy_unused_candidate",
            "missing_module_status",
        }
    ]
    if review_rows:
        for row in review_rows[:200]:
            lines.append(
                f"- `{row.get('module_path')}` signal={row.get('classification_signal')} "
                f"imports={row.get('python_import_count')} text_refs={row.get('text_reference_count')}"
            )
    else:
        lines.append("- No first-pass review rows detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing report outputs.")
    parser.add_argument(
        "--fail-on-missing-status",
        action="store_true",
        help="Return non-zero when a tracked root project_*.py module lacks docs/module-status.md status.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_usage_audit()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "root_module_usage_audit "
        f"root_project_modules={summary['root_project_modules']} "
        f"missing_module_status_rows={summary['missing_module_status_rows']} "
        f"modules_with_python_import_refs={summary['modules_with_python_import_refs']}"
    )
    return exit_code_for(payload, fail_on_missing_status=args.fail_on_missing_status)


if __name__ == "__main__":
    raise SystemExit(main())
