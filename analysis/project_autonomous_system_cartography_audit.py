# ARCH_TAG: analysis

from __future__ import annotations

import sys
import csv
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"

MODULE_MAP_MD = REPORTS_DIR / "system_module_map.md"
STALE_AUDIT_CSV = REPORTS_DIR / "stale_artifact_audit.csv"
CODE_MESS_MD = REPORTS_DIR / "code_mess_inventory.md"
ARCHIVE_CANDIDATES_MD = REPORTS_DIR / "safe_archive_candidates.md"


ARCH_TAG_RE = re.compile("^\\s*(?:#\\s*)?ARCH_TAG:\\s*(?P<tag>[a-zA-Z0-9_-]+)\\s*$")
ARCH_ROLE_RE = re.compile("^\\s*(?:#\\s*)?ARCH_ROLE:\\s*(?P<role>.+?)\\s*$")

STATUS_EXCLUDE_PREFIXES: Tuple[str, ...] = (
    "reports/",
    "data/",
    "data-passive/",
    "local_artifacts/",
    "logs/",
    "logs-passive/",
    "runtime/",
    "runtime-passive/",
    ".venv",
    ".git/",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def safe_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except Exception:
        return default


def read_head_lines(path: Path, max_lines: int = 25) -> List[str]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            lines: List[str] = []
            for _ in range(max_lines):
                line = handle.readline()
                if not line:
                    break
                lines.append(line.rstrip("\n"))
            return lines
    except Exception:
        return []


@dataclass(frozen=True)
class ModuleInfo:
    rel_path: str
    arch_tag: str
    arch_role: str


def scan_modules(root: Path) -> List[ModuleInfo]:
    tracked = git_tracked_paths(root)
    candidates: List[Path] = []

    exclude_prefixes = (
        "reports/",
        "data/",
        "data-passive/",
        "local_artifacts/",
        "logs/",
        "logs-passive/",
        "runtime-passive/",
        ".venv",
        ".git/",
    )

    if tracked:
        for rel in sorted(tracked):
            if not (rel.endswith(".py") or rel.endswith(".sh")):
                continue
            if rel.startswith(exclude_prefixes):
                continue
            path = root / rel
            if path.is_file():
                candidates.append(path)
    else:
        candidates.extend(sorted(root.glob("*.py")))
        candidates.extend(sorted((root / "scripts").glob("*.py")))
        candidates.extend(sorted((root / "scripts").glob("*.sh")))
        candidates.extend(sorted((root / "ops").glob("*.py")))
        candidates = [path for path in candidates if path.is_file()]

    # De-dup in case we merged from multiple sources above.
    candidates = sorted({path.resolve() for path in candidates})

    modules: List[ModuleInfo] = []
    for path in candidates:
        head = read_head_lines(path)
        arch_tag = "unknown"
        arch_role = ""
        for line in head:
            match = ARCH_TAG_RE.match(line)
            if match:
                arch_tag = match.group("tag").strip().lower()
            match = ARCH_ROLE_RE.match(line)
            if match:
                arch_role = match.group("role").strip()
        rel_path = str(path.resolve().relative_to(root.resolve()))
        modules.append(ModuleInfo(rel_path=rel_path, arch_tag=arch_tag, arch_role=arch_role))
    modules.sort(key=lambda item: (item.arch_tag, item.rel_path))
    return modules


def render_module_map(modules: Sequence[ModuleInfo], generated_at: datetime) -> str:
    lines: List[str] = []
    lines.append("# System Module Map (Autonomous Night)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(generated_at)}`")
    lines.append("- Source: tag scan across git-tracked `*.py` / `*.sh` (excludes `data/` and `reports/`).")
    lines.append("")
    by_tag: Dict[str, List[ModuleInfo]] = {}
    for module in modules:
        by_tag.setdefault(module.arch_tag, []).append(module)

    lines.append("## By Architecture Tag")
    lines.append("")
    for tag in sorted(by_tag.keys()):
        lines.append(f"### `{tag}`")
        lines.append("")
        for module in by_tag[tag]:
            role = f" — {module.arch_role}" if module.arch_role else ""
            lines.append(f"- `{module.rel_path}`{role}")
        lines.append("")

    untagged = [m for m in modules if m.arch_tag == "unknown"]
    if untagged:
        lines.append("## Notes")
        lines.append("")
        lines.append(f"- Untagged modules found: `{len(untagged)}` (consider adding `# ARCH_TAG:` and `# ARCH_ROLE:`).")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def classify_report_file(path: Path) -> str:
    name = path.name.lower()
    if name.endswith((".csv", ".tsv")):
        return "table"
    if name.endswith((".json", ".jsonl")):
        return "json"
    if name.endswith((".md", ".txt")):
        return "report"
    if name.endswith((".png", ".jpg", ".jpeg")):
        return "image"
    return "other"


def artifact_recommendation(*, category: str, age_days: float, path: Path) -> str:
    name = path.name.lower()
    if name.endswith((".bak", ".tmp")) or name.startswith("tmp_"):
        return "safe_to_archive"
    if "baseline_hashes" in name or "guardrails_check" in name or "execution_manifest" in name:
        return "active"
    if category == "image":
        return "active"
    if age_days >= 45:
        return "safe_to_archive"
    if age_days >= 14 and category in {"report", "table", "json"}:
        return "needs_owner_review"
    return "active"


def staleness_band(age_days: float) -> str:
    if age_days < 1:
        return "fresh_<1d"
    if age_days < 7:
        return "recent_1_7d"
    if age_days < 30:
        return "stale_7_30d"
    return "ancient_30d_plus"


def stale_candidate(category: str, age_days: float, path: Path) -> bool:
    name = path.name.lower()
    if name.endswith((".png", ".jpg", ".jpeg")):
        return False
    if "baseline_hashes" in name or "guardrails_check" in name or "execution_manifest" in name:
        return False
    if category in {"report", "table", "json"} and age_days >= 14:
        return True
    if age_days >= 45:
        return True
    return False


def build_stale_audit(rows_dir: Path, now: datetime) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for path in sorted(rows_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        rel = str(path.relative_to(ROOT))
        stat = path.stat()
        age_days = max(0.0, (now.timestamp() - stat.st_mtime) / 86400.0)
        category = classify_report_file(path)
        rows.append(
            {
                "path": rel,
                "category": category,
                "age_days": round(age_days, 2),
                "bytes": stat.st_size,
                "updated_at_utc": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "staleness_band": staleness_band(age_days),
                "stale_candidate": "yes" if stale_candidate(category, age_days, path) else "no",
                "recommendation": artifact_recommendation(category=category, age_days=age_days, path=path),
            }
        )
    return rows


def write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def render_code_mess(modules: Sequence[ModuleInfo], generated_at: datetime) -> str:
    unknown = [m for m in modules if m.arch_tag == "unknown"]
    parked = [m for m in modules if m.arch_tag == "parked"]
    legacy = [m for m in modules if m.arch_tag == "legacy"]

    lines = [
        "# Code Mess Inventory (Autonomous Night)",
        "",
        f"- Generated at (UTC): `{iso(generated_at)}`",
        "",
        "## Findings",
        "",
        f"- Untagged (`ARCH_TAG` missing): `{len(unknown)}`",
        f"- Parked modules: `{len(parked)}`",
        f"- Legacy modules: `{len(legacy)}`",
        "",
        "## Untagged Modules",
        "",
    ]
    if unknown:
        for module in unknown:
            lines.append(f"- `{module.rel_path}`")
    else:
        lines.append("_none_")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_archive_candidates(stale_rows: Sequence[Dict[str, object]], generated_at: datetime) -> str:
    candidates = [row for row in stale_rows if row.get("recommendation") in {"safe_to_archive", "needs_owner_review"}]
    candidates.sort(key=lambda row: (str(row.get("recommendation")), -float(row.get("age_days") or 0.0)))

    lines = [
        "# Safe Archive Candidates (Autonomous Night)",
        "",
        f"- Generated at (UTC): `{iso(generated_at)}`",
        "- Rule: do not delete automatically; this is a review list.",
        "",
        "| Recommendation | Path | Age (days) | Bytes |",
        "| --- | --- | --- | --- |",
    ]
    if not candidates:
        lines.append("| _none_ |  |  |  |")
        lines.append("")
        return "\n".join(lines)

    for row in candidates[:250]:
        lines.append(
            f"| {row.get('recommendation')} | `{row.get('path')}` | {row.get('age_days')} | {row.get('bytes')} |"
        )
    if len(candidates) > 250:
        lines.append("")
        lines.append(f"_Truncated to first 250; total `{len(candidates)}` candidates._")
    lines.append("")
    return "\n".join(lines)


def git_tracked_paths(root: Path) -> Optional[set[str]]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(root),
            check=True,
            capture_output=True,
        )
        raw = result.stdout.decode("utf-8", errors="replace")
        return {p for p in raw.split("\x00") if p}
    except Exception:
        return None


def git_status_porcelain(root: Path) -> List[str]:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z"],
            cwd=str(root),
            check=True,
            capture_output=True,
        )
        raw = result.stdout.decode("utf-8", errors="replace")
        return [line for line in raw.split("\x00") if line]
    except Exception:
        return []


@dataclass(frozen=True)
class StatusRow:
    status: str
    path: str


def parse_status_rows(lines: Sequence[str]) -> List[StatusRow]:
    rows: List[StatusRow] = []
    for line in lines:
        if len(line) < 4:
            continue
        status = line[:2]
        path = line[3:].strip()
        if not path:
            continue
        # Handle rename rows like: "R  old -> new"
        if " -> " in path:
            _, new_path = path.split(" -> ", 1)
            path = new_path.strip()
        rows.append(StatusRow(status=status, path=path))
    return rows


def should_exclude_status_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return normalized.startswith(STATUS_EXCLUDE_PREFIXES)


def build_workspace_junk_candidates(root: Path, now: datetime) -> List[Dict[str, object]]:
    tracked = git_tracked_paths(root)
    patterns = [
        "tmp_*",
        "*.bak",
        "*.bak_*",
        "*.old",
        "*.orig",
    ]
    junk_paths: List[Path] = []
    for pattern in patterns:
        junk_paths.extend(sorted(root.glob(pattern)))

    rows: List[Dict[str, object]] = []
    for path in junk_paths:
        if not path.is_file():
            continue
        rel = str(path.relative_to(root))
        stat = path.stat()
        age_days = max(0.0, (now.timestamp() - stat.st_mtime) / 86400.0)
        is_tracked = (rel in tracked) if tracked is not None else None
        recommendation = "safe_to_archive" if (is_tracked is False or is_tracked is None) else "needs_owner_review"
        rows.append(
            {
                "recommendation": recommendation,
                "path": rel,
                "age_days": round(age_days, 2),
                "bytes": stat.st_size,
                "tracked": "yes" if is_tracked else ("no" if is_tracked is False else "unknown"),
            }
        )
    rows.sort(key=lambda row: (str(row.get("recommendation")), -float(row.get("age_days") or 0.0), str(row.get("path"))))
    return rows


def render_working_tree_drift(root: Path, generated_at: datetime) -> str:
    lines = [
        "## Working Tree Drift (Non-Invasive)",
        "",
        "- Source: `git status --porcelain=v1`.",
        "- Note: this is *not* a recommendation to delete; it highlights unreviewed local drift that can hide protected-file edits.",
        "",
    ]
    status_lines = git_status_porcelain(root)
    if not status_lines:
        lines.append("_No git status data available._")
        lines.append("")
        return "\n".join(lines)

    rows = [row for row in parse_status_rows(status_lines) if not should_exclude_status_path(row.path)]
    tracked_changed = [row for row in rows if row.status != "??"]
    untracked = [row for row in rows if row.status == "??"]

    lines.append(f"- Tracked changes (outside excluded dirs): `{len(tracked_changed)}`")
    lines.append(f"- Untracked entries (outside excluded dirs): `{len(untracked)}`")
    lines.append("")

    if untracked:
        lines.append("### Untracked (Needs Owner Review)")
        lines.append("")
        lines.append("| Recommendation | Path | Notes |")
        lines.append("| --- | --- | --- |")
        for row in untracked[:200]:
            notes = "untracked directory" if row.path.endswith("/") else "untracked file"
            lines.append(f"| needs_owner_review | `{row.path}` | {notes} |")
        if len(untracked) > 200:
            lines.append("")
            lines.append(f"_Truncated to first 200; total `{len(untracked)}` untracked entries._")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    now = utc_now()
    modules = scan_modules(ROOT)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    MODULE_MAP_MD.write_text(render_module_map(modules, now), encoding="utf-8")

    stale_rows = build_stale_audit(REPORTS_DIR, now)
    write_csv(
        STALE_AUDIT_CSV,
        fieldnames=["path", "category", "age_days", "bytes", "updated_at_utc", "staleness_band", "stale_candidate", "recommendation"],
        rows=stale_rows,
    )

    CODE_MESS_MD.write_text(render_code_mess(modules, now), encoding="utf-8")
    archive_md = render_archive_candidates(stale_rows, now)
    workspace_junk = build_workspace_junk_candidates(ROOT, now)
    if workspace_junk:
        archive_md = (
            archive_md.rstrip()
            + "\n"
            + "## Workspace Junk Candidates\n\n"
            + "| Recommendation | Path | Age (days) | Bytes | Tracked | |\n"
        )
        # Fix header formatting (no trailing column)
        archive_md = archive_md.replace("| Recommendation | Path | Age (days) | Bytes | Tracked | |", "| Recommendation | Path | Age (days) | Bytes | Tracked |")
        archive_md += "| --- | --- | --- | --- | --- |\n"
        for row in workspace_junk[:200]:
            archive_md += (
                f"| {row.get('recommendation')} | `{row.get('path')}` | {row.get('age_days')} | {row.get('bytes')} | {row.get('tracked')} |\n"
            )
        if len(workspace_junk) > 200:
            archive_md += f"\n_Truncated to first 200; total `{len(workspace_junk)}` workspace candidates._\n"
        archive_md += "\n"

    drift_md = render_working_tree_drift(ROOT, now)
    if drift_md.strip():
        archive_md = archive_md.rstrip() + "\n" + drift_md.rstrip() + "\n"

    ARCHIVE_CANDIDATES_MD.write_text(archive_md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
