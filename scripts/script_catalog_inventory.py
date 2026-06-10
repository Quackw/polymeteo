#!/usr/bin/env python3
"""Read-only inventory for tracked scripts and catalog coverage.

The inventory turns `docs/script-catalog.md` from a human document into an
auditable map: every tracked operational script is classified as directly
cataloged, runner-managed, pattern-managed, or uncataloged.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import repo_hygiene_audit as hygiene


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "script_catalog_inventory.json"
OUTPUT_CSV = REPORT_DIR / "script_catalog_inventory.csv"
OUTPUT_MD = REPORT_DIR / "script_catalog_inventory.md"

LARGE_SCRIPT_LINES = 800
HUGE_SCRIPT_LINES = 1500


@dataclass(frozen=True)
class ScriptInventoryRow:
    path: str
    coverage: str
    status: str
    owner: str
    safe_to_run: str
    cron_systemd: str
    size_bytes: int
    loc: int
    note: str


@dataclass(frozen=True)
class PatternReviewRow:
    path: str
    status: str
    review_reason: str
    next_safe_step: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def tracked_script_paths(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    tracked = list(tracked_files) if tracked_files is not None else hygiene.git_ls_files(root=root)
    return sorted(path for path in tracked if hygiene.script_needs_catalog(path))


def parse_direct_catalog_rows(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    rows: dict[str, dict[str, str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("| `scripts/"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 6:
            continue
        script_match = re.fullmatch(r"`([^`]+)`", cells[0])
        if not script_match:
            continue
        rows[script_match.group(1)] = {
            "status": cells[1],
            "owner": cells[2],
            "safe_to_run": cells[3],
            "cron_systemd": cells[4],
            "note": cells[5],
        }
    return rows


def stale_direct_catalog_paths(
    direct_catalog: Mapping[str, Mapping[str, str]],
    tracked_files: Sequence[str],
) -> list[str]:
    """Return direct catalog entries that no longer point at tracked files."""

    tracked = set(tracked_files)
    return sorted(path for path in direct_catalog if path not in tracked)


def script_file_stats(root: Path, path: str) -> tuple[int, int]:
    file_path = root / path
    try:
        stat = file_path.stat()
        loc = len(file_path.read_text(encoding="utf-8", errors="ignore").splitlines())
    except OSError:
        return 0, 0
    return stat.st_size, loc


def classify_script(
    path: str,
    *,
    root: Path = ROOT,
    direct_catalog: Mapping[str, Mapping[str, str]],
    runner_paths: set[str],
) -> ScriptInventoryRow:
    size_bytes, loc = script_file_stats(root, path)
    if path in direct_catalog:
        row = direct_catalog[path]
        return ScriptInventoryRow(
            path=path,
            coverage="direct_catalog",
            status=str(row.get("status") or ""),
            owner=str(row.get("owner") or ""),
            safe_to_run=str(row.get("safe_to_run") or ""),
            cron_systemd=str(row.get("cron_systemd") or ""),
            size_bytes=size_bytes,
            loc=loc,
            note=str(row.get("note") or ""),
        )
    if path in runner_paths:
        return ScriptInventoryRow(
            path=path,
            coverage="runner_managed",
            status="active_runner_stage",
            owner="runner",
            safe_to_run="yes, via runner",
            cron_systemd="yes",
            size_bytes=size_bytes,
            loc=loc,
            note="Invoked by scripts/thermal_core_live_micro_runner.sh; keep path stable until runner migration.",
        )
    pattern_status = hygiene.pattern_catalog_status(path)
    if pattern_status:
        return ScriptInventoryRow(
            path=path,
            coverage="pattern_catalog",
            status=pattern_status,
            owner="pattern",
            safe_to_run="case-by-case",
            cron_systemd="unknown",
            size_bytes=size_bytes,
            loc=loc,
            note="Covered by docs/script-catalog.md pattern-managed paths.",
        )
    inferred = hygiene.infer_uncataloged_script_status(path)
    return ScriptInventoryRow(
        path=path,
        coverage="uncataloged",
        status=inferred,
        owner="unknown",
        safe_to_run="unknown",
        cron_systemd="unknown",
        size_bytes=size_bytes,
        loc=loc,
        note="Add direct catalog row or a documented pattern before relying on this script operationally.",
    )


PATTERN_DIRECT_REVIEW_TOKENS = (
    "live",
    "trade",
    "trading",
    "telegram",
    "watcher",
    "runner",
    "bot",
    "credential",
    "order",
)


def pattern_review_reason(row: ScriptInventoryRow) -> str:
    if row.coverage != "pattern_catalog":
        return ""
    lower_path = row.path.lower()
    matched = [token for token in PATTERN_DIRECT_REVIEW_TOKENS if token in lower_path]
    if not matched:
        return ""
    return f"pattern-managed path contains live/trading-adjacent token(s): {', '.join(matched)}"


def build_pattern_review_rows(rows: Sequence[ScriptInventoryRow]) -> list[PatternReviewRow]:
    review_rows: list[PatternReviewRow] = []
    for row in rows:
        reason = pattern_review_reason(row)
        if not reason:
            continue
        review_rows.append(
            PatternReviewRow(
                path=row.path,
                status=row.status,
                review_reason=reason,
                next_safe_step="add direct catalog row or document why pattern coverage is sufficient before relocation",
            )
        )
    return sorted(review_rows, key=lambda item: (item.status, item.path))


def build_inventory(
    root: Path = ROOT,
    *,
    tracked_files: Sequence[str] | None = None,
) -> dict[str, object]:
    tracked = list(tracked_files) if tracked_files is not None else hygiene.git_ls_files(root=root)
    direct_catalog = parse_direct_catalog_rows(root / "docs" / "script-catalog.md")
    runner_paths = hygiene.parse_runner_invoked_script_paths(root / "scripts" / "thermal_core_live_micro_runner.sh")
    stale_catalog_paths = stale_direct_catalog_paths(direct_catalog, tracked)
    rows = [
        classify_script(path, root=root, direct_catalog=direct_catalog, runner_paths=runner_paths)
        for path in tracked_script_paths(root, tracked_files=tracked)
    ]
    by_coverage = Counter(row.coverage for row in rows)
    by_status = Counter(row.status for row in rows)
    pattern_review_rows = build_pattern_review_rows(rows)
    pattern_review_by_status = Counter(row.status for row in pattern_review_rows)
    large_script_rows = [row for row in rows if row.loc >= LARGE_SCRIPT_LINES]
    huge_script_rows = [row for row in rows if row.loc >= HUGE_SCRIPT_LINES]
    largest_scripts = sorted(rows, key=lambda row: (row.loc, row.size_bytes, row.path), reverse=True)[:20]
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "script_catalog_inventory",
        "read_only": True,
        "summary": {
            "tracked_scripts": len(rows),
            "total_script_loc": sum(row.loc for row in rows),
            "total_script_size_bytes": sum(row.size_bytes for row in rows),
            "large_script_review_rows": len(large_script_rows),
            "huge_script_review_rows": len(huge_script_rows),
            "largest_scripts": [
                {
                    "path": row.path,
                    "loc": row.loc,
                    "size_bytes": row.size_bytes,
                    "coverage": row.coverage,
                    "status": row.status,
                }
                for row in largest_scripts
            ],
            "direct_catalog_entries": len(direct_catalog),
            "stale_direct_catalog_entries": len(stale_catalog_paths),
            "pattern_direct_review_rows": len(pattern_review_rows),
            "pattern_direct_review_by_status": dict(sorted(pattern_review_by_status.items())),
            "by_coverage": dict(sorted(by_coverage.items())),
            "by_status": dict(sorted(by_status.items())),
            "uncataloged": by_coverage.get("uncataloged", 0),
            "next_action": (
                "remove or repair stale direct catalog rows"
                if stale_catalog_paths
                else "catalog uncategorized scripts directly before relocation"
                if by_coverage.get("uncataloged", 0)
                else "script catalog coverage complete through direct, runner, or pattern rules"
            ),
        },
        "rows": [asdict(row) for row in rows],
        "pattern_direct_review_rows": [asdict(row) for row in pattern_review_rows],
        "stale_direct_catalog_paths": stale_catalog_paths,
    }


def exit_code_for(
    payload: Mapping[str, object],
    *,
    fail_on_uncataloged: bool,
    fail_on_stale_catalog: bool = False,
    fail_on_pattern_direct_review: bool = False,
) -> int:
    if not fail_on_uncataloged and not fail_on_stale_catalog and not fail_on_pattern_direct_review:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    if fail_on_uncataloged and int(summary_map.get("uncataloged") or 0):
        return 1
    if fail_on_stale_catalog and int(summary_map.get("stale_direct_catalog_entries") or 0):
        return 1
    if fail_on_pattern_direct_review and int(summary_map.get("pattern_direct_review_rows") or 0):
        return 1
    return 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "path",
        "coverage",
        "status",
        "owner",
        "safe_to_run",
        "cron_systemd",
        "size_bytes",
        "loc",
        "note",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Script Catalog Inventory",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Tracked scripts: `{summary_map.get('tracked_scripts')}`",
        f"- Total script LOC: `{summary_map.get('total_script_loc')}`",
        f"- Total script size bytes: `{summary_map.get('total_script_size_bytes')}`",
        f"- Large script review rows: `{summary_map.get('large_script_review_rows')}`",
        f"- Huge script review rows: `{summary_map.get('huge_script_review_rows')}`",
        f"- Direct catalog entries: `{summary_map.get('direct_catalog_entries')}`",
        f"- Stale direct catalog entries: `{summary_map.get('stale_direct_catalog_entries')}`",
        f"- Pattern direct-review rows: `{summary_map.get('pattern_direct_review_rows')}`",
        f"- Pattern direct-review by status: `{summary_map.get('pattern_direct_review_by_status')}`",
        f"- By coverage: `{summary_map.get('by_coverage')}`",
        f"- Uncategorized/uncataloged: `{summary_map.get('uncataloged')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Uncataloged Scripts",
        "",
    ]
    uncataloged = [row for row in rows if row.get("coverage") == "uncataloged"]
    if uncataloged:
        for row in uncataloged[:200]:
            lines.append(f"- `{row.get('path')}` status=`{row.get('status')}`")
    else:
        lines.append("- None.")
    pattern_review = [
        row for row in payload.get("pattern_direct_review_rows", []) if isinstance(row, Mapping)
    ]
    lines.extend(["", "## Pattern Direct-Review Rows", ""])
    if pattern_review:
        for row in pattern_review[:200]:
            lines.append(
                f"- `{row.get('path')}` status=`{row.get('status')}` "
                f"reason={row.get('review_reason')}"
            )
    else:
        lines.append("- None.")
    largest_scripts = [row for row in summary_map.get("largest_scripts", []) if isinstance(row, Mapping)]
    lines.extend(["", "## Largest Scripts", ""])
    if largest_scripts:
        for row in largest_scripts:
            lines.append(
                f"- `{row.get('path')}` loc={row.get('loc')} size={row.get('size_bytes')} "
                f"coverage={row.get('coverage')} status={row.get('status')}"
            )
    else:
        lines.append("- None.")
    stale_paths = payload.get("stale_direct_catalog_paths")
    stale = stale_paths if isinstance(stale_paths, list) else []
    lines.extend(["", "## Stale Direct Catalog Entries", ""])
    if stale:
        for path in stale[:200]:
            lines.append(f"- `{path}`")
    else:
        lines.append("- None.")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    parser.add_argument(
        "--fail-on-uncataloged",
        action="store_true",
        help="Return non-zero when tracked scripts are not covered by direct, runner, or pattern catalog rules.",
    )
    parser.add_argument(
        "--fail-on-stale-catalog",
        action="store_true",
        help="Return non-zero when docs/script-catalog.md has direct rows for paths not tracked by git.",
    )
    parser.add_argument(
        "--fail-on-pattern-direct-review",
        action="store_true",
        help="Return non-zero when live/trading-adjacent pattern-managed scripts need direct catalog review.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_inventory()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "script_catalog_inventory "
        f"tracked_scripts={summary['tracked_scripts']} "
        f"total_script_loc={summary['total_script_loc']} "
        f"large_script_review_rows={summary['large_script_review_rows']} "
        f"huge_script_review_rows={summary['huge_script_review_rows']} "
        f"by_coverage={summary['by_coverage']} "
        f"uncataloged={summary['uncataloged']} "
        f"stale_direct_catalog_entries={summary['stale_direct_catalog_entries']} "
        f"pattern_direct_review_rows={summary['pattern_direct_review_rows']}"
    )
    return exit_code_for(
        payload,
        fail_on_uncataloged=args.fail_on_uncataloged,
        fail_on_stale_catalog=args.fail_on_stale_catalog,
        fail_on_pattern_direct_review=args.fail_on_pattern_direct_review,
    )


if __name__ == "__main__":
    raise SystemExit(main())
