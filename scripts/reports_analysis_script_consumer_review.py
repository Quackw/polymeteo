#!/usr/bin/env python3
"""Review script/analysis consumers that keep reports/analysis paths unarchived.

This is a read-only planner. It joins the reports consumer-reference review
with script catalog coverage so cleanup can prioritize pattern-managed,
research, and analysis-only consumers before any archive moves.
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
from typing import Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import reports_analysis_consumer_reference_review as consumer_review
from scripts import script_catalog_inventory


REPORT_DIR = ROOT / "reports" / "analysis"
OUTPUT_JSON = REPORT_DIR / "reports_analysis_script_consumer_review.json"
OUTPUT_CSV = REPORT_DIR / "reports_analysis_script_consumer_review.csv"
OUTPUT_MD = REPORT_DIR / "reports_analysis_script_consumer_review.md"


@dataclass(frozen=True)
class ScriptConsumerReviewRow:
    source_path: str
    consumer_path: str
    consumer_kind: str
    catalog_coverage: str
    catalog_status: str
    catalog_owner: str
    safe_to_run: str
    cron_systemd: str
    report_family: str
    recommended_action: str
    migration_risk: str
    reason: str


@dataclass(frozen=True)
class ScriptConsumerSummaryRow:
    consumer_path: str
    consumer_kind: str
    catalog_coverage: str
    catalog_status: str
    catalog_owner: str
    safe_to_run: str
    cron_systemd: str
    report_count: int
    edge_count: int
    families: str
    highest_migration_risk: str
    recommended_action: str
    next_safe_step: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def split_samples(samples: str) -> list[str]:
    return [sample.strip() for sample in samples.split(",") if sample.strip()]


def report_family(path: str) -> str:
    if "/" in path:
        return path.split("/", 1)[0]
    return path.split("_", 1)[0] if "_" in path else Path(path).stem


def consumer_kind(path: str) -> str:
    if path.startswith("scripts/"):
        return "script"
    if path.startswith("analysis/"):
        return "analysis_module"
    return "other"


def action_for_consumer(
    *,
    kind: str,
    coverage: str,
    status: str,
    cron_systemd: str,
) -> tuple[str, str, str]:
    if cron_systemd == "yes" or coverage == "runner_managed":
        return (
            "keep_until_runner_consumer_migrated",
            "high",
            "runner/systemd consumer path must stay stable until migration",
        )
    if kind == "analysis_module":
        return (
            "review_analysis_module_reference",
            "medium",
            "analysis module references report path; migrate to manifest/current pointer if still useful",
        )
    if coverage == "direct_catalog":
        if status in {"analysis_report", "analysis_helper", "research_backfill", "repair_report"}:
            return (
                "candidate_direct_catalog_consumer_migration",
                "low",
                "direct catalog research/report consumer can be migrated deliberately",
            )
        return (
            "review_direct_catalog_consumer",
            "medium",
            "direct catalog consumer needs owner review before archive",
        )
    if coverage == "pattern_catalog":
        return (
            "candidate_pattern_consumer_migration",
            "medium",
            "pattern-managed script should get direct owner decision or manifest/current pointer",
        )
    if coverage == "uncataloged":
        return (
            "catalog_consumer_before_archive",
            "high",
            "uncataloged script consumer must be cataloged before archive work",
        )
    return (
        "manual_consumer_review_required",
        "medium",
        "consumer path is outside known script catalog classes",
    )


def build_script_lookup(root: Path = ROOT) -> dict[str, Mapping[str, object]]:
    inventory = script_catalog_inventory.build_inventory(root)
    return {
        str(row.get("path") or ""): row
        for row in inventory.get("rows", [])
        if isinstance(row, Mapping) and str(row.get("path") or "")
    }


def row_for_consumer(
    *,
    source_path: str,
    consumer_path: str,
    script_lookup: Mapping[str, Mapping[str, object]],
) -> ScriptConsumerReviewRow:
    kind = consumer_kind(consumer_path)
    catalog = script_lookup.get(consumer_path, {}) if kind == "script" else {}
    coverage = str(catalog.get("coverage") or ("analysis_module" if kind == "analysis_module" else "uncataloged"))
    status = str(catalog.get("status") or ("analysis_module" if kind == "analysis_module" else ""))
    owner = str(catalog.get("owner") or ("analysis" if kind == "analysis_module" else "unknown"))
    safe_to_run = str(catalog.get("safe_to_run") or ("library/module" if kind == "analysis_module" else "unknown"))
    cron_systemd = str(catalog.get("cron_systemd") or "no")
    action, risk, reason = action_for_consumer(
        kind=kind,
        coverage=coverage,
        status=status,
        cron_systemd=cron_systemd,
    )
    return ScriptConsumerReviewRow(
        source_path=source_path,
        consumer_path=consumer_path,
        consumer_kind=kind,
        catalog_coverage=coverage,
        catalog_status=status,
        catalog_owner=owner,
        safe_to_run=safe_to_run,
        cron_systemd=cron_systemd,
        report_family=report_family(source_path),
        recommended_action=action,
        migration_risk=risk,
        reason=reason,
    )


def highest_risk(rows: list[ScriptConsumerReviewRow]) -> str:
    risk_rank = {"high": 0, "medium": 1, "low": 2}
    return min((row.migration_risk for row in rows), key=lambda risk: risk_rank.get(risk, 9), default="unknown")


def summary_action(rows: list[ScriptConsumerReviewRow]) -> tuple[str, str]:
    actions = {row.recommended_action for row in rows}
    if "keep_until_runner_consumer_migrated" in actions:
        return (
            "defer_runner_consumer_migration",
            "map runner contract first; do not change report path until runner smoke coverage exists",
        )
    if "catalog_consumer_before_archive" in actions:
        return (
            "catalog_before_migration",
            "add direct script catalog row before changing report path references",
        )
    if "review_analysis_module_reference" in actions:
        return (
            "review_analysis_module_outputs",
            "decide whether outputs are curated keep, current pointer, or archive candidates",
        )
    if "candidate_pattern_consumer_migration" in actions:
        return (
            "migrate_pattern_consumer_paths",
            "replace direct report paths with manifest/current pointers in a focused batch",
        )
    if "candidate_direct_catalog_consumer_migration" in actions:
        return (
            "migrate_direct_consumer_paths",
            "replace direct report paths with manifest/current pointers after owner review",
        )
    return (
        "manual_consumer_review_required",
        "review owner/status before path migration",
    )


def build_consumer_summaries(rows: list[ScriptConsumerReviewRow]) -> list[ScriptConsumerSummaryRow]:
    by_consumer: dict[str, list[ScriptConsumerReviewRow]] = {}
    for row in rows:
        by_consumer.setdefault(row.consumer_path, []).append(row)

    summaries: list[ScriptConsumerSummaryRow] = []
    for consumer_path, consumer_rows in by_consumer.items():
        first = consumer_rows[0]
        action, next_step = summary_action(consumer_rows)
        summaries.append(
            ScriptConsumerSummaryRow(
                consumer_path=consumer_path,
                consumer_kind=first.consumer_kind,
                catalog_coverage=first.catalog_coverage,
                catalog_status=first.catalog_status,
                catalog_owner=first.catalog_owner,
                safe_to_run=first.safe_to_run,
                cron_systemd=first.cron_systemd,
                report_count=len({row.source_path for row in consumer_rows}),
                edge_count=len(consumer_rows),
                families=", ".join(sorted({row.report_family for row in consumer_rows})),
                highest_migration_risk=highest_risk(consumer_rows),
                recommended_action=action,
                next_safe_step=next_step,
            )
        )
    risk_rank = {"high": 0, "medium": 1, "low": 2}
    summaries.sort(
        key=lambda row: (
            risk_rank.get(row.highest_migration_risk, 9),
            -row.edge_count,
            row.consumer_path,
        )
    )
    return summaries


def build_review(root: Path = ROOT) -> dict[str, object]:
    consumer_payload = consumer_review.build_review(root)
    consumer_rows = [row for row in consumer_payload.get("rows", []) if isinstance(row, Mapping)]
    script_lookup = build_script_lookup(root)
    rows: list[ScriptConsumerReviewRow] = []
    seen: set[tuple[str, str]] = set()
    for report_row in consumer_rows:
        if report_row.get("reference_class") != "script_or_analysis_reference":
            continue
        source_path = str(report_row.get("source_path") or "")
        consumers = split_samples(str(report_row.get("script_reference_samples") or ""))
        for consumer_path in consumers:
            key = (source_path, consumer_path)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                row_for_consumer(
                    source_path=source_path,
                    consumer_path=consumer_path,
                    script_lookup=script_lookup,
                )
            )
    rows.sort(
        key=lambda row: (
            {"high": 0, "medium": 1, "low": 2}.get(row.migration_risk, 9),
            row.recommended_action,
            row.consumer_path,
            row.source_path,
        )
    )

    by_action = Counter(row.recommended_action for row in rows)
    by_risk = Counter(row.migration_risk for row in rows)
    by_coverage = Counter(row.catalog_coverage for row in rows)
    by_family = Counter(row.report_family for row in rows)
    by_consumer = Counter(row.consumer_path for row in rows)
    consumer_summaries = build_consumer_summaries(rows)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "mode": "reports_analysis_script_consumer_review",
        "dry_run": True,
        "source_consumer_review_generated_at_utc": consumer_payload.get("generated_at_utc"),
        "summary": {
            "consumer_edges": len(rows),
            "unique_reports": len({row.source_path for row in rows}),
            "unique_consumers": len({row.consumer_path for row in rows}),
            "runner_or_systemd_edges": sum(
                1 for row in rows if row.cron_systemd == "yes" or row.catalog_coverage == "runner_managed"
            ),
            "candidate_migration_edges": (
                by_action.get("candidate_direct_catalog_consumer_migration", 0)
                + by_action.get("candidate_pattern_consumer_migration", 0)
            ),
            "analysis_module_edges": by_action.get("review_analysis_module_reference", 0),
            "by_recommended_action": dict(sorted(by_action.items())),
            "by_migration_risk": dict(sorted(by_risk.items())),
            "by_catalog_coverage": dict(sorted(by_coverage.items())),
            "top_report_families": dict(by_family.most_common(12)),
            "top_consumers": dict(by_consumer.most_common(12)),
            "top_consumer_summary_rows": [asdict(row) for row in consumer_summaries[:12]],
            "next_action": (
                "migrate pattern/direct report consumers to manifest/current pointers"
                if rows
                else "no script or analysis report consumers remain"
            ),
        },
        "rows": [asdict(row) for row in rows],
        "consumer_summaries": [asdict(row) for row in consumer_summaries],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / OUTPUT_JSON.name
    csv_path = output_dir / OUTPUT_CSV.name
    md_path = output_dir / OUTPUT_MD.name
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    consumer_summaries = [row for row in payload.get("consumer_summaries", []) if isinstance(row, Mapping)]
    fieldnames = [
        "source_path",
        "consumer_path",
        "consumer_kind",
        "catalog_coverage",
        "catalog_status",
        "catalog_owner",
        "safe_to_run",
        "cron_systemd",
        "report_family",
        "recommended_action",
        "migration_risk",
        "reason",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})

    consumer_csv_path = output_dir / "reports_analysis_script_consumer_summary.csv"
    consumer_fieldnames = [
        "consumer_path",
        "consumer_kind",
        "catalog_coverage",
        "catalog_status",
        "catalog_owner",
        "safe_to_run",
        "cron_systemd",
        "report_count",
        "edge_count",
        "families",
        "highest_migration_risk",
        "recommended_action",
        "next_safe_step",
    ]
    with consumer_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=consumer_fieldnames)
        writer.writeheader()
        for row in consumer_summaries:
            writer.writerow({field: row.get(field, "") for field in consumer_fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Reports Analysis Script Consumer Review",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Dry run: `{payload.get('dry_run')}`",
        f"- Consumer edges: `{summary_map.get('consumer_edges', 0)}`",
        f"- Unique reports: `{summary_map.get('unique_reports', 0)}`",
        f"- Unique consumers: `{summary_map.get('unique_consumers', 0)}`",
        f"- Runner/systemd edges: `{summary_map.get('runner_or_systemd_edges', 0)}`",
        f"- Candidate migration edges: `{summary_map.get('candidate_migration_edges', 0)}`",
        f"- Analysis module edges: `{summary_map.get('analysis_module_edges', 0)}`",
        f"- By recommended action: `{summary_map.get('by_recommended_action', {})}`",
        f"- By migration risk: `{summary_map.get('by_migration_risk', {})}`",
        f"- By catalog coverage: `{summary_map.get('by_catalog_coverage', {})}`",
        f"- Top report families: `{summary_map.get('top_report_families', {})}`",
        f"- Top consumers: `{summary_map.get('top_consumers', {})}`",
        f"- Next action: `{summary_map.get('next_action', '')}`",
        "",
        "## Top Consumer Summary",
        "",
    ]
    if consumer_summaries:
        for row in consumer_summaries[:20]:
            lines.append(
                "- "
                f"`{row.get('consumer_path')}` "
                f"edges={row.get('edge_count')} "
                f"reports={row.get('report_count')} "
                f"risk={row.get('highest_migration_risk')} "
                f"action={row.get('recommended_action')}"
            )
    else:
        lines.append("- No script/analysis consumers.")
    lines.extend([
        "",
        "## Top Consumer Edges",
        "",
    ])
    if rows:
        for row in rows[:40]:
            lines.append(
                "- "
                f"`{row.get('consumer_path')}` -> `{row.get('source_path')}` "
                f"action={row.get('recommended_action')} "
                f"risk={row.get('migration_risk')} "
                f"coverage={row.get('catalog_coverage')}"
            )
    else:
        lines.append("- No script/analysis consumer edges.")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def exit_code_for(payload: Mapping[str, object], *, fail_on_runner_edges: bool) -> int:
    if not fail_on_runner_edges:
        return 0
    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    return 1 if int(summary_map.get("runner_or_systemd_edges") or 0) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-write", action="store_true", help="Do not write JSON/CSV/MD outputs.")
    parser.add_argument(
        "--fail-on-runner-edges",
        action="store_true",
        help="Exit non-zero if runner/systemd consumers still reference archive-plan reports.",
    )
    args = parser.parse_args()

    payload = build_review()
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "reports_analysis_script_consumer_review "
        f"consumer_edges={summary['consumer_edges']} "
        f"unique_reports={summary['unique_reports']} "
        f"unique_consumers={summary['unique_consumers']} "
        f"runner_or_systemd_edges={summary['runner_or_systemd_edges']} "
        f"candidate_migration_edges={summary['candidate_migration_edges']} "
        f"analysis_module_edges={summary['analysis_module_edges']}"
    )
    return exit_code_for(payload, fail_on_runner_edges=args.fail_on_runner_edges)


if __name__ == "__main__":
    raise SystemExit(main())
