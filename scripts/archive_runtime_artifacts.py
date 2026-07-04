#!/usr/bin/env python3
"""Safely archive disposable runtime artifacts.

Default mode is dry-run. With --apply, only conservative policy classes are
moved into archive/runtime_artifacts/<timestamp>/ with a manifest. This script
does not delete files and intentionally skips model history and generated
analysis datasets.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from audit_runtime_artifacts import ArtifactRow, build_rows, human_size
else:
    from scripts.audit_runtime_artifacts import ArtifactRow, build_rows, human_size


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_ROOT = ROOT / "archive" / "runtime_artifacts"
SAFE_ACTIONS = {"review_then_prune", "rotate_or_prune"}
SAFE_POLICIES = {"data/quarantine", "runtime", "logs"}
PROTECTED_RUNTIME_SENTINELS = {
    "runtime/alerts_disabled",
    "runtime/telegram_outbound_disabled",
}


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def is_safe_candidate(row: ArtifactRow) -> bool:
    return (
        row.kind == "cleanup_candidate"
        and row.action in SAFE_ACTIONS
        and row.policy in SAFE_POLICIES
        and not row.path.endswith(".lock")
        and row.path not in PROTECTED_RUNTIME_SENTINELS
    )


def collect_candidates(top_n: int) -> list[ArtifactRow]:
    rows = build_rows(top_n=top_n)
    return [row for row in rows if is_safe_candidate(row)]


def archive_candidate(row: ArtifactRow, batch_dir: Path) -> dict:
    source = ROOT / row.path
    target = batch_dir / row.path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))
    return {
        **asdict(row),
        "archived_to": str(target.relative_to(ROOT)),
    }


def write_manifest(batch_dir: Path, entries: list[dict], dry_run: bool) -> Path:
    batch_dir.mkdir(parents=True, exist_ok=True)
    manifest = batch_dir / ("dry_run_manifest.jsonl" if dry_run else "manifest.jsonl")
    with manifest.open("w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return manifest


def build_summary(
    *,
    mode: str,
    entries: list[dict],
    candidate_bytes: int,
    manifest: Path,
    batch_dir: Path,
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "mode": mode,
        "dry_run": mode == "dry-run",
        "entries": len(entries),
        "candidate_bytes": candidate_bytes,
        "candidate_size": human_size(candidate_bytes),
        "safe_actions": sorted(SAFE_ACTIONS),
        "safe_policies": sorted(SAFE_POLICIES),
        "batch_dir": str(batch_dir.relative_to(ROOT)),
        "manifest": str(manifest.relative_to(ROOT)),
        "next_action": (
            "review dry-run manifest before rerunning with --apply"
            if mode == "dry-run"
            else "review archive manifest and verify live health"
        ),
    }


def write_summary(batch_dir: Path, summary: dict[str, object]) -> Path:
    path = batch_dir / "summary.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-n", type=int, default=50, help="max old files to inspect per policy")
    parser.add_argument("--apply", action="store_true", help="move safe candidates into archive/")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    candidates = collect_candidates(top_n=max(1, args.top_n))
    batch_dir = ARCHIVE_ROOT / utc_stamp()
    total_bytes = sum(row.size_bytes for row in candidates)

    if args.apply:
        entries = [archive_candidate(row, batch_dir) for row in candidates if (ROOT / row.path).exists()]
        manifest = write_manifest(batch_dir, entries, dry_run=False)
        summary = build_summary(
            mode="apply",
            entries=entries,
            candidate_bytes=total_bytes,
            manifest=manifest,
            batch_dir=batch_dir,
        )
        summary_path = write_summary(batch_dir, summary)
        print(f"mode=apply")
        print(f"archived={len(entries)}")
    else:
        entries = [
            {
                **asdict(row),
                "would_archive_to": str((batch_dir / row.path).relative_to(ROOT)),
            }
            for row in candidates
        ]
        manifest = write_manifest(batch_dir, entries, dry_run=True)
        summary = build_summary(
            mode="dry-run",
            entries=entries,
            candidate_bytes=total_bytes,
            manifest=manifest,
            batch_dir=batch_dir,
        )
        summary_path = write_summary(batch_dir, summary)
        print(f"mode=dry-run")
        print(f"candidates={len(entries)}")

    print(f"candidate_bytes={total_bytes}")
    print(f"candidate_size={human_size(total_bytes)}")
    print(f"manifest={manifest}")
    print(f"summary={summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
