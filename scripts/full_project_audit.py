#!/usr/bin/env python3
"""Full read-only project audit for Wearher / Polymeteo.

The script creates reports under reports/audit/. It intentionally does not
modify runtime truth, alerts, thresholds, trading logic, or secrets.
"""

from __future__ import annotations

import ast
import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = ROOT / "reports/audit"
NOW = datetime.now(timezone.utc)

CRITICAL_FILES = [
    "polymeteo_unified.py",
    "project_config.py",
    "project_paths.py",
    "project_runtime.py",
    "night_runner.py",
]
ROOT_DIRS = [
    "analysis",
    "config",
    "docs",
    "models/metadata",
    "monitoring",
    "ops",
    "scripts",
    "tests",
]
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
DEPENDENCY_IMPORT_MAP = {
    "requests": "requests",
    "pytz": "pytz",
    "pandas": "pandas",
    "numpy": "numpy",
    "sklearn": "scikit-learn",
    "astral": "astral",
    "yaml": "PyYAML",
    "xarray": "xarray",
    "cfgrib": "cfgrib",
    "aiohttp": "aiohttp",
}


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    purpose: str
    tracked: bool
    runtime_like: bool


def run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=timeout,
    )


def git_ls_files() -> list[str]:
    result = run(["git", "ls-files"])
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def git_ignored_entries() -> list[str]:
    result = run(["git", "status", "--ignored", "--short"])
    entries = []
    for line in result.stdout.splitlines():
        if line.startswith("!! "):
            entries.append(line[3:].rstrip("/"))
    return entries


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


def file_info(path: str, tracked: bool = True) -> FileInfo:
    full = ROOT / path
    size = full.stat().st_size if full.exists() and full.is_file() else 0
    return FileInfo(
        path=path,
        size=size,
        purpose=purpose_for(path),
        tracked=tracked,
        runtime_like=is_runtime_like(path),
    )


def write(path: str, text: str) -> None:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    (AUDIT_DIR / path).write_text(text, encoding="utf-8")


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


def env_example_vars() -> set[str]:
    path = ROOT / ".env.example"
    if not path.exists():
        return set()
    vars_: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        vars_.add(line.split("=", 1)[0].strip())
    return vars_


def requirements() -> set[str]:
    path = ROOT / "requirements.txt"
    if not path.exists():
        return set()
    deps = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        deps.add(re.split(r"[<>=~! ]", clean, 1)[0])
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


def build_file_inventory(files: list[str], ignored: list[str]) -> None:
    rows = [file_info(f, True) for f in files]
    ignored_rows = [file_info(f, False) for f in ignored]
    by_dir: dict[str, list[FileInfo]] = defaultdict(list)
    for row in rows:
        top = row.path.split("/", 1)[0] if "/" in row.path else "root"
        by_dir[top].append(row)

    lines = [
        "# 01 File Inventory",
        "",
        f"- Generated UTC: `{NOW.isoformat()}`",
        f"- Tracked files: `{len(rows)}`",
        f"- Ignored local/runtime entries visible: `{len(ignored_rows)}`",
        "",
        "## Directory Map",
        "",
    ]
    for directory in sorted(by_dir):
        total_size = sum(item.size for item in by_dir[directory])
        purposes = Counter(item.purpose for item in by_dir[directory])
        runtime_count = sum(1 for item in by_dir[directory] if item.runtime_like)
        lines.append(
            f"- `{directory}/`: `{len(by_dir[directory])}` tracked files, `{total_size}` bytes, "
            f"purposes={dict(purposes)}, runtime_like={runtime_count}"
        )

    for directory in ROOT_DIRS:
        subset = rel_files_under(directory, files)
        lines.extend(["", f"## `{directory}/`", ""])
        if not subset:
            lines.append("- No tracked files.")
            continue
        for f in subset:
            info = file_info(f, True)
            runtime_note = " runtime-like" if info.runtime_like else ""
            lines.append(f"- `{f}` — {info.size} bytes — {info.purpose}{runtime_note}")

    root_files = [f for f in files if "/" not in f]
    lines.extend(["", "## Root Files", ""])
    for f in root_files:
        info = file_info(f, True)
        runtime_note = " runtime-like" if info.runtime_like else ""
        lines.append(f"- `{f}` — {info.size} bytes — {info.purpose}{runtime_note}")

    lines.extend(["", "## Ignored Runtime / Local Entries", ""])
    for f in ignored:
        info = file_info(f, False)
        lines.append(f"- `{f}` — {info.purpose}")

    runtime_tracked = [item for item in rows if item.runtime_like]
    lines.extend(["", "## Runtime Data In Tracked Code", ""])
    if runtime_tracked:
        lines.append("- WATCH: tracked files that look runtime-like:")
        for item in runtime_tracked:
            lines.append(f"- `{item.path}` — {item.purpose}")
    else:
        lines.append("- PASS: no tracked runtime/data/log directories are committed.")
    write("01_file_inventory.md", "\n".join(lines) + "\n")


def build_code_health(files: list[str]) -> dict[str, Any]:
    py_files = [f for f in files if f.endswith(".py")]
    local_modules = {Path(f).stem for f in py_files}
    todo_hits: list[tuple[str, int, str]] = []
    missing_local_imports: list[tuple[str, str]] = []
    env_used: set[str] = set()
    import_counter: Counter[str] = Counter()

    for f in py_files:
        path = ROOT / f
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if re.search(r"\b(TODO|FIXME|HACK|XXX)\b", line, flags=re.IGNORECASE):
                todo_hits.append((f, lineno, line.strip()))
        imports = scan_imports(path)
        for imp in imports:
            import_counter[imp] += 1
            if imp.startswith("project_") or imp in local_modules:
                if imp not in local_modules and not (ROOT / f"{imp}.py").exists():
                    missing_local_imports.append((f, imp))
        env_used.update(scan_env_vars(path))

    env_docs = env_example_vars()
    env_missing = sorted(env_used - env_docs)
    env_extra = sorted(env_docs - env_used)

    config_results: list[tuple[str, str, str]] = []
    for f in ["config/ltac_dns_resolver.json", "config/ltac_dns_resolver_test_unreachable.json"]:
        ok, msg = validate_json(ROOT / f)
        config_results.append((f, "PASS" if ok else "FAIL", msg))
    for f in ROOT.glob("models/metadata/*.json"):
        ok, msg = validate_json(f)
        config_results.append((f.relative_to(ROOT).as_posix(), "PASS" if ok else "FAIL", msg))
    yaml_path = ROOT / "config/ltac_data_contracts.yaml"
    ok, msg = validate_yaml(yaml_path)
    config_results.append(("config/ltac_data_contracts.yaml", "PASS" if ok else "WATCH", msg))

    monitoring_rows = []
    for f in [
        "monitoring/summary.md",
        "monitoring/live_status.csv",
        "monitoring/live_status.json",
        "monitoring/nightly_status.csv",
        "monitoring/nightly_status.json",
    ]:
        freshness, detail = load_monitoring_file(ROOT / f)
        monitoring_rows.append((f, freshness, detail))

    summary_text = ""
    summary_path = ROOT / "monitoring/summary.md"
    if summary_path.exists():
        summary_text = summary_path.read_text(encoding="utf-8", errors="replace")[:3000]

    lines = [
        "# 02 Code Health",
        "",
        f"- Python files tracked: `{len(py_files)}`",
        f"- Critical files checked: `{', '.join(CRITICAL_FILES)}`",
        f"- TODO/FIXME/HACK/XXX hits: `{len(todo_hits)}`",
        f"- Missing local import candidates: `{len(missing_local_imports)}`",
        f"- Environment variables used in code: `{len(env_used)}`",
        f"- Environment variables missing from `.env.example`: `{len(env_missing)}`",
        "",
        "## Critical File Importability",
        "",
    ]
    for f in CRITICAL_FILES:
        result = run([sys.executable, "-m", "py_compile", f])
        status = "PASS" if result.returncode == 0 else "FAIL"
        detail = (result.stderr or result.stdout).strip()
        lines.append(f"- `{f}`: {status}{' — ' + detail if detail else ''}")

    lines.extend(["", "## TODO / FIXME / HACK / XXX", ""])
    if todo_hits:
        for f, lineno, line in todo_hits[:80]:
            lines.append(f"- `{f}:{lineno}` — `{line}`")
    else:
        lines.append("- PASS: no markers found.")

    lines.extend(["", "## Missing Local Imports", ""])
    if missing_local_imports:
        for f, imp in sorted(set(missing_local_imports))[:80]:
            lines.append(f"- `{f}` imports `{imp}` but no tracked local module was found.")
    else:
        lines.append("- PASS: no obvious missing local imports.")

    lines.extend(["", "## `.env.example` Coverage", ""])
    if env_missing:
        lines.append("Missing from `.env.example`:")
        for key in env_missing:
            lines.append(f"- `{key}`")
    else:
        lines.append("- PASS: all statically detected env vars are documented.")
    if env_extra:
        lines.append("")
        lines.append("Documented but not statically detected in code:")
        for key in env_extra:
            lines.append(f"- `{key}`")

    lines.extend(["", "## Config / Metadata Validation", ""])
    for f, status, detail in config_results:
        lines.append(f"- `{f}`: {status} — {detail}")

    lines.extend(["", "## Monitoring Freshness", ""])
    for f, freshness, detail in monitoring_rows:
        lines.append(f"- `{f}`: `{freshness}` — {detail}")
    if summary_text:
        lines.extend(["", "### monitoring/summary.md excerpt", "", "```text", summary_text, "```"])

    lines.extend(["", "## Import Hotspots", ""])
    for module, count in import_counter.most_common(30):
        lines.append(f"- `{module}` imported in `{count}` files")

    write("02_code_health.md", "\n".join(lines) + "\n")
    return {
        "todo_hits": len(todo_hits),
        "missing_local_imports": len(missing_local_imports),
        "env_missing": env_missing,
        "config_results": config_results,
        "monitoring_rows": monitoring_rows,
    }


def run_tests(files: list[str], *, mode: str = "operator") -> dict[str, Any]:
    test_files = [f for f in files if f.startswith("tests/test_") and f.endswith(".py")]
    operator_targets = [
        "tests/test_no_candidate_feed_watchdog.py",
        "tests/test_micro_live_closeout_resolver.py",
        "tests/test_source_thermal_movement_audit.py",
        "tests/test_thermal_core_candidate_generator.py",
        "tests/test_thermal_core_closeout_monitor.py",
        "tests/test_thermal_core_paper_order_simulator.py",
        "tests/test_thermal_core_feed_freshness_watchdog.py",
        "tests/test_thermal_core_post_peak_upper_no_live_readiness_audit.py",
    ]
    existing_operator_targets = [f for f in operator_targets if (ROOT / f).exists()]
    output = ""
    ran = None
    if mode == "full":
        result = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"], timeout=180)
        output = (result.stdout or "") + (result.stderr or "")
        match = re.search(r"Ran (\d+) tests? in ([0-9.]+)s", output)
        ran = int(match.group(1)) if match else None
        status = "PASS" if result.returncode == 0 else "FAIL"
        command_text = "python3 -m unittest discover -s tests -p 'test_*.py'"
    elif mode == "skip":
        status = "SKIPPED"
        command_text = "not run (--test-mode skip)"
        output = "Full test execution skipped by audit operator profile."
    else:
        status = "PROFILED"
        command_text = "operator profile only; run targeted pytest separately"
        output = (
            "Operator audit profile does not run the full test world. "
            "Use targeted pytest for listed thermal-core/feed/closeout tests, "
            "and --test-mode full only when the machine is intentionally reserved for it."
        )
    critical_keywords = {
        "ank": [f for f in test_files if "ankara" in f.lower() or "ltac" in f.lower() or "ank" in f.lower()],
        "tomorrow": [f for f in test_files if "tomorrow" in f.lower()],
        "pm": [f for f in test_files if "polymarket" in f.lower() or "market" in f.lower() or "pm" in f.lower()],
        "status": [f for f in test_files if "status" in f.lower() or "health" in f.lower() or "monitoring" in f.lower()],
        "ltac_contract": [f for f in test_files if "ltac" in f.lower() or "contract" in f.lower()],
        "ensemble": [f for f in test_files if "ensemble" in f.lower() or "ecmwf" in f.lower() or "gefs" in f.lower()],
    }
    api_test_hits = []
    for f in test_files:
        text = (ROOT / f).read_text(encoding="utf-8", errors="replace")
        if re.search(r"requests\.|http://|https://|urlopen|Client\(", text):
            api_test_hits.append(f)

    init_exists = (ROOT / "tests/__init__.py").exists()
    lines = [
        "# 03 Test Coverage",
        "",
        f"- Test files: `{len(test_files)}`",
        f"- `tests/__init__.py`: `{'present' if init_exists else 'missing'}`",
        f"- Test mode: `{mode}`",
        f"- Test execution status: `{status}`",
        f"- Tests run: `{ran if ran is not None else 'unknown'}`",
        "",
        "## Full Test Command",
        "",
        f"`{command_text}`",
        "",
        "```text",
        output[-12000:] if output else "(no output)",
        "```",
        "",
        "## Critical Path Coverage",
        "",
    ]
    for key, matches in critical_keywords.items():
        lines.append(f"- `{key}`: `{len(matches)}` matching test files")
        for f in matches[:20]:
            lines.append(f"  - `{f}`")

    lines.extend(["", "## Operator Profile Targets", ""])
    for f in existing_operator_targets:
        lines.append(f"- `{f}`")

    lines.extend(["", "## Test Isolation Risk", ""])
    if api_test_hits:
        lines.append("- WATCH: tests containing network/client patterns; verify they mock calls:")
        for f in api_test_hits[:80]:
            lines.append(f"- `{f}`")
    else:
        lines.append("- PASS: no obvious real API call patterns found in tests.")

    write("03_test_coverage.md", "\n".join(lines) + "\n")
    return {
        "status": status,
        "mode": mode,
        "ran": ran,
        "test_files": len(test_files),
        "api_test_hits": api_test_hits,
        "operator_targets": existing_operator_targets,
    }


def dependency_audit(files: list[str]) -> dict[str, Any]:
    py_files = [f for f in files if f.endswith(".py")]
    imports: Counter[str] = Counter()
    for f in py_files:
        for imp in scan_imports(ROOT / f):
            imports[imp] += 1
    req = requirements()
    ltac_req_path = ROOT / "analysis/requirements-ltac.txt"
    ltac_req = set()
    if ltac_req_path.exists():
        for line in ltac_req_path.read_text(encoding="utf-8").splitlines():
            clean = line.strip()
            if clean and not clean.startswith("#"):
                ltac_req.add(re.split(r"[<>=~! ]", clean, 1)[0])
    external_needed = {
        DEPENDENCY_IMPORT_MAP[k]
        for k in imports
        if k in DEPENDENCY_IMPORT_MAP
    }
    missing_from_req = sorted(external_needed - req)
    ltac_missing_from_main = sorted(ltac_req - req)
    lines = [
        "# 04 Dependencies",
        "",
        f"- `requirements.txt` exists: `{(ROOT / 'requirements.txt').exists()}`",
        f"- Main requirements: `{sorted(req)}`",
        f"- `analysis/requirements-ltac.txt` exists: `{ltac_req_path.exists()}`",
        f"- LTAC requirements: `{sorted(ltac_req)}`",
        f"- Detected external dependencies: `{sorted(external_needed)}`",
        "",
        "## Findings",
        "",
    ]
    if missing_from_req:
        lines.append("- WATCH: detected imports missing from main `requirements.txt`:")
        for dep in missing_from_req:
            lines.append(f"- `{dep}`")
    else:
        lines.append("- PASS: detected imports are covered by main requirements.")
    if ltac_missing_from_main:
        lines.append("")
        lines.append("- WATCH: dependencies in `analysis/requirements-ltac.txt` not present in main requirements:")
        for dep in ltac_missing_from_main:
            lines.append(f"- `{dep}`")
    else:
        lines.append("")
        lines.append("- PASS: LTAC requirements are included in main requirements.")

    lines.extend(["", "## Top Imports", ""])
    for module, count in imports.most_common(60):
        lines.append(f"- `{module}`: `{count}`")

    write("04_dependencies.md", "\n".join(lines) + "\n")
    return {"missing_from_req": missing_from_req, "ltac_missing_from_main": ltac_missing_from_main}


def documentation_audit(files: list[str]) -> dict[str, Any]:
    docs = [f for f in files if f.startswith("docs/") or ("/" not in f and f.endswith(".md"))]
    missing_refs = []
    for f in docs:
        text = (ROOT / f).read_text(encoding="utf-8", errors="replace")
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            clean = target.split("#", 1)[0].strip("<>")
            if not clean:
                continue
            path = Path(clean)
            if path.is_absolute():
                exists = path.exists()
            else:
                exists = (ROOT / path).exists() or (ROOT / Path(f).parent / path).exists()
            if not exists:
                missing_refs.append((f, target))
    lines = [
        "# 05 Documentation",
        "",
        f"- Documentation files found: `{len(docs)}`",
        f"- Missing local markdown/file references: `{len(missing_refs)}`",
        "",
        "## Docs Inventory",
        "",
    ]
    for f in sorted(docs):
        size = (ROOT / f).stat().st_size
        title = ""
        for line in (ROOT / f).read_text(encoding="utf-8", errors="replace").splitlines()[:10]:
            if line.startswith("#"):
                title = line.strip("# ").strip()
                break
        lines.append(f"- `{f}` — {size} bytes — {title or 'no H1 in first 10 lines'}")

    lines.extend(["", "## Missing References", ""])
    if missing_refs:
        for f, target in missing_refs[:100]:
            lines.append(f"- `{f}` links `{target}` but target was not found locally.")
    else:
        lines.append("- PASS: no missing local references detected.")

    readme = ROOT / "README.md"
    lines.extend(["", "## README Verdict", ""])
    if readme.exists():
        text = readme.read_text(encoding="utf-8", errors="replace")
        checks = {
            "has install command": "pip install -r requirements.txt" in text,
            "has bot launch": "polymeteo_unified.py" in text,
            "has tests": "unittest" in text,
            "has structure guard": "project_structure_guard.py" in text,
        }
        for label, ok in checks.items():
            lines.append(f"- `{label}`: `{'PASS' if ok else 'WATCH'}`")
    else:
        lines.append("- FAIL: README.md missing.")

    write("05_documentation.md", "\n".join(lines) + "\n")
    return {"docs": len(docs), "missing_refs": missing_refs}


def production_readiness(files: list[str]) -> dict[str, Any]:
    ops_files = [f for f in files if f.startswith("ops/")]
    systemd_files = [f for f in ops_files if f.endswith((".service", ".timer"))]
    systemd_results = []
    for f in systemd_files:
        text = (ROOT / f).read_text(encoding="utf-8", errors="replace")
        if f.endswith(".service"):
            ok = "[Unit]" in text and "[Service]" in text
        else:
            ok = "[Unit]" in text and "[Timer]" in text
        systemd_results.append((f, ok))

    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8", errors="replace")
    ignore_checks = {
        ".env excluded": ".env" in gitignore,
        "__pycache__ excluded": "__pycache__/" in gitignore,
        "*.pyc excluded": "*.pyc" in gitignore,
        "logs excluded": "logs/" in gitignore,
        "runtime excluded": "runtime/" in gitignore,
        "reports excluded": "reports/" in gitignore,
        "data excluded": "data/" in gitignore,
        "monitoring runtime excluded": "monitoring/*.json" in gitignore and "monitoring/*.csv" in gitignore,
        "backtest_results excluded": "backtest_results.json" in gitignore,
    }

    env_docs = env_example_vars()
    lines = [
        "# 06 Production Readiness",
        "",
        f"- Ops files: `{len(ops_files)}`",
        f"- systemd files: `{len(systemd_files)}`",
        f"- `.env.example` variables: `{len(env_docs)}`",
        "",
        "## systemd Validation",
        "",
    ]
    for f, ok in systemd_results:
        lines.append(f"- `{f}`: `{'PASS' if ok else 'FAIL'}`")

    lines.extend(["", "## .gitignore Checks", ""])
    for label, ok in ignore_checks.items():
        lines.append(f"- `{label}`: `{'PASS' if ok else 'WATCH'}`")

    lines.extend(["", "## .env.example Variables", ""])
    for key in sorted(env_docs):
        lines.append(f"- `{key}`")

    if "TELEGRAM_BOT_TOKEN=your-telegram-bot-token" in (ROOT / ".env.example").read_text(encoding="utf-8", errors="replace"):
        lines.append("")
        lines.append("- PASS: `.env.example` contains placeholder values, not real secrets.")

    write("06_production_readiness.md", "\n".join(lines) + "\n")
    return {"systemd_results": systemd_results, "ignore_checks": ignore_checks}


def cleanup_plan(files: list[str], ignored: list[str]) -> dict[str, Any]:
    tracked_junk = [
        f for f in files
        if Path(f).name in {".DS_Store", "day_state.json", "bot.log", "bot_restart.log"}
        or Path(f).suffix.lower() in {".pyc", ".pyo", ".rtf", ".jpg", ".jpeg", ".png"}
    ]
    duplicates = []
    pairs = [
        ("config/ltac_data_contracts.yaml", "models/metadata/ltac_data_contracts.json"),
        ("models/metadata/ltac_canonical_input_map.csv", "models/metadata/ltac_canonical_input_map.json"),
    ]
    for a, b in pairs:
        duplicates.append((a, b, (ROOT / a).exists(), (ROOT / b).exists()))

    truncated = [f for f in files if "unreachab" in f or "..." in f or "tmp_" in f]
    lines = [
        "# 07 Cleanup Plan",
        "",
        f"- Tracked junk candidates: `{len(tracked_junk)}`",
        f"- Ignored local/runtime entries: `{len(ignored)}`",
        f"- Duplicate/parallel format pairs checked: `{len(duplicates)}`",
        "",
        "## Tracked Junk",
        "",
    ]
    if tracked_junk:
        for f in tracked_junk:
            lines.append(f"- `{f}`")
    else:
        lines.append("- PASS: no tracked junk candidates found.")

    lines.extend(["", "## Ignored Local / Runtime Entries To Keep Out Of Git", ""])
    for f in ignored:
        lines.append(f"- `{f}`")

    lines.extend(["", "## Duplicate / Parallel Formats", ""])
    for a, b, a_exists, b_exists in duplicates:
        lines.append(f"- `{a}` exists={a_exists}; `{b}` exists={b_exists}")
        lines.append("  - Action: keep both only if one is source contract and one is generated/materialized metadata; document owner.")

    lines.extend(["", "## Ambiguous / Truncated Names", ""])
    if truncated:
        for f in truncated:
            lines.append(f"- `{f}`")
    else:
        lines.append("- PASS: no obvious tracked truncated/temp names.")

    lines.extend(["", "## Recommendations", ""])
    lines.append("- Keep `reports/`, `data/`, `logs/`, `runtime/`, `monitoring/*.json/csv`, and `local_artifacts/` ignored.")
    lines.append("- Do not delete legacy shadow content; review `project_runtime_vs_preview_diff.py` separately if needed.")
    lines.append("- Do not mass-move root Python modules; follow `docs/ROOT_MODULE_MIGRATION_PLAN.md`.")

    write("07_cleanup_plan.md", "\n".join(lines) + "\n")
    return {"tracked_junk": tracked_junk, "duplicates": duplicates}


def gap_analysis(files: list[str]) -> dict[str, Any]:
    checks = {
        "Ensemble sources": ["analysis/project_istanbul_free_ensemble_sources.py", "analysis/project_london_dual_temperature_ensemble.py", "project_ecmwf_ai_benchmark.py"],
        "GribStream integration": ["analysis/project_istanbul_free_ensemble_sources.py"],
        "London EGLC readiness": ["analysis/project_london_eglc_readiness_blueprint.py", "analysis/project_london_settlement_evidence_factory.py"],
        "Paris Tmin settlement": ["project_paris_tmin_settlement_verification.py", "project_paris_tmin_evidence_refresh.py"],
        "Trading gate logic": ["runtime_preview_gate.py", "project_product_control_layer.py", "analysis/project_network_readiness_repair_v3.py"],
        "Morning Brief v2": ["project_weather_scene_narrative.py", "project_scene_markers.py", "project_atmosphere_emoji.py"],
        "System Source Reliability Hardening": ["project_system_source_reliability_hardening.py"],
        "Paris Tmin CLOB Backfill": ["project_paris_tmin_market_intelligence.py", "project_paris_tmin_evidence_refresh.py"],
    }
    lines = [
        "# 08 Gap Analysis",
        "",
        "## Implemented / Present Signals",
        "",
    ]
    present = {}
    for label, candidates in checks.items():
        found = [f for f in candidates if f in files]
        present[label] = found
        lines.append(f"- `{label}`: `{'PRESENT' if found else 'MISSING'}`")
        for f in found:
            lines.append(f"  - `{f}`")

    lines.extend(["", "## Gaps / Uncertainties", ""])
    lines.append("- Ensemble exploration code exists, but production integration status must be verified through runtime cards and reliability reports.")
    lines.append("- GribStream token/source may be configured locally, but `.env` is intentionally not audited for secret values.")
    lines.append("- London readiness and settlement evidence factories exist, but London remains gated until WU/EGLC mismatch evidence is sufficient.")
    lines.append("- Paris Tmin has settlement/CLOB evidence code, but readiness still depends on verified sample gates.")
    lines.append("- Morning Brief/card narrative components exist, but final Telegram UX must be checked from bot output, not only code presence.")

    lines.extend(["", "## Developed But Needs Evidence Confirmation", ""])
    lines.append("- Free Ensemble Exploration Pack: code present; verify latest generated `reports/ensemble/` artifacts locally.")
    lines.append("- Source Reliability Hardening Pack: code present; verify latest `reports/analysis/reliability_gate_*` outputs.")
    lines.append("- London EGLC Blueprint: code present; verify settlement sample count and mismatch root cause report.")
    lines.append("- Paris Tmin CLOB Backfill: code present; verify CLOB unique market snapshots, not bucket rows.")

    write("08_gap_analysis.md", "\n".join(lines) + "\n")
    return {"present": present}


def final_summary(
    code: dict[str, Any],
    tests: dict[str, Any],
    deps: dict[str, Any],
    docs: dict[str, Any],
    prod: dict[str, Any],
    cleanup: dict[str, Any],
    gaps: dict[str, Any],
) -> None:
    test_status = tests["status"]
    test_mode = tests.get("mode", "operator")
    full_tests_passed = test_mode == "full" and test_status == "PASS"
    dep_risk = bool(deps["missing_from_req"] or deps["ltac_missing_from_main"])
    env_risk = bool(code["env_missing"])
    monitoring_degraded = any(row[1] in {"stale", "old", "missing"} for row in code["monitoring_rows"])
    systemd_fail = any(not ok for _, ok in prod["systemd_results"])

    components = [
        ("Главный бот", "WORKING" if full_tests_passed else "WATCH", "Монолит; health отдельно OK если check_health PASS", "P1"),
        ("LTAC контракт", "PRESENT", "Есть отдельные contracts/config/model metadata; LTAC forecast stale warnings возможны runtime-level", "P1"),
        ("Тесты", test_status, f"Mode {test_mode}; ran {tests.get('ran')}", "P0" if test_mode == "full" and test_status != "PASS" else "P1"),
        ("Зависимости", "WATCH" if dep_risk else "OK", "main requirements минимальны; LTAC deps частично отдельные", "P1"),
        ("Документация", "WATCH" if docs["missing_refs"] else "OK", f"Docs={docs['docs']}", "P2"),
        ("Мониторинг", "WATCH" if monitoring_degraded else "OK", "Проверить summary/live/nightly freshness", "P1"),
        ("Деплой", "WATCH" if systemd_fail else "OK", "systemd templates present; path relies on symlink", "P2"),
        ("Ensemble integration", "PARTIAL", "Code present; production edge gate requires generated evidence", "P1"),
    ]

    lines = [
        "# 09 Final Summary",
        "",
        "## Component Table",
        "",
        "| Компонент | Статус | Риски | Приоритет |",
        "|-----------|--------|-------|-----------|",
    ]
    for row in components:
        lines.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} |")

    p0 = []
    p1 = []
    p2 = []
    p3 = []
    if test_mode == "full" and test_status != "PASS":
        p0.append("Разобрать failing unittest и не деплоить до зелёного full test run.")
    elif test_mode != "full":
        p1.append("Перед production/live rollout прогнать targeted pytest и отдельный full test run в зарезервированном окне.")
    if code["missing_local_imports"]:
        p0.append("Починить missing local imports before deployment.")
    if env_risk:
        p1.append("Документировать недостающие env vars в `.env.example`.")
    if dep_risk:
        p1.append("Свести `requirements.txt` и `analysis/requirements-ltac.txt`; добавить недостающие runtime/model deps.")
    p1.append("Закрыть London WU/EGLC settlement mismatch before any real London trading.")
    p1.append("Paris Tmin не повышать до trading-ready без settlement ≥7/10 и CLOB ≥10 unique snapshots.")
    if monitoring_degraded:
        p1.append("Разобрать monitoring freshness/degraded status and preview gate blocks.")
    p2.append("Продолжить root-module migration only by low-risk domain batches.")
    p2.append("Обновить docs/backtest reports after fresh evidence runs.")
    p3.append("Документировать duplicate metadata formats and owner/source of truth.")
    p3.append("Review legacy shadow-only files before deleting or ignoring forever.")

    def section(title: str, items: list[str]) -> None:
        lines.extend(["", title, ""])
        if items:
            for idx, item in enumerate(items, start=1):
                lines.append(f"{idx}. {item}")
        else:
            lines.append("- None.")

    section("## P0 (критично, сломает прод)", p0)
    section("## P1 (высокий риск)", p1)
    section("## P2 (улучшения)", p2)
    section("## P3 (технический долг)", p3)

    can_deploy = not p0
    lines.extend(["", "## Verdict", ""])
    if can_deploy:
        lines.append(
            "Можно деплоить как runtime/monitoring версию при условии: не включать auto-trading и не повышать gated города без evidence gates."
        )
    else:
        lines.append(
            "Нельзя деплоить как production trading версию до закрытия P0; минимально нужно сделать full test green и убрать import/runtime blockers."
        )

    lines.extend(["", "## Evidence Links", ""])
    for idx in range(1, 9):
        lines.append(f"- `reports/audit/{idx:02d}_{['file_inventory','code_health','test_coverage','dependencies','documentation','production_readiness','cleanup_plan','gap_analysis'][idx-1]}.md`")

    write("09_final_summary.md", "\n".join(lines) + "\n")


def update_audit_readme() -> None:
    lines = [
        "# Wearher / Polymeteo Full Audit",
        "",
        f"Generated UTC: `{NOW.isoformat()}`",
        "",
        "Artifacts:",
        "",
        "- `01_file_inventory.md` — full tracked inventory and ignored runtime/local entries.",
        "- `02_code_health.md` — code, config, monitoring and env health.",
        "- `03_test_coverage.md` — unittest run and critical coverage scan.",
        "- `04_dependencies.md` — requirements and import dependency audit.",
        "- `05_documentation.md` — docs inventory and README checks.",
        "- `06_production_readiness.md` — ops, `.gitignore`, `.env.example` readiness.",
        "- `07_cleanup_plan.md` — cleanup and duplicate-format plan.",
        "- `08_gap_analysis.md` — implementation vs planned-system gaps.",
        "- `09_final_summary.md` — status table, P0-P3, deploy verdict.",
        "",
        "Guardrail: this audit is report-level only and does not modify live truth, alerts, thresholds, settlement truth, or trading logic.",
    ]
    write("README.md", "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build read-only Polymeteo project audit reports.")
    parser.add_argument(
        "--test-mode",
        choices=("operator", "full", "skip"),
        default="operator",
        help="operator is safe/default and does not run the full test universe; full preserves old behavior.",
    )
    args = parser.parse_args(argv)
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    files = git_ls_files()
    ignored = git_ignored_entries()
    build_file_inventory(files, ignored)
    code = build_code_health(files)
    tests = run_tests(files, mode=args.test_mode)
    deps = dependency_audit(files)
    docs = documentation_audit(files)
    prod = production_readiness(files)
    cleanup = cleanup_plan(files, ignored)
    gaps = gap_analysis(files)
    final_summary(code, tests, deps, docs, prod, cleanup, gaps)
    update_audit_readme()
    print(f"audit_dir={AUDIT_DIR}")
    print("created=10")
    print(f"test_mode={args.test_mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
