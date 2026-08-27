#!/usr/bin/env python3
"""Run the large Server174 truth projection only when its inputs changed."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


DEFAULT_STATE = BASE_DIR / "runtime" / "weather_brain_truth_audit_inputs.json"


def input_paths() -> list[Path]:
    from scripts import weather_brain_truth_audit as audit

    paths = [
        audit.BRAIN_JSON,
        audit.FEATURE_LOG_JSONL,
        audit.JOURNAL_JSONL,
        audit.PAPER_CLOSEOUT_JSON,
        audit.SOURCE_CLOSEOUT_AUDIT_JSONL,
    ]
    for profile in audit.STATION_PROFILES.values():
        path = getattr(profile, "daily_path", None)
        if isinstance(path, Path):
            paths.append(path)
    return sorted(set(paths), key=str)


def fingerprint(paths: Iterable[Path]) -> tuple[str, list[dict[str, object]]]:
    rows: list[dict[str, object]] = []
    digest = hashlib.sha256()
    for path in paths:
        try:
            stat = path.stat()
            row = {
                "path": str(path),
                "exists": True,
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "inode": stat.st_ino,
            }
        except FileNotFoundError:
            row = {"path": str(path), "exists": False}
        encoded = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
        digest.update(encoded)
        rows.append(row)
    return digest.hexdigest(), rows


def atomic_json(path: Path, value: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(incoming, path)


def run(
    *,
    audit: Path,
    state: Path,
    force: bool = False,
    min_interval_sec: float = 0.0,
) -> str:
    before, _ = fingerprint(input_paths())
    try:
        previous = json.loads(state.read_text())
    except (OSError, json.JSONDecodeError):
        previous = {}
    if not force and previous.get("fingerprint") == before:
        return "unchanged_skip"
    previous_run_epoch = previous.get("last_run_epoch_sec")
    if previous_run_epoch is None and previous:
        try:
            previous_run_epoch = state.stat().st_mtime
        except OSError:
            previous_run_epoch = None
    if (
        not force
        and min_interval_sec > 0
        and previous_run_epoch is not None
        and time.time() - float(previous_run_epoch) < min_interval_sec
    ):
        return "changed_deferred"
    subprocess.run([sys.executable, str(audit)], check=True)
    after, rows = fingerprint(input_paths())
    atomic_json(state, {
        "schema_version": "weather_brain_truth_audit_input_gate_v1",
        "fingerprint": after,
        "inputs": rows,
        "audit": str(audit),
        "last_run_epoch_sec": time.time(),
    })
    return "forced_run" if force else "inputs_changed_run"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--min-interval-sec",
        type=float,
        default=float(os.environ.get("POLYMETEO_TRUTH_AUDIT_MIN_INTERVAL_SEC", "3600")),
        help="Minimum interval between full projection rewrites when inputs keep changing.",
    )
    args = parser.parse_args()
    status = run(
        audit=args.audit,
        state=args.state,
        force=args.force,
        min_interval_sec=args.min_interval_sec,
    )
    print(f"weather_brain_truth_audit_gate status={status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
