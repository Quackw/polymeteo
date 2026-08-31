#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# Preserve the canonical runtime path instead of pinning this long-lived loop
# and every child it launches to an obsolete immutable release.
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
    "capture_execution_proof",
    "build_execution_snapshot",
    # Derived timing evidence can be rebuilt on the next cycle. A bounded
    # timeout must remain visible without restarting the source observer.
    "build_execution_timing_proof_board",
    "build_project_integrity_audit",
}


def run_date() -> str:
    return datetime.now().astimezone().date().isoformat()


def report_paths(date_str: str) -> dict[str, Path]:
    return {
        "hot_csv": OUT / f"weather_hot_city_watchlist_{date_str}.csv",
        "report_json": OUT / f"weather_hot_city_watch_loop_{date_str}.json",
        "report_md": OUT / f"weather_hot_city_watch_loop_{date_str}.md",
    }


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main_cycle_has_recent_broad_coverage(
    date_str: str, *, max_age_seconds: int = 900,
) -> bool:
    """Treat a fresh main-cycle report as ownership of the broad report chain.

    The hot loop is a fallback observer, not a second owner of the same forty
    derived boards.  Source-specific HKO/WU/METAR and order-book timers run
    independently, so deferring this duplicate chain does not discard source
    observations.
    """
    path = OUT / f"weather_live_preprint_loop_{date_str}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(str(payload.get("generated_at_utc") or "").replace("Z", "+00:00"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return False
    age_seconds = (datetime.now(timezone.utc) - generated.astimezone(timezone.utc)).total_seconds()
    return 0 <= age_seconds <= max_age_seconds


def server_load_is_high(max_load: float) -> bool:
    """Fail safe when the host is already busy with source/book capture."""

    if max_load <= 0:
        return False
    try:
        return os.getloadavg()[0] >= max_load
    except (AttributeError, OSError):
        # Platforms without load average retain the previous behaviour.  The
        # recent-main-cycle ownership check still prevents duplicate work.
        return False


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
            "status": "degraded" if name in NON_FATAL_STEPS else "error",
            "returncode": None,
            "duration_sec": round(time.monotonic() - started, 3),
            "stdout_tail": (exc.stdout or "")[-1000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": f"TimeoutExpired: {exc}",
        }
    ok_codes = {0}
    status = "ok" if completed.returncode in ok_codes else "error"
    if status == "error" and name in NON_FATAL_STEPS:
        status = "degraded"
    return {
        "name": name,
        "status": status,
        "returncode": completed.returncode,
        "duration_sec": round(time.monotonic() - started, 3),
        "stdout_tail": completed.stdout[-1000:],
        "stderr_tail": completed.stderr[-1000:],
    }


def write_md(payload: dict[str, Any], paths: dict[str, Path], date_str: str) -> None:
    hot = payload.get("hot_cities", [])
    lines = [
        f"# Hot City Watch Loop - {date_str}",
        "",
        "Адаптивный частый режим. Он активен только когда есть hotlist.",
        "",
        f"- status: `{payload.get('status')}`",
        f"- mode: `{payload.get('mode')}`",
        f"- generated UTC: `{payload.get('generated_at_utc')}`",
        f"- interval sec: `{payload.get('interval_sec')}`",
        f"- idle interval sec: `{payload.get('idle_interval_sec')}`",
        f"- cycles completed: `{payload.get('cycles_completed')}`",
        f"- hot count: `{payload.get('hot_count')}`",
        "",
        "## Hot Cities",
        "",
    ]
    if not hot:
        lines.append("Сейчас горячих городов нет.")
    else:
        lines.append("| # | Город | Next | YES | Score |")
        lines.append("|---:|---|---:|---:|---:|")
        for row in hot:
            lines.append(
                f"| {row.get('hot_rank')} | {row.get('city')} | {row.get('next_bucket')} | "
                f"{row.get('next_yes_cents')} | {row.get('hot_score')} |"
            )
    lines.extend(["", "## Last Cycle", "", "| Step | Status | Seconds |", "|---|---|---:|"])
    for step in payload.get("last_steps", []):
        lines.append(f"| `{step.get('name')}` | {step.get('status')} | {step.get('duration_sec')} |")
    lines.extend(
        [
            "",
            "## Safety",
            "",
            "- Если hotlist пустой, цикл не дёргает Polymarket часто.",
            "- Если hotlist есть, сначала обновляет погоду горячих городов, потом рынок/пульт/closeout.",
            "- Реальные деньги выключены.",
        ]
    )
    paths["report_md"].write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run adaptive hot city watch loop.")
    parser.add_argument("--interval-sec", type=int, default=20)
    parser.add_argument("--idle-interval-sec", type=int, default=60)
    parser.add_argument("--initial-delay-sec", type=int, default=0)
    parser.add_argument(
        "--max-load",
        type=float,
        default=2.0,
        help="defer duplicate derived boards at or above this 1-minute load",
    )
    parser.add_argument("--cycles", type=int, default=0, help="0 means forever")
    args = parser.parse_args()

    # Keep this broad report chain away from the simultaneous startup of the
    # main observer.  Fast source-specific timers continue independently.
    if args.initial_delay_sec > 0:
        time.sleep(args.initial_delay_sec)

    cycles_completed = 0
    while True:
        date_str = run_date()
        paths = report_paths(date_str)
        steps: list[dict[str, Any]] = []
        status = "ok"
        mode = "idle"
        hot_rows: list[dict[str, str]] = []
        write_json(
            paths["report_json"],
            {
                "schema_version": 1,
                "run_date": date_str,
                "generated_at_utc": now_utc(),
                "status": "running",
                "mode": mode,
                "interval_sec": args.interval_sec,
                "idle_interval_sec": args.idle_interval_sec,
                "cycles_completed": cycles_completed,
                "hot_count": 0,
                "hot_cities": [],
                "last_steps": [{"name": "cycle_started", "status": "running", "duration_sec": ""}],
            },
        )
        try:
            steps.append(
                run_step(
                    "build_hot_city_watchlist",
                    [str(WORK / "build_hot_city_watchlist.py")],
                    timeout=30,
                )
            )
            if steps[-1]["status"] != "ok":
                status = "error"
            else:
                hot_rows = read_csv(paths["hot_csv"])
                recent_main_coverage = bool(hot_rows) and main_cycle_has_recent_broad_coverage(date_str)
                high_server_load = bool(hot_rows) and server_load_is_high(args.max_load)
                defer_broad_steps = recent_main_coverage or high_server_load
                if defer_broad_steps:
                    mode = (
                        "hot_deferred_recent_main_cycle"
                        if recent_main_coverage
                        else "hot_deferred_server_load"
                    )
                    steps.append(
                        {
                            "name": "defer_broad_steps_while_main_cycle_runs",
                            "status": "deferred",
                            "duration_sec": 0,
                            "stdout_tail": (
                                "fresh main observer cycle owns shared derived reports"
                                if recent_main_coverage
                                else f"server 1-minute load is at or above {args.max_load}"
                            ),
                            "stderr_tail": "",
                        }
                    )
                if hot_rows and not defer_broad_steps:
                    mode = "hot"
                    for name, command, timeout in [
                        (
                            "refresh_hot_weather_facts",
                            [
                                str(WORK / "refresh_hot_weather_facts.py"),
                                "--max-stations",
                                "4",
                                "--station-timeout-sec",
                                "12",
                                "--total-budget-sec",
                                "45",
                            ],
                            60,
                        ),
                        ("guard_day_state_full_snapshot", [str(WORK / "guard_day_state_full_snapshot.py")], 30),
                        ("build_weather_signal_passport", [str(WORK / "build_weather_signal_passport.py")], 90),
                        (
                            "build_all_cities_weather_conditions_audit",
                            [str(WORK / "build_all_cities_weather_conditions_audit.py")],
                            60,
                        ),
                        ("build_weather_decision_cockpit", [str(WORK / "build_weather_decision_cockpit.py")], 60),
                        ("build_weather_city_product_layer", [str(WORK / "build_weather_city_product_layer.py")], 60),
                        ("refresh_market_topology", [str(TOPOLOGY_ROOT / "scripts/polymarket_weather_topology_watchdog.py")], 120),
                        ("refresh_market_quotes", [str(PM / "scripts/polymarket_connection_hub.py")], 120),
                        ("build_live_preprint_pult", [str(WORK / "build_live_preprint_pult.py")], 60),
                        ("build_money_hunt_board_early", [str(WORK / "build_weather_money_hunt_board.py")], 30),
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
                            "build_edge_acceleration_watch",
                            [str(WORK / "build_weather_edge_acceleration_watch.py")],
                            30,
                        ),
                        (
                            "build_source_review_paper_candidates",
                            [str(WORK / "build_source_review_paper_candidates.py")],
                            30,
                        ),
                        ("close_preprint_paper_journal", [str(WORK / "close_live_preprint_paper_journal.py")], 60),
                        ("build_money_hunt_board", [str(WORK / "build_weather_money_hunt_board.py")], 30),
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
                        ("build_profit_ops_board_precapture", [str(WORK / "build_weather_profit_ops_board.py")], 30),
                        ("capture_execution_proof", [str(WORK / "build_weather_execution_proof_capture.py")], 90),
                        ("build_profit_ops_board", [str(WORK / "build_weather_profit_ops_board.py")], 30),
                        ("build_case_outcome_tracker", [str(WORK / "build_weather_case_outcome_tracker.py")], 30),
                        ("build_closeout_readiness_board", [str(WORK / "build_weather_closeout_readiness_board.py")], 30),
                        ("build_watch_triage_board", [str(WORK / "build_weather_watch_triage_board.py")], 30),
                        ("build_execution_proof_scorecard", [str(WORK / "build_weather_execution_proof_scorecard.py")], 30),
                        (
                            "build_execution_timing_proof_board",
                            [str(WORK / "build_weather_execution_timing_proof_board.py")],
                            30,
                        ),
                        ("build_paper_realism_audit", [str(WORK / "build_weather_paper_realism_audit.py")], 30),
                        ("build_missed_edge_board", [str(WORK / "build_weather_missed_edge_board.py")], 30),
                        ("build_outcome_safety_audit", [str(WORK / "build_weather_outcome_safety_audit.py")], 30),
                        ("rebuild_hot_city_watchlist", [str(WORK / "build_hot_city_watchlist.py")], 30),
                        ("build_money_hunt_board", [str(WORK / "build_weather_money_hunt_board.py")], 30),
                        ("build_micro_live_readiness", [str(WORK / "build_weather_micro_live_readiness.py")], 30),
                        ("build_system_control_board", [str(WORK / "build_weather_system_control_board.py")], 30),
                        ("build_live_launch_pack", [str(WORK / "build_weather_live_launch_pack.py")], 30),
                        ("build_scout_scorecard", [str(WORK / "build_weather_scout_scorecard.py")], 30),
                        ("build_paper_harvest_board", [str(WORK / "build_weather_paper_harvest_board.py")], 30),
                        ("build_strategy_scorecard", [str(WORK / "build_weather_strategy_scorecard.py")], 30),
                        ("notify_ready_telegram", [str(WORK / "notify_weather_ready_telegram.py")], 30),
                        (
                            "build_telegram_signal_paper_closeout",
                            [str(WORK / "build_telegram_signal_paper_closeout.py")],
                            30,
                        ),
                        ("build_exit_strategy_simulator", [str(WORK / "build_exit_strategy_simulator.py")], 30),
                        (
                            "build_strategy_evidence_scorecard",
                            [str(WORK / "build_strategy_evidence_scorecard.py")],
                            30,
                        ),
                        ("build_herbie_live_fusion", [str(WORK / "build_herbie_live_fusion.py")], 30),
                        ("build_bottom_entry_lab", [str(WORK / "build_bottom_entry_lab.py")], 90),
                        ("build_hot_city_watchlist_final_sync", [str(WORK / "build_hot_city_watchlist.py")], 30),
                        ("guard_day_state_full_snapshot", [str(WORK / "guard_day_state_full_snapshot.py")], 30),
                        (
                            "build_core_data_integrity_audit",
                            [str(WORK / "build_weather_core_data_integrity_audit.py")],
                            30,
                        ),
                        ("build_hardening_guard", [str(WORK / "build_weather_hardening_guard.py")], 30),
                    ]:
                        steps.append(run_step(name, command, timeout=timeout))
                        if steps[-1]["status"] == "error":
                            status = "error"
                            break
                    hot_rows = read_csv(paths["hot_csv"])
        except Exception as exc:  # keep loop visible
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
        payload = {
            "schema_version": 1,
            "run_date": date_str,
            "generated_at_utc": now_utc(),
            "status": status,
            "mode": mode,
            "interval_sec": args.interval_sec,
            "idle_interval_sec": args.idle_interval_sec,
            "cycles_completed": cycles_completed,
            "hot_count": len(hot_rows),
            "hot_cities": hot_rows[:7],
            "last_steps": steps,
        }
        write_json(paths["report_json"], payload)
        write_md(payload, paths, date_str)
        print(json.dumps(payload, ensure_ascii=False), flush=True)

        if args.cycles and cycles_completed >= args.cycles:
            break
        time.sleep(max(10, args.interval_sec if hot_rows else args.idle_interval_sec))


if __name__ == "__main__":
    main()
