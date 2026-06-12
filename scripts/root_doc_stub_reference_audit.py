#!/usr/bin/env python3
from __future__ import annotations

"""Audit root markdown compatibility stubs and their remaining in-repo consumers.

This is a read-only governance report. It does not move or delete files.
"""

import csv
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
REPORT_MD = REPORT_DIR / "root_doc_stub_reference_audit.md"
REPORT_CSV = REPORT_DIR / "root_doc_stub_reference_audit.csv"
REPORT_JSON = REPORT_DIR / "root_doc_stub_reference_audit.json"

CANONICAL_RE = re.compile(r"Canonical location:\s*(.+?)\s*$")


@dataclass(frozen=True)
class StubRow:
    stub_path: str
    canonical_path: str
    canonical_exists: bool
    non_doc_ref_count: int
    doc_ref_count: int
    reference_paths: list[str]
    status: str
    next_action: str


def _git_ls_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _extract_canonical_path(text: str) -> str | None:
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "# Moved":
        return None
    for line in lines[1:5]:
        match = CANONICAL_RE.search(line.strip())
        if not match:
            continue
        raw = match.group(1).strip().strip(".")
        if raw.startswith("`") and raw.endswith("`"):
            return raw.strip("`")
        md_link = re.match(r"\[(.+?)\]\((.+?)\)$", raw)
        if md_link:
            target = md_link.group(2).strip()
            if target.startswith("/"):
                try:
                    return str(Path(target).relative_to(ROOT))
                except ValueError:
                    return target
            return target
        return raw
    return None


def _root_doc_stubs(tracked_files: Iterable[str]) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for rel_path in sorted(tracked_files):
        if "/" in rel_path or not rel_path.endswith(".md"):
            continue
        file_path = ROOT / rel_path
        if not file_path.exists():
            continue
        canonical = _extract_canonical_path(file_path.read_text(encoding="utf-8"))
        if canonical:
            rows.append((rel_path, canonical))
    return rows


def _find_reference_paths(stub_name: str, tracked_files: Iterable[str]) -> list[str]:
    refs: list[str] = []
    needle = stub_name
    for rel_path in tracked_files:
        if rel_path == stub_name:
            continue
        file_path = ROOT / rel_path
        if not file_path.exists() or not file_path.is_file():
            continue
        try:
            text = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if needle in text:
            refs.append(rel_path)
    return sorted(set(refs))


def build_rows(root: Path = ROOT) -> list[StubRow]:
    tracked_files = _git_ls_files() if root == ROOT else [
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
    ]
    rows: list[StubRow] = []
    for stub_path, canonical_path in _root_doc_stubs(tracked_files):
        reference_paths = _find_reference_paths(stub_path, tracked_files)
        doc_refs = [path for path in reference_paths if path.endswith(".md") or path.startswith("docs/")]
        non_doc_refs = [path for path in reference_paths if path not in doc_refs]
        canonical_exists = (root / canonical_path).exists()
        if not canonical_exists:
            status = "broken_stub"
            next_action = "restore canonical target or fix stub path"
        elif non_doc_refs:
            status = "keep_compat"
            next_action = "retain stub until non-doc consumers migrate"
        else:
            status = "retire_review_candidate"
            next_action = "eligible for controlled retirement review after manual link/path audit"
        rows.append(
            StubRow(
                stub_path=stub_path,
                canonical_path=canonical_path,
                canonical_exists=canonical_exists,
                non_doc_ref_count=len(non_doc_refs),
                doc_ref_count=len(doc_refs),
                reference_paths=reference_paths,
                status=status,
                next_action=next_action,
            )
        )
    return rows


def write_reports(rows: list[StubRow]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "stub_path",
                "canonical_path",
                "canonical_exists",
                "non_doc_ref_count",
                "doc_ref_count",
                "status",
                "next_action",
                "reference_paths",
            ],
        )
        writer.writeheader()
        for row in rows:
            payload = row.__dict__.copy()
            payload["reference_paths"] = ";".join(row.reference_paths)
            writer.writerow(payload)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "stub_count": len(rows),
        "status_counts": {
            status: sum(1 for row in rows if row.status == status)
            for status in sorted({row.status for row in rows})
        },
        "retire_review_candidates": [row.stub_path for row in rows if row.status == "retire_review_candidate"],
        "keep_compat": [row.stub_path for row in rows if row.status == "keep_compat"],
        "broken_stub": [row.stub_path for row in rows if row.status == "broken_stub"],
    }
    REPORT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# Root Doc Stub Reference Audit",
        "",
        f"- Generated UTC: `{summary['generated_at_utc']}`",
        f"- Root markdown compatibility stubs: `{len(rows)}`",
        "",
        "## Status Counts",
        "",
    ]
    for status, count in summary["status_counts"].items():
        lines.append(f"- `{status}`: `{count}`")
    lines.extend(["", "## Stub Rows", ""])
    for row in rows:
        lines.append(
            f"- `{row.stub_path}` -> `{row.canonical_path}` | status=`{row.status}` | "
            f"non_doc_refs=`{row.non_doc_ref_count}` | doc_refs=`{row.doc_ref_count}`"
        )
        if row.reference_paths:
            lines.append(f"  - refs: {', '.join(row.reference_paths)}")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rows = build_rows()
    write_reports(rows)
    print(f"stub_count={len(rows)}")
    print(
        "status_counts="
        + json.dumps(
            {status: sum(1 for row in rows if row.status == status) for status in sorted({row.status for row in rows})},
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    print(f"report={REPORT_MD}")
    print(f"csv={REPORT_CSV}")
    print(f"json={REPORT_JSON}")
    if any(row.status == "broken_stub" for row in rows):
        print("ERROR: broken root doc stub detected")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
