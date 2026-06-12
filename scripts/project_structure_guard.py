#!/usr/bin/env python3
"""Generate a safe project-structure guard report.

The guard does not move files or change runtime state. It classifies tracked
source files, ignored runtime/local artifacts, and root-level clutter so we can
keep the repo organized without breaking imports in the live bot.
"""

from __future__ import annotations

import csv
import json
import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports/analysis"
REPORT_MD = REPORT_DIR / "project_structure_guard.md"
REPORT_CSV = REPORT_DIR / "project_structure_guard.csv"
REPORT_JSON = REPORT_DIR / "project_structure_guard.json"
ROOT_PY_RUNTIME_CONTRACTS = ROOT / "config/root_python_runtime_contracts.txt"
ROOT_PY_COMPATIBILITY_WRAPPERS = ROOT / "config/root_python_compatibility_wrappers.txt"

# Refactoring of the root directory is frozen around two explicit root Python
# classes:
# - runtime contracts that still genuinely live at root
# - compatibility wrappers whose canonical implementation moved elsewhere
# New root Python files must be explicitly reviewed into one of those manifests,
# or moved into a domain package.

TRACKED_JUNK_SUFFIXES = {".pyc", ".pyo", ".rtf", ".jpg", ".jpeg", ".png"}
TRACKED_JUNK_NAMES = {
    ".DS_Store",
    "bot.log",
    "bot_restart.log",
    "night_runner.log",
    "polymeteo.log",
    "day_state.json",
    "forecast_history.json",
}
GENERATED_DIRS = {
    "data",
    "reports",
    "logs",
    "runtime",
    "monitoring",
    "external",
    "trader",
    "models/checkpoints",
    "local_artifacts",
}
ROOT_IGNORED_RUNTIME_STATE = {
    "day_state.json",
    "day_state_floor.json",
    "forecast_history.json",
    "nearby_stations_result.json",
}
ROOT_IGNORED_OPERATOR_LOG_PREFIXES = (
    "screenlog.",
)
ROOT_IGNORED_OPERATOR_LOG_NAMES = {
    "bot_restart.log",
}
ROOT_IGNORED_SCRATCH_NAMES = {
    "20",
}


@dataclass(frozen=True)
class FileRow:
    path: str
    layer: str
    tracked: bool
    root_level: bool
    size: int
    note: str


def _run(args: list[str]) -> str:
    result = subprocess.run(args, cwd=ROOT, check=True, text=True, capture_output=True)
    return result.stdout


def _git_ls_files() -> list[str]:
    return [line.strip() for line in _run(["git", "ls-files"]).splitlines() if line.strip()]


def _git_ignored() -> list[str]:
    lines = _run(["git", "status", "--ignored", "--short"]).splitlines()
    ignored: list[str] = []
    for line in lines:
        if line.startswith("!! "):
            ignored.append(line[3:])
    return ignored


def _root_python_manifest(path: Path) -> set[str]:
    if not path.exists():
        return set()
    entries: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        entries.add(line)
    return entries


def _root_python_runtime_contracts() -> set[str]:
    return _root_python_manifest(ROOT_PY_RUNTIME_CONTRACTS)


def _root_python_compatibility_wrappers() -> set[str]:
    return _root_python_manifest(ROOT_PY_COMPATIBILITY_WRAPPERS)


def _root_python_allowlist() -> set[str]:
    return _root_python_runtime_contracts() | _root_python_compatibility_wrappers()


def _top_dir(path: str) -> str:
    parts = path.split("/")
    return parts[0] if parts else path


def classify_tracked(path: str) -> tuple[str, str]:
    if path.startswith("docs/"):
        return "docs", "durable documentation"
    if path.startswith("scripts/"):
        return "scripts", "operator/build/audit script"
    if path.startswith("tests/"):
        return "tests", "test/guardrail"
    if path.startswith("ops/"):
        return "ops", "deployment template"
    if path.startswith("config/"):
        return "config", "configuration"
    if path.startswith("models/metadata/"):
        return "model_metadata", "tracked model metadata"
    if path.startswith("monitoring/README.md"):
        return "monitoring_contract", "tracked README only"
    if path.endswith(".md"):
        return "root_docs", "legacy root documentation"
    if path.endswith(".py"):
        if path == "polymeteo_unified.py":
            return "runtime_entrypoint", "main bot entrypoint"
        if path.startswith("project_"):
            return "project_module", "root project module"
        return "root_python", "root Python module/script"
    if path.endswith((".sh", ".plist", ".json", ".csv", ".txt", ".yaml")):
        return "root_support", "tracked support/config artifact"
    return "other_tracked", "tracked but uncategorized"


def is_tracked_junk(path: str) -> bool:
    p = Path(path)
    if p.name in TRACKED_JUNK_NAMES:
        return True
    if p.suffix.lower() in TRACKED_JUNK_SUFFIXES:
        return True
    return any(part == "__pycache__" for part in p.parts)


def row_exists(row: FileRow) -> bool:
    return (ROOT / row.path).exists()


def classify_ignored_root_artifact(path: str) -> tuple[str, str]:
    name = Path(path).name
    if name == ".env" or name.startswith(".env."):
        return "local_secret_config", "local untracked environment/config secret"
    if name in ROOT_IGNORED_RUNTIME_STATE:
        return "generated_runtime_state", "legacy/generated runtime state fallback"
    if name in ROOT_IGNORED_OPERATOR_LOG_NAMES or any(
        name.startswith(prefix) for prefix in ROOT_IGNORED_OPERATOR_LOG_PREFIXES
    ):
        return "local_operator_log", "local operator log or detached terminal capture"
    if name in ROOT_IGNORED_SCRATCH_NAMES or Path(path).suffix.lower() == ".rtf":
        return "local_scratch_reference", "local scratch/reference artifact"
    return "ignored_other", "ignored local/generated artifact"


def build_rows() -> tuple[list[FileRow], list[str]]:
    tracked = _git_ls_files()
    ignored = _git_ignored()
    rows: list[FileRow] = []

    for path in tracked:
        full = ROOT / path
        size = full.stat().st_size if full.exists() and full.is_file() else 0
        layer, note = classify_tracked(path)
        if is_tracked_junk(path):
            note = "tracked junk candidate; should be removed from git"
        rows.append(
            FileRow(
                path=path,
                layer=layer,
                tracked=True,
                root_level="/" not in path,
                size=size,
                note=note,
            )
        )

    for path in ignored:
        normalized = path.rstrip("/")
        if not normalized:
            continue
        full = ROOT / normalized
        size = full.stat().st_size if full.exists() and full.is_file() else 0
        rows.append(
            FileRow(
                path=normalized,
                layer="ignored_local_or_generated",
                tracked=False,
                root_level="/" not in normalized,
                size=size,
                note="ignored by git; local/runtime/generated",
            )
        )
    return rows, ignored


def build_summary(rows: list[FileRow], *, generated_at_utc: str | None = None) -> dict[str, object]:
    tracked_rows = [row for row in rows if row.tracked]
    ignored_rows = [row for row in rows if not row.tracked]
    root_tracked = [row for row in tracked_rows if row.root_level and row_exists(row)]
    tracked_junk = [row for row in tracked_rows if is_tracked_junk(row.path)]
    root_python = [row for row in root_tracked if row.path.endswith(".py")]
    root_python_paths = sorted(row.path for row in root_python)
    runtime_contracts = _root_python_runtime_contracts()
    compatibility_wrappers = _root_python_compatibility_wrappers()
    allowlist = runtime_contracts | compatibility_wrappers
    unexpected_root_python = [path for path in root_python_paths if path not in allowlist]
    missing_runtime_contract_entries = sorted(path for path in runtime_contracts if not (ROOT / path).exists())
    missing_compatibility_wrapper_entries = sorted(
        path for path in compatibility_wrappers if not (ROOT / path).exists()
    )
    missing_allowlist_entries = sorted(path for path in allowlist if not (ROOT / path).exists())
    layer_counts = Counter(row.layer for row in tracked_rows)
    ignored_root_rows = [row for row in ignored_rows if row.root_level]
    ignored_root_file_rows = [row for row in ignored_root_rows if (ROOT / row.path).is_file()]
    ignored_root_dir_rows = [row for row in ignored_root_rows if (ROOT / row.path).is_dir()]
    ignored_root_class_counts = Counter(
        classify_ignored_root_artifact(row.path)[0] for row in ignored_root_file_rows
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "root": str(ROOT),
        "tracked_files": len(tracked_rows),
        "ignored_entries": len(ignored_rows),
        "root_level_tracked_files": len(root_tracked),
        "root_python_files": len(root_python),
        "root_python_runtime_contract_entries": len(runtime_contracts),
        "root_python_compatibility_wrapper_entries": len(compatibility_wrappers),
        "root_python_allowlist_entries": len(allowlist),
        "unexpected_root_python": unexpected_root_python,
        "missing_runtime_contract_entries": missing_runtime_contract_entries,
        "missing_compatibility_wrapper_entries": missing_compatibility_wrapper_entries,
        "missing_allowlist_entries": missing_allowlist_entries,
        "tracked_junk": [row.path for row in tracked_junk],
        "by_tracked_layer": dict(sorted(layer_counts.items())),
        "ignored_root_artifacts": [
            {
                "path": row.path,
                "classification": classify_ignored_root_artifact(row.path)[0],
                "note": classify_ignored_root_artifact(row.path)[1],
            }
            for row in sorted(ignored_root_file_rows, key=lambda row: row.path)
        ],
        "ignored_root_artifacts_by_class": dict(sorted(ignored_root_class_counts.items())),
        "ignored_root_directories": sorted(row.path for row in ignored_root_dir_rows),
        "pass": not tracked_junk and not unexpected_root_python,
        "next_action": (
            "remove tracked junk candidates from git or classify unexpected root python"
            if tracked_junk or unexpected_root_python
            else (
                "root structure guard passes; keep new root python reviewed through "
                "config/root_python_runtime_contracts.txt or "
                "config/root_python_compatibility_wrappers.txt"
            )
        ),
    }


def write_reports(rows: list[FileRow]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["path", "layer", "tracked", "root_level", "size", "note"],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)

    tracked_rows = [row for row in rows if row.tracked]
    ignored_rows = [row for row in rows if not row.tracked]
    root_tracked = [row for row in tracked_rows if row.root_level and row_exists(row)]
    tracked_junk = [row for row in tracked_rows if is_tracked_junk(row.path)]
    root_python = [row for row in root_tracked if row.path.endswith(".py")]
    root_python_paths = sorted(row.path for row in root_python)
    runtime_contracts = _root_python_runtime_contracts()
    compatibility_wrappers = _root_python_compatibility_wrappers()
    allowlist = runtime_contracts | compatibility_wrappers
    unexpected_root_python = [path for path in root_python_paths if path not in allowlist]
    missing_runtime_contract_entries = sorted(path for path in runtime_contracts if not (ROOT / path).exists())
    missing_compatibility_wrapper_entries = sorted(
        path for path in compatibility_wrappers if not (ROOT / path).exists()
    )
    missing_allowlist_entries = sorted(path for path in allowlist if not (ROOT / path).exists())
    layer_counts = Counter(row.layer for row in tracked_rows)
    ignored_roots = [row for row in ignored_rows if row.root_level]
    ignored_root_files = [row for row in ignored_roots if (ROOT / row.path).is_file()]
    ignored_root_dirs = [row for row in ignored_roots if (ROOT / row.path).is_dir()]
    ignored_root_classes = Counter(
        classify_ignored_root_artifact(row.path)[0] for row in ignored_root_files
    )
    summary = build_summary(rows)
    REPORT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# Project Structure Guard",
        "",
        f"- Generated UTC: `{datetime.now(timezone.utc).isoformat()}`",
        f"- Root: `{ROOT}`",
        f"- Tracked files: `{len(tracked_rows)}`",
        f"- Ignored local/generated entries visible in status: `{len(ignored_rows)}`",
        f"- Root-level tracked files: `{len(root_tracked)}`",
        f"- Root-level tracked Python files: `{len(root_python)}`",
        f"- Root Python runtime contract entries: `{len(runtime_contracts)}`",
        f"- Root Python compatibility wrapper entries: `{len(compatibility_wrappers)}`",
        f"- Root Python total reviewed entries: `{len(allowlist)}`",
        f"- Unexpected root Python files: `{len(unexpected_root_python)}`",
        f"- Missing runtime contract entries: `{len(missing_runtime_contract_entries)}`",
        f"- Missing compatibility wrapper entries: `{len(missing_compatibility_wrapper_entries)}`",
        f"- Missing total reviewed entries: `{len(missing_allowlist_entries)}`",
        f"- Tracked junk candidates: `{len(tracked_junk)}`",
        "",
        "## Verdict",
        "",
    ]

    if tracked_junk:
        lines.append("- ACTION NEEDED: tracked junk candidates are present.")
    else:
        lines.append("- PASS: no tracked junk candidates were found.")

    if unexpected_root_python:
        lines.append("- ACTION NEEDED: new root Python modules are not allowlisted.")
    else:
        lines.append("- PASS: all root Python modules are reviewed in the root policy manifests.")

    if missing_allowlist_entries:
        lines.append("- WATCH: root policy manifests contain entries that no longer exist; clean them after the next migration batch.")

    lines.extend(["", "## Root Python Policy Manifests", ""])
    lines.append(f"- Runtime contracts manifest: `config/{ROOT_PY_RUNTIME_CONTRACTS.name}`")
    lines.append(f"- Compatibility wrappers manifest: `config/{ROOT_PY_COMPATIBILITY_WRAPPERS.name}`")

    lines.extend(["", "## Root Runtime Contracts", ""])
    for path in sorted(runtime_contracts):
        lines.append(f"- `{path}`")

    lines.extend(["", "## Root Compatibility Wrappers", ""])
    for path in sorted(compatibility_wrappers):
        lines.append(f"- `{path}`")

    lines.extend(["", "## Tracked Layers", ""])
    for layer, count in sorted(layer_counts.items()):
        lines.append(f"- `{layer}`: `{count}`")

    lines.extend(["", "## Root-Level Python Modules", ""])
    for row in root_python[:220]:
        lines.append(f"- `{row.path}`")

    lines.extend(["", "## Unexpected Root-Level Python Modules", ""])
    if unexpected_root_python:
        for path in unexpected_root_python:
            lines.append(f"- `{path}`")
    else:
        lines.append("- None.")

    lines.extend(["", "## Missing Runtime Contract Entries", ""])
    if missing_runtime_contract_entries:
        for path in missing_runtime_contract_entries:
            lines.append(f"- `{path}`")
    else:
        lines.append("- None.")

    lines.extend(["", "## Missing Compatibility Wrapper Entries", ""])
    if missing_compatibility_wrapper_entries:
        for path in missing_compatibility_wrapper_entries:
            lines.append(f"- `{path}`")
    else:
        lines.append("- None.")

    lines.extend(["", "## Missing Total Reviewed Entries", ""])
    if missing_allowlist_entries:
        for path in missing_allowlist_entries:
            lines.append(f"- `{path}`")
    else:
        lines.append("- None.")

    lines.extend(["", "## Ignored Root-Level Local Artifacts", ""])
    if ignored_root_files:
        for name, count in sorted(ignored_root_classes.items()):
            lines.append(f"- `{name}`: `{count}`")
        lines.append("")
        for row in ignored_root_files[:80]:
            classification, note = classify_ignored_root_artifact(row.path)
            lines.append(f"- `{row.path}` — `{classification}` ({note})")
    else:
        lines.append("- None visible.")

    lines.extend(["", "## Ignored Root-Level Directories", ""])
    if ignored_root_dirs:
        for row in ignored_root_dirs[:80]:
            lines.append(f"- `{row.path}/`")
    else:
        lines.append("- None visible.")

    lines.extend(["", "## Generated / Local Directory Policy", ""])
    for directory in sorted(GENERATED_DIRS):
        lines.append(f"- `{directory}/`: generated, local, external, or runtime-owned unless explicitly tracked.")

    lines.extend([
        "",
        "## Professional Cleanup Policy",
        "",
        "- Do not move root runtime modules in bulk; this project uses direct imports heavily.",
        "- Keep durable specifications in `docs/`.",
        "- Keep repeatable operators and auditors in `scripts/`.",
        "- Keep generated reports in `reports/` and leave them ignored unless promoted deliberately.",
        "- Keep runtime state in `data/`, `runtime/`, `monitoring/`, and `logs/`.",
        "- Keep manual screenshots/prompts/downloads in `local_artifacts/`.",
        "",
        "## Companion Operator Checks",
        "",
        "- `python3 scripts/audit_runtime_artifacts.py`: dry-run data/report/log cleanup audit.",
        "- `./check_health.sh`: live runtime health check after cleanup-facing changes.",
        "- `docs/LIVE_SYSTEM_CONTRACT.md`: stable live runtime contract.",
        "- `docs/MODEL_GOVERNANCE.md`: model promotion path from shadow to champion.",
    ])

    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rows, _ignored = build_rows()
    write_reports(rows)
    tracked_junk = [row.path for row in rows if row.tracked and is_tracked_junk(row.path)]
    root_python = sorted(
        row.path
        for row in rows
        if row.tracked and row.root_level and row.path.endswith(".py") and row_exists(row)
    )
    runtime_contracts = _root_python_runtime_contracts()
    compatibility_wrappers = _root_python_compatibility_wrappers()
    allowlist = runtime_contracts | compatibility_wrappers
    unexpected_root_python = [path for path in root_python if path not in allowlist]
    missing_runtime_contract_entries = sorted(path for path in runtime_contracts if not (ROOT / path).exists())
    missing_compatibility_wrapper_entries = sorted(
        path for path in compatibility_wrappers if not (ROOT / path).exists()
    )
    missing_allowlist_entries = sorted(path for path in allowlist if not (ROOT / path).exists())
    print(f"tracked_files={sum(1 for row in rows if row.tracked)}")
    print(f"ignored_entries={sum(1 for row in rows if not row.tracked)}")
    print(f"tracked_junk={len(tracked_junk)}")
    print(f"root_python_files={len(root_python)}")
    print(f"root_python_runtime_contract_entries={len(runtime_contracts)}")
    print(f"root_python_compatibility_wrapper_entries={len(compatibility_wrappers)}")
    print(f"unexpected_root_python={len(unexpected_root_python)}")
    print(f"missing_runtime_contract_entries={len(missing_runtime_contract_entries)}")
    print(f"missing_compatibility_wrapper_entries={len(missing_compatibility_wrapper_entries)}")
    print(f"missing_allowlist_entries={len(missing_allowlist_entries)}")
    print(f"report={REPORT_MD}")
    print(f"csv={REPORT_CSV}")
    print(f"json={REPORT_JSON}")
    if tracked_junk:
        print("ERROR: tracked junk candidates are present")
        return 1
    if unexpected_root_python:
        print("ERROR: unexpected root Python modules are present")
        for path in unexpected_root_python:
            print(f"  - {path}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
