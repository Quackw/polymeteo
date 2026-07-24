#!/usr/bin/env python3
"""Serialize memory-heavy paper analytics so they cannot exhaust the live VPS."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/weather-hunt/new-chat")
LOCK = Path("/run/lock/weather-hunt-heavy-replay.lock")
STATUS = ROOT / "outputs" / "weather_analysis_scheduler_status.json"
TASKS = {
    "three_layers_audit": (
        ("work/build_active_market_coverage_reconciliation.py",),
        ("work/audit_three_weather_layers.py",),
    ),
    "b06_route": (
        ("work/build_b11_provisional_official_floor.py",),
        ("work/build_official_max_revision_journal.py",),
        ("work/build_b06_source_lag_recovery.py", "--stake-usd", "1"),
        ("work/build_wu_only_lag_shadow.py", "--stake-usd", "1"),
        ("work/build_wu_fast_lag_shadow.py", "--stake-usd", "1"),
        ("work/build_strategy_ledger.py",),
        ("work/build_b10_shadow_signal_router.py", "--start-date", "2026-07-17"),
        ("work/build_active_market_coverage_reconciliation.py",),
        ("work/build_system_end_to_end_contract.py",),
    ),
    "us_range": (
        ("work/build_us_range_flip_radar.py",),
        ("work/build_strategy_ledger.py",),
    ),
    "asia_flip": (
        ("work/build_asia_fast_flip_radar.py",),
        ("work/build_strategy_ledger.py",),
    ),
    "causal": (
        ("work/build_causal_candidate_journal.py",),
        ("work/build_source_lag_causal_journal.py",),
        ("work/build_cheap_exact_yes_cohort.py",),
        ("work/build_low_entry_radar.py",),
        ("work/build_trajectory_edge_radar.py",),
        ("work/build_three_bucket_ladder.py",),
        ("work/build_b11_provisional_official_floor.py",),
        ("work/build_official_max_revision_journal.py",),
        ("work/build_b06_source_lag_recovery.py", "--stake-usd", "1"),
        ("work/build_wu_only_lag_shadow.py", "--stake-usd", "1"),
        ("work/build_wu_fast_lag_shadow.py", "--stake-usd", "1"),
        ("work/build_strategy_ledger.py",),
        ("work/build_b07_exit_proof_scorecard.py",),
        (
            "work/build_b09_telegram_coverage_audit.py",
            "--start-date",
            "2026-07-16",
        ),
        ("work/build_b08_alert_dedup_shadow.py", "--start-date", "2026-07-10"),
        ("work/build_b10_shadow_signal_router.py", "--start-date", "2026-07-17"),
        ("work/build_active_market_coverage_reconciliation.py",),
        ("work/build_system_end_to_end_contract.py",),
    ),
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def acquire(handle, timeout: int) -> float:
    started = time.monotonic()
    while True:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return time.monotonic() - started
        except BlockingIOError:
            if time.monotonic() - started >= timeout:
                raise TimeoutError(
                    f"analysis lock remained busy for {timeout}s"
                )
            time.sleep(5)


def run_script(relative: str, arguments: tuple[str, ...]) -> str:
    script = ROOT / relative
    completed = subprocess.run(
        [sys.executable, "-B", str(script), *arguments],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-2000:]
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(
            f"{relative} exited with status {completed.returncode}{suffix}"
        )
    return completed.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    parser.add_argument("--lock-timeout-sec", type=int, default=1800)
    args = parser.parse_args()
    started_at = now_utc()
    started = time.monotonic()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        waited = acquire(lock, args.lock_timeout_sec)
        runs = []
        try:
            for command in TASKS[args.task]:
                stdout = run_script(command[0], command[1:])
                runs.append(
                    {"command": command[0], "stdout": stdout[-2000:]}
                )
            payload = {
                "schema_version": 1,
                "generated_at_utc": now_utc(),
                "status": "ok",
                "task": args.task,
                "started_at_utc": started_at,
                "lock_wait_seconds": round(waited, 3),
                "runtime_seconds": round(time.monotonic() - started, 3),
                "shadow_only": True,
                "live_trading_allowed": False,
                "runs": runs,
            }
            atomic_json(STATUS, payload)
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            return 0
        except Exception as exc:
            payload = {
                "schema_version": 1,
                "generated_at_utc": now_utc(),
                "status": "error",
                "task": args.task,
                "started_at_utc": started_at,
                "lock_wait_seconds": round(waited, 3),
                "runtime_seconds": round(time.monotonic() - started, 3),
                "shadow_only": True,
                "live_trading_allowed": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
            atomic_json(STATUS, payload)
            raise


if __name__ == "__main__":
    raise SystemExit(main())
