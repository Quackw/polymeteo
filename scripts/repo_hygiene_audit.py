#!/usr/bin/env python3
"""Read-only repo hygiene audit for Polymeteo.

The audit reports cleanup risks without moving, deleting, formatting, or
rewriting production files. It is intended to guide controlled cleanup batches.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "repo_hygiene_audit.json"
OUTPUT_CSV = REPORT_DIR / "repo_hygiene_audit.csv"
OUTPUT_MD = REPORT_DIR / "repo_hygiene_audit.md"

SCRIPT_CATALOG = ROOT / "docs" / "script-catalog.md"
MODULE_STATUS = ROOT / "docs" / "module-status.md"
RUNNER_SCRIPT = ROOT / "scripts" / "thermal_core_live_micro_runner.sh"

OPERATIONAL_EXTENSIONS = {".py", ".sh", ".ps1", ".plist", ".service", ".timer"}
GENERATED_PREFIXES = (
    "data/",
    "reports/analysis/",
    "runtime/",
    "logs/",
    "runtime-passive/",
    "logs-passive/",
    "data-passive/",
    "passive/",
    "var/",
    ".cache/",
    "local_artifacts/",
    "backups/",
    "archive/runtime_artifacts/",
)
TRACKED_GENERATED_ALLOWLIST = {
    "local_artifacts/README.md",
    "local_artifacts/external_manifest.md",
    "local_artifacts/trader_manifest.md",
    "reports/analysis/README.md",
    "reports/analysis/manifest.csv",
    "reports/analysis/current/.gitkeep",
    "reports/analysis/archive/.gitkeep",
    "reports/analysis/metoffice_quota_assessment.md",
    "reports/analysis/source_repair_status_2026-04-28.md",
}
TRACKED_GENERATED_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".log",
    ".pkl",
    ".gz",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".duckdb",
    ".parquet",
    ".grib",
    ".grib2",
    ".idx",
    ".nc",
}


@dataclass(frozen=True)
class AuditIssue:
    category: str
    path: str
    severity: str
    recommended_action: str
    note: str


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


def git_status_short(*, root: Path = ROOT) -> list[str]:
    return [
        line.rstrip()
        for line in run_git(["status", "--short", "--untracked-files=all"], root=root).splitlines()
        if line.strip()
    ]


def parse_backtick_paths(path: Path) -> set[str]:
    if not path.exists():
        return set()
    text = path.read_text(encoding="utf-8")
    return {match.group(1).strip() for match in re.finditer(r"`([^`\n]+)`", text) if match.group(1).strip()}


def parse_catalog_script_paths(path: Path = SCRIPT_CATALOG) -> set[str]:
    return {item for item in parse_backtick_paths(path) if item.startswith("scripts/")}


def parse_module_status_paths(path: Path = MODULE_STATUS) -> set[str]:
    return {item for item in parse_backtick_paths(path) if item.startswith("project_") and item.endswith(".py")}


def parse_runner_invoked_script_paths(path: Path = RUNNER_SCRIPT) -> set[str]:
    if not path.exists():
        return set()
    text = path.read_text(encoding="utf-8")
    return {match.group(1).strip() for match in re.finditer(r"^\s*run_py\s+(scripts/[^\s\"']+)", text, re.MULTILINE)}


def status_path(line: str) -> tuple[str, str]:
    status = line[:2]
    path = line[3:].strip()
    if " -> " in path:
        path = path.split(" -> ", 1)[1].strip()
    return status, path


def is_untracked_operational(path: str) -> bool:
    p = Path(path)
    if path.startswith(("reports/", "data/", "runtime/", "logs/", "backups/", "archive/", "tests/")):
        return False
    return p.suffix in OPERATIONAL_EXTENSIONS or path.startswith("scripts/")


def tracked_generated_reason(path: str) -> str | None:
    if path in TRACKED_GENERATED_ALLOWLIST:
        return None
    if any(path.startswith(prefix) for prefix in GENERATED_PREFIXES):
        return "tracked generated/runtime path"
    if Path(path).suffix.lower() in TRACKED_GENERATED_SUFFIXES:
        return "tracked generated file suffix"
    if "__pycache__/" in path or path.endswith("__pycache__"):
        return "tracked Python cache"
    return None


def script_needs_catalog(path: str) -> bool:
    if not path.startswith("scripts/"):
        return False
    if path.endswith("/.gitkeep") or path.endswith("/README.md"):
        return False
    return Path(path).suffix in OPERATIONAL_EXTENSIONS


def infer_uncataloged_script_status(path: str) -> str:
    """Best-effort bucket for planning catalog cleanup.

    This is not a deletion signal. It only helps choose small review batches.
    """
    p = Path(path)
    name = p.name
    stem = p.stem
    if path.startswith("scripts/backfill/"):
        return "repair_backfill"
    if path.startswith("scripts/repair/"):
        return "one_off_repair"
    if path.startswith("scripts/research/"):
        return "research"
    if path.startswith("scripts/deploy/"):
        return "deploy_helper"
    if "runner" in stem or "watcher" in stem or stem.endswith("_bot") or stem.startswith("bot_"):
        return "possible_entrypoint"
    if "backfill" in stem or "repair" in stem or "unblock" in stem:
        return "repair_tool"
    if "audit" in stem or "drilldown" in stem or "board" in stem or "worklist" in stem:
        return "diagnostic_board_or_audit"
    if stem.startswith("build_") or stem.startswith("refresh_") or "package" in stem:
        return "build_or_refresh_tool"
    if "simulator" in stem or "backtest" in stem or "replay" in stem:
        return "simulation_or_backtest"
    if "scraper" in stem or "probe" in stem or "fetch" in stem or "importer" in stem or "export" in stem:
        return "data_collection_or_migration"
    if p.suffix == ".sh":
        return "shell_helper"
    return "uncategorized_script"


def pattern_catalog_status(path: str) -> str | None:
    if not script_needs_catalog(path):
        return None
    stem = Path(path).stem
    if path.startswith("scripts/build_") and path.endswith(".py"):
        return "pattern_build_or_refresh_tool"
    if path.startswith("scripts/refresh_") and path.endswith(".py"):
        return "pattern_build_or_refresh_tool"
    if path.startswith("scripts/") and path.endswith("_package.py"):
        return "pattern_build_or_refresh_tool"
    if path.startswith("scripts/update_") and path.endswith("_shadow_journal.py"):
        return "pattern_shadow_journal_update"
    if path.startswith("scripts/ltac_") and path.endswith(".py"):
        return "pattern_ltac_operational_tool"
    if path.startswith("scripts/polymeteo_2_0_") and path.endswith(".py"):
        return "pattern_polymeteo2_shadow_or_research"
    if path.startswith("scripts/polymeteo_city_") and path.endswith(".py"):
        return "pattern_city_quality_analysis"
    if path.startswith("scripts/polymeteo_temperature_") and path.endswith(".py"):
        return "pattern_temperature_analysis"
    if path.startswith("scripts/thermal_core_") and path.endswith(".py"):
        return "pattern_thermal_core_research_tool"
    if path.startswith("scripts/iem_asos_") and path.endswith(".py"):
        return "pattern_iem_asos_maintenance"
    if path.startswith("scripts/edge_radar_") and path.endswith(".py"):
        return "pattern_edge_radar_research"
    if path.startswith("scripts/") and path.count("/") >= 2 and path.endswith(".py"):
        return "pattern_script_package_module"
    if path.startswith("scripts/") and path.endswith(".py") and (
        "audit" in stem or "drilldown" in stem or "board" in stem or "worklist" in stem
    ):
        return "pattern_diagnostic_board_or_audit"
    return None


def reports_analysis_inventory(root: Path = ROOT) -> dict[str, object]:
    base = root / "reports" / "analysis"
    if not base.exists():
        return {"exists": False, "files": 0, "by_extension": {}, "oldest_files": []}
    files = [path for path in base.rglob("*") if path.is_file()]
    by_extension = Counter(path.suffix.lower() or "<none>" for path in files)
    now = datetime.now(timezone.utc)
    oldest: list[dict[str, object]] = []
    for path in sorted(files, key=lambda item: item.stat().st_mtime)[:20]:
        age_days = (now - datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)).total_seconds() / 86400
        oldest.append(
            {
                "path": str(path.relative_to(root)),
                "age_days": round(age_days, 2),
                "size_bytes": path.stat().st_size,
            }
        )
    return {
        "exists": True,
        "files": len(files),
        "by_extension": dict(sorted(by_extension.items())),
        "oldest_files": oldest,
    }


def build_audit(*, root: Path = ROOT) -> dict[str, object]:
    tracked = git_ls_files(root=root)
    status_lines = git_status_short(root=root)
    direct_catalog_paths = parse_catalog_script_paths(root / "docs" / "script-catalog.md")
    runner_paths = parse_runner_invoked_script_paths(root / "scripts" / "thermal_core_live_micro_runner.sh")
    pattern_catalog = {path: pattern_catalog_status(path) for path in tracked}
    pattern_catalog = {path: status for path, status in pattern_catalog.items() if status}
    catalog_paths = direct_catalog_paths | runner_paths | set(pattern_catalog)
    module_status_paths = parse_module_status_paths(root / "docs" / "module-status.md")

    issues: list[AuditIssue] = []
    for line in status_lines:
        status, path = status_path(line)
        if status == "??" and is_untracked_operational(path):
            issues.append(
                AuditIssue(
                    category="untracked_operational_file",
                    path=path,
                    severity="high",
                    recommended_action="classify and either track, move to research/repair, or delete",
                    note="Operational-looking file is outside git auditability.",
                )
            )

    for path in tracked:
        reason = tracked_generated_reason(path)
        if reason:
            issues.append(
                AuditIssue(
                    category="tracked_generated_artifact",
                    path=path,
                    severity="medium",
                    recommended_action="remove from git tracking only after confirming it is generated",
                    note=reason,
                )
            )

    for path in tracked:
        if script_needs_catalog(path) and path not in catalog_paths:
            inferred_status = infer_uncataloged_script_status(path)
            issues.append(
                AuditIssue(
                    category="script_catalog_gap",
                    path=path,
                    severity="low",
                    recommended_action="add catalog row or explicitly mark as generated/legacy",
                    note=f"Tracked executable script lacks docs/script-catalog.md entry; inferred_status={inferred_status}.",
                )
            )

    for path in tracked:
        if path.startswith("project_") and path.endswith(".py") and path not in module_status_paths:
            issues.append(
                AuditIssue(
                    category="root_module_status_gap",
                    path=path,
                    severity="medium",
                    recommended_action="add docs/module-status.md row before relocation decisions",
                    note="Root project module has no status classification.",
                )
            )

    by_category = Counter(issue.category for issue in issues)
    by_severity = Counter(issue.severity for issue in issues)
    script_gap_by_inferred_status = Counter(
        infer_uncataloged_script_status(issue.path) for issue in issues if issue.category == "script_catalog_gap"
    )
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "repo_hygiene_audit",
        "read_only": True,
        "summary": {
            "tracked_files": len(tracked),
            "status_entries": len(status_lines),
            "issues": len(issues),
            "by_category": dict(sorted(by_category.items())),
            "by_severity": dict(sorted(by_severity.items())),
            "script_catalog_gap_by_inferred_status": dict(sorted(script_gap_by_inferred_status.items())),
            "catalog_script_entries": len(catalog_paths),
            "direct_catalog_script_entries": len(direct_catalog_paths),
            "runner_invoked_script_entries": len(runner_paths),
            "pattern_catalog_script_entries": len(pattern_catalog),
            "pattern_catalog_by_status": dict(sorted(Counter(pattern_catalog.values()).items())),
            "module_status_entries": len(module_status_paths),
            "reports_analysis": reports_analysis_inventory(root),
            "next_action": "fix high severity items first; then expand script catalog coverage in small batches",
        },
        "issues": [asdict(issue) for issue in issues],
    }


def write_outputs(payload: Mapping[str, object]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    issues = [item for item in payload.get("issues", []) if isinstance(item, Mapping)]
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["category", "path", "severity", "recommended_action", "note"],
        )
        writer.writeheader()
        for issue in issues:
            writer.writerow(dict(issue))

    summary = payload.get("summary", {})
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Repo Hygiene Audit",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Tracked files: `{summary_map.get('tracked_files')}`",
        f"- Status entries: `{summary_map.get('status_entries')}`",
        f"- Issues: `{summary_map.get('issues')}`",
        f"- By category: `{summary_map.get('by_category')}`",
        f"- By severity: `{summary_map.get('by_severity')}`",
        f"- Script catalog gaps by inferred status: `{summary_map.get('script_catalog_gap_by_inferred_status')}`",
        f"- Catalog script entries: `{summary_map.get('catalog_script_entries')}`",
        f"- Direct catalog script entries: `{summary_map.get('direct_catalog_script_entries')}`",
        f"- Runner-invoked script entries: `{summary_map.get('runner_invoked_script_entries')}`",
        f"- Pattern catalog script entries: `{summary_map.get('pattern_catalog_script_entries')}`",
        f"- Pattern catalog by status: `{summary_map.get('pattern_catalog_by_status')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Top Issues",
        "",
    ]
    if issues:
        for issue in issues[:200]:
            lines.append(
                f"- `{issue.get('severity')}` `{issue.get('category')}` `{issue.get('path')}`: "
                f"{issue.get('recommended_action')} ({issue.get('note')})"
            )
    else:
        lines.append("- No hygiene issues detected by this audit.")

    reports = summary_map.get("reports_analysis")
    lines.extend(["", "## Reports Analysis Inventory", ""])
    lines.append(f"```json\n{json.dumps(reports, ensure_ascii=False, indent=2, sort_keys=True)}\n```")
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="Return non-zero when hygiene issues are detected.",
    )
    return parser.parse_args(argv)


def exit_code_for(payload: Mapping[str, object], *, fail_on_issues: bool) -> int:
    if not fail_on_issues:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("issues") or 0) else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_audit()
    write_outputs(payload)
    summary = payload["summary"]
    print(
        "repo_hygiene_audit "
        f"issues={summary['issues']} "
        f"by_category={summary['by_category']} "
        f"by_severity={summary['by_severity']}"
    )
    print(f"report={OUTPUT_MD}")
    print(f"csv={OUTPUT_CSV}")
    print(f"json={OUTPUT_JSON}")
    return exit_code_for(payload, fail_on_issues=args.fail_on_issues)


if __name__ == "__main__":
    raise SystemExit(main())
