#!/usr/bin/env python3
"""Dry-run review plan for large tracked scripts.

This plan does not move, split, or delete scripts. It turns the large/huge
script counts from ``script_catalog_inventory`` into a ranked queue with the
evidence needed before any future cleanup batch.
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

from scripts import script_catalog_inventory as inventory


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "script_bloat_review_plan.json"
OUTPUT_CSV = REPORT_DIR / "script_bloat_review_plan.csv"
OUTPUT_MD = REPORT_DIR / "script_bloat_review_plan.md"

REVIEWED_LARGE_SCRIPT_FILES = {
    "scripts/source_runtime_repair_worklist_support.py",
    "scripts/thermal_core_candidate_generator.py",
    "scripts/vps_health_board.py",
    "scripts/weather_brain_go_no_go_control_board.py",
    "scripts/weather_brain_paper_trade_simulator.py",
    "scripts/weather_brain_paper_trade_summary.py",
    "scripts/weather_brain_quality_repair_action_support.py",
    "scripts/weather_brain_soft_support_control_board.py",
}


@dataclass(frozen=True)
class ScriptBloatReviewRow:
    path: str
    status: str
    coverage: str
    owner: str
    safe_to_run: str
    cron_systemd: str
    loc: int
    size_bytes: int
    priority: int
    review_type: str
    risk_flags: str
    required_evidence: str
    next_safe_step: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def is_large(row: Mapping[str, object]) -> bool:
    return int(row.get("loc") or 0) >= inventory.LARGE_SCRIPT_LINES


def risk_flags_for(row: Mapping[str, object]) -> list[str]:
    flags: list[str] = []
    loc = int(row.get("loc") or 0)
    status = str(row.get("status") or "")
    coverage = str(row.get("coverage") or "")
    cron_systemd = str(row.get("cron_systemd") or "")
    safe_to_run = str(row.get("safe_to_run") or "")
    path = str(row.get("path") or "")

    if loc >= inventory.HUGE_SCRIPT_LINES:
        flags.append("huge_script")
    elif loc >= inventory.LARGE_SCRIPT_LINES:
        flags.append("large_script")
    if coverage == "runner_managed" or cron_systemd == "yes":
        flags.append("runner_or_systemd_path")
    if "live" in status or "live" in path:
        flags.append("live_adjacent")
    if "telegram" in status or "telegram" in path:
        flags.append("telegram_adjacent")
    if safe_to_run.startswith("no"):
        flags.append("operator_only")
    if "research" in status or "pattern" in status:
        flags.append("research_or_pattern_managed")
    return flags


def priority_for(row: Mapping[str, object]) -> int:
    flags = set(risk_flags_for(row))
    status = str(row.get("status") or "")
    loc = int(row.get("loc") or 0)
    if "huge_script" in flags and ("runner_or_systemd_path" in flags or "active" in status):
        return 1
    if "huge_script" in flags:
        return 2
    if "runner_or_systemd_path" in flags or "active" in status:
        return 3
    if "live_adjacent" in flags or "telegram_adjacent" in flags:
        return 4
    if loc >= inventory.LARGE_SCRIPT_LINES:
        return 5
    return 9


def review_type_for(row: Mapping[str, object]) -> str:
    flags = set(risk_flags_for(row))
    status = str(row.get("status") or "")
    if "runner_or_systemd_path" in flags:
        return "active_runner_script_split_review"
    if "live_adjacent" in flags or "telegram_adjacent" in flags:
        return "live_or_tg_adjacent_split_review"
    if "active" in status:
        return "active_script_split_review"
    if "research_or_pattern_managed" in flags:
        return "research_bloat_review"
    return "large_script_review"


def required_evidence_for(row: Mapping[str, object]) -> str:
    review_type = review_type_for(row)
    if review_type == "active_runner_script_split_review":
        return "runner reference audit; direct catalog owner; focused tests; wrapper/migration plan before any move"
    if review_type == "live_or_tg_adjacent_split_review":
        return "policy owner; TG/live safety tests; confirm no permission/gate behavior changes"
    if review_type == "active_script_split_review":
        return "script owner; public CLI contract; focused tests before split"
    if review_type == "research_bloat_review":
        return "owner/use-case note; archive vs split decision; confirm not runner/systemd referenced"
    return "owner note; import/text references; focused tests before split/archive"


def next_safe_step_for(row: Mapping[str, object]) -> str:
    review_type = review_type_for(row)
    if review_type == "active_runner_script_split_review":
        return "map CLI/output contract and extract helper only after smoke coverage; keep old path stable"
    if review_type == "live_or_tg_adjacent_split_review":
        return "add direct safety notes/tests before touching code; do not change gates or send paths"
    if review_type == "active_script_split_review":
        return "identify pure helper seams and add tests; split in a separate compatibility-preserving batch"
    if review_type == "research_bloat_review":
        return "decide owner and whether to archive, split, or leave; no production path changes"
    return "perform reference audit and owner review before any relocation"


def plan_row(row: Mapping[str, object]) -> ScriptBloatReviewRow | None:
    if not is_large(row):
        return None
    if str(row.get("path") or "") in REVIEWED_LARGE_SCRIPT_FILES:
        return None
    flags = risk_flags_for(row)
    return ScriptBloatReviewRow(
        path=str(row.get("path") or ""),
        status=str(row.get("status") or ""),
        coverage=str(row.get("coverage") or ""),
        owner=str(row.get("owner") or ""),
        safe_to_run=str(row.get("safe_to_run") or ""),
        cron_systemd=str(row.get("cron_systemd") or ""),
        loc=int(row.get("loc") or 0),
        size_bytes=int(row.get("size_bytes") or 0),
        priority=priority_for(row),
        review_type=review_type_for(row),
        risk_flags=", ".join(flags),
        required_evidence=required_evidence_for(row),
        next_safe_step=next_safe_step_for(row),
    )


def build_review_plan(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    inventory_payload = inventory.build_inventory(root, tracked_files=tracked_files)
    inventory_rows = [row for row in inventory_payload.get("rows", []) if isinstance(row, Mapping)]
    reviewed_large_rows = [
        row for row in inventory_rows if is_large(row) and str(row.get("path") or "") in REVIEWED_LARGE_SCRIPT_FILES
    ]
    rows = [planned for row in inventory_rows if (planned := plan_row(row)) is not None]
    rows.sort(key=lambda row: (row.priority, -row.loc, row.path))
    by_review_type = Counter(row.review_type for row in rows)
    by_owner = Counter(row.owner for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "script_bloat_review_plan",
        "dry_run": True,
        "source_inventory_mode": inventory_payload.get("mode"),
        "summary": {
            "review_rows": len(rows),
            "huge_review_rows": sum(1 for row in rows if row.loc >= inventory.HUGE_SCRIPT_LINES),
            "large_review_rows": sum(1 for row in rows if row.loc >= inventory.LARGE_SCRIPT_LINES),
            "reviewed_large_rows": len(reviewed_large_rows),
            "by_review_type": dict(sorted(by_review_type.items())),
            "by_owner": dict(sorted(by_owner.items())),
            "top_priority": rows[0].priority if rows else None,
            "top_candidate": rows[0].path if rows else None,
            "next_action": (
                f"review priority {rows[0].priority} script {rows[0].path} without moving paths"
                if rows
                else "no large script review rows remain"
            ),
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_review_rows: bool) -> int:
    if not fail_on_review_rows:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("review_rows") or 0) else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "path",
        "status",
        "coverage",
        "owner",
        "safe_to_run",
        "cron_systemd",
        "loc",
        "size_bytes",
        "priority",
        "review_type",
        "risk_flags",
        "required_evidence",
        "next_safe_step",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Script Bloat Review Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Review rows: `{summary_map.get('review_rows')}`",
        f"- Huge review rows: `{summary_map.get('huge_review_rows')}`",
        f"- Large review rows: `{summary_map.get('large_review_rows')}`",
        f"- Reviewed large rows: `{summary_map.get('reviewed_large_rows')}`",
        f"- By review type: `{summary_map.get('by_review_type')}`",
        f"- Top candidate: `{summary_map.get('top_candidate')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Review Queue",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- P{row.get('priority')} `{row.get('path')}` "
                f"type=`{row.get('review_type')}` loc={row.get('loc')} "
                f"flags=`{row.get('risk_flags')}` next={row.get('next_safe_step')}"
            )
    else:
        lines.append("- No large script review rows.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-review-rows",
        action="store_true",
        help="Return non-zero when large scripts still need review.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_review_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "script_bloat_review_plan "
        f"review_rows={summary['review_rows']} "
        f"huge_review_rows={summary['huge_review_rows']} "
        f"reviewed_large_rows={summary['reviewed_large_rows']} "
        f"by_review_type={summary['by_review_type']} "
        f"top_candidate={summary['top_candidate']} "
        f"next_action={summary['next_action']}"
    )
    return exit_code_for(payload, fail_on_review_rows=args.fail_on_review_rows)


if __name__ == "__main__":
    raise SystemExit(main())
