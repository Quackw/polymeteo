#!/usr/bin/env python3
"""Review plan for reports/analysis paths with tracked consumer references.

This script is read-only. It consumes the dry-run archive plan and classifies
referenced report paths so archive cleanup can separate active consumers from
legacy/docs/test-only references before any move is attempted.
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

from scripts import reports_analysis_archive_plan as archive_plan


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "reports_analysis_consumer_reference_review.json"
OUTPUT_CSV = REPORT_DIR / "reports_analysis_consumer_reference_review.csv"
OUTPUT_MD = REPORT_DIR / "reports_analysis_consumer_reference_review.md"

ACTIVE_TOP_LEVELS = {"forecast", "gates", "market", "trading", "core", "monitoring"}
REVIEW_TOP_LEVELS = {"scripts", "analysis"}
SOFT_REFERENCE_TOP_LEVELS = {"docs", "tests", "legacy", "experiments", "evidence"}


@dataclass(frozen=True)
class ConsumerReferenceReviewRow:
    source_path: str
    retention_class: str
    age_days: float
    size_bytes: int
    consumer_reference_count: int
    reference_class: str
    recommended_action: str
    active_reference_count: int
    script_reference_count: int
    doc_test_reference_count: int
    legacy_experiment_reference_count: int
    other_reference_count: int
    active_reference_samples: str
    script_reference_samples: str
    doc_test_reference_samples: str
    legacy_experiment_reference_samples: str
    other_reference_samples: str
    reason: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def split_samples(samples: str) -> list[str]:
    return [sample.strip() for sample in samples.split(",") if sample.strip()]


def top_level(path: str) -> str:
    return path.split("/", 1)[0] if "/" in path else "root"


def bucket_for_reference(path: str) -> str:
    top = top_level(path)
    if top in ACTIVE_TOP_LEVELS:
        return "active"
    if top in REVIEW_TOP_LEVELS:
        return "script"
    if top in {"docs", "tests"}:
        return "doc_test"
    if top in {"legacy", "experiments"}:
        return "legacy_experiment"
    return "other"


def reference_class_for(buckets: Counter[str]) -> tuple[str, str, str]:
    if buckets.get("active"):
        return (
            "active_code_reference",
            "keep_until_active_consumer_migrated",
            "active package or runtime-adjacent code references this report",
        )
    if buckets.get("script"):
        return (
            "script_or_analysis_reference",
            "review_script_consumer_before_archive",
            "scripts or analysis modules reference this report path",
        )
    if buckets.get("doc_test") and not buckets.get("legacy_experiment") and not buckets.get("other"):
        return (
            "docs_tests_only_reference",
            "candidate_after_doc_test_review",
            "only docs/tests reference this report path",
        )
    if buckets.get("legacy_experiment") and not buckets.get("doc_test") and not buckets.get("other"):
        return (
            "legacy_experiment_only_reference",
            "candidate_after_legacy_review",
            "only legacy or experiment code references this report path",
        )
    if buckets.get("doc_test") or buckets.get("legacy_experiment"):
        return (
            "mixed_soft_reference",
            "review_soft_references_before_archive",
            "docs/tests/legacy/experiment references are mixed with other paths",
        )
    return (
        "other_reference",
        "manual_reference_review_required",
        "reference source is outside known cleanup buckets",
    )


def join_limited(paths: Sequence[str], *, limit: int = 8) -> str:
    return ", ".join(paths[:limit])


def plan_row(row: Mapping[str, object]) -> ConsumerReferenceReviewRow | None:
    reference_count = int(row.get("consumer_reference_count") or 0)
    if not reference_count:
        return None

    samples = split_samples(str(row.get("consumer_reference_samples") or ""))
    by_bucket: dict[str, list[str]] = {
        "active": [],
        "script": [],
        "doc_test": [],
        "legacy_experiment": [],
        "other": [],
    }
    for sample in samples:
        by_bucket[bucket_for_reference(sample)].append(sample)

    bucket_counts = Counter({bucket: len(paths) for bucket, paths in by_bucket.items()})
    reference_class, recommended_action, reason = reference_class_for(bucket_counts)
    return ConsumerReferenceReviewRow(
        source_path=str(row.get("source_path") or ""),
        retention_class=str(row.get("retention_class") or ""),
        age_days=float(row.get("age_days") or 0.0),
        size_bytes=int(row.get("size_bytes") or 0),
        consumer_reference_count=reference_count,
        reference_class=reference_class,
        recommended_action=recommended_action,
        active_reference_count=bucket_counts.get("active", 0),
        script_reference_count=bucket_counts.get("script", 0),
        doc_test_reference_count=bucket_counts.get("doc_test", 0),
        legacy_experiment_reference_count=bucket_counts.get("legacy_experiment", 0),
        other_reference_count=bucket_counts.get("other", 0),
        active_reference_samples=join_limited(by_bucket["active"]),
        script_reference_samples=join_limited(by_bucket["script"]),
        doc_test_reference_samples=join_limited(by_bucket["doc_test"]),
        legacy_experiment_reference_samples=join_limited(by_bucket["legacy_experiment"]),
        other_reference_samples=join_limited(by_bucket["other"]),
        reason=reason,
    )


def build_review(root: Path = ROOT) -> dict[str, object]:
    plan_payload = archive_plan.build_archive_plan(root)
    plan_rows = [row for row in plan_payload.get("rows", []) if isinstance(row, Mapping)]
    rows = [planned for row in plan_rows if (planned := plan_row(row)) is not None]
    rows.sort(
        key=lambda row: (
            {
                "active_code_reference": 0,
                "script_or_analysis_reference": 1,
                "mixed_soft_reference": 2,
                "docs_tests_only_reference": 3,
                "legacy_experiment_only_reference": 4,
                "other_reference": 5,
            }.get(row.reference_class, 9),
            -row.consumer_reference_count,
            row.source_path,
        )
    )

    by_reference_class = Counter(row.reference_class for row in rows)
    by_action = Counter(row.recommended_action for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "reports_analysis_consumer_reference_review",
        "dry_run": True,
        "source_archive_plan_generated_at_utc": plan_payload.get("generated_at_utc"),
        "summary": {
            "referenced_rows": len(rows),
            "active_code_reference_rows": by_reference_class.get("active_code_reference", 0),
            "script_or_analysis_reference_rows": by_reference_class.get("script_or_analysis_reference", 0),
            "soft_reference_rows": (
                by_reference_class.get("docs_tests_only_reference", 0)
                + by_reference_class.get("legacy_experiment_only_reference", 0)
                + by_reference_class.get("mixed_soft_reference", 0)
            ),
            "other_reference_rows": by_reference_class.get("other_reference", 0),
            "candidate_after_reference_review_rows": (
                by_action.get("candidate_after_doc_test_review", 0)
                + by_action.get("candidate_after_legacy_review", 0)
            ),
            "by_reference_class": dict(sorted(by_reference_class.items())),
            "by_recommended_action": dict(sorted(by_action.items())),
            "top_reference_rows": [row.source_path for row in rows[:10]],
            "next_action": (
                "migrate active/script consumers before archive"
                if by_reference_class.get("active_code_reference") or by_reference_class.get("script_or_analysis_reference")
                else "review soft references for archive eligibility"
            ),
        },
        "rows": [asdict(row) for row in rows],
    }


def exit_code_for(payload: Mapping[str, object], *, fail_on_active_refs: bool) -> int:
    if not fail_on_active_refs:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    active_rows = int(summary_map.get("active_code_reference_rows") or 0)
    script_rows = int(summary_map.get("script_or_analysis_reference_rows") or 0)
    return 1 if active_rows or script_rows else 0


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    fieldnames = [
        "source_path",
        "retention_class",
        "age_days",
        "size_bytes",
        "consumer_reference_count",
        "reference_class",
        "recommended_action",
        "active_reference_count",
        "script_reference_count",
        "doc_test_reference_count",
        "legacy_experiment_reference_count",
        "other_reference_count",
        "active_reference_samples",
        "script_reference_samples",
        "doc_test_reference_samples",
        "legacy_experiment_reference_samples",
        "other_reference_samples",
        "reason",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Reports Analysis Consumer Reference Review",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Referenced rows: `{summary_map.get('referenced_rows', 0)}`",
        f"- Active-code reference rows: `{summary_map.get('active_code_reference_rows', 0)}`",
        f"- Script/analysis reference rows: `{summary_map.get('script_or_analysis_reference_rows', 0)}`",
        f"- Soft-reference rows: `{summary_map.get('soft_reference_rows', 0)}`",
        f"- Other-reference rows: `{summary_map.get('other_reference_rows', 0)}`",
        f"- Candidate-after-reference-review rows: `{summary_map.get('candidate_after_reference_review_rows', 0)}`",
        f"- By reference class: `{summary_map.get('by_reference_class', {})}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action', {})}`",
        f"- Next action: `{summary_map.get('next_action', '')}`",
        "",
        "## Top Reference Rows",
        "",
    ]
    if rows:
        for row in rows[:30]:
            lines.append(
                "- "
                f"`{row.get('source_path')}` "
                f"class={row.get('reference_class')} "
                f"refs={row.get('consumer_reference_count')} "
                f"action={row.get('recommended_action')}"
            )
    else:
        lines.append("- No consumer-referenced rows.")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Do not write JSON/CSV/MD outputs.")
    parser.add_argument(
        "--fail-on-active-refs",
        action="store_true",
        help="Exit non-zero if active code or script/analysis references remain.",
    )
    args = parser.parse_args()

    payload = build_review()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "reports_analysis_consumer_reference_review "
        f"referenced_rows={summary['referenced_rows']} "
        f"active_code_reference_rows={summary['active_code_reference_rows']} "
        f"script_or_analysis_reference_rows={summary['script_or_analysis_reference_rows']} "
        f"soft_reference_rows={summary['soft_reference_rows']} "
        f"candidate_after_reference_review_rows={summary['candidate_after_reference_review_rows']}"
    )
    return exit_code_for(payload, fail_on_active_refs=args.fail_on_active_refs)


if __name__ == "__main__":
    raise SystemExit(main())
