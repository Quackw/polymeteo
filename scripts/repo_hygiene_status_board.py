#!/usr/bin/env python3
"""Read-only aggregate status board for repo hygiene cleanup.

The individual inventories remain the source of truth. This board collects
their summaries into one operator-facing view so cleanup work can be planned
without weakening production, paper, or Telegram paths.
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

from scripts import docs_inventory
from scripts import package_cleanup_review_plan
from scripts import repo_hygiene_audit
from scripts import reports_analysis_inventory
from scripts import root_module_wrapper_lifecycle_plan
from scripts import script_bloat_review_plan
from scripts import script_catalog_inventory
from scripts import tests_inventory


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "repo_hygiene_status_board.json"
OUTPUT_CSV = REPORT_DIR / "repo_hygiene_status_board.csv"
OUTPUT_MD = REPORT_DIR / "repo_hygiene_status_board.md"


@dataclass(frozen=True)
class HygieneStatusRow:
    surface: str
    status: str
    blocker_count: int
    review_count: int
    headline_metric: str
    next_action: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _summary(payload: Mapping[str, object]) -> Mapping[str, object]:
    summary = payload.get("summary")
    return summary if isinstance(summary, Mapping) else {}


def _int(value: object) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def status_for(*, blocker_count: int, review_count: int) -> str:
    if blocker_count:
        return "blocker"
    if review_count:
        return "review"
    return "clean"


def row_for_repo_hygiene(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    blockers = _int(summary.get("issues"))
    return HygieneStatusRow(
        surface="repo_hygiene",
        status=status_for(blocker_count=blockers, review_count=0),
        blocker_count=blockers,
        review_count=0,
        headline_metric=f"issues={blockers}",
        next_action=str(summary.get("next_action") or "fix high severity items first"),
    )


def row_for_scripts(
    payload: Mapping[str, object],
    bloat_payload: Mapping[str, object],
) -> HygieneStatusRow:
    summary = _summary(payload)
    bloat_summary = _summary(bloat_payload)
    blockers = (
        _int(summary.get("uncataloged"))
        + _int(summary.get("stale_direct_catalog_entries"))
        + _int(summary.get("pattern_direct_review_rows"))
    )
    reviews = _int(bloat_summary.get("review_rows"))
    large_reviews = _int(bloat_summary.get("large_review_rows"))
    huge_reviews = _int(bloat_summary.get("huge_review_rows"))
    return HygieneStatusRow(
        surface="scripts",
        status=status_for(blocker_count=blockers, review_count=reviews),
        blocker_count=blockers,
        review_count=reviews,
        headline_metric=(
            f"tracked={summary.get('tracked_scripts')} loc={summary.get('total_script_loc')} "
            f"large={large_reviews} huge={huge_reviews}"
        ),
        next_action=str(
            bloat_summary.get("next_action")
            or summary.get("next_action")
            or "review largest scripts in small batches"
        ),
    )


def row_for_docs(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    blockers = len(summary.get("governance_missing") or [])
    reviews = _int(summary.get("large_doc_review_rows")) + _int(summary.get("stale_doc_review_rows"))
    return HygieneStatusRow(
        surface="docs",
        status=status_for(blocker_count=blockers, review_count=reviews),
        blocker_count=blockers,
        review_count=reviews,
        headline_metric=(
            f"docs={summary.get('docs')} loc={summary.get('total_doc_loc')} "
            f"large={summary.get('large_doc_review_rows')} stale={summary.get('stale_doc_review_rows')}"
        ),
        next_action=str(summary.get("next_action") or "review large/stale docs in small batches"),
    )


def row_for_tests(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    blockers = len(summary.get("governance_missing") or [])
    reviews = _int(summary.get("large_test_review_rows")) + _int(summary.get("huge_test_review_rows"))
    return HygieneStatusRow(
        surface="tests",
        status=status_for(blocker_count=blockers, review_count=reviews),
        blocker_count=blockers,
        review_count=reviews,
        headline_metric=(
            f"tests={summary.get('tests')} loc={summary.get('total_test_loc')} "
            f"functions={summary.get('total_test_functions')} large={summary.get('large_test_review_rows')} "
            f"huge={summary.get('huge_test_review_rows')}"
        ),
        next_action=str(summary.get("next_action") or "review large test files in small batches"),
    )


def row_for_reports(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    blockers = len(summary.get("governance_missing") or [])
    reviews = _int(summary.get("large_file_review_rows")) + _int(summary.get("archive_candidates"))
    return HygieneStatusRow(
        surface="reports_analysis",
        status=status_for(blocker_count=blockers, review_count=reviews),
        blocker_count=blockers,
        review_count=reviews,
        headline_metric=(
            f"files={summary.get('files')} bytes={summary.get('total_size_bytes')} "
            f"large={summary.get('large_file_review_rows')} archive_candidates={summary.get('archive_candidates')}"
        ),
        next_action=str(summary.get("next_action") or "review archive candidates with dry-run mover"),
    )


def row_for_packages(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    reviews = _int(summary.get("review_rows"))
    return HygieneStatusRow(
        surface="packages",
        status=status_for(blocker_count=0, review_count=reviews),
        blocker_count=0,
        review_count=reviews,
        headline_metric=f"review_rows={reviews} by_type={summary.get('by_review_type')}",
        next_action=str(summary.get("next_action") or "no package cleanup review rows remain"),
    )


def row_for_root_wrappers(payload: Mapping[str, object]) -> HygieneStatusRow:
    summary = _summary(payload)
    blockers = _int(summary.get("missing_compatibility_guard_rows")) + _int(
        summary.get("broken_wrapper_target_rows")
    )
    reviews = _int(summary.get("retirement_candidate_rows")) + _int(summary.get("python_import_blocked_rows"))
    return HygieneStatusRow(
        surface="root_wrappers",
        status=status_for(blocker_count=blockers, review_count=reviews),
        blocker_count=blockers,
        review_count=reviews,
        headline_metric=(
            f"wrappers={summary.get('wrapper_rows')} guarded={summary.get('guarded_docs_only_rows')} "
            f"retire={summary.get('retirement_candidate_rows')}"
        ),
        next_action=str(summary.get("next_action") or "keep guarded compatibility wrappers"),
    )


def overall_status(rows: Sequence[HygieneStatusRow]) -> str:
    if any(row.status == "blocker" for row in rows):
        return "blocker"
    if any(row.status == "review" for row in rows):
        return "review"
    return "clean"


def blocker_queue(rows: Sequence[HygieneStatusRow]) -> list[dict[str, object]]:
    blockers = [row for row in rows if row.blocker_count]
    blockers.sort(key=lambda row: (-row.blocker_count, row.surface))
    return [
        {
            "surface": row.surface,
            "blocker_count": row.blocker_count,
            "headline_metric": row.headline_metric,
            "next_action": row.next_action,
        }
        for row in blockers
    ]


def review_queue(rows: Sequence[HygieneStatusRow]) -> list[dict[str, object]]:
    reviews = [row for row in rows if row.review_count and not row.blocker_count]
    reviews.sort(key=lambda row: (-row.review_count, row.surface))
    return [
        {
            "surface": row.surface,
            "review_count": row.review_count,
            "headline_metric": row.headline_metric,
            "next_action": row.next_action,
        }
        for row in reviews
    ]


def build_status_board(root: Path = ROOT) -> dict[str, object]:
    script_inventory_payload = script_catalog_inventory.build_inventory(root)
    script_bloat_payload = script_bloat_review_plan.build_review_plan(root)
    rows = [
        row_for_repo_hygiene(repo_hygiene_audit.build_audit(root=root)),
        row_for_scripts(script_inventory_payload, script_bloat_payload),
        row_for_docs(docs_inventory.build_inventory(root)),
        row_for_tests(tests_inventory.build_inventory(root)),
        row_for_reports(reports_analysis_inventory.build_inventory(root)),
        row_for_packages(package_cleanup_review_plan.build_review_plan(root)),
        row_for_root_wrappers(root_module_wrapper_lifecycle_plan.build_wrapper_lifecycle_plan(root)),
    ]
    by_status = Counter(row.status for row in rows)
    status = overall_status(rows)
    blockers = blocker_queue(rows)
    reviews = review_queue(rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "repo_hygiene_status_board",
        "read_only": True,
        "summary": {
            "overall_status": status,
            "surfaces": len(rows),
            "blocker_surfaces": int(by_status.get("blocker") or 0),
            "review_surfaces": int(by_status.get("review") or 0),
            "clean_surfaces": int(by_status.get("clean") or 0),
            "total_blockers": sum(row.blocker_count for row in rows),
            "total_review_rows": sum(row.review_count for row in rows),
            "by_status": dict(sorted(by_status.items())),
            "blocker_queue": blockers,
            "review_queue": reviews,
            "top_review_surface": reviews[0]["surface"] if reviews else None,
            "top_review_count": reviews[0]["review_count"] if reviews else 0,
            "next_action": next_action_for(rows),
        },
        "rows": [asdict(row) for row in rows],
    }


def next_action_for(rows: Sequence[HygieneStatusRow]) -> str:
    blockers = [row for row in rows if row.status == "blocker"]
    if blockers:
        return f"fix blocker surface first: {blockers[0].surface} -> {blockers[0].next_action}"
    reviews = [row for row in rows if row.status == "review"]
    if reviews:
        reviews.sort(key=lambda row: (-row.review_count, row.surface))
        return f"plan controlled review batch for {reviews[0].surface}: {reviews[0].next_action}"
    return "all hygiene surfaces are clean by current guards"


def exit_code_for(payload: Mapping[str, object], *, fail_on_blocker: bool) -> int:
    if not fail_on_blocker:
        return 0
    summary = _summary(payload)
    return 1 if _int(summary.get("blocker_surfaces")) else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = ["surface", "status", "blocker_count", "review_count", "headline_metric", "next_action"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = _summary(payload)
    lines = [
        "# Repo Hygiene Status Board",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Overall status: `{summary.get('overall_status')}`",
        f"- Surfaces: `{summary.get('surfaces')}`",
        f"- Blocker surfaces: `{summary.get('blocker_surfaces')}`",
        f"- Review surfaces: `{summary.get('review_surfaces')}`",
        f"- Clean surfaces: `{summary.get('clean_surfaces')}`",
        f"- Total blockers: `{summary.get('total_blockers')}`",
        f"- Total review rows: `{summary.get('total_review_rows')}`",
        f"- Top review surface: `{summary.get('top_review_surface')}`",
        f"- Top review count: `{summary.get('top_review_count')}`",
        f"- Next action: `{summary.get('next_action')}`",
        "",
        "## Blocker Queue",
        "",
    ]
    blocker_rows = [row for row in summary.get("blocker_queue", []) if isinstance(row, Mapping)]
    if blocker_rows:
        for row in blocker_rows:
            lines.append(
                f"- `{row.get('surface')}` blockers={row.get('blocker_count')} "
                f"metric={row.get('headline_metric')} next={row.get('next_action')}"
            )
    else:
        lines.append("- None.")
    lines.extend(
        [
            "",
            "## Review Queue",
            "",
        ]
    )
    review_rows = [row for row in summary.get("review_queue", []) if isinstance(row, Mapping)]
    if review_rows:
        for row in review_rows:
            lines.append(
                f"- `{row.get('surface')}` reviews={row.get('review_count')} "
                f"metric={row.get('headline_metric')} next={row.get('next_action')}"
            )
    else:
        lines.append("- None.")
    lines.extend(
        [
            "",
            "## Surfaces",
            "",
        ]
    )
    for row in rows:
        lines.append(
            f"- `{row.get('surface')}` status={row.get('status')} blockers={row.get('blocker_count')} "
            f"reviews={row.get('review_count')} metric={row.get('headline_metric')} next={row.get('next_action')}"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-blocker",
        action="store_true",
        help="Return non-zero when any aggregate hygiene surface has blockers.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_status_board()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "repo_hygiene_status_board "
        f"overall_status={summary['overall_status']} "
        f"blocker_surfaces={summary['blocker_surfaces']} "
        f"review_surfaces={summary['review_surfaces']} "
        f"total_blockers={summary['total_blockers']} "
        f"total_review_rows={summary['total_review_rows']} "
        f"top_review_surface={summary['top_review_surface']} "
        f"top_review_count={summary['top_review_count']}"
    )
    return exit_code_for(payload, fail_on_blocker=args.fail_on_blocker)


if __name__ == "__main__":
    raise SystemExit(main())
