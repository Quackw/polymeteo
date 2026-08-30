#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# A long-lived loop must keep using the canonical runtime symlink across
# immutable-release switches. Resolving __file__ pins children to the release
# that happened to be active when the loop started.
ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
PM_CANDIDATES = [
    Path("/opt/polymeteo_executor"),
    Path("/Users/mac/Projects/polymeteo"),
    ROOT.parent / "polymeteo",
]
PM = next((path for path in PM_CANDIDATES if path.exists()), PM_CANDIDATES[0])
TOPOLOGY_ROOT = (
    ROOT
    if (ROOT / "scripts" / "polymarket_weather_topology_watchdog.py").is_file()
    else PM
)
WORK = ROOT / "work"
OUT = ROOT / "outputs"
CHILD_ENV = os.environ.copy()
CHILD_ENV["WEATHER_HUNT_ROOT"] = str(ROOT)
CHILD_ENV["PYTHONPATH"] = os.pathsep.join(
    part for part in (str(WORK), CHILD_ENV.get("PYTHONPATH", "")) if part
)
NON_FATAL_STEPS = {
    "capture_execution_proof_direct_source_lag",
    "build_execution_proof_capture",
    "build_execution_snapshot",
    # Derived timing evidence can be rebuilt on the next cycle. A bounded
    # timeout must remain visible without restarting the source observer.
    "build_execution_timing_proof_board",
    # This is a derived paper exit simulation.  A timeout must stay visible as
    # incomplete evidence, but it must not restart the weather/source observer
    # or interrupt preservation of the current cycle's observations.
    "build_profit_protection_exit_sim",
    "refresh_hko_official_source",
    "build_project_integrity_audit",
}
WARNING_STATUSES = {
    "warning", "warning_observation_incomplete", "warning_integrity_incomplete",
}


def run_date() -> str:
    return datetime.now().astimezone().date().isoformat()


def report_paths(date_str: str) -> dict[str, Path]:
    return {
        "report_json": OUT / f"weather_live_preprint_loop_{date_str}.json",
        "report_md": OUT / f"weather_live_preprint_loop_{date_str}.md",
        "pult_md": OUT / f"weather_live_preprint_pult_{date_str}.md",
        "closeout_md": OUT / f"weather_live_preprint_closeout_{date_str}.md",
        "source_review_md": OUT / f"weather_source_review_paper_candidates_{date_str}.md",
        "integrity_md": OUT / f"weather_core_data_integrity_audit_{date_str}.md",
        "freshness_repair_md": OUT / f"weather_freshness_repair_board_{date_str}.md",
        "profit_ops_md": OUT / f"weather_profit_ops_board_{date_str}.md",
        "case_tracker_md": OUT / f"weather_case_outcome_tracker_{date_str}.md",
        "paper_harvest_md": OUT / f"weather_paper_harvest_board_{date_str}.md",
        "closeout_readiness_md": OUT / f"weather_closeout_readiness_board_{date_str}.md",
        "paper_realism_md": OUT / f"weather_paper_realism_audit_{date_str}.md",
        "execution_proof_todo_md": OUT / f"weather_execution_proof_todo_{date_str}.md",
        "execution_proof_capture_md": OUT / f"weather_execution_proof_capture_{date_str}.md",
        "execution_proof_scorecard_md": OUT / f"weather_execution_proof_scorecard_{date_str}.md",
        "execution_timing_proof_md": OUT / f"weather_execution_timing_proof_board_{date_str}.md",
        "strategy_lane_audit_md": OUT / f"weather_strategy_lane_audit_{date_str}.md",
        "no_ready_reason_md": OUT / f"weather_no_ready_reason_board_{date_str}.md",
        "outcome_safety_md": OUT / f"weather_outcome_safety_audit_{date_str}.md",
        "micro_live_readiness_md": OUT / f"weather_micro_live_readiness_{date_str}.md",
        "money_hunt_md": OUT / f"weather_money_hunt_board_{date_str}.md",
        "learning_md": OUT / f"weather_learning_board_{date_str}.md",
        "wu_audit_md": OUT / f"weather_wu_system_audit_{date_str}.md",
    }


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_step(name: str, args: list[str], *, timeout: int) -> dict[str, Any]:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            [sys.executable, *args],
            cwd=str(ROOT),
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
            env=CHILD_ENV,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "name": name,
            "status": "warning" if name in NON_FATAL_STEPS else "error",
            "returncode": None,
            "duration_sec": round(time.monotonic() - started, 3),
            "stdout_tail": (exc.stdout or "")[-1200:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": f"TimeoutExpired: {exc}",
        }
    ok_codes = {0}
    status = "ok" if completed.returncode in ok_codes else "error"
    if name == "build_project_integrity_audit" and completed.returncode == 1:
        status = "warning"
    details: dict[str, Any] = {}
    if name == "refresh_weather_cycle" and completed.returncode == 2:
        try:
            details = json.loads(completed.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            details = {}
        if details.get("status") == "degraded" and not details.get("source_failures"):
            status = "warning"
    if (
        status == "error"
        and name in NON_FATAL_STEPS
        and not (
            name == "build_project_integrity_audit"
            and completed.returncode == 2
        )
    ):
        status = "warning"
    return {
        "name": name,
        "status": status,
        "returncode": completed.returncode,
        "duration_sec": round(time.monotonic() - started, 3),
        "stdout_tail": completed.stdout[-1200:],
        "stderr_tail": completed.stderr[-1200:],
        "source_failures": details.get("source_failures", []),
        "non_source_failures": details.get("non_source_failures", []),
    }


def aggregate_cycle_status(steps: list[dict[str, Any]]) -> str:
    """A later green consumer can never mask an earlier failed producer."""
    if any(
        step.get("name") == "build_project_integrity_audit"
        and step.get("returncode") == 2
        for step in steps
    ):
        return "blocked_integrity"
    if any(step.get("status") == "error" for step in steps):
        return "degraded_weather_refresh"
    if any(
        step.get("name") == "build_project_integrity_audit"
        and step.get("status") in WARNING_STATUSES
        for step in steps
    ):
        return "warning_integrity_incomplete"
    if any(step.get("status") in WARNING_STATUSES for step in steps):
        return "warning_observation_incomplete"
    return "ok"


def final_cycle_status(status: str, steps: list[dict[str, Any]]) -> str:
    """Keep an integrity block visible without relabeling other loop errors."""

    if any(
        step.get("name") == "build_project_integrity_audit"
        and step.get("returncode") == 2
        for step in steps
    ):
        return "blocked_integrity"
    return status if status == "error" else aggregate_cycle_status(steps)


def write_md(payload: dict[str, Any], paths: dict[str, Path], date_str: str) -> None:
    lines = [
        f"# Live Pre-Print Loop - {date_str}",
        "",
        "Частый сторож pre-print. Реальных сделок нет, только paper/watch.",
        "",
        f"- status: `{payload.get('status')}`",
        f"- generated UTC: `{payload.get('generated_at_utc')}`",
        f"- fast interval sec: `{payload.get('interval_sec')}`",
        f"- weather refresh sec: `{payload.get('weather_refresh_sec')}`",
        f"- cycles completed: `{payload.get('cycles_completed')}`",
        "",
        "## Last Cycle",
        "",
        "| Step | Status | Seconds |",
        "|---|---|---:|",
    ]
    for step in payload.get("last_steps", []):
        lines.append(f"| `{step.get('name')}` | {step.get('status')} | {step.get('duration_sec')} |")
    lines.extend(
        [
            "",
            "## Current Pult",
            "",
            f"- `{paths['pult_md']}`",
            f"- `{paths['source_review_md']}`",
            f"- `{paths['closeout_md']}`",
            f"- `{paths['integrity_md']}`",
            f"- `{paths['freshness_repair_md']}`",
            f"- `{paths['profit_ops_md']}`",
            f"- `{paths['case_tracker_md']}`",
            f"- `{paths['paper_harvest_md']}`",
            f"- `{paths['closeout_readiness_md']}`",
            f"- `{paths['paper_realism_md']}`",
            f"- `{paths['execution_proof_todo_md']}`",
            f"- `{paths['execution_proof_capture_md']}`",
            f"- `{paths['execution_proof_scorecard_md']}`",
            f"- `{paths['execution_timing_proof_md']}`",
            f"- `{paths['strategy_lane_audit_md']}`",
            f"- `{paths['no_ready_reason_md']}`",
            f"- `{paths['outcome_safety_md']}`",
            f"- `{paths['micro_live_readiness_md']}`",
            f"- `{paths['money_hunt_md']}`",
            f"- `{paths['learning_md']}`",
            f"- `{paths['wu_audit_md']}`",
        ]
    )
    paths["report_md"].write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run live pre-print pult loop.")
    parser.add_argument("--interval-sec", type=int, default=60)
    parser.add_argument("--weather-refresh-sec", type=int, default=180)
    parser.add_argument("--cycles", type=int, default=0, help="0 means forever")
    args = parser.parse_args()

    cycles_completed = 0
    last_weather_refresh = 0.0
    while True:
        date_str = run_date()
        paths = report_paths(date_str)
        steps: list[dict[str, Any]] = []
        status = "ok"
        write_json(
            paths["report_json"],
            {
                "schema_version": 1,
                "run_date": date_str,
                "generated_at_utc": now_utc(),
                "status": "running",
                "interval_sec": args.interval_sec,
                "weather_refresh_sec": args.weather_refresh_sec,
                "cycles_completed": cycles_completed,
                "last_steps": [{"name": "cycle_started", "status": "running", "duration_sec": ""}],
            },
        )
        try:
            steps.append(
                run_step(
                    "refresh_hko_official_source",
                    [str(WORK / "fetch_hko_official_temperature.py")],
                    timeout=30,
                )
            )
            now_monotonic = time.monotonic()
            need_weather_refresh = (
                cycles_completed == 0
                or now_monotonic - last_weather_refresh >= max(args.weather_refresh_sec, args.interval_sec)
            )
            if need_weather_refresh:
                steps.append(
                    run_step(
                        "refresh_weather_cycle",
                        [str(WORK / "run_peak_shift_watch_cycle.py")],
                        timeout=240,
                    )
                )
                weather_refresh_status = steps[-1]["status"]
                # Record the attempt cadence independently from success.  A
                # failed weather producer must stay visible, but retrying it on
                # every fast market loop would create avoidable load.
                last_weather_refresh = now_monotonic
                if weather_refresh_status != "ok":
                    status = "degraded_weather_refresh"
                steps.append(
                    run_step(
                        "refresh_market_topology",
                        [str(TOPOLOGY_ROOT / "scripts/polymarket_weather_topology_watchdog.py")],
                        timeout=120,
                    )
                )
                if steps[-1]["status"] != "ok":
                    status = "degraded_weather_refresh"
                steps.append(
                    run_step(
                        "refresh_market_quotes",
                        [str(PM / "scripts/polymarket_connection_hub.py")],
                        timeout=120,
                    )
                )
            else:
                steps.append(
                    run_step(
                        "refresh_market_quotes",
                        [str(PM / "scripts/polymarket_connection_hub.py")],
                        timeout=120,
                    )
                )
            if steps[-1]["status"] != "ok":
                status = "degraded_weather_refresh"
                # A guarded weather refresh must not kill market/outcome bookkeeping.
                # Continue with the last good weather board and try weather again later.
                last_weather_refresh = now_monotonic

            # Never let a later successful market/topology step erase an
            # earlier producer failure from the same cycle.
            status = aggregate_cycle_status(steps)

            if status in {
                "ok",
                "warning_observation_incomplete",
                "warning_integrity_incomplete",
                "degraded_weather_refresh",
            }:
                next_steps = [
                    ("guard_day_state_full_snapshot", [str(WORK / "guard_day_state_full_snapshot.py")], 30),
                    ("check_weather_active_code_syntax", [str(WORK / "check_weather_active_code_syntax.py")], 30),
                    ("build_live_preprint_pult", [str(WORK / "build_live_preprint_pult.py")], 60),
                    ("capture_execution_proof_direct_source_lag", [str(WORK / "build_weather_execution_proof_capture.py")], 90),
                    ("check_weather_timing_layer", [str(WORK / "check_weather_timing_layer.py")], 30),
                    (
                        "build_source_review_paper_candidates",
                        [str(WORK / "build_source_review_paper_candidates.py")],
                        30,
                    ),
                    (
                        "close_preprint_paper_journal",
                        [str(WORK / "close_live_preprint_paper_journal.py")],
                        60,
                    ),
                    (
                        "build_core_data_integrity_audit",
                        [str(WORK / "build_weather_core_data_integrity_audit.py")],
                        30,
                    ),
                    (
                        "build_freshness_repair_board",
                        [str(WORK / "build_weather_freshness_repair_board.py")],
                        30,
                    ),
                    (
                        "build_edge_acceleration_watch",
                        [str(WORK / "build_weather_edge_acceleration_watch.py")],
                        30,
                    ),
                    (
                        "build_money_hunt_board",
                        [str(WORK / "build_weather_money_hunt_board.py")],
                        30,
                    ),
                    (
                        "build_execution_snapshot_immediate_money",
                        [
                            str(WORK / "build_weather_execution_snapshot.py"),
                            "--source",
                            "money",
                            "--max-capture",
                            "6",
                        ],
                        45,
                    ),
                    (
                        "build_execution_snapshot_followup",
                        [
                            str(WORK / "build_weather_execution_snapshot.py"),
                            "--source",
                            "all",
                            "--max-capture",
                            "10",
                        ],
                        90,
                    ),
                    (
                        "build_execution_proof_capture",
                        [str(WORK / "build_weather_execution_proof_capture.py")],
                        90,
                    ),
                    (
                        "build_profit_ops_board",
                        [str(WORK / "build_weather_profit_ops_board.py")],
                        30,
                    ),
                    (
                        "build_case_outcome_tracker",
                        [str(WORK / "build_weather_case_outcome_tracker.py")],
                        30,
                    ),
                    (
                        "build_paper_harvest_board",
                        [str(WORK / "build_weather_paper_harvest_board.py")],
                        30,
                    ),
                    (
                        "build_closeout_readiness_board",
                        [str(WORK / "build_weather_closeout_readiness_board.py")],
                        30,
                    ),
                    (
                        "build_paper_realism_audit",
                        [str(WORK / "build_weather_paper_realism_audit.py")],
                        30,
                    ),
                    (
                        "build_execution_proof_todo",
                        [str(WORK / "build_weather_execution_proof_todo.py")],
                        30,
                    ),
                    (
                        "build_case_outcome_tracker_after_execution_capture",
                        [str(WORK / "build_weather_case_outcome_tracker.py")],
                        30,
                    ),
                    (
                        "build_paper_harvest_board_after_execution_capture",
                        [str(WORK / "build_weather_paper_harvest_board.py")],
                        30,
                    ),
                    (
                        "build_closeout_readiness_board_after_execution_capture",
                        [str(WORK / "build_weather_closeout_readiness_board.py")],
                        30,
                    ),
                    (
                        "build_watch_triage_board",
                        [str(WORK / "build_weather_watch_triage_board.py")],
                        30,
                    ),
                    (
                        "build_execution_proof_scorecard",
                        [str(WORK / "build_weather_execution_proof_scorecard.py")],
                        30,
                    ),
                    (
                        "build_execution_timing_proof_board",
                        [str(WORK / "build_weather_execution_timing_proof_board.py")],
                        30,
                    ),
                    (
                        "build_exit_side_snapshot",
                        [
                            str(WORK / "build_weather_exit_side_snapshot.py"),
                            "--max-capture",
                            "12",
                        ],
                        90,
                    ),
                    (
                        "build_profit_protection_exit_sim",
                        [str(WORK / "build_weather_profit_protection_exit_sim.py")],
                        30,
                    ),
                    (
                        "build_strategy_lane_audit",
                        [str(WORK / "build_weather_strategy_lane_audit.py")],
                        30,
                    ),
                    (
                        "build_no_ready_reason_board",
                        [str(WORK / "build_weather_no_ready_reason_board.py")],
                        30,
                    ),
                    (
                        "build_outcome_safety_audit",
                        [str(WORK / "build_weather_outcome_safety_audit.py")],
                        30,
                    ),
                    (
                        "build_micro_live_readiness",
                        [str(WORK / "build_weather_micro_live_readiness.py")],
                        30,
                    ),
                    (
                        "build_learning_board",
                        [str(WORK / "build_weather_learning_board.py")],
                        30,
                    ),
                    (
                        "build_system_control_board",
                        [str(WORK / "build_weather_system_control_board.py")],
                        30,
                    ),
                    (
                        "build_settlement_source_alignment_audit",
                        [str(WORK / "build_settlement_source_alignment_audit.py")],
                        30,
                    ),
                    (
                        "build_live_launch_pack",
                        [str(WORK / "build_weather_live_launch_pack.py")],
                        30,
                    ),
                    (
                        "build_tomorrow_money_go_no_go",
                        [str(WORK / "build_tomorrow_money_go_no_go.py")],
                        30,
                    ),
                    (
                        "build_scout_scorecard",
                        [str(WORK / "build_weather_scout_scorecard.py")],
                        30,
                    ),
                    (
                        "build_paper_harvest_board_after_scout",
                        [str(WORK / "build_weather_paper_harvest_board.py")],
                        30,
                    ),
                    (
                        "notify_ready_telegram",
                        [str(WORK / "notify_weather_ready_telegram.py")],
                        30,
                    ),
                    (
                        "build_telegram_signal_paper_closeout",
                        [str(WORK / "build_telegram_signal_paper_closeout.py")],
                        30,
                    ),
                    (
                        "build_exit_strategy_simulator",
                        [str(WORK / "build_exit_strategy_simulator.py")],
                        30,
                    ),
                    (
                        "build_strategy_evidence_scorecard",
                        [str(WORK / "build_strategy_evidence_scorecard.py")],
                        30,
                    ),
                    (
                        "build_herbie_live_fusion",
                        [str(WORK / "build_herbie_live_fusion.py")],
                        30,
                    ),
                    (
                        "build_bottom_entry_lab",
                        [str(WORK / "build_bottom_entry_lab.py")],
                        90,
                    ),
                    (
                        "build_hot_city_watchlist_final_sync",
                        [str(WORK / "build_hot_city_watchlist.py")],
                        30,
                    ),
                    (
                        "build_wu_system_audit",
                        [str(WORK / "build_wu_system_audit.py")],
                        30,
                    ),
                    ("guard_day_state_full_snapshot", [str(WORK / "guard_day_state_full_snapshot.py")], 30),
                    (
                        "build_hardening_guard",
                        [str(WORK / "build_weather_hardening_guard.py")],
                        30,
                    ),
                    (
                        "build_project_integrity_audit",
                        [str(WORK / "build_weather_project_integrity_audit.py")],
                        60,
                    ),
                ]
                for name, step_args, timeout in next_steps:
                    steps.append(run_step(name, step_args, timeout=timeout))
                    if steps[-1]["status"] == "error":
                        status = "error"
                        break
        except Exception as exc:  # keep loop alive and visible
            status = "error"
            steps.append(
                {
                    "name": "loop_exception",
                    "status": "error",
                    "returncode": None,
                    "duration_sec": 0,
                    "stdout_tail": "",
                    "stderr_tail": type(exc).__name__ + ": " + str(exc),
                }
            )

        cycles_completed += 1
        date_str = run_date()
        paths = report_paths(date_str)
        status = final_cycle_status(status, steps)
        payload = {
            "schema_version": 1,
            "run_date": date_str,
            "generated_at_utc": now_utc(),
            "status": status,
            "interval_sec": args.interval_sec,
            "weather_refresh_sec": args.weather_refresh_sec,
            "cycles_completed": cycles_completed,
            "last_steps": steps,
            "warning_steps": [
                step.get("name") for step in steps if step.get("status") in WARNING_STATUSES
            ],
            "failed_steps": [step.get("name") for step in steps if step.get("status") == "error"],
        }
        write_json(paths["report_json"], payload)
        write_md(payload, paths, date_str)
        print(json.dumps(payload, ensure_ascii=False), flush=True)

        if args.cycles and cycles_completed >= args.cycles:
            break
        time.sleep(max(30, args.interval_sec))


if __name__ == "__main__":
    main()
