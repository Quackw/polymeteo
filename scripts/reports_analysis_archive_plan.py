#!/usr/bin/env python3
"""Dry-run archive plan for reports/analysis artifacts.

This planner consumes the reports inventory policy and writes a proposed move
plan. It never moves, deletes, or rewrites source report files.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import reports_analysis_inventory as inventory

REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "reports_analysis_archive_plan.json"
OUTPUT_CSV = REPORT_DIR / "reports_analysis_archive_plan.csv"
OUTPUT_MD = REPORT_DIR / "reports_analysis_archive_plan.md"

PLANNED_ACTIONS = {"archive_candidate", "review_for_archive", "review_large_file"}


@dataclass(frozen=True)
class ArchivePlanRow:
    source_path: str
    proposed_destination: str
    size_bytes: int
    age_days: float
    retention_class: str
    inventory_action: str
    move_ready: bool
    reason: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def archive_destination(relative_path: str) -> str:
    safe_path = relative_path.strip("/")
    if not safe_path:
        return "archive/unknown"
    top = safe_path.split("/", 1)[0] if "/" in safe_path else "root"
    return f"archive/{top}/{safe_path}"


def plan_row(row: Mapping[str, object]) -> ArchivePlanRow | None:
    action = str(row.get("recommended_action") or "")
    if action not in PLANNED_ACTIONS:
        return None
    source_path = str(row.get("path") or "")
    move_ready = action == "archive_candidate"
    if action == "archive_candidate":
        reason = "ready_for_archive_by_retention_policy"
    elif action == "review_for_archive":
        reason = "operator_review_required_before_archive"
    else:
        reason = "large_file_review_required_before_archive"
    return ArchivePlanRow(
        source_path=source_path,
        proposed_destination=archive_destination(source_path),
        size_bytes=int(row.get("size_bytes") or 0),
        age_days=float(row.get("age_days") or 0.0),
        retention_class=str(row.get("retention_class") or ""),
        inventory_action=action,
        move_ready=move_ready,
        reason=reason,
    )


def build_archive_plan(root: Path = ROOT, *, now: datetime | None = None) -> dict[str, object]:
    inventory_payload = inventory.build_inventory(root, now=now)
    rows = [row for row in inventory_payload.get("rows", []) if isinstance(row, Mapping)]
    plan_rows = [planned for row in rows if (planned := plan_row(row)) is not None]
    by_action = Counter(row.inventory_action for row in plan_rows)
    move_ready_rows = [row for row in plan_rows if row.move_ready]
    return {
        "schema_version": 1,
        "generated_at_utc": (now or utc_now()).replace(microsecond=0).isoformat(),
        "mode": "reports_analysis_archive_plan",
        "dry_run": True,
        "source_inventory_mode": inventory_payload.get("mode"),
        "summary": {
            "planned_rows": len(plan_rows),
            "move_ready_rows": len(move_ready_rows),
            "review_required_rows": len(plan_rows) - len(move_ready_rows),
            "planned_size_bytes": sum(row.size_bytes for row in plan_rows),
            "move_ready_size_bytes": sum(row.size_bytes for row in move_ready_rows),
            "by_inventory_action": dict(sorted(by_action.items())),
            "next_action": "review plan; only add a separate apply tool after consumer checks pass",
        },
        "rows": [asdict(row) for row in plan_rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_move_ready: bool) -> int:
    if not fail_on_move_ready:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("move_ready_rows") or 0) else 0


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
                "source_path",
                "proposed_destination",
                "size_bytes",
                "age_days",
                "retention_class",
                "inventory_action",
                "move_ready",
                "reason",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Reports Analysis Archive Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Planned rows: `{summary_map.get('planned_rows')}`",
        f"- Move-ready rows: `{summary_map.get('move_ready_rows')}`",
        f"- Review-required rows: `{summary_map.get('review_required_rows')}`",
        f"- Planned size bytes: `{summary_map.get('planned_size_bytes')}`",
        f"- By inventory action: `{summary_map.get('by_inventory_action')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## First Planned Rows",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- `{row.get('source_path')}` -> `{row.get('proposed_destination')}` "
                f"move_ready={row.get('move_ready')} reason={row.get('reason')}"
            )
    else:
        lines.append("- No planned archive moves.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing plan outputs.")
    parser.add_argument(
        "--fail-on-move-ready",
        action="store_true",
        help="Return non-zero when archive rows are ready to move by retention policy.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_archive_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "reports_analysis_archive_plan "
        f"planned_rows={summary['planned_rows']} "
        f"move_ready_rows={summary['move_ready_rows']} "
        f"review_required_rows={summary['review_required_rows']}"
    )
    return exit_code_for(payload, fail_on_move_ready=args.fail_on_move_ready)


if __name__ == "__main__":
    raise SystemExit(main())
