#!/usr/bin/env python3
"""Dry-run/apply helper for reports/analysis archive plans.

By default this tool is read-only. It only moves rows that the archive plan
already marks as move-ready, and `--execute` must be supplied explicitly.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import reports_analysis_archive_plan as archive_plan


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "reports_analysis_archive_apply.json"
OUTPUT_CSV = REPORT_DIR / "reports_analysis_archive_apply.csv"
OUTPUT_MD = REPORT_DIR / "reports_analysis_archive_apply.md"


@dataclass(frozen=True)
class ArchiveApplyRow:
    source_path: str
    proposed_destination: str
    move_ready: bool
    applied: bool
    status: str
    reason: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_relative(path_text: object) -> Path:
    text = str(path_text or "").strip().lstrip("/")
    return Path(text)


def safe_report_path(root: Path, relative_path: Path) -> Path:
    base = (root / "reports" / "analysis").resolve()
    target = (base / relative_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"path escapes reports/analysis: {relative_path}")
    return target


def build_apply_rows(
    root: Path = ROOT,
    *,
    execute: bool = False,
    now: datetime | None = None,
) -> dict[str, object]:
    plan = archive_plan.build_archive_plan(root, now=now)
    rows = [row for row in plan.get("rows", []) if isinstance(row, Mapping)]
    output_rows: list[ArchiveApplyRow] = []
    for row in rows:
        source_rel = normalize_relative(row.get("source_path"))
        dest_rel = normalize_relative(row.get("proposed_destination"))
        move_ready = bool(row.get("move_ready"))
        source_path = safe_report_path(root, source_rel)
        dest_path = safe_report_path(root, dest_rel)

        applied = False
        if not move_ready:
            status = "skipped_not_move_ready"
            reason = str(row.get("reason") or "archive plan did not mark row move-ready")
        elif not source_path.exists():
            status = "skipped_missing_source"
            reason = "source report does not exist"
        elif dest_path.exists():
            status = "skipped_destination_exists"
            reason = "destination already exists; refusing to overwrite"
        elif not execute:
            status = "dry_run_ready"
            reason = "would move with --execute"
        else:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_path), str(dest_path))
            applied = True
            status = "moved"
            reason = "moved by explicit --execute"

        output_rows.append(
            ArchiveApplyRow(
                source_path=str(source_rel),
                proposed_destination=str(dest_rel),
                move_ready=move_ready,
                applied=applied,
                status=status,
                reason=reason,
            )
        )

    moved_rows = [row for row in output_rows if row.applied]
    ready_rows = [row for row in output_rows if row.status == "dry_run_ready"]
    return {
        "schema_version": 1,
        "generated_at_utc": (now or utc_now()).replace(microsecond=0).isoformat(),
        "mode": "reports_analysis_archive_apply",
        "execute": execute,
        "source_plan_mode": plan.get("mode"),
        "summary": {
            "planned_rows": len(output_rows),
            "move_ready_rows": sum(1 for row in output_rows if row.move_ready),
            "dry_run_ready_rows": len(ready_rows),
            "applied_rows": len(moved_rows),
            "skipped_rows": len(output_rows) - len(moved_rows),
            "next_action": (
                "inspect moved rows and rerun inventory"
                if moved_rows
                else "no files moved; review dry_run_ready rows before explicit --execute"
            ),
        },
        "rows": [asdict(row) for row in output_rows],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = ["source_path", "proposed_destination", "move_ready", "applied", "status", "reason"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Reports Analysis Archive Apply",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Execute: `{payload.get('execute')}`",
        f"- Planned rows: `{summary_map.get('planned_rows')}`",
        f"- Move-ready rows: `{summary_map.get('move_ready_rows')}`",
        f"- Dry-run ready rows: `{summary_map.get('dry_run_ready_rows')}`",
        f"- Applied rows: `{summary_map.get('applied_rows')}`",
        f"- Skipped rows: `{summary_map.get('skipped_rows')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Rows",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- `{row.get('source_path')}` -> `{row.get('proposed_destination')}` "
                f"status={row.get('status')} reason={row.get('reason')}"
            )
    else:
        lines.append("- No archive rows.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def exit_code_for(payload: Mapping[str, object], *, fail_on_ready: bool) -> int:
    if not fail_on_ready:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("dry_run_ready_rows") or 0) else 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Actually move move-ready rows.")
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing apply outputs.")
    parser.add_argument(
        "--fail-on-ready",
        action="store_true",
        help="Return non-zero when dry-run rows are ready to move.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_apply_rows(execute=args.execute)
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "reports_analysis_archive_apply "
        f"execute={payload['execute']} "
        f"planned_rows={summary['planned_rows']} "
        f"move_ready_rows={summary['move_ready_rows']} "
        f"dry_run_ready_rows={summary['dry_run_ready_rows']} "
        f"applied_rows={summary['applied_rows']} "
        f"skipped_rows={summary['skipped_rows']}"
    )
    return exit_code_for(payload, fail_on_ready=args.fail_on_ready)


if __name__ == "__main__":
    raise SystemExit(main())
