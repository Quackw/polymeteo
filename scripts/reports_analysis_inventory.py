#!/usr/bin/env python3
"""Read-only inventory for generated reports/analysis artifacts.

The tool classifies report files for future retention work. It does not delete,
archive, move, or rewrite existing reports.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "reports_analysis_inventory.json"
OUTPUT_CSV = REPORT_DIR / "reports_analysis_inventory.csv"
OUTPUT_MD = REPORT_DIR / "reports_analysis_inventory.md"
LARGE_FILE_REVIEW_SIZE_BYTES = 50 * 1024 * 1024
LARGE_FILE_REVIEW_AGE_DAYS = 14.0

GOVERNANCE_FILES = {
    "README.md",
    "manifest.csv",
    "current/.gitkeep",
    "archive/.gitkeep",
    "metoffice_quota_assessment.md",
    "source_repair_status_2026-04-28.md",
}
REQUIRED_GOVERNANCE_FILES = {
    "README.md",
    "manifest.csv",
    "current/.gitkeep",
    "archive/.gitkeep",
}
MANIFEST_PATH = REPORT_DIR / "manifest.csv"


@dataclass(frozen=True)
class ReportInventoryRow:
    path: str
    size_bytes: int
    age_days: float
    extension: str
    report_type: str
    retention_class: str
    recommended_action: str
    note: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def report_type_for(path: Path) -> str:
    name = path.name.lower()
    if path.suffix.lower() == ".csv":
        return "tabular_report"
    if path.suffix.lower() == ".json":
        return "json_board_or_report"
    if path.suffix.lower() == ".jsonl":
        return "append_log_or_history"
    if path.suffix.lower() == ".md":
        return "markdown_report"
    if path.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg"}:
        return "visual_artifact"
    if "manifest" in name:
        return "manifest"
    return "generated_artifact"


def manifest_retention_classes(root: Path = ROOT) -> dict[str, str]:
    manifest_path = MANIFEST_PATH if root == ROOT else root / "reports" / "analysis" / "manifest.csv"
    if not manifest_path.exists():
        return {}
    try:
        with manifest_path.open("r", encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle)
            return {
                str(row.get("filename") or "").strip(): str(row.get("retention_class") or "").strip()
                for row in rows
                if str(row.get("filename") or "").strip()
            }
    except OSError:
        return {}


def retention_for(
    relative_path: str,
    *,
    age_days: float,
    size_bytes: int,
    manifest_retention: Mapping[str, str] | None = None,
) -> tuple[str, str, str]:
    manifest_class = (manifest_retention or {}).get(relative_path)
    if manifest_class == "keep":
        return ("keep", "keep_in_place", "manifest retention keep")
    if relative_path in GOVERNANCE_FILES:
        return ("keep", "keep_in_place", "tracked governance file")
    if relative_path.startswith(("current/", "archive/")):
        return ("keep", "managed_subtree", "managed reports/analysis subtree")
    if age_days >= 90:
        return ("archive", "archive_candidate", "older than 90 days")
    if age_days >= 30:
        return ("90d", "review_for_archive", "older than 30 days")
    if size_bytes >= LARGE_FILE_REVIEW_SIZE_BYTES and age_days >= LARGE_FILE_REVIEW_AGE_DAYS:
        return ("30d", "review_large_file", "large generated artifact")
    if size_bytes >= LARGE_FILE_REVIEW_SIZE_BYTES:
        return ("30d", "retain_recent_large", "recent large generated artifact")
    return ("30d", "retain_recent", "recent generated artifact")


def iter_report_files(root: Path = ROOT, *, now: datetime | None = None) -> Iterable[ReportInventoryRow]:
    base = root / "reports" / "analysis"
    if not base.exists():
        return []
    now_dt = now or utc_now()
    manifest_retention = manifest_retention_classes(root)
    rows: list[ReportInventoryRow] = []
    for path in sorted(item for item in base.rglob("*") if item.is_file()):
        relative_path = str(path.relative_to(base))
        stat = path.stat()
        age_days = (now_dt - datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)).total_seconds() / 86400
        retention_class, action, note = retention_for(
            relative_path,
            age_days=age_days,
            size_bytes=stat.st_size,
            manifest_retention=manifest_retention,
        )
        rows.append(
            ReportInventoryRow(
                path=relative_path,
                size_bytes=stat.st_size,
                age_days=round(age_days, 2),
                extension=path.suffix.lower() or "<none>",
                report_type=report_type_for(path),
                retention_class=retention_class,
                recommended_action=action,
                note=note,
            )
        )
    return rows


def build_inventory(root: Path = ROOT, *, now: datetime | None = None) -> dict[str, object]:
    rows = list(iter_report_files(root, now=now))
    present_paths = {row.path for row in rows}
    missing_governance = sorted(REQUIRED_GOVERNANCE_FILES - present_paths)
    by_retention = Counter(row.retention_class for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    by_type = Counter(row.report_type for row in rows)
    by_extension = Counter(row.extension for row in rows)
    largest_rows = sorted(rows, key=lambda row: (row.size_bytes, row.path), reverse=True)[:20]
    return {
        "schema_version": 1,
        "generated_at_utc": (now or utc_now()).replace(microsecond=0).isoformat(),
        "mode": "reports_analysis_inventory",
        "read_only": True,
        "summary": {
            "files": len(rows),
            "total_size_bytes": sum(row.size_bytes for row in rows),
            "large_file_review_rows": int(by_action.get("review_large_file") or 0),
            "large_recent_rows": int(by_action.get("retain_recent_large") or 0),
            "largest_files": [
                {
                    "path": row.path,
                    "size_bytes": row.size_bytes,
                    "retention_class": row.retention_class,
                    "recommended_action": row.recommended_action,
                }
                for row in largest_rows
            ],
            "by_retention_class": dict(sorted(by_retention.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "by_report_type": dict(sorted(by_type.items())),
            "by_extension": dict(sorted(by_extension.items())),
            "archive_candidates": int(by_action.get("archive_candidate") or 0),
            "governance_missing": missing_governance,
            "next_action": "review archive candidates with a dry-run mover; do not delete directly",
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
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "path",
                "size_bytes",
                "age_days",
                "extension",
                "report_type",
                "retention_class",
                "recommended_action",
                "note",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Reports Analysis Inventory",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Files: `{summary_map.get('files')}`",
        f"- Total size bytes: `{summary_map.get('total_size_bytes')}`",
        f"- Large-file review rows: `{summary_map.get('large_file_review_rows')}`",
        f"- Recent large rows: `{summary_map.get('large_recent_rows')}`",
        f"- By retention class: `{summary_map.get('by_retention_class')}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action')}`",
        f"- Governance missing: `{summary_map.get('governance_missing')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Archive Candidates",
        "",
    ]
    archive_rows = [row for row in rows if row.get("recommended_action") == "archive_candidate"]
    if archive_rows:
        for row in archive_rows[:200]:
            lines.append(f"- `{row.get('path')}` age_days={row.get('age_days')} size={row.get('size_bytes')}")
    else:
        lines.append("- No archive candidates detected.")
    lines.extend(["", "## Largest Files", ""])
    largest_files = [row for row in summary_map.get("largest_files", []) if isinstance(row, Mapping)]
    if largest_files:
        for row in largest_files:
            lines.append(
                f"- `{row.get('path')}` size={row.get('size_bytes')} "
                f"retention={row.get('retention_class')} action={row.get('recommended_action')}"
            )
    else:
        lines.append("- No report files detected.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing inventory outputs.")
    parser.add_argument(
        "--fail-on-governance-gap",
        action="store_true",
        help="Return non-zero when required reports/analysis governance files are missing.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_inventory()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "reports_analysis_inventory "
        f"files={summary['files']} "
        f"total_size_bytes={summary['total_size_bytes']} "
        f"large_file_review_rows={summary['large_file_review_rows']} "
        f"archive_candidates={summary['archive_candidates']} "
        f"governance_missing={summary['governance_missing']} "
        f"by_retention_class={summary['by_retention_class']}"
    )
    return exit_code_for(payload, fail_on_governance_gap=args.fail_on_governance_gap)


if __name__ == "__main__":
    raise SystemExit(main())
