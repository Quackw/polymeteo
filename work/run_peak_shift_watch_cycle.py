#!/usr/bin/env python3
"""Run paper weather producers without letting auxiliary failures hide facts."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUT = ROOT / "outputs"
PM_CANDIDATES = [
    Path("/Users/mac/Projects/polymeteo"),
    Path("/opt/polymeteo_executor"),
    ROOT,
]
PM_ROOT = next((path for path in PM_CANDIDATES if path.exists()), ROOT)


@dataclass(frozen=True)
class Step:
    name: str
    path: Path
    args: tuple[str, ...] = ()
    role: str = "downstream"  # source | auxiliary | downstream


def default_steps(root: Path = ROOT, pm_root: Path = PM_ROOT) -> list[Step]:
    work = root / "work"
    scripts = pm_root / "scripts"
    return [
        Step("guard_day_state_full_snapshot", work / "guard_day_state_full_snapshot.py", role="source"),
        Step("refresh_market_quotes", scripts / "polymarket_connection_hub.py", role="auxiliary"),
        Step("refresh_fresh_pair_candidates", work / "refresh_fresh_pair_candidates.py", role="auxiliary"),
        Step("build_all_city_source_lag_radar", work / "build_all_city_source_lag_radar.py"),
        Step("probe_peak_shift_wu_watch", work / "probe_peak_shift_wu_watch.py", ("--refresh",)),
        Step("build_weather_signal_passport", work / "build_weather_signal_passport.py"),
        Step("build_all_cities_weather_conditions_audit", work / "build_all_cities_weather_conditions_audit.py"),
        Step("build_weather_decision_cockpit", work / "build_weather_decision_cockpit.py"),
        Step("build_weather_city_product_layer", work / "build_weather_city_product_layer.py"),
        Step("build_pre_print_weather_watch", work / "build_pre_print_weather_watch.py"),
        Step("build_peak_shift_detector", work / "build_peak_shift_detector.py"),
        Step("build_early_price_gap_watch", work / "build_early_price_gap_watch.py"),
        Step(
            "build_weather_execution_snapshot",
            work / "build_weather_execution_snapshot.py",
            ("--source", "peak_shift", "--max-capture", "8"),
        ),
    ]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def run_step(step: Step, *, root: Path, timeout_seconds: int) -> dict[str, Any]:
    started = time.monotonic()
    if not step.path.exists():
        return {
            "name": step.name,
            "script": str(step.path),
            "role": step.role,
            "status": "missing",
            "returncode": None,
            "duration_sec": 0.0,
            "stderr_tail": "script missing",
        }
    try:
        result = subprocess.run(
            [sys.executable, str(step.path), *step.args],
            cwd=str(root),
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "name": step.name,
            "script": str(step.path),
            "role": step.role,
            "status": "timeout",
            "returncode": None,
            "duration_sec": round(time.monotonic() - started, 3),
            "stdout_tail": (exc.stdout or "")[-800:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": f"TimeoutExpired after {timeout_seconds}s",
        }
    return {
        "name": step.name,
        "script": str(step.path),
        "args": list(step.args),
        "role": step.role,
        "status": "ok" if result.returncode == 0 else "error",
        "returncode": result.returncode,
        "duration_sec": round(time.monotonic() - started, 3),
        "stdout_tail": result.stdout[-800:],
        "stderr_tail": result.stderr[-800:],
    }


def run_cycle(
    steps: Iterable[Step],
    *,
    root: Path,
    report_path: Path,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for step in steps:
        # Every step runs.  Missing evidence is retained in the report and an
        # auxiliary failure cannot suppress source capture or later boards.
        results.append(run_step(step, root=root, timeout_seconds=timeout_seconds))
    source_failures = [row["name"] for row in results if row["role"] == "source" and row["status"] != "ok"]
    other_failures = [row["name"] for row in results if row["role"] != "source" and row["status"] != "ok"]
    status = "error" if source_failures else "degraded" if other_failures else "ok"
    payload = {
        "schema_version": "weather_peak_shift_watch_cycle_v2",
        "generated_at_utc": now_utc(),
        "status": status,
        "source_failures": source_failures,
        "non_source_failures": other_failures,
        "pipeline": results,
        "all_steps_attempted": True,
        "auxiliary_failure_blocks_source_capture": False,
        "all_observations_retained": True,
        "safety": {
            "paper_only": True,
            "live_changed": False,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_changed": False,
        },
    }
    atomic_json(report_path, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout-seconds", type=int, default=180)
    args = parser.parse_args()
    report = args.report or args.root / "outputs" / "weather_peak_shift_watch_cycle.json"
    result = run_cycle(
        default_steps(args.root),
        root=args.root,
        report_path=report,
        timeout_seconds=args.timeout_seconds,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "ok" else 1 if result["status"] == "error" else 2


if __name__ == "__main__":
    raise SystemExit(main())
