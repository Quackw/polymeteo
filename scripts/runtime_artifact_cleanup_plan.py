#!/usr/bin/env python3
"""Build a non-destructive cleanup plan for remaining runtime artifacts.

This is the second layer after ``archive_runtime_artifacts.py``. It does not
move, compress, truncate, or delete files. The output is an operator plan that
separates safe already-handled items from files that need an explicit
cold-archive, compression, or prune decision.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from audit_runtime_artifacts import ArtifactRow, build_rows, human_size
else:
    from scripts.audit_runtime_artifacts import ArtifactRow, build_rows, human_size


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
REPORT_JSON = REPORT_DIR / "runtime_artifact_cleanup_plan.json"
REPORT_CSV = REPORT_DIR / "runtime_artifact_cleanup_plan.csv"
REPORT_MD = REPORT_DIR / "runtime_artifact_cleanup_plan.md"


@dataclass(frozen=True)
class PlanRow:
    path: str
    size_bytes: int
    age_days: float | None
    policy: str
    action: str
    plan_bucket: str
    operator_decision: str
    safety_note: str


def plan_bucket_for(row: ArtifactRow) -> tuple[str, str, str]:
    if row.kind != "cleanup_candidate":
        return ("ignore_non_candidate", "none", "directory and missing rows are context only")
    if row.path.endswith(".lock"):
        return (
            "manual_lock_review",
            "verify no local process owns the lock before removing by hand",
            "lock files are never moved automatically",
        )
    if row.action in {"rotate_or_prune", "review_then_prune"}:
        return (
            "safe_runtime_archive",
            "run archive_runtime_artifacts.py first; apply only if dry-run shows candidates",
            "safe archiver moves files into archive/runtime_artifacts and does not delete",
        )
    if row.action == "archive_or_compress":
        return (
            "compress_or_cold_archive",
            "choose gzip/cold-archive target before applying any move or compression",
            "history/live archive files can support replay or audit work",
        )
    if row.action == "archive_or_prune":
        return (
            "generated_report_archive_review",
            "confirm report is reproducible or cold-archived before prune/compress",
            "reports/analysis can contain operator evidence used for audits",
        )
    if row.action == "preserve_or_cold_archive":
        return (
            "preserve_until_cold_archive_exists",
            "do not move until a cold archive and restore path are documented",
            "raw and research history are expensive to rebuild",
        )
    return (
        "manual_policy_review",
        "add a specific retention policy before changing this file",
        "unknown action class is intentionally fail-closed",
    )


def build_plan(rows: list[ArtifactRow]) -> list[PlanRow]:
    plan: list[PlanRow] = []
    for row in rows:
        if row.kind != "cleanup_candidate":
            continue
        bucket, decision, note = plan_bucket_for(row)
        plan.append(
            PlanRow(
                path=row.path,
                size_bytes=row.size_bytes,
                age_days=row.age_days,
                policy=row.policy,
                action=row.action,
                plan_bucket=bucket,
                operator_decision=decision,
                safety_note=note,
            )
        )
    plan.sort(key=lambda item: (item.plan_bucket, -item.size_bytes, item.path))
    return plan


def summarize(plan: list[PlanRow]) -> dict[str, object]:
    by_bucket: dict[str, dict[str, int]] = {}
    for row in plan:
        bucket = by_bucket.setdefault(row.plan_bucket, {"rows": 0, "bytes": 0})
        bucket["rows"] += 1
        bucket["bytes"] += row.size_bytes

    manual_or_cold = [
        row
        for row in plan
        if row.plan_bucket
        not in {
            "safe_runtime_archive",
        }
    ]
    return {
        "schema_version": 1,
        "dry_run": True,
        "rows": len(plan),
        "candidate_bytes": sum(row.size_bytes for row in plan),
        "candidate_size": human_size(sum(row.size_bytes for row in plan)),
        "by_bucket": by_bucket,
        "manual_or_cold_archive_rows": len(manual_or_cold),
        "manual_or_cold_archive_bytes": sum(row.size_bytes for row in manual_or_cold),
        "next_action": (
            "review bucketed plan; do not apply compression, prune, or lock removal without a separate confirmation"
        ),
    }


def write_reports(plan: list[PlanRow]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    summary = summarize(plan)
    payload = {
        **summary,
        "rows_detail": [asdict(row) for row in plan],
    }
    REPORT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "path",
                "size_bytes",
                "age_days",
                "policy",
                "action",
                "plan_bucket",
                "operator_decision",
                "safety_note",
            ],
        )
        writer.writeheader()
        for row in plan:
            data = asdict(row)
            data["age_days"] = "" if row.age_days is None else f"{row.age_days:.2f}"
            writer.writerow(data)

    lines = [
        "# Runtime Artifact Cleanup Plan",
        "",
        f"- Dry run: `{summary['dry_run']}`",
        f"- Candidate rows: `{summary['rows']}`",
        f"- Candidate bytes: `{summary['candidate_size']}`",
        f"- Manual/cold-archive rows: `{summary['manual_or_cold_archive_rows']}`",
        f"- Manual/cold-archive bytes: `{human_size(int(summary['manual_or_cold_archive_bytes']))}`",
        "",
        "## Buckets",
        "",
    ]
    for bucket, stats in sorted(summary["by_bucket"].items()):
        lines.append(f"- `{bucket}`: `{stats['rows']}` rows, `{human_size(stats['bytes'])}`")

    lines.extend(["", "## Top Rows", ""])
    for row in sorted(plan, key=lambda item: item.size_bytes, reverse=True)[:30]:
        age = "unknown age" if row.age_days is None else f"{row.age_days:.1f}d"
        lines.append(
            f"- `{row.path}`: `{human_size(row.size_bytes)}`, {age}, "
            f"`{row.plan_bucket}` - {row.operator_decision}"
        )

    lines.extend(
        [
            "",
            "## Safety",
            "",
            "- This plan is dry-run only.",
            "- Do not remove lock files until process ownership is checked.",
            "- Do not compress or prune history/report files without a separate cold-archive or reproducibility decision.",
            "- This plan does not change live, risk, orders, Telegram gates, or runtime state.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-n", type=int, default=20, help="max old files to inspect per policy")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = build_rows(top_n=max(1, args.top_n))
    plan = build_plan(rows)
    write_reports(plan)
    summary = summarize(plan)
    print(f"runtime_artifact_cleanup_plan rows={summary['rows']} candidate_bytes={summary['candidate_bytes']}")
    print(f"manual_or_cold_archive_rows={summary['manual_or_cold_archive_rows']}")
    print(f"report={REPORT_MD}")
    print(f"json={REPORT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
