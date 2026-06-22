#!/usr/bin/env python3
"""Read-only package module inventory for active, legacy, and experiment code.

This is a bloat/dead-code planning tool, not a deletion tool. It summarizes
tracked package modules, line counts, public shape, and import reachability so
cleanup can proceed in small, testable batches.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "package_module_inventory.json"
OUTPUT_CSV = REPORT_DIR / "package_module_inventory.csv"
OUTPUT_MD = REPORT_DIR / "package_module_inventory.md"
REVIEW_EXCEPTIONS_JSON = ROOT / "config" / "package_module_review_exceptions.json"

PACKAGE_LAYERS = {
    "core": "active_core",
    "forecast": "active_forecast",
    "market": "active_market",
    "evidence": "active_evidence",
    "gates": "active_gate",
    "trading": "active_trading",
    "legacy": "legacy_implementation",
    "experiments": "experiment_implementation",
}
PACKAGE_IMPORT_HINTS = tuple(
    token
    for package in PACKAGE_LAYERS
    for token in (f"import {package}", f"from {package}", f"{package}.")
)
PACKAGE_ROOTS = tuple(PACKAGE_LAYERS)
LARGE_MODULE_LINES = 800
HUGE_MODULE_LINES = 1500
DOCUMENTED_EXCEPTION_ACTION = "keep_documented_large_module"
PACKAGE_PATH_TOKEN_PATTERN = re.compile(
    r"\b(?:core|forecast|market|evidence|gates|trading|legacy|experiments)/[A-Za-z0-9_./]+\.py\b"
)


@dataclass(frozen=True)
class PackageModuleRow:
    path: str
    package: str
    module: str
    layer: str
    arch_tag: str
    arch_role: str
    loc: int
    code_lines: int
    comment_lines: int
    blank_lines: int
    functions: int
    classes: int
    import_reference_count: int
    direct_importers: str
    path_reference_count: int
    direct_path_referrers: str
    risk_flags: str
    recommended_action: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_git(args: Sequence[str], *, root: Path = ROOT) -> str:
    result = subprocess.run(["git", *args], cwd=root, check=True, text=True, capture_output=True)
    return result.stdout


def git_ls_files(*, root: Path = ROOT) -> list[str]:
    return [line.strip() for line in run_git(["ls-files"], root=root).splitlines() if line.strip()]


def tracked_package_modules(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    tracked = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    modules: list[str] = []
    for path in tracked:
        if not path.endswith(".py"):
            continue
        if "/" not in path:
            continue
        package = path.split("/", 1)[0]
        if package in PACKAGE_ROOTS:
            modules.append(path)
    return sorted(modules)


def module_name_for(path: str) -> str:
    return ".".join(Path(path).with_suffix("").parts)


@lru_cache(maxsize=None)
def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


@lru_cache(maxsize=None)
def _parse_ast(path: Path) -> ast.AST | None:
    text = _read_text(path)
    if text is None:
        return None
    try:
        return ast.parse(text, filename=str(path))
    except SyntaxError:
        return None


def imported_modules_for_file(path: Path) -> set[str]:
    text = _read_text(path)
    if not text:
        return set()
    if not any(token in text for token in PACKAGE_IMPORT_HINTS):
        return set()
    tree = _parse_ast(path)
    if tree is None:
        return set()
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                continue
            module = node.module or ""
            if module:
                imported.add(module)
            for alias in node.names:
                if module:
                    imported.add(f"{module}.{alias.name}")
                else:
                    imported.add(alias.name)
    return imported


def import_reference_map(root: Path, tracked_files: Sequence[str]) -> dict[str, set[str]]:
    python_files = [path for path in tracked_files if path.endswith(".py")]
    references: dict[str, set[str]] = defaultdict(set)
    for importer in python_files:
        imports = imported_modules_for_file(root / importer)
        for imported in imports:
            references[imported].add(importer)
    return references


def path_reference_map(root: Path, tracked_files: Sequence[str], module_paths: Sequence[str]) -> dict[str, set[str]]:
    references: dict[str, set[str]] = defaultdict(set)
    module_path_set = set(module_paths)
    candidates = [path for path in tracked_files if path.endswith((".py", ".sh", ".md", ".toml", ".yaml", ".yml"))]
    for referrer in candidates:
        try:
            text = (root / referrer).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "/" not in text or ".py" not in text:
            continue
        referenced_paths = {match.group(0) for match in PACKAGE_PATH_TOKEN_PATTERN.finditer(text)}
        for module_path in sorted(referenced_paths & module_path_set):
            if referrer != module_path:
                references[module_path].add(referrer)
    return references


def module_stats(path: Path) -> tuple[int, int, int, int, int, int]:
    text = _read_text(path) or ""
    lines = text.splitlines()
    loc = len(lines)
    blank = sum(1 for line in lines if not line.strip())
    comments = sum(1 for line in lines if line.strip().startswith("#"))
    code = loc - blank - comments
    tree = _parse_ast(path)
    if tree is None:
        return loc, code, comments, blank, 0, 0
    functions = 0
    classes = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
        elif isinstance(node, ast.ClassDef):
            classes += 1
    return loc, code, comments, blank, functions, classes


def architecture_metadata(path: Path) -> tuple[str, str]:
    tag = ""
    role = ""
    lines = (_read_text(path) or "").splitlines()[:40]
    for line in lines:
        clean = line.strip().lstrip("#").strip()
        if clean.startswith("ARCH_TAG:"):
            tag = clean.split(":", 1)[1].strip()
        elif clean.startswith("ARCH_ROLE:"):
            role = clean.split(":", 1)[1].strip()
    return tag, role


def load_review_exceptions(root: Path = ROOT) -> dict[str, Mapping[str, object]]:
    path = root / "config" / REVIEW_EXCEPTIONS_JSON.name
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = payload.get("exceptions") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        return {}
    exceptions: dict[str, Mapping[str, object]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        review_state = str(row.get("review_state") or "").strip()
        path_value = str(row.get("path") or "").strip()
        if review_state != "accepted_keep" or not path_value:
            continue
        exceptions[path_value] = row
    return exceptions


def risk_flags_for(
    *,
    path: str,
    layer: str,
    loc: int,
    import_reference_count: int,
    path_reference_count: int = 0,
    arch_tag: str = "",
) -> list[str]:
    flags: list[str] = []
    if loc >= HUGE_MODULE_LINES:
        flags.append("huge_module")
    elif loc >= LARGE_MODULE_LINES:
        flags.append("large_module")
    if arch_tag == "parked":
        flags.append("parked_module")
    if path_reference_count > 0:
        flags.append("path_referenced_entrypoint")
    if import_reference_count == 0 and not path.endswith("/__init__.py"):
        flags.append("no_import_references")
    if (
        layer.startswith("legacy")
        and import_reference_count == 0
        and path_reference_count == 0
        and not path.endswith("/__init__.py")
        and arch_tag != "parked"
    ):
        flags.append("legacy_archive_candidate_review")
    if (
        layer.startswith("experiment")
        and import_reference_count == 0
        and path_reference_count == 0
        and not path.endswith("/__init__.py")
        and arch_tag != "parked"
    ):
        flags.append("experiment_archive_candidate_review")
    return flags


def recommended_action_for(flags: Sequence[str], layer: str) -> str:
    if "huge_module" in flags:
        return "review_for_split_or_catalog_owner"
    if "large_module" in flags:
        return "review_large_module"
    if "legacy_archive_candidate_review" in flags:
        return "review_legacy_archive_or_delete"
    if "experiment_archive_candidate_review" in flags:
        return "review_experiment_archive_or_delete"
    if "parked_module" in flags:
        return "keep_parked_module"
    if "path_referenced_entrypoint" in flags:
        return "keep_path_referenced_entrypoint"
    if "no_import_references" in flags:
        return "verify_entrypoint_or_orphan_status"
    if layer.startswith("active"):
        return "keep_active"
    return "keep_with_wrapper_context"


def apply_review_exception(
    *,
    path: str,
    flags: Sequence[str],
    layer: str,
    recommended_action: str,
    review_exceptions: Mapping[str, Mapping[str, object]],
) -> tuple[list[str], str]:
    exception = review_exceptions.get(path)
    if not exception:
        return list(flags), recommended_action
    if recommended_action not in {"review_for_split_or_catalog_owner", "review_large_module"}:
        return list(flags), recommended_action
    if not layer.startswith("active"):
        return list(flags), recommended_action
    updated_flags = list(flags)
    if "documented_review_exception" not in updated_flags:
        updated_flags.append("documented_review_exception")
    return updated_flags, DOCUMENTED_EXCEPTION_ACTION


def build_inventory(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    module_paths = tracked_package_modules(root, tracked_files=tracked)
    reference_map = import_reference_map(root, tracked)
    path_refs = path_reference_map(root, tracked, module_paths)
    review_exceptions = load_review_exceptions(root)
    rows: list[PackageModuleRow] = []
    for path in module_paths:
        package = path.split("/", 1)[0]
        module = module_name_for(path)
        layer = PACKAGE_LAYERS[package]
        arch_tag, arch_role = architecture_metadata(root / path)
        loc, code, comments, blank, functions, classes = module_stats(root / path)
        direct_importers = sorted(reference_map.get(module, set()))
        direct_path_referrers = sorted(path_refs.get(path, set()))
        flags = risk_flags_for(
            path=path,
            layer=layer,
            loc=loc,
            import_reference_count=len(direct_importers),
            path_reference_count=len(direct_path_referrers),
            arch_tag=arch_tag,
        )
        recommended_action = recommended_action_for(flags, layer)
        flags, recommended_action = apply_review_exception(
            path=path,
            flags=flags,
            layer=layer,
            recommended_action=recommended_action,
            review_exceptions=review_exceptions,
        )
        rows.append(
            PackageModuleRow(
                path=path,
                package=package,
                module=module,
                layer=layer,
                arch_tag=arch_tag,
                arch_role=arch_role,
                loc=loc,
                code_lines=code,
                comment_lines=comments,
                blank_lines=blank,
                functions=functions,
                classes=classes,
                import_reference_count=len(direct_importers),
                direct_importers=", ".join(direct_importers[:20]),
                path_reference_count=len(direct_path_referrers),
                direct_path_referrers=", ".join(direct_path_referrers[:20]),
                risk_flags=", ".join(flags),
                recommended_action=recommended_action,
            )
        )

    by_package = Counter(row.package for row in rows)
    by_layer = Counter(row.layer for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    by_flag = Counter(flag for row in rows for flag in row.risk_flags.split(", ") if flag)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "package_module_inventory",
        "read_only": True,
        "summary": {
            "modules": len(rows),
            "total_loc": sum(row.loc for row in rows),
            "by_package": dict(sorted(by_package.items())),
            "by_layer": dict(sorted(by_layer.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "by_risk_flag": dict(sorted(by_flag.items())),
            "documented_review_exceptions": sorted(review_exceptions),
            "largest_modules": [
                {"path": row.path, "loc": row.loc, "action": row.recommended_action}
                for row in sorted(rows, key=lambda item: item.loc, reverse=True)[:20]
            ],
            "next_action": "review large/no-reference modules in small batches; do not delete from inventory alone",
        },
        "rows": [asdict(row) for row in rows],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "path",
        "package",
        "module",
        "layer",
        "arch_tag",
        "arch_role",
        "loc",
        "code_lines",
        "comment_lines",
        "blank_lines",
        "functions",
        "classes",
        "import_reference_count",
        "direct_importers",
        "path_reference_count",
        "direct_path_referrers",
        "risk_flags",
        "recommended_action",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Package Module Inventory",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Modules: `{summary_map.get('modules')}`",
        f"- Total LOC: `{summary_map.get('total_loc')}`",
        f"- By package: `{summary_map.get('by_package')}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action')}`",
        f"- By risk flag: `{summary_map.get('by_risk_flag')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Largest Modules",
        "",
    ]
    for item in summary_map.get("largest_modules", []) if isinstance(summary_map.get("largest_modules"), list) else []:
        if isinstance(item, Mapping):
            lines.append(f"- `{item.get('path')}` loc={item.get('loc')} action=`{item.get('action')}`")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_inventory()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "package_module_inventory "
        f"modules={summary['modules']} "
        f"total_loc={summary['total_loc']} "
        f"by_recommended_action={summary['by_recommended_action']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
