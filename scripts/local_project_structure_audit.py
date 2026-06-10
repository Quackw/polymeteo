#!/usr/bin/env python3
"""Audit the local Polymeteo project layout.

This script is intentionally read-only. It checks the canonical Git workspace,
the legacy Documents alias/shadow folder, and hard-coded absolute paths that can
send generated outputs to the wrong place.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


CANONICAL_ROOT = Path(__file__).resolve().parents[1]
LEGACY_ALIAS = Path("/Users/mac/Documents/Погода")
LEGACY_PARENT = Path("/Users/mac/Documents")
LEGACY_PATH_LITERAL = "/Users/mac/Documents/Погода"
REPORT_DIR = CANONICAL_ROOT / "reports/analysis"
CSV_PATH = REPORT_DIR / "local_project_structure_audit.csv"
JSON_PATH = REPORT_DIR / "local_project_structure_audit.json"
MD_PATH = REPORT_DIR / "local_project_structure_audit.md"


@dataclass(frozen=True)
class FileComparison:
    rel_path: str
    status: str
    canonical_size: int | None
    legacy_size: int | None


def _run_git_ls_files() -> list[str]:
    try:
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=CANONICAL_ROOT,
            check=True,
            text=True,
            capture_output=True,
        )
    except Exception:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_legacy_shadow() -> Path | None:
    override = os.getenv("POLYMETEO_LEGACY_SHADOW_DIR", "").strip()
    if override:
        path = Path(override).expanduser()
        return path if path.exists() else None

    candidates = sorted(
        LEGACY_PARENT.glob("Погода_legacy_shadow_*"),
        key=lambda path: path.stat().st_mtime if path.exists() else 0,
        reverse=True,
    )
    if candidates:
        return candidates[0]

    if LEGACY_ALIAS.exists() and not LEGACY_ALIAS.is_symlink():
        return LEGACY_ALIAS
    return None


def _iter_files(root: Path) -> list[Path]:
    skip_names = {".git", "__pycache__", ".DS_Store"}
    files: list[Path] = []
    for path in root.rglob("*"):
        if any(part in skip_names for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def compare_legacy_shadow(shadow_root: Path | None) -> list[FileComparison]:
    if shadow_root is None:
        return []

    rel_paths = {
        path.relative_to(shadow_root).as_posix()
        for path in _iter_files(shadow_root)
    }
    rel_paths.update(
        path.relative_to(CANONICAL_ROOT).as_posix()
        for path in _iter_files(CANONICAL_ROOT)
        if len(path.relative_to(CANONICAL_ROOT).parts) <= 3
    )

    rows: list[FileComparison] = []
    for rel_path in sorted(rel_paths):
        canonical = CANONICAL_ROOT / rel_path
        legacy = shadow_root / rel_path
        canonical_exists = canonical.exists() and canonical.is_file()
        legacy_exists = legacy.exists() and legacy.is_file()
        if canonical_exists and legacy_exists:
            status = "same" if _sha256(canonical) == _sha256(legacy) else "different"
        elif canonical_exists:
            status = "only_canonical"
        else:
            status = "only_legacy"
        rows.append(
            FileComparison(
                rel_path=rel_path,
                status=status,
                canonical_size=canonical.stat().st_size if canonical_exists else None,
                legacy_size=legacy.stat().st_size if legacy_exists else None,
            )
        )
    return rows


def find_hardcoded_legacy_refs() -> list[tuple[str, int, str]]:
    refs: list[tuple[str, int, str]] = []
    for rel_path in _run_git_ls_files():
        path = CANONICAL_ROOT / rel_path
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if LEGACY_PATH_LITERAL not in text:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if LEGACY_PATH_LITERAL in line:
                refs.append((rel_path, lineno, line.strip()))
    return refs


def _is_runtime_code_ref(rel_path: str) -> bool:
    if not rel_path.endswith(".py"):
        return False
    if rel_path.startswith("tests/"):
        return False
    if rel_path == "scripts/local_project_structure_audit.py":
        return False
    return True


def alias_status_and_target() -> tuple[str, str]:
    if LEGACY_ALIAS.is_symlink():
        return "symlink", str(LEGACY_ALIAS.resolve())
    if LEGACY_ALIAS.exists():
        return "real_directory", str(LEGACY_ALIAS)
    return "missing", ""


def build_summary(
    shadow_root: Path | None,
    comparisons: list[FileComparison],
    hardcoded_refs: list[tuple[str, int, str]],
    *,
    generated_at_utc: str | None = None,
) -> dict[str, object]:
    counts: dict[str, int] = {}
    for row in comparisons:
        counts[row.status] = counts.get(row.status, 0) + 1

    alias_status, alias_target = alias_status_and_target()
    runtime_code_refs = [ref for ref in hardcoded_refs if _is_runtime_code_ref(ref[0])]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "canonical_root": str(CANONICAL_ROOT),
        "legacy_alias_path": str(LEGACY_ALIAS),
        "legacy_alias_status": alias_status,
        "legacy_alias_target": alias_target,
        "legacy_alias_points_to_canonical": alias_status == "symlink" and Path(alias_target) == CANONICAL_ROOT,
        "legacy_shadow_inspected": str(shadow_root) if shadow_root else None,
        "comparison_counts": {key: counts.get(key, 0) for key in ["different", "only_legacy", "only_canonical", "same"]},
        "hardcoded_legacy_refs": len(hardcoded_refs),
        "runtime_code_legacy_refs": len(runtime_code_refs),
        "doc_template_metadata_legacy_refs": len(hardcoded_refs) - len(runtime_code_refs),
        "next_action": (
            "fix executable legacy path references before cleanup continues"
            if runtime_code_refs
            else "legacy refs are documentation/template/metadata only; keep alias and review shadow evidence separately"
        ),
    }


def exit_code_for(summary: dict[str, object], *, fail_on_action_needed: bool) -> int:
    if not fail_on_action_needed:
        return 0
    if not bool(summary.get("legacy_alias_points_to_canonical")):
        return 1
    if int(summary.get("runtime_code_legacy_refs") or 0):
        return 1
    return 0


def write_outputs(
    shadow_root: Path | None,
    comparisons: list[FileComparison],
    hardcoded_refs: list[tuple[str, int, str]],
) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["rel_path", "status", "canonical_size", "legacy_size"],
        )
        writer.writeheader()
        for row in comparisons:
            writer.writerow(
                {
                    "rel_path": row.rel_path,
                    "status": row.status,
                    "canonical_size": row.canonical_size if row.canonical_size is not None else "",
                    "legacy_size": row.legacy_size if row.legacy_size is not None else "",
                }
            )

    summary = build_summary(shadow_root, comparisons, hardcoded_refs)
    JSON_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    counts = summary["comparison_counts"]
    alias_status = str(summary["legacy_alias_status"])
    alias_target = str(summary["legacy_alias_target"])

    lines = [
        "# Local Project Structure Audit",
        "",
        f"- Generated UTC: `{summary['generated_at_utc']}`",
        f"- Canonical Git root: `{CANONICAL_ROOT}`",
        f"- Legacy alias path: `{LEGACY_ALIAS}`",
        f"- Legacy alias status: `{alias_status}`",
        f"- Legacy alias target: `{alias_target or 'n/a'}`",
        f"- Legacy shadow inspected: `{shadow_root or 'none'}`",
        "",
        "## Verdict",
        "",
    ]

    if alias_status == "symlink" and Path(alias_target) == CANONICAL_ROOT:
        lines.append("- PASS: `/Users/mac/Documents/Погода` points to the canonical Git workspace.")
    elif alias_status == "real_directory":
        lines.append("- ACTION NEEDED: `/Users/mac/Documents/Погода` is still a real folder, not the canonical workspace link.")
    else:
        lines.append("- ACTION NEEDED: legacy alias path is missing.")

    runtime_code_refs = [ref for ref in hardcoded_refs if _is_runtime_code_ref(ref[0])]
    if runtime_code_refs:
        lines.append(
            f"- ACTION NEEDED: `{len(runtime_code_refs)}` executable Python legacy path references remain."
        )
    elif hardcoded_refs:
        lines.append(
            f"- PASS: no executable Python legacy path references remain. "
            f"`{len(hardcoded_refs)}` documentation/template/metadata references are still recorded below."
        )
    else:
        lines.append("- PASS: no tracked hard-coded legacy path references found.")

    lines.extend([
        "",
        "## Legacy Shadow Comparison",
        "",
    ])
    if not comparisons:
        lines.append("- No legacy shadow folder found or inspected.")
    else:
        for status in ["different", "only_legacy", "only_canonical", "same"]:
            lines.append(f"- `{status}`: `{counts.get(status, 0)}`")

        interesting = [row for row in comparisons if row.status in {"different", "only_legacy"}]
        if interesting:
            lines.extend(["", "### Items To Review", ""])
            for row in interesting[:40]:
                lines.append(
                    f"- `{row.status}` `{row.rel_path}` "
                    f"(canonical={row.canonical_size or 'n/a'}, legacy={row.legacy_size or 'n/a'})"
                )

    lines.extend(["", "## Hard-Coded Legacy Path References", ""])
    if not hardcoded_refs:
        lines.append("- None.")
    else:
        lines.append(f"- Total tracked references: `{len(hardcoded_refs)}`")
        lines.append(f"- Executable Python references: `{len(runtime_code_refs)}`")
        lines.append("")
        for rel_path, lineno, line in hardcoded_refs[:80]:
            lines.append(f"- `{rel_path}:{lineno}` — `{line}`")

    lines.extend([
        "",
        "## Rules",
        "",
        "- Canonical workspace is the Git root reported above.",
        "- Legacy shadow content is evidence only; do not merge it into runtime without a focused review.",
        "- Runtime outputs stay local/ignored unless explicitly promoted as analysis artifacts.",
    ])

    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fail-on-action-needed",
        action="store_true",
        help="Return non-zero when alias or executable legacy-path checks fail.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    shadow_root = _find_legacy_shadow()
    comparisons = compare_legacy_shadow(shadow_root)
    hardcoded_refs = find_hardcoded_legacy_refs()
    write_outputs(shadow_root, comparisons, hardcoded_refs)
    summary = build_summary(shadow_root, comparisons, hardcoded_refs)
    print(f"canonical_root={CANONICAL_ROOT}")
    print(f"legacy_shadow={shadow_root or 'none'}")
    print(f"comparisons={len(comparisons)}")
    print(f"hardcoded_refs={len(hardcoded_refs)}")
    print(f"report={MD_PATH}")
    print(f"csv={CSV_PATH}")
    print(f"json={JSON_PATH}")
    return exit_code_for(summary, fail_on_action_needed=args.fail_on_action_needed)


if __name__ == "__main__":
    raise SystemExit(main())
