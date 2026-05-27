# ARCH_TAG: analysis
# ARCH_ROLE: Reliability Gatekeeper — freeze/check protected file hashes (shadow-only)

from __future__ import annotations

import sys
import csv
import hashlib
import argparse
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"

REGISTRY_CSV = REPORTS_DIR / "do_not_touch_registry.csv"
BASELINE_CSV = REPORTS_DIR / "autonomous_hardening_baseline_hashes.csv"
MANIFEST_MD = REPORTS_DIR / "autonomous_hardening_execution_manifest.md"
CHECK_MD = REPORTS_DIR / "autonomous_hardening_guardrails_check.md"
BLOCKER_MD = REPORTS_DIR / "autonomous_hardening_guardrails_blocker.md"


HARD_PROTECTED_SCOPES: Tuple[str, ...] = (
    "Telegram routing",
    "auto-trading",
    "live truth contract",
    "production thresholds",
)


EXCLUDE_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
}

EXCLUDE_FILES = {
    ".DS_Store",
}

EXCLUDE_SUFFIXES = {
    ".pyc",
    ".pyo",
}


@dataclass(frozen=True)
class HashRow:
    scope: str
    path: str
    sha256: str
    bytes: int
    mtime_utc: str


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def git_head_sha(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except Exception:
        return "unknown"


def parse_registry_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def iter_registry_targets(registry_rows: Sequence[Dict[str, str]]) -> List[Tuple[str, Path]]:
    targets: List[Tuple[str, Path]] = []
    for row in registry_rows:
        scope = str(row.get("scope") or "").strip()
        if scope not in HARD_PROTECTED_SCOPES:
            continue
        paths_cell = str(row.get("paths") or "").strip()
        if not paths_cell:
            continue
        parts = [item.strip() for item in paths_cell.split(";") if item.strip()]
        for part in parts:
            targets.append((scope, (ROOT / part).resolve()))
    return targets


def is_excluded_path(path: Path) -> bool:
    name = path.name
    if name in EXCLUDE_FILES:
        return True
    if path.suffix in EXCLUDE_SUFFIXES:
        return True
    for parent in path.parents:
        if parent.name in EXCLUDE_DIRS:
            return True
    return False


def iter_files_under(path: Path) -> Iterator[Path]:
    if path.is_file():
        if not is_excluded_path(path):
            yield path
        return
    if not path.exists():
        return
    for item in sorted(path.rglob("*")):
        if item.is_file() and not is_excluded_path(item):
            yield item


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_mtime_utc(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()


def relpath_from_root(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except Exception:
        return str(path)


def build_hash_rows(registry_rows: Sequence[Dict[str, str]]) -> List[HashRow]:
    rows: List[HashRow] = []
    for scope, target in iter_registry_targets(registry_rows):
        for file_path in iter_files_under(target):
            rel = relpath_from_root(file_path)
            try:
                size = file_path.stat().st_size
            except FileNotFoundError:
                continue
            rows.append(
                HashRow(
                    scope=scope,
                    path=rel,
                    sha256=sha256_file(file_path),
                    bytes=int(size),
                    mtime_utc=file_mtime_utc(file_path),
                )
            )
    rows.sort(key=lambda item: (item.scope, item.path))
    return rows


def write_baseline_csv(path: Path, rows: Sequence[HashRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["scope", "path", "sha256", "bytes", "mtime_utc"])
        for row in rows:
            writer.writerow([row.scope, row.path, row.sha256, row.bytes, row.mtime_utc])


def read_baseline_csv(path: Path) -> List[HashRow]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        out: List[HashRow] = []
        for row in reader:
            out.append(
                HashRow(
                    scope=str(row.get("scope") or ""),
                    path=str(row.get("path") or ""),
                    sha256=str(row.get("sha256") or ""),
                    bytes=int(row.get("bytes") or 0),
                    mtime_utc=str(row.get("mtime_utc") or ""),
                )
            )
        return out


def compare_to_baseline(baseline: Sequence[HashRow]) -> Tuple[int, int, List[Tuple[HashRow, Optional[HashRow]]]]:
    baseline_map: Dict[str, HashRow] = {row.path: row for row in baseline}
    missing_paths = 0
    mismatches: List[Tuple[HashRow, Optional[HashRow]]] = []

    for path, base_row in baseline_map.items():
        live_path = ROOT / path
        if not live_path.exists():
            missing_paths += 1
            mismatches.append((base_row, None))
            continue
        if is_excluded_path(live_path):
            # Baseline should not contain excluded files, but guard anyway.
            continue
        live_row = HashRow(
            scope=base_row.scope,
            path=base_row.path,
            sha256=sha256_file(live_path),
            bytes=int(live_path.stat().st_size),
            mtime_utc=file_mtime_utc(live_path),
        )
        if live_row.sha256 != base_row.sha256:
            mismatches.append((base_row, live_row))

    return (len(baseline), missing_paths, mismatches)


def render_manifest_md(*, generated_utc: str, git_sha: str) -> str:
    scopes = "\n".join(f"- {scope}" for scope in HARD_PROTECTED_SCOPES)
    return "\n".join(
        [
            "# Autonomous Hardening Execution Manifest",
            "",
            f"- Generated at (UTC): `{generated_utc}`",
            f"- Git SHA: `{git_sha}`",
            f"- Registry source: `{REGISTRY_CSV.as_posix()}`",
            f"- Baseline hashes: `{BASELINE_CSV.as_posix()}`",
            "",
            "## Hard-Protected Scopes Hashed",
            "",
            scopes,
            "",
            "## Notes",
            "",
            "- This baseline is the *starting state for this run*; it may differ from git history.",
            "- Settlement/backfill report files are intentionally excluded from the hard-protected hash set (they can be regenerated as evidence artifacts).",
            "- Excludes `trader/.git` and other ephemeral cache directories from the hash set to avoid false-positive drift.",
            "",
        ]
    )


def render_check_md(
    *,
    generated_utc: str,
    baseline_rows: int,
    missing_paths: int,
    mismatches: Sequence[Tuple[HashRow, Optional[HashRow]]],
) -> str:
    lines = [
        "# Autonomous Hardening Guardrails Check",
        "",
        f"- Generated at (UTC): `{generated_utc}`",
        f"- Baseline: `{BASELINE_CSV.as_posix()}`",
        "",
        "## Protected File Hash Comparison",
        "",
        f"- Baseline rows checked: `{baseline_rows}`",
        f"- Missing paths now: `{missing_paths}`",
        f"- Hash mismatches: `{len(mismatches)}`",
    ]
    if mismatches:
        lines.append("")
        lines.append("## Mismatches")
        lines.append("")
        lines.append("| Scope | Path | Baseline sha256 | Live sha256 |")
        lines.append("| --- | --- | --- | --- |")
        for base_row, live_row in mismatches[:200]:
            live_sha = (live_row.sha256 if live_row else "MISSING")
            lines.append(f"| {base_row.scope} | `{base_row.path}` | `{base_row.sha256}` | `{live_sha}` |")
        if len(mismatches) > 200:
            lines.append("")
            lines.append(f"_Truncated to first 200 mismatches; total `{len(mismatches)}`._")
    lines.append("")
    return "\n".join(lines)


def git_porcelain_counts(root: Path) -> Tuple[int, int]:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain=v1"],
            cwd=str(root),
            check=True,
            capture_output=True,
            text=True,
        )
        tracked = 0
        untracked = 0
        for line in result.stdout.splitlines():
            if line.startswith("??"):
                untracked += 1
            elif line.strip():
                tracked += 1
        return tracked, untracked
    except Exception:
        return 0, 0


def git_numstat_for_paths(root: Path, rel_paths: Sequence[str]) -> Dict[str, Tuple[int, int]]:
    out: Dict[str, Tuple[int, int]] = {}
    if not rel_paths:
        return out
    try:
        result = subprocess.run(
            ["git", "diff", "--numstat", "--", *rel_paths],
            cwd=str(root),
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:
        return out
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        try:
            ins = int(parts[0]) if parts[0].isdigit() else 0
            dels = int(parts[1]) if parts[1].isdigit() else 0
        except Exception:
            ins, dels = 0, 0
        path = parts[2].strip()
        if path:
            out[path] = (ins, dels)
    return out


def render_blocker_md(
    *,
    generated_utc: str,
    git_sha: str,
    mismatches: Sequence[Tuple[HashRow, Optional[HashRow]]],
    tracked_modified: int,
    untracked_entries: int,
    numstats: Dict[str, Tuple[int, int]],
) -> str:
    lines = [
        "# Guardrails Blocker — Protected File Drift",
        "",
        f"- Updated at (UTC): `{generated_utc}`",
        f"- Git HEAD: `{git_sha}`",
        f"- Latest guardrails check (UTC): `{generated_utc}`",
        "",
        "## What happened",
        "",
        f"Guardrails check reports `mismatches={len(mismatches)}` against the frozen baseline hashes.",
        "",
        "This is a hard stop per `reports/analysis/autonomous_product_hardening_night_tz.md`:",
        "do not proceed with autonomous hardening while protected production files drift",
        "without an explicit operator decision.",
        "",
        "## Protected mismatches",
        "",
        "Files (working tree vs baseline):",
        "",
    ]
    rel_paths: List[str] = []
    for base_row, _live_row in mismatches:
        rel_paths.append(base_row.path)
        lines.append(f"- `{base_row.path}` (scope: {base_row.scope})")

    if rel_paths:
        lines.extend(
            [
                "",
                "Git diff size (working tree vs HEAD) for the mismatched files:",
                "",
            ]
        )
        combined_ins = 0
        combined_del = 0
        for rel in rel_paths:
            ins, dels = numstats.get(rel, (0, 0))
            combined_ins += ins
            combined_del += dels
            lines.append(f"- `{rel}`: `{ins} insertions, {dels} deletions`")
        lines.append(f"- Combined: `{combined_ins} insertions, {combined_del} deletions`")

    lines.extend(
        [
            "",
            "## Working tree summary",
            "",
            f"- Tracked modified files: `{tracked_modified}`",
            f"- Untracked entries: `{untracked_entries}`",
            "",
            "## Operator next steps (explicit decision required)",
            "",
            "Pick one:",
            "",
            "1. Revert/stash protected-file edits, re-run guardrails check, then resume night work.",
            "2. If protected edits are intended, re-freeze a new baseline, and document why the new baseline is safe.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze/check protected production file hashes for autonomous night runs.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true", help="Write a new baseline hashes CSV + manifest (default).")
    mode.add_argument("--check", action="store_true", help="Check current files against existing baseline without rewriting it.")
    args = parser.parse_args()

    do_freeze = bool(args.freeze or (not args.check))
    do_check = True

    generated_utc = utc_now_iso()

    if do_freeze:
        registry_rows = parse_registry_rows(REGISTRY_CSV)
        rows = build_hash_rows(registry_rows)
        write_baseline_csv(BASELINE_CSV, rows)
        manifest = render_manifest_md(generated_utc=generated_utc, git_sha=git_head_sha(ROOT))
        MANIFEST_MD.write_text(manifest, encoding="utf-8")

    baseline = read_baseline_csv(BASELINE_CSV)
    baseline_rows, missing_paths, mismatches = compare_to_baseline(baseline)

    if do_check:
        check_text = render_check_md(
            generated_utc=generated_utc,
            baseline_rows=baseline_rows,
            missing_paths=missing_paths,
            mismatches=mismatches,
        )
        CHECK_MD.write_text(check_text, encoding="utf-8")

    if missing_paths > 0 or mismatches:
        tracked_modified, untracked_entries = git_porcelain_counts(ROOT)
        rel_paths = [base_row.path for base_row, _live_row in mismatches]
        numstats = git_numstat_for_paths(ROOT, rel_paths)
        blocker_text = render_blocker_md(
            generated_utc=generated_utc,
            git_sha=git_head_sha(ROOT),
            mismatches=mismatches,
            tracked_modified=tracked_modified,
            untracked_entries=untracked_entries,
            numstats=numstats,
        )
        BLOCKER_MD.write_text(blocker_text, encoding="utf-8")
    else:
        # If a previous run wrote a blocker file, remove it once the guardrails check is clean.
        # This prevents stale "hard stop" artifacts from persisting after the operator fixes drift.
        try:
            if BLOCKER_MD.exists():
                BLOCKER_MD.unlink()
        except Exception:
            pass

    print(
        "guardrails_check "
        f"mode={'freeze+check' if do_freeze else 'check'}; "
        f"baseline_rows={baseline_rows}; "
        f"missing_paths={missing_paths}; "
        f"mismatches={len(mismatches)}"
    )

    # Return non-zero if there are mismatches: makes it safe to use in CI/automation.
    return 0 if (missing_paths == 0 and not mismatches) else 2


if __name__ == "__main__":
    raise SystemExit(main())
