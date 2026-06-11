#!/usr/bin/env python3
"""Pure scanner and classification helpers for full project audit."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


RUNTIME_DIRS = {
    "data",
    "reports",
    "logs",
    "runtime",
    "monitoring",
    "external",
    "trader",
    "local_artifacts",
}
RUNTIME_NAMES = {
    "day_state.json",
    "forecast_history.json",
    "bot.log",
    "bot_restart.log",
    "night_runner.log",
    "polymeteo.log",
    "backtest_results.json",
}


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    purpose: str
    tracked: bool
    runtime_like: bool


def purpose_for(path: str) -> str:
    if path.startswith("docs/") or path.endswith(".md"):
        return "docs"
    if path.startswith("tests/"):
        return "test"
    if path.startswith("scripts/") or path.endswith(".py"):
        return "code"
    if path.startswith("config/") or path.endswith((".yaml", ".yml", ".json", ".plist")):
        return "config"
    if path.startswith("models/metadata/"):
        return "model_metadata"
    if path.startswith("ops/"):
        return "ops"
    if path.endswith((".csv", ".jsonl")):
        return "data"
    if path.endswith((".sh", ".service", ".timer")):
        return "ops"
    return "other"


def is_runtime_like(path: str) -> bool:
    first = path.split("/", 1)[0]
    return first in RUNTIME_DIRS or Path(path).name in RUNTIME_NAMES


def file_info(root: Path, path: str, tracked: bool = True) -> FileInfo:
    full = root / path
    size = full.stat().st_size if full.exists() and full.is_file() else 0
    return FileInfo(
        path=path,
        size=size,
        purpose=purpose_for(path),
        tracked=tracked,
        runtime_like=is_runtime_like(path),
    )


def rel_files_under(prefix: str, files: list[str]) -> list[str]:
    prefix_clean = prefix.rstrip("/") + "/"
    return [f for f in files if f.startswith(prefix_clean)]


def scan_imports(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".", 1)[0])
    return imports


def scan_env_vars(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return set()
    patterns = [
        r"os\.getenv\(\s*[\"']([A-Z0-9_]+)[\"']",
        r"get_env(?:_bool)?\(\s*[\"']([A-Z0-9_]+)[\"']",
        r"os\.environ(?:\.get)?\(\s*[\"']([A-Z0-9_]+)[\"']",
        r"os\.environ\[\s*[\"']([A-Z0-9_]+)[\"']\s*\]",
    ]
    found = set()
    for pattern in patterns:
        found.update(re.findall(pattern, text))
    return found


def env_example_vars(root: Path) -> set[str]:
    path = root / ".env.example"
    if not path.exists():
        return set()
    vars_: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        vars_.add(line.split("=", 1)[0].strip())
    return vars_


def requirements(root: Path) -> set[str]:
    path = root / "requirements.txt"
    if not path.exists():
        return set()
    deps = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        deps.add(re.split(r"[<>=~! ]", clean, maxsplit=1)[0])
    return deps


def load_monitoring_file(path: Path) -> tuple[str, str]:
    if not path.exists():
        return "missing", "file not found"
    age_seconds = int((datetime.now(timezone.utc).timestamp() - path.stat().st_mtime))
    freshness = "fresh" if age_seconds < 300 else "stale" if age_seconds < 3600 else "old"
    return freshness, f"age={age_seconds}s size={path.stat().st_size}"


def validate_json(path: Path) -> tuple[bool, str]:
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return True, "valid"
    except Exception as exc:
        return False, str(exc)


def validate_yaml(path: Path) -> tuple[bool, str]:
    try:
        import yaml  # type: ignore
    except Exception:
        return False, "PyYAML not installed; YAML syntax not validated by parser"
    try:
        yaml.safe_load(path.read_text(encoding="utf-8"))
        return True, "valid"
    except Exception as exc:
        return False, str(exc)
