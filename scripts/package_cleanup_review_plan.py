#!/usr/bin/env python3
"""Dry-run cleanup review plan for package module bloat/orphan candidates."""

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

from scripts import package_module_inventory as inventory


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "package_cleanup_review_plan.json"
OUTPUT_CSV = REPORT_DIR / "package_cleanup_review_plan.csv"
OUTPUT_MD = REPORT_DIR / "package_cleanup_review_plan.md"
TELEGRAM_CARD_OWNER_MAP = ROOT / "docs" / "architecture" / "telegram_weather_card_owner_map.md"

REVIEW_ACTIONS = {
    "review_for_split_or_catalog_owner",
    "review_large_module",
    "review_experiment_archive_or_delete",
    "review_legacy_archive_or_delete",
    "verify_entrypoint_or_orphan_status",
}


@dataclass(frozen=True)
class CleanupReviewRow:
    path: str
    package: str
    layer: str
    loc: int
    import_reference_count: int
    risk_flags: str
    inventory_action: str
    priority: int
    review_type: str
    required_evidence: str
    next_safe_step: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def priority_for(row: Mapping[str, object]) -> int:
    flags = str(row.get("risk_flags") or "")
    action = str(row.get("recommended_action") or "")
    layer = str(row.get("layer") or "")
    loc = int(row.get("loc") or 0)
    if "huge_module" in flags:
        return 1
    if action == "review_legacy_archive_or_delete" or "legacy_archive_candidate_review" in flags:
        return 2
    if action == "review_experiment_archive_or_delete" or "experiment_archive_candidate_review" in flags:
        return 3
    if action == "verify_entrypoint_or_orphan_status":
        return 3
    if layer.startswith("legacy") or layer.startswith("experiment"):
        return 4
    if loc >= inventory.LARGE_MODULE_LINES:
        return 5
    return 9


def review_type_for(row: Mapping[str, object]) -> str:
    flags = str(row.get("risk_flags") or "")
    action = str(row.get("recommended_action") or "")
    layer = str(row.get("layer") or "")
    if "huge_module" in flags:
        return "split_or_owner_review"
    if action == "review_legacy_archive_or_delete" or "legacy_archive_candidate_review" in flags:
        return "legacy_orphan_review"
    if action == "review_experiment_archive_or_delete" or "experiment_archive_candidate_review" in flags:
        return "experiment_orphan_review"
    if action == "verify_entrypoint_or_orphan_status":
        return "entrypoint_or_orphan_review"
    if layer.startswith("experiment"):
        return "experiment_bloat_review"
    if layer.startswith("legacy"):
        return "legacy_bloat_review"
    return "active_large_module_review"


def required_evidence_for(row: Mapping[str, object]) -> str:
    review_type = review_type_for(row)
    path = str(row.get("path") or "")
    if review_type in {"legacy_orphan_review", "experiment_orphan_review", "entrypoint_or_orphan_review"}:
        return "rg import/text references; tests covering wrappers; confirm no runner/systemd/script catalog path"
    if review_type in {"legacy_bloat_review", "experiment_bloat_review"}:
        return "owner/use-case note; wrapper import tests; split/archive decision record"
    if review_type == "split_or_owner_review" and path == "core/telegram_weather_card.py" and TELEGRAM_CARD_OWNER_MAP.exists():
        return "owner map exists; keep facade stable; focused card/chaos tests before lowest-risk extract"
    return "module owner; public API map; focused tests before any split"


def next_safe_step_for(row: Mapping[str, object]) -> str:
    review_type = review_type_for(row)
    path = str(row.get("path") or "")
    if review_type == "legacy_orphan_review":
        return "perform reference audit; if still orphan, archive or delete in a separate batch with tests"
    if review_type == "experiment_orphan_review":
        return "perform reference audit; if still orphan, archive or delete from experiments in a separate batch with tests"
    if review_type == "entrypoint_or_orphan_review":
        return "confirm whether module is CLI/data entrypoint; otherwise mark archive candidate"
    if review_type in {"legacy_bloat_review", "experiment_bloat_review"}:
        return "document owner and decide split vs archive; do not change imports in this plan"
    if review_type == "split_or_owner_review":
        if path == "core/telegram_weather_card.py" and TELEGRAM_CARD_OWNER_MAP.exists():
            return "owner map exists; extract lowest-risk zone behind unchanged facade and rerun card/chaos tests"
        return "create module owner map and identify cohesive split seams before editing"
    return "review public API and add focused tests before splitting"


def plan_row(row: Mapping[str, object]) -> CleanupReviewRow | None:
    action = str(row.get("recommended_action") or "")
    if action not in REVIEW_ACTIONS:
        return None
    return CleanupReviewRow(
        path=str(row.get("path") or ""),
        package=str(row.get("package") or ""),
        layer=str(row.get("layer") or ""),
        loc=int(row.get("loc") or 0),
        import_reference_count=int(row.get("import_reference_count") or 0),
        risk_flags=str(row.get("risk_flags") or ""),
        inventory_action=action,
        priority=priority_for(row),
        review_type=review_type_for(row),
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
    rows = [planned for row in inventory_rows if (planned := plan_row(row)) is not None]
    rows.sort(key=lambda row: (row.priority, -row.loc, row.path))
    by_review_type = Counter(row.review_type for row in rows)
    by_package = Counter(row.package for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "package_cleanup_review_plan",
        "dry_run": True,
        "source_inventory_mode": inventory_payload.get("mode"),
        "summary": {
            "review_rows": len(rows),
            "by_review_type": dict(sorted(by_review_type.items())),
            "by_package": dict(sorted(by_package.items())),
            "top_priority": rows[0].priority if rows else None,
            "next_action": (
                f"review priority {rows[0].priority} candidate {rows[0].path} without deleting"
                if rows
                else "no package cleanup review rows remain"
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
        "package",
        "layer",
        "loc",
        "import_reference_count",
        "risk_flags",
        "inventory_action",
        "priority",
        "review_type",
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
        "# Package Cleanup Review Plan",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Review rows: `{summary_map.get('review_rows')}`",
        f"- By review type: `{summary_map.get('by_review_type')}`",
        f"- By package: `{summary_map.get('by_package')}`",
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
                f"next={row.get('next_safe_step')}"
            )
    else:
        lines.append("- No package cleanup review rows.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-review-rows",
        action="store_true",
        help="Return non-zero when package cleanup candidates need review.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_review_plan()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "package_cleanup_review_plan "
        f"review_rows={summary['review_rows']} "
        f"by_review_type={summary['by_review_type']} "
        f"next_action={summary['next_action']}"
    )
    return exit_code_for(payload, fail_on_review_rows=args.fail_on_review_rows)


if __name__ == "__main__":
    raise SystemExit(main())
