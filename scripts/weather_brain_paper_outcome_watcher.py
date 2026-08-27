#!/usr/bin/env python3
"""Read-only watcher for weather-brain paper outcomes.

It refreshes truth/paper/go-no-go reports and records when paper pending rows
turn into closed paper wins/losses. It never sends Telegram messages, places
orders, changes live flags, or changes risk settings.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
LOG_DIR = BASE_DIR / "logs"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_paper_outcome_watcher.json"
STATE_JSON = ANALYSIS_DIR / "weather_brain_paper_outcome_watcher_state.json"
LOG_JSONL = LOG_DIR / "weather_brain_paper_outcome_watcher.jsonl"


REFRESH_COMMANDS = [
    [
        "python3",
        "scripts/run_weather_brain_truth_audit_if_inputs_changed.py",
        "--audit",
        "scripts/weather_brain_truth_audit.py",
    ],
    ["python3", "scripts/weather_brain_paper_trade_simulator.py"],
    ["python3", "scripts/weather_brain_strict_paper_signal_board.py"],
    ["python3", "scripts/weather_brain_go_no_go_control_board.py"],
]


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return value if isinstance(value, list) else []


def paper_case_key(row: Mapping[str, Any]) -> str:
    parts = [
        row.get("icao"),
        row.get("local_date"),
        row.get("strategy"),
        row.get("side"),
        row.get("strategy_bucket"),
        row.get("entry_price"),
        row.get("paper_trial_reason"),
    ]
    return "|".join(str(part or "") for part in parts)


def compact_case(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "entry_price": row.get("entry_price"),
        "paper_permission": row.get("paper_permission"),
        "paper_outcome": row.get("paper_outcome"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "paper_trial_reason": row.get("paper_trial_reason"),
    }


def closed_outcome_counts(closed_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    wins = sum(1 for row in closed_rows if row.get("paper_outcome") == "paper_win")
    losses = sum(1 for row in closed_rows if row.get("paper_outcome") == "paper_loss")
    pnl_values = [row.get("paper_pnl_usd") for row in closed_rows if isinstance(row.get("paper_pnl_usd"), (int, float))]
    return {
        "watcher_supported_wins": wins,
        "watcher_supported_losses": losses,
        "watcher_supported_pnl_usd": round(float(sum(pnl_values)), 4) if pnl_values else 0,
    }


def newly_closed_snapshot(newly_closed: list[Mapping[str, Any]]) -> dict[str, Any]:
    entry_prices = [
        row.get("entry_price")
        for row in newly_closed
        if isinstance(row.get("entry_price"), (int, float))
    ]
    return {
        "newly_closed_icaos": sorted({str(row.get("icao")) for row in newly_closed if row.get("icao")}),
        "newly_closed_strategies": sorted({str(row.get("strategy")) for row in newly_closed if row.get("strategy")}),
        "newly_closed_min_entry_price": min(entry_prices) if entry_prices else None,
        "newly_closed_max_entry_price": max(entry_prices) if entry_prices else None,
    }


def run_refresh() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for cmd in REFRESH_COMMANDS:
        started = now_utc()
        proc = subprocess.run(cmd, cwd=BASE_DIR, capture_output=True, text=True, check=False)
        results.append(
            {
                "cmd": cmd,
                "started_at_utc": started,
                "returncode": proc.returncode,
                "stdout_tail": proc.stdout.strip().splitlines()[-3:],
                "stderr_tail": proc.stderr.strip().splitlines()[-3:],
            }
        )
        if proc.returncode != 0:
            break
    return results


def build_payload(refresh_results: list[Mapping[str, Any]]) -> dict[str, Any]:
    paper = read_json(PAPER_JSON, {})
    strict = read_json(STRICT_JSON, {})
    go = read_json(GO_JSON, {})
    state = read_json(STATE_JSON, {})
    paper_summary = paper.get("summary") if isinstance(paper.get("summary"), Mapping) else {}
    strict_summary = strict.get("summary") if isinstance(strict.get("summary"), Mapping) else {}
    go_summary = go.get("summary") if isinstance(go.get("summary"), Mapping) else {}

    supported_rows = [
        row
        for row in rows(paper)
        if row.get("paper_permission")
        in {"paper_sim_weather_supported", "paper_sim_weather_supported_soft", "paper_trial_weather_supported"}
    ]
    pending_rows = [row for row in supported_rows if row.get("paper_outcome") == "paper_pending_truth"]
    closed_rows = [row for row in supported_rows if row.get("paper_outcome") in {"paper_win", "paper_loss"}]
    watcher_counts = closed_outcome_counts(closed_rows)

    previous_closed = set(state.get("closed_case_keys") or [])
    current_closed = {paper_case_key(row) for row in closed_rows}
    newly_closed = [compact_case(row) for row in closed_rows if paper_case_key(row) not in previous_closed]
    newly_closed_summary = newly_closed_snapshot(newly_closed)

    payload = {
        "mode": "weather_brain_paper_outcome_watcher",
        "generated_at_utc": now_utc(),
        "read_only": True,
        "safety": {
            "sends_telegram": False,
            "places_orders": False,
            "changes_live_flags": False,
            "changes_risk_limits": False,
        },
        "refresh_results": refresh_results,
        "summary": {
            "watcher_supported_scope": "strict_soft_and_trial_supported_rows",
            "paper_generated_at_utc": paper.get("generated_at_utc"),
            "paper_rows": paper_summary.get("rows", paper.get("rows")),
            "trial_supported_rows": paper_summary.get("trial_supported_rows"),
            "trial_closed_rows": paper_summary.get("paper_trial_closed_rows"),
            "paper_trial_pending_truth_rows": paper_summary.get("paper_trial_pending_truth_rows"),
            "paper_trial_wins": paper_summary.get("paper_trial_wins"),
            "paper_trial_losses": paper_summary.get("paper_trial_losses"),
            "paper_trial_pnl_usd": paper_summary.get("paper_trial_pnl_usd"),
            "all_watcher_supported_rows": len(supported_rows),
            "supported_pending_rows": len(pending_rows),
            "supported_closed_rows": len(closed_rows),
            "newly_closed_rows": len(newly_closed),
            **newly_closed_summary,
            **watcher_counts,
            "paper_wins": paper_summary.get("paper_wins"),
            "paper_losses": paper_summary.get("paper_losses"),
            "paper_pnl_usd": paper_summary.get("paper_pnl_usd"),
            "money_lane_supported_closed_rows": go_summary.get("supported_closed_rows"),
            "money_lane_supported_pending_rows": go_summary.get("supported_pending_truth_rows"),
            "money_lane_supported_pnl_usd": go_summary.get("supported_pnl_usd"),
            "research_supported_closed_rows": go_summary.get("research_supported_closed_rows"),
            "research_supported_pending_rows": go_summary.get("research_supported_pending_truth_rows"),
            "counter_reconciliation_status": go_summary.get("counter_reconciliation_status"),
            "strict_paper_signal_candidates": strict_summary.get(
                "strict_paper_signal_candidates", strict.get("strict_paper_signal_candidates")
            ),
            "go_no_go_verdict": go_summary.get("go_no_go_verdict", go.get("go_no_go_verdict")),
            "go_no_go_stage": go_summary.get("stage", go.get("stage")),
        },
        "newly_closed": newly_closed,
        "pending_sample": [compact_case(row) for row in pending_rows[:25]],
        "source_paths": {
            "paper_json": str(PAPER_JSON),
            "strict_json": str(STRICT_JSON),
            "go_json": str(GO_JSON),
            "state_json": str(STATE_JSON),
            "log_jsonl": str(LOG_JSONL),
        },
    }
    write_json(STATE_JSON, {"closed_case_keys": sorted(current_closed), "updated_at_utc": payload["generated_at_utc"]})
    return payload


def run_once() -> dict[str, Any]:
    refresh_results = run_refresh()
    payload = build_payload(refresh_results)
    write_json(OUTPUT_JSON, payload)
    append_jsonl(LOG_JSONL, {"generated_at_utc": payload["generated_at_utc"], **payload["summary"]})
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch paper outcome closeouts without live/TG actions.")
    parser.add_argument("--interval-sec", type=int, default=900)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    while True:
        payload = run_once()
        summary = payload["summary"]
        print(
            "weather_brain_paper_outcome_watcher "
            f"pending={summary['supported_pending_rows']} "
            f"closed={summary['supported_closed_rows']} "
            f"newly_closed={summary['newly_closed_rows']} "
            f"watcher_wins={summary.get('watcher_supported_wins')} "
            f"watcher_losses={summary.get('watcher_supported_losses')} "
            f"watcher_pnl={summary.get('watcher_supported_pnl_usd')} "
            f"wins={summary.get('paper_wins')} losses={summary.get('paper_losses')} "
            f"pnl={summary.get('paper_pnl_usd')} "
            f"money_closed={summary.get('money_lane_supported_closed_rows')} "
            f"money_pnl={summary.get('money_lane_supported_pnl_usd')} "
            f"research_closed={summary.get('research_supported_closed_rows')} "
            f"strict_candidates={summary.get('strict_paper_signal_candidates')}",
            flush=True,
        )
        if args.once:
            break
        time.sleep(max(60, int(args.interval_sec)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
