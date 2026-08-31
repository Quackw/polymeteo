#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = BASE_DIR / "config" / "server174_root_crontab_manifest_v1.json"


def active_entries(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def audit(crontab_text: str, manifest: dict[str, Any]) -> dict[str, Any]:
    entries = active_entries(crontab_text)
    jobs = manifest.get("jobs") or []
    job_results: list[dict[str, Any]] = []
    matched_indexes: set[int] = set()
    for job in jobs:
        schedule = str(job["schedule"])
        marker = str(job["command_contains"])
        matches = [i for i, line in enumerate(entries) if line.startswith(schedule + " ") and marker in line]
        matched_indexes.update(matches)
        job_results.append({"id": job["id"], "matches": len(matches), "ok": len(matches) == 1})

    prohibited = [
        fragment
        for fragment in manifest.get("prohibited_command_fragments") or []
        if any(fragment in line for line in entries)
    ]
    unregistered = [line for i, line in enumerate(entries) if i not in matched_indexes]
    count_ok = len(entries) == int(manifest["expected_entry_count"])
    ok = count_ok and all(row["ok"] for row in job_results) and not prohibited and not unregistered
    return {
        "status": "PROVEN" if ok else "BROKEN",
        "entry_count": len(entries),
        "expected_entry_count": int(manifest["expected_entry_count"]),
        "count_ok": count_ok,
        "jobs": job_results,
        "prohibited_fragments_found": prohibited,
        "unregistered_entries": unregistered,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Server174 root crontab against its canonical manifest.")
    parser.add_argument("--crontab-file", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    result = audit(
        args.crontab_file.read_text(encoding="utf-8"),
        json.loads(args.manifest.read_text(encoding="utf-8")),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "PROVEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
