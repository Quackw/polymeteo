#!/usr/bin/env python3
"""Prove the Python file closure of a release from explicit runtime roots.

The audit never imports or executes project code.  It follows local ``work``
and ``scripts`` imports plus Python file paths embedded in command lists.  A
fallback tree may be supplied to identify code that exists only in a runtime
snapshot and therefore cannot be reproduced by ``git archive``.
"""
from __future__ import annotations

import argparse
import ast
import json
from collections import deque
from pathlib import Path
from typing import Iterable


PROJECT_PREFIX = "/opt/weather-hunt/new-chat/"
CODE_ROOTS = ("work/", "scripts/", "deploy/", "dashboard/", "core/", "forecast/")
LOCAL_PACKAGES = {"work", "scripts", "deploy", "dashboard", "core", "forecast"}


def normalized_path(value: str, *, parent: Path) -> str | None:
    candidate = value.strip()
    if candidate.startswith(PROJECT_PREFIX):
        candidate = candidate[len(PROJECT_PREFIX) :]
    if not candidate.endswith(".py"):
        return None
    if candidate.startswith(CODE_ROOTS):
        return Path(candidate).as_posix()
    return None


def import_paths(tree: ast.AST, *, parent: Path) -> Iterable[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module in LOCAL_PACKAGES:
                for alias in node.names:
                    yield f"{node.module}/{alias.name.replace('.', '/')}.py"
            elif node.module.split(".", 1)[0] in LOCAL_PACKAGES:
                yield node.module.replace(".", "/") + ".py"
            elif "." not in node.module and node.module.startswith("weather_"):
                yield (parent / f"{node.module}.py").as_posix()
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] in LOCAL_PACKAGES:
                    yield alias.name.replace(".", "/") + ".py"


def string_paths(tree: ast.AST, *, parent: Path) -> Iterable[str]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        resolved = normalized_path(node.value, parent=parent)
        if resolved:
            yield resolved

    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
            continue
        parts: list[str] = []

        def collect(value: ast.AST) -> bool:
            if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Div):
                return collect(value.left) and collect(value.right)
            if isinstance(value, ast.Name):
                mapping = {
                    "ROOT": "",
                    "root": "",
                    "WORK": "work",
                    "work": "work",
                    "SCRIPTS": "scripts",
                    "scripts": "scripts",
                }
                if value.id in mapping:
                    parts.append(mapping[value.id])
                    return True
                return False
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
                return True
            return False

        if collect(node):
            joined = "/".join(part.strip("/") for part in parts if part)
            resolved = normalized_path(joined, parent=parent)
            if resolved:
                yield resolved


def resolve(
    path: str,
    project_root: Path,
    fallback_root: Path | None,
    tracked_files: set[str] | None,
) -> tuple[Path | None, str]:
    local = project_root / path
    if local.is_file() and (tracked_files is None or path in tracked_files):
        return local, "versioned_tree"
    if fallback_root is not None:
        fallback = fallback_root / path
        if fallback.is_file():
            return fallback, "fallback_only"
    return None, "missing"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--roots", type=Path, required=True)
    parser.add_argument("--fallback-root", type=Path)
    parser.add_argument(
        "--tracked-files",
        type=Path,
        help="Optional newline-delimited commit tree; untracked files cannot satisfy closure.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    project_root = args.project_root.resolve()
    fallback_root = args.fallback_root.resolve() if args.fallback_root else None
    tracked_files = None
    if args.tracked_files:
        tracked_files = {
            line.strip()
            for line in args.tracked_files.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    roots = {
        line.strip()
        for line in args.roots.read_text(encoding="utf-8").splitlines()
        if line.strip() and line.strip().endswith(".py")
    }
    queue = deque(sorted(roots))
    visited: set[str] = set()
    fallback_only: set[str] = set()
    missing: set[str] = set()
    parse_errors: dict[str, str] = {}
    edges: dict[str, list[str]] = {}

    while queue:
        relative = queue.popleft()
        if relative in visited:
            continue
        visited.add(relative)
        source, source_kind = resolve(relative, project_root, fallback_root, tracked_files)
        if source is None:
            missing.add(relative)
            continue
        if source_kind == "fallback_only":
            fallback_only.add(relative)
        try:
            tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        except (OSError, SyntaxError, UnicodeError) as exc:
            parse_errors[relative] = f"{type(exc).__name__}: {exc}"
            continue
        dependencies = set(import_paths(tree, parent=Path(relative).parent))
        dependencies.update(string_paths(tree, parent=Path(relative).parent))
        dependencies.discard(relative)
        edges[relative] = sorted(dependencies)
        queue.extend(sorted(dependencies - visited))

    payload = {
        "schema_version": 1,
        "status": "PROVEN" if not fallback_only and not missing and not parse_errors else "PARTIAL",
        "project_root": str(project_root),
        "fallback_root": str(fallback_root) if fallback_root else None,
        "root_count": len(roots),
        "closure_count": len(visited),
        "versioned_count": len(visited - fallback_only - missing),
        "fallback_only_count": len(fallback_only),
        "missing_count": len(missing),
        "parse_error_count": len(parse_errors),
        "fallback_only": sorted(fallback_only),
        "missing": sorted(missing),
        "parse_errors": parse_errors,
        "edges": edges,
    }
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if payload["status"] == "PROVEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
