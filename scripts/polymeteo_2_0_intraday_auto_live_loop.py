#!/usr/bin/env python3
"""Lightweight server loop for explicit intraday live auto-bot runs."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import log_file  # noqa: E402
from scripts.polymeteo_2_0_intraday_auto_live import live_loop_steps, run_intraday_auto_live  # noqa: E402


DEFAULT_INTERVAL_SECONDS = 15 * 60
DEFAULT_LOOP_LOG_JSONL = log_file("intraday_auto_live_loop.jsonl")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def append_loop_log(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def run_once(*, log_jsonl: Path = DEFAULT_LOOP_LOG_JSONL) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        payload = run_intraday_auto_live(steps=live_loop_steps())
        summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
        row = {
            "timestamp_utc": now_utc(),
            "status": "ok",
            "duration_s": round(time.perf_counter() - started, 3),
            "summary": dict(summary),
        }
        try:
            from scripts.polymeteo_autonomous_status import run_autonomous_status

            status_payload = run_autonomous_status()
            row["autonomous_status"] = status_payload.get("status")
            row["autonomous_blockers"] = len(status_payload.get("blockers") or [])
        except Exception as exc:  # pragma: no cover - status should not kill loop.
            row["autonomous_status"] = "status_error"
            row["autonomous_status_error"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # pragma: no cover - defensive loop guard.
        row = {
            "timestamp_utc": now_utc(),
            "status": "error",
            "duration_s": round(time.perf_counter() - started, 3),
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
    append_loop_log(log_jsonl, row)
    return row


def run_loop(
    *,
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
    max_runs: int | None = None,
    log_jsonl: Path = DEFAULT_LOOP_LOG_JSONL,
) -> int:
    runs = 0
    while True:
        row = run_once(log_jsonl=log_jsonl)
        print(
            "intraday_auto_live_loop "
            f"status={row.get('status')} duration={row.get('duration_s')}s "
            f"timestamp={row.get('timestamp_utc')}",
            flush=True,
        )
        runs += 1
        if max_runs is not None and runs >= max_runs:
            return 0
        time.sleep(max(60, int(interval_seconds)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-seconds", type=int, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--max-runs", type=int, default=None)
    parser.add_argument("--log-jsonl", type=Path, default=DEFAULT_LOOP_LOG_JSONL)
    args = parser.parse_args()
    return run_loop(
        interval_seconds=args.interval_seconds,
        max_runs=args.max_runs,
        log_jsonl=args.log_jsonl,
    )


if __name__ == "__main__":
    raise SystemExit(main())
