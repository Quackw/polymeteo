#!/usr/bin/env python3
"""Report runtime/data artifacts that are candidates for cleanup.

This script is intentionally non-destructive. It writes a Markdown and CSV
report so the operator can review size, age, and recommended action before any
cleanup command exists.
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
REPORT_MD = REPORT_DIR / "runtime_artifact_audit.md"
REPORT_CSV = REPORT_DIR / "runtime_artifact_audit.csv"
REPORT_JSON = REPORT_DIR / "runtime_artifact_audit.json"


@dataclass(frozen=True)
class Policy:
    path: str
    retain_days: int | None
    action: str
    note: str


@dataclass(frozen=True)
class ArtifactRow:
    path: str
    kind: str
    size_bytes: int
    age_days: float | None
    policy: str
    action: str
    note: str


POLICIES = [
    Policy("data/backtest_snapshots", 30, "archive_or_compress", "snapshot history; useful but grows quickly"),
    Policy("data/live/archive", 14, "archive_or_compress", "live archive cache"),
    Policy("data/quarantine", 7, "review_then_prune", "staging/quarantine data should not accumulate"),
    Policy("logs", 14, "rotate_or_prune", "operator logs are disposable after review"),
    Policy("runtime", 7, "review_then_prune", "runtime heartbeat/state cache"),
    Policy("reports/analysis", 45, "archive_or_prune", "generated analysis reports"),
    Policy("reports/archive", 90, "archive_or_prune", "old generated reports"),
    Policy(
        "external/poly-market-backtesting",
        None,
        "move_outside_workspace",
        "large external project; weather-market analysis can use POLYMARKET_BACKTEST_DB after move",
    ),
    Policy("trader", None, "move_outside_workspace", "large external/local trading workspace"),
    Policy("data/raw", 365, "preserve_or_cold_archive", "raw source history; expensive to rebuild"),
    Policy("data/asian_history", 365, "preserve_or_cold_archive", "research/history dataset"),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def file_age_days(path: Path, now: datetime) -> float:
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (now - mtime).total_seconds() / 86400


def directory_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            total += child.stat().st_size
    return total


def human_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def iter_policy_rows(policy: Policy, now: datetime, top_n: int) -> list[ArtifactRow]:
    base = ROOT / policy.path
    if not base.exists():
        return [
            ArtifactRow(
                path=policy.path,
                kind="missing",
                size_bytes=0,
                age_days=None,
                policy=policy.path,
                action="none",
                note="path does not exist",
            )
        ]

    total_size = directory_size(base)
    rows = [
        ArtifactRow(
            path=policy.path,
            kind="directory",
            size_bytes=total_size,
            age_days=None,
            policy=policy.path,
            action=policy.action,
            note=policy.note,
        )
    ]

    if policy.retain_days is None:
        return rows

    candidates: list[ArtifactRow] = []
    for child in base.rglob("*"):
        if not child.is_file():
            continue
        age = file_age_days(child, now)
        if age < policy.retain_days:
            continue
        candidates.append(
            ArtifactRow(
                path=str(child.relative_to(ROOT)),
                kind="cleanup_candidate",
                size_bytes=child.stat().st_size,
                age_days=age,
                policy=policy.path,
                action=policy.action,
                note=f"older than {policy.retain_days} days",
            )
        )
    candidates.sort(key=lambda row: (row.size_bytes, row.age_days or 0), reverse=True)
    rows.extend(candidates[:top_n])
    return rows


def build_rows(top_n: int) -> list[ArtifactRow]:
    now = utc_now()
    rows: list[ArtifactRow] = []
    for policy in POLICIES:
        rows.extend(iter_policy_rows(policy, now, top_n))
    return rows


def build_summary(rows: list[ArtifactRow], *, generated_at_utc: str | None = None) -> dict[str, object]:
    directories = [row for row in rows if row.kind == "directory"]
    candidates = [row for row in rows if row.kind == "cleanup_candidate"]
    missing = [row for row in rows if row.kind == "missing"]
    by_action: dict[str, int] = {}
    for row in rows:
        by_action[row.action] = by_action.get(row.action, 0) + 1
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or utc_now().replace(microsecond=0).isoformat(),
        "root": str(ROOT),
        "dry_run": True,
        "policies": len(POLICIES),
        "directory_watchlist_rows": len(directories),
        "cleanup_candidates": len(candidates),
        "missing_policy_paths": [row.path for row in missing],
        "candidate_bytes": sum(row.size_bytes for row in candidates),
        "directory_bytes": sum(row.size_bytes for row in directories),
        "by_action": dict(sorted(by_action.items())),
        "next_action": (
            "review cleanup candidates before any archive/prune command"
            if candidates
            else "no files exceeded configured retention windows"
        ),
    }


def write_reports(rows: list[ArtifactRow]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with REPORT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["path", "kind", "size_bytes", "age_days", "policy", "action", "note"],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "path": row.path,
                    "kind": row.kind,
                    "size_bytes": row.size_bytes,
                    "age_days": "" if row.age_days is None else f"{row.age_days:.2f}",
                    "policy": row.policy,
                    "action": row.action,
                    "note": row.note,
                }
            )

    directories = [row for row in rows if row.kind == "directory"]
    candidates = [row for row in rows if row.kind == "cleanup_candidate"]
    candidate_bytes = sum(row.size_bytes for row in candidates)
    summary: Mapping[str, object] = build_summary(rows)
    REPORT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# Runtime Artifact Audit",
        "",
        f"- Generated UTC: `{summary['generated_at_utc']}`",
        f"- Root: `{ROOT}`",
        f"- Cleanup candidates shown: `{len(candidates)}`",
        f"- Candidate bytes in report: `{human_size(candidate_bytes)}`",
        "",
        "## Directory Watchlist",
        "",
    ]
    for row in sorted(directories, key=lambda item: item.size_bytes, reverse=True):
        lines.append(f"- `{row.path}`: `{human_size(row.size_bytes)}` -> `{row.action}` ({row.note})")

    lines.extend(["", "## Cleanup Candidates", ""])
    if candidates:
        for row in candidates:
            age = "unknown age" if row.age_days is None else f"{row.age_days:.1f}d"
            lines.append(
                f"- `{row.path}`: `{human_size(row.size_bytes)}`, {age}, "
                f"`{row.action}` ({row.note})"
            )
    else:
        lines.append("- No files exceeded the configured retention windows.")

    lines.extend(
        [
            "",
            "## Safety",
            "",
            "- This report is dry-run only.",
            "- Do not prune `data/raw` or city raw history unless it has a cold archive.",
            "- Do not move live `data/`, `runtime/`, or `logs/` paths while the bot is running.",
            "- Review this report before creating any destructive cleanup command.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-n", type=int, default=20, help="max old files to show per policy")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = build_rows(top_n=max(1, args.top_n))
    write_reports(rows)
    candidates = [row for row in rows if row.kind == "cleanup_candidate"]
    print(f"policies={len(POLICIES)}")
    print(f"cleanup_candidates={len(candidates)}")
    print(f"candidate_bytes={sum(row.size_bytes for row in candidates)}")
    print(f"report={REPORT_MD}")
    print(f"csv={REPORT_CSV}")
    print(f"json={REPORT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
