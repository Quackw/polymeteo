#!/usr/bin/env python3
"""Read-only inventory for tracked documentation files.

This is a documentation hygiene tool, not an archive/delete tool. It keeps the
operator-facing docs surface auditable by tracking required governance docs,
document size, age, and review-oriented classes.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "docs_inventory.json"
OUTPUT_CSV = REPORT_DIR / "docs_inventory.csv"
OUTPUT_MD = REPORT_DIR / "docs_inventory.md"

REQUIRED_GOVERNANCE_DOCS = {
    "docs/repo-layout.md",
    "docs/REPO_GOVERNANCE_CONTRACT.md",
    "docs/module-status.md",
    "docs/script-catalog.md",
    "docs/WEATHER_BRAIN_FILTER_POLICY.md",
    "docs/PROJECT_STRUCTURE_MAP.md",
    "docs/CANONICAL_SMOKE_LIST.md",
}
LARGE_DOC_LINES = 500
STALE_DOC_DAYS = 180.0
REVIEWED_LARGE_DOCS = {
    "docs/HANDOFF_CURRENT.md",
}


@dataclass(frozen=True)
class DocsInventoryRow:
    path: str
    category: str
    size_bytes: int
    loc: int
    age_days: float
    recommended_action: str
    note: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def git_ls_files(*, root: Path = ROOT) -> list[str]:
    result = subprocess.run(["git", "ls-files"], cwd=root, check=True, text=True, capture_output=True)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def tracked_doc_paths(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    tracked = list(tracked_files) if tracked_files is not None else git_ls_files(root=root)
    return sorted(path for path in tracked if path.startswith("docs/") and Path(path).suffix.lower() == ".md")


def category_for(path: str) -> str:
    name = Path(path).name.lower()
    if path in REQUIRED_GOVERNANCE_DOCS:
        return "governance"
    if path.startswith("docs/archive/"):
        return "archive"
    if path.startswith("docs/research/"):
        return "research"
    if "runbook" in name or "operations" in name or "server" in name:
        return "runbook"
    if "policy" in name or "contract" in name or "manifest" in name:
        return "policy_or_contract"
    if "plan" in name or "roadmap" in name:
        return "plan"
    if "audit" in name or "review" in name:
        return "audit_or_review"
    return "general"


def recommended_action_for(*, path: str, category: str, loc: int, age_days: float) -> tuple[str, str]:
    if category == "governance":
        return ("keep_governance", "required governance doc")
    if category == "archive":
        return ("keep_archive", "archived documentation; do not move without history review")
    if loc >= LARGE_DOC_LINES and path in REVIEWED_LARGE_DOCS:
        return (
            "keep_reviewed_large_doc",
            "current handoff source of truth; keep until a deliberate handoff compaction",
        )
    if loc >= LARGE_DOC_LINES:
        return ("review_large_doc", "large documentation file; consider splitting only after owner review")
    if age_days >= STALE_DOC_DAYS and category not in {"governance", "archive"}:
        return ("review_stale_doc", "older documentation; verify still current before relying on it")
    return ("keep_current_doc", "tracked documentation")


def iter_docs(root: Path = ROOT, *, now: datetime | None = None, tracked_files: Sequence[str] | None = None) -> Iterable[DocsInventoryRow]:
    now_dt = now or utc_now()
    rows: list[DocsInventoryRow] = []
    for path in tracked_doc_paths(root, tracked_files=tracked_files):
        file_path = root / path
        try:
            stat = file_path.stat()
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        loc = len(text.splitlines())
        age_days = (now_dt - datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)).total_seconds() / 86400
        category = category_for(path)
        action, note = recommended_action_for(path=path, category=category, loc=loc, age_days=age_days)
        rows.append(
            DocsInventoryRow(
                path=path,
                category=category,
                size_bytes=stat.st_size,
                loc=loc,
                age_days=round(age_days, 2),
                recommended_action=action,
                note=note,
            )
        )
    return rows


def build_inventory(
    root: Path = ROOT,
    *,
    now: datetime | None = None,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    rows = list(iter_docs(root, now=now, tracked_files=tracked_files))
    present_paths = {row.path for row in rows}
    missing_governance = sorted(REQUIRED_GOVERNANCE_DOCS - present_paths)
    by_category = Counter(row.category for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    largest_docs = sorted(rows, key=lambda row: (row.loc, row.size_bytes, row.path), reverse=True)[:20]
    return {
        "schema_version": 1,
        "generated_at_utc": (now or utc_now()).replace(microsecond=0).isoformat(),
        "mode": "docs_inventory",
        "read_only": True,
        "summary": {
            "docs": len(rows),
            "total_doc_loc": sum(row.loc for row in rows),
            "total_doc_size_bytes": sum(row.size_bytes for row in rows),
            "governance_missing": missing_governance,
            "large_doc_review_rows": int(by_action.get("review_large_doc") or 0),
            "stale_doc_review_rows": int(by_action.get("review_stale_doc") or 0),
            "reviewed_large_doc_rows": int(by_action.get("keep_reviewed_large_doc") or 0),
            "archive_doc_rows": int(by_category.get("archive") or 0),
            "by_category": dict(sorted(by_category.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "largest_docs": [
                {
                    "path": row.path,
                    "loc": row.loc,
                    "size_bytes": row.size_bytes,
                    "category": row.category,
                    "recommended_action": row.recommended_action,
                }
                for row in largest_docs
            ],
            "next_action": (
                "restore required governance docs"
                if missing_governance
                else "review large/stale docs in small batches; do not delete from inventory alone"
            ),
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_governance_gap: bool) -> int:
    if not fail_on_governance_gap:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if summary_map.get("governance_missing") else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = ["path", "category", "size_bytes", "loc", "age_days", "recommended_action", "note"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Docs Inventory",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Docs: `{summary_map.get('docs')}`",
        f"- Total doc LOC: `{summary_map.get('total_doc_loc')}`",
        f"- Total doc size bytes: `{summary_map.get('total_doc_size_bytes')}`",
        f"- Governance missing: `{summary_map.get('governance_missing')}`",
        f"- Large doc review rows: `{summary_map.get('large_doc_review_rows')}`",
        f"- Stale doc review rows: `{summary_map.get('stale_doc_review_rows')}`",
        f"- Reviewed large doc rows: `{summary_map.get('reviewed_large_doc_rows')}`",
        f"- Archive doc rows: `{summary_map.get('archive_doc_rows')}`",
        f"- By category: `{summary_map.get('by_category')}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Largest Docs",
        "",
    ]
    largest_docs = [row for row in summary_map.get("largest_docs", []) if isinstance(row, Mapping)]
    if largest_docs:
        for row in largest_docs:
            lines.append(
                f"- `{row.get('path')}` loc={row.get('loc')} size={row.get('size_bytes')} "
                f"category={row.get('category')} action={row.get('recommended_action')}"
            )
    else:
        lines.append("- No docs detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-governance-gap",
        action="store_true",
        help="Return non-zero when required governance docs are missing.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_inventory()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "docs_inventory "
        f"docs={summary['docs']} "
        f"total_doc_loc={summary['total_doc_loc']} "
        f"large_doc_review_rows={summary['large_doc_review_rows']} "
        f"stale_doc_review_rows={summary['stale_doc_review_rows']} "
        f"reviewed_large_doc_rows={summary['reviewed_large_doc_rows']} "
        f"archive_doc_rows={summary['archive_doc_rows']} "
        f"governance_missing={summary['governance_missing']}"
    )
    return exit_code_for(payload, fail_on_governance_gap=args.fail_on_governance_gap)


if __name__ == "__main__":
    raise SystemExit(main())
