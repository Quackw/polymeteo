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
import subprocess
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
    consumer_reference_count: int
    consumer_reference_samples: str
    archive_risk: str
    review_category: str
    move_ready: bool
    retention_decision: str
    days_until_archive_candidate: float | None
    reason: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def git_tracked_files(root: Path) -> list[str]:
    if not (root / ".git").exists():
        return []
    try:
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def candidate_reference_files(root: Path) -> list[str]:
    tracked = git_tracked_files(root)
    if not tracked:
        return [
            str(path.relative_to(root))
            for path in root.rglob("*")
            if path.is_file()
            and ".git" not in path.parts
            and not str(path.relative_to(root)).startswith("reports/analysis/")
        ]
    return [
        path
        for path in tracked
        if not path.startswith("reports/analysis/")
        and not path.startswith("reports/")
        and not path.startswith(("data/", "runtime/", "logs/"))
        and Path(path).suffix.lower() in {".py", ".sh", ".md", ".txt", ".toml", ".yaml", ".yml", ".json"}
    ]


def reference_file_texts(root: Path, files: Sequence[str]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for file_path in files:
        path = root / file_path
        try:
            texts[file_path] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return texts


def report_reference_samples(
    root: Path,
    relative_path: str,
    *,
    files: Sequence[str] | None = None,
    file_texts: Mapping[str, str] | None = None,
) -> list[str]:
    if not relative_path:
        return []
    relative = Path(relative_path)
    needles = {
        f"reports/analysis/{relative_path}",
        str(Path("reports") / "analysis" / relative_path),
    }
    # Many runtime scripts construct analysis paths as ANALYSIS_DIR / "file.ext"
    # rather than embedding the full reports/analysis prefix. For top-level
    # artifacts, also treat the bare filename as a consumer hint.
    if len(relative.parts) == 1:
        needles.add(relative.name)
    samples: list[str] = []
    candidate_files = list(files if files is not None else candidate_reference_files(root))
    texts = file_texts if file_texts is not None else reference_file_texts(root, candidate_files)
    for file_path in candidate_files:
        if file_path.startswith("reports/"):
            continue
        text = texts.get(file_path)
        if text is None:
            continue
        if any(needle in text for needle in needles):
            samples.append(file_path)
            if len(samples) >= 8:
                break
    return samples


def archive_destination(relative_path: str) -> str:
    safe_path = relative_path.strip("/")
    if not safe_path:
        return "archive/unknown"
    top = safe_path.split("/", 1)[0] if "/" in safe_path else "root"
    return f"archive/{top}/{safe_path}"


def report_path(root: Path, relative_path: Path) -> Path:
    return root / "reports" / "analysis" / relative_path


def has_archive_ready_companion(root: Path, source_path: str) -> bool:
    path = Path(source_path)
    if not source_path.endswith("_historical_backtest.json"):
        return False
    companion = path.with_suffix(".csv")
    return report_path(root, companion).exists()


def review_category_for(
    action: str,
    *,
    reference_count: int,
    root: Path,
    source_path: str,
) -> tuple[str, str, bool, str]:
    if reference_count:
        return (
            "referenced_active_consumer",
            "consumer_reference_review_required",
            False,
            "tracked code/docs reference this report path",
        )
    if action == "review_large_file" and has_archive_ready_companion(root, source_path):
        return (
            "unreferenced_generated_artifact",
            "move_ready_large_companion_archival",
            True,
            "bulky raw artifact has retained CSV companion and no active consumers",
        )
    if action == "archive_candidate":
        return (
            "unreferenced_generated_artifact",
            "move_ready_unreferenced",
            True,
            "ready_for_archive_by_retention_policy",
        )
    if action == "review_for_archive":
        return (
            "unreferenced_generated_artifact",
            "time_retention_review_unreferenced",
            False,
            "operator_review_required_before_archive",
        )
    return (
        "unreferenced_large_artifact",
        "large_file_review_unreferenced",
        False,
        "large_file_review_required_before_archive",
    )


def retention_decision_for(
    action: str,
    *,
    archive_risk: str,
    age_days: float,
    move_ready: bool,
) -> tuple[str, float | None]:
    if move_ready:
        return ("archive_ready_now", 0.0)
    if archive_risk == "referenced_active_consumer":
        return ("keep_until_consumer_reference_review", None)
    if action == "review_for_archive":
        return ("hold_until_90d_then_archive", round(max(0.0, 90.0 - age_days), 2))
    if action == "review_large_file":
        return ("manual_large_file_review", None)
    return ("manual_review_required", None)


def plan_row(
    row: Mapping[str, object],
    *,
    root: Path = ROOT,
    reference_files: Sequence[str] | None = None,
    reference_texts: Mapping[str, str] | None = None,
) -> ArchivePlanRow | None:
    action = str(row.get("recommended_action") or "")
    if action not in PLANNED_ACTIONS:
        return None
    source_path = str(row.get("path") or "")
    references = report_reference_samples(
        root,
        source_path,
        files=reference_files,
        file_texts=reference_texts,
    )
    archive_risk, review_category, move_ready, reason = review_category_for(
        action,
        reference_count=len(references),
        root=root,
        source_path=source_path,
    )
    age_days = float(row.get("age_days") or 0.0)
    retention_decision, days_until_archive_candidate = retention_decision_for(
        action,
        archive_risk=archive_risk,
        age_days=age_days,
        move_ready=move_ready,
    )
    return ArchivePlanRow(
        source_path=source_path,
        proposed_destination=archive_destination(source_path),
        size_bytes=int(row.get("size_bytes") or 0),
        age_days=age_days,
        retention_class=str(row.get("retention_class") or ""),
        inventory_action=action,
        consumer_reference_count=len(references),
        consumer_reference_samples=", ".join(references),
        archive_risk=archive_risk,
        review_category=review_category,
        move_ready=move_ready,
        retention_decision=retention_decision,
        days_until_archive_candidate=days_until_archive_candidate,
        reason=reason,
    )


def build_archive_plan(root: Path = ROOT, *, now: datetime | None = None) -> dict[str, object]:
    inventory_payload = inventory.build_inventory(root, now=now)
    rows = [row for row in inventory_payload.get("rows", []) if isinstance(row, Mapping)]
    reference_files = candidate_reference_files(root)
    reference_texts = reference_file_texts(root, reference_files)
    plan_rows = [
        planned
        for row in rows
        if (
            planned := plan_row(
                row,
                root=root,
                reference_files=reference_files,
                reference_texts=reference_texts,
            )
        )
        is not None
    ]
    by_action = Counter(row.inventory_action for row in plan_rows)
    by_risk = Counter(row.archive_risk for row in plan_rows)
    by_review_category = Counter(row.review_category for row in plan_rows)
    by_retention_decision = Counter(row.retention_decision for row in plan_rows)
    move_ready_rows = [row for row in plan_rows if row.move_ready]
    referenced_rows = [row for row in plan_rows if row.consumer_reference_count]
    unreferenced_review_rows = [
        row for row in plan_rows if not row.consumer_reference_count and not row.move_ready
    ]
    referenced_review_rows = [
        row for row in plan_rows if row.consumer_reference_count and not row.move_ready
    ]
    scheduled_unreferenced_review_rows = sorted(
        [
            row
            for row in unreferenced_review_rows
            if row.days_until_archive_candidate is not None
        ],
        key=lambda item: (float(item.days_until_archive_candidate or 0), item.source_path),
    )
    next_days_until_archive = (
        scheduled_unreferenced_review_rows[0].days_until_archive_candidate
        if scheduled_unreferenced_review_rows
        else None
    )
    due_within_7d_rows = [
        row
        for row in scheduled_unreferenced_review_rows
        if float(row.days_until_archive_candidate or 0) <= 7.0
    ]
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
            "consumer_referenced_rows": len(referenced_rows),
            "unreferenced_rows": len(plan_rows) - len(referenced_rows),
            "unreferenced_review_rows": len(unreferenced_review_rows),
            "referenced_review_rows": len(referenced_review_rows),
            "scheduled_unreferenced_review_rows": len(scheduled_unreferenced_review_rows),
            "next_unreferenced_archive_candidate_days": next_days_until_archive,
            "next_unreferenced_archive_candidate_paths": [
                row.source_path for row in scheduled_unreferenced_review_rows[:10]
            ],
            "unreferenced_review_due_within_7d_rows": len(due_within_7d_rows),
            "unreferenced_review_due_within_7d_paths": [
                row.source_path for row in due_within_7d_rows[:20]
            ],
            "first_unreferenced_review_paths": [
                row.source_path
                for row in sorted(
                    unreferenced_review_rows,
                    key=lambda item: (-item.age_days, item.source_path),
                )[:20]
            ],
            "planned_size_bytes": sum(row.size_bytes for row in plan_rows),
            "move_ready_size_bytes": sum(row.size_bytes for row in move_ready_rows),
            "by_inventory_action": dict(sorted(by_action.items())),
            "by_archive_risk": dict(sorted(by_risk.items())),
            "by_review_category": dict(sorted(by_review_category.items())),
            "by_retention_decision": dict(sorted(by_retention_decision.items())),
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
                "consumer_reference_count",
                "consumer_reference_samples",
                "archive_risk",
                "review_category",
                "move_ready",
                "retention_decision",
                "days_until_archive_candidate",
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
        f"- Consumer-referenced rows: `{summary_map.get('consumer_referenced_rows')}`",
        f"- Unreferenced rows: `{summary_map.get('unreferenced_rows')}`",
        f"- Unreferenced review rows: `{summary_map.get('unreferenced_review_rows')}`",
        f"- Referenced review rows: `{summary_map.get('referenced_review_rows')}`",
        f"- Scheduled unreferenced review rows: `{summary_map.get('scheduled_unreferenced_review_rows')}`",
        f"- Next unreferenced archive candidate days: `{summary_map.get('next_unreferenced_archive_candidate_days')}`",
        f"- Next unreferenced archive candidate paths: `{summary_map.get('next_unreferenced_archive_candidate_paths')}`",
        f"- Unreferenced review due within 7d rows: `{summary_map.get('unreferenced_review_due_within_7d_rows')}`",
        f"- Unreferenced review due within 7d paths: `{summary_map.get('unreferenced_review_due_within_7d_paths')}`",
        f"- First unreferenced review paths: `{summary_map.get('first_unreferenced_review_paths')}`",
        f"- Planned size bytes: `{summary_map.get('planned_size_bytes')}`",
        f"- By inventory action: `{summary_map.get('by_inventory_action')}`",
        f"- By archive risk: `{summary_map.get('by_archive_risk')}`",
        f"- By review category: `{summary_map.get('by_review_category')}`",
        f"- By retention decision: `{summary_map.get('by_retention_decision')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## First Planned Rows",
        "",
    ]
    if rows:
        for row in rows[:200]:
            lines.append(
                f"- `{row.get('source_path')}` -> `{row.get('proposed_destination')}` "
                f"move_ready={row.get('move_ready')} risk={row.get('archive_risk')} "
                f"refs={row.get('consumer_reference_count')} reason={row.get('reason')}"
            )
    else:
        lines.append("- No planned archive moves.")
    unreferenced_review_rows = [
        row for row in rows if not row.get("consumer_reference_count") and not row.get("move_ready")
    ]
    lines.extend(["", "## Unreferenced Review Candidates", ""])
    if unreferenced_review_rows:
        for row in sorted(
            unreferenced_review_rows,
            key=lambda item: (-float(item.get("age_days") or 0), str(item.get("source_path") or "")),
        )[:200]:
            lines.append(
                f"- `{row.get('source_path')}` age_days={row.get('age_days')} "
                f"action={row.get('inventory_action')} decision={row.get('retention_decision')} "
                f"days_until_archive={row.get('days_until_archive_candidate')} reason={row.get('reason')}"
            )
    else:
        lines.append("- None.")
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
        f"review_required_rows={summary['review_required_rows']} "
        f"consumer_referenced_rows={summary['consumer_referenced_rows']} "
        f"unreferenced_rows={summary['unreferenced_rows']} "
        f"unreferenced_review_rows={summary['unreferenced_review_rows']} "
        f"referenced_review_rows={summary['referenced_review_rows']} "
        f"scheduled_unreferenced_review_rows={summary['scheduled_unreferenced_review_rows']} "
        f"next_unreferenced_archive_candidate_days={summary['next_unreferenced_archive_candidate_days']} "
        f"unreferenced_review_due_within_7d_rows={summary['unreferenced_review_due_within_7d_rows']}"
    )
    return exit_code_for(payload, fail_on_move_ready=args.fail_on_move_ready)


if __name__ == "__main__":
    raise SystemExit(main())
