#!/usr/bin/env python3
"""Read-only readiness gate for retiring the legacy WeatherBuck timer.

The gate deliberately does not mutate state or call systemd.  It permits the
operator retirement step only after every retained paper position is terminal.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


WAIT_EXIT = 3
INVALID_EXIT = 2
TERMINAL_STATUSES = frozenset({"closed_official", "closed_replaced"})


def assess(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("WeatherBuck state must be a JSON object")
    positions = state.get("positions")
    if not isinstance(positions, list):
        raise ValueError("WeatherBuck state must contain a positions list")

    statuses: Counter[str] = Counter()
    malformed = 0
    for position in positions:
        if not isinstance(position, dict) or not isinstance(position.get("status"), str):
            malformed += 1
            continue
        statuses[position["status"]] += 1

    open_positions = statuses.get("open", 0)
    unknown_statuses = sorted(set(statuses) - TERMINAL_STATUSES - {"open"})
    ready = bool(positions) and open_positions == 0 and malformed == 0 and not unknown_statuses
    blockers: list[str] = []
    if not positions:
        blockers.append("empty_position_ledger")
    if open_positions:
        blockers.append(f"open_positions={open_positions}")
    if malformed:
        blockers.append(f"malformed_positions={malformed}")
    if unknown_statuses:
        blockers.append("unknown_statuses=" + ",".join(unknown_statuses))

    return {
        "schema_version": "weatherbuck_retirement_readiness_v1",
        "decision": "READY_TO_RETIRE" if ready else "WAIT_FOR_CLOSEOUT",
        "ready": ready,
        "positions": len(positions),
        "status_counts": dict(sorted(statuses.items())),
        "malformed_positions": malformed,
        "unknown_statuses": unknown_statuses,
        "blockers": blockers,
        "authorized_action_when_ready": (
            "disable_weather_weatherbuck_early_paper_timer"
            if ready
            else "none"
        ),
        "safety": {
            "state_mutations": 0,
            "trading_logic_changes": 0,
            "orders": 0,
            "live_changes": 0,
            "risk_changes": 0,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    try:
        payload = assess(json.loads(args.state.read_text()))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"decision": "INVALID", "error": str(exc)}, sort_keys=True))
        return INVALID_EXIT
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["ready"] else WAIT_EXIT


if __name__ == "__main__":
    raise SystemExit(main())
