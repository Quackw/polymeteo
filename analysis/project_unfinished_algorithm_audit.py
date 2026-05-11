# ARCH_TAG: analysis

from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
import tokenize
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR

ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"

MD_OUT = REPORTS_DIR / "unfinished_algorithm_audit.md"
CSV_OUT = REPORTS_DIR / "unfinished_algorithm_audit.csv"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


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


EXCLUDE_PREFIXES = (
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


@dataclass(frozen=True)
class Finding:
    kind: str
    path: str
    line: int
    excerpt: str


COMMENT_PATTERNS: Sequence[tuple[str, re.Pattern[str]]] = (
    ("todo", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("fixme", re.compile(r"\bFIXME\b", re.IGNORECASE)),
    ("hack", re.compile(r"\bHACK\b", re.IGNORECASE)),
    ("xxx", re.compile(r"\bXXX\b", re.IGNORECASE)),
    ("wip", re.compile(r"\bWIP\b", re.IGNORECASE)),
    ("tbd", re.compile(r"\bTBD\b", re.IGNORECASE)),
)


def iter_candidate_files(root: Path) -> List[Path]:
    tracked = git_tracked_paths(root)
    if tracked is None:
        candidates = sorted(root.rglob("*.py"))
        return [path for path in candidates if path.is_file()]

    candidates: List[Path] = []
    for rel in sorted(tracked):
        if not rel.endswith(".py"):
            continue
        if rel.startswith(EXCLUDE_PREFIXES):
            continue
        path = root / rel
        if path.is_file():
            candidates.append(path)
    return candidates


def scan_file(path: Path, rel_path: str) -> Iterable[Finding]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    findings: List[Finding] = []
    lines = text.splitlines()

    # Token scan (avoid false positives from string literals / regex patterns).
    try:
        stream = io.StringIO(text)
        for token in tokenize.generate_tokens(stream.readline):
            if token.type == tokenize.NAME and token.string == "NotImplementedError":
                line_no = token.start[0]
                source_line = lines[line_no - 1] if 1 <= line_no <= len(lines) else token.string
                excerpt = source_line.strip()
                if len(excerpt) > 180:
                    excerpt = excerpt[:177] + "..."
                findings.append(Finding(kind="not_implemented", path=rel_path, line=line_no, excerpt=excerpt))
                continue
            if token.type != tokenize.COMMENT:
                continue
            comment = token.string.lstrip("#").strip()
            if not comment:
                continue
            line_no = token.start[0]
            source_line = lines[line_no - 1] if 1 <= line_no <= len(lines) else token.string
            for kind, pattern in COMMENT_PATTERNS:
                if pattern.search(comment) is None:
                    continue
                excerpt = source_line.strip()
                if len(excerpt) > 180:
                    excerpt = excerpt[:177] + "..."
                findings.append(Finding(kind=kind, path=rel_path, line=line_no, excerpt=excerpt))
                break
    except Exception:
        # Tokenization errors should not block report generation.
        pass

    return findings


def write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Finding]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "kind": row.kind,
                    "path": row.path,
                    "line": row.line,
                    "excerpt": row.excerpt,
                }
            )


def render_md(findings: Sequence[Finding], generated_at: datetime) -> str:
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.kind] = counts.get(finding.kind, 0) + 1

    lines: List[str] = []
    lines.append("# Unfinished Algorithm / TODO Audit (Autonomous Night)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(generated_at)}`")
    lines.append("- Scope: git-tracked `*.py` excluding `reports/`, `data/`, `logs/`, venvs.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    if not findings:
        lines.append("- Findings: `0`")
        lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    total = len(findings)
    lines.append(f"- Findings: `{total}`")
    for kind in sorted(counts):
        lines.append(f"  - `{kind}`: `{counts[kind]}`")
    lines.append("")
    lines.append("## Findings")
    lines.append("")
    lines.append("| Kind | File | Line | Excerpt |")
    lines.append("| --- | --- | ---: | --- |")
    for finding in findings[:400]:
        lines.append(f"| `{finding.kind}` | `{finding.path}` | {finding.line} | `{finding.excerpt}` |")
    if len(findings) > 400:
        lines.append("")
        lines.append(f"_Truncated to first 400; total `{len(findings)}` findings._")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    now = utc_now()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    findings: List[Finding] = []
    for path in iter_candidate_files(ROOT):
        rel_path = str(path.resolve().relative_to(ROOT.resolve()))
        if rel_path == "analysis/project_unfinished_algorithm_audit.py":
            continue
        findings.extend(scan_file(path, rel_path))

    # Keep stable ordering for diffs.
    findings.sort(key=lambda row: (row.kind, row.path, row.line))

    write_csv(CSV_OUT, fieldnames=["kind", "path", "line", "excerpt"], rows=findings)
    MD_OUT.write_text(render_md(findings, now), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
