#!/usr/bin/env python3
"""Truthful freshness guard for the observer-only Weather Hunt runtime."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[2]))
OUTPUTS = ROOT / "outputs"
STATE_PATH = OUTPUTS / "weather_hunt_freshness_guard_state.json"
REQUIRED_PREFIXES = (
    "weather_live_preprint_loop_",
    "weather_hot_city_watch_loop_",
    "weather_system_control_board_",
)
DERIVED_BOARD_MAX_AGE_MULTIPLIER = 3
NONCRITICAL_STATUSES = {
    "blocked_integrity",
    "running",
    "warning_observation_incomplete",
    "warning_integrity_incomplete",
}


def latest_file(prefix: str, outputs: Path = OUTPUTS) -> Path | None:
    candidates = list(outputs.glob(f"{prefix}*.json"))
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None


def max_age_for_prefix(prefix: str, max_age_sec: int) -> int:
    return max_age_sec * DERIVED_BOARD_MAX_AGE_MULTIPLIER if prefix == "weather_system_control_board_" else max_age_sec


def check(max_age_sec: int, outputs: Path = OUTPUTS) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    warnings: list[str] = []
    now = time.time()
    for prefix in REQUIRED_PREFIXES:
        path = latest_file(prefix, outputs)
        if path is None:
            problems.append(f"{prefix}:missing")
            continue
        age = now - path.stat().st_mtime
        if age > max_age_for_prefix(prefix, max_age_sec):
            problems.append(f"{path.name}:stale:{age:.0f}s")
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{path.name}:invalid_json:{type(exc).__name__}")
            continue
        status = str(payload.get("status", "")).lower()
        if prefix == "weather_system_control_board_" or status == "ok":
            continue
        finding = f"{path.name}:status:{status or 'missing'}"
        if status in NONCRITICAL_STATUSES:
            warnings.append(finding)
        else:
            problems.append(finding)
    return problems, warnings


def read_state(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def write_state(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def confirmed_problems(problems: list[str], state_path: Path, required: int) -> tuple[list[str], int]:
    if not problems:
        write_state(state_path, {"signature": "", "consecutive_status_failures": 0})
        return [], 0
    if any(":status:" not in problem for problem in problems):
        return problems, required
    signature = "|".join(sorted(problems))
    previous = read_state(state_path)
    count = int(previous.get("consecutive_status_failures") or 0) + 1 if previous.get("signature") == signature else 1
    write_state(state_path, {"signature": signature, "consecutive_status_failures": count})
    return (problems if count >= required else []), count


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Weather Hunt loop freshness.")
    parser.add_argument("--max-age-sec", type=int, default=300)
    parser.add_argument("--confirm-status-failures", type=int, default=2)
    parser.add_argument("--state", type=Path, default=STATE_PATH)
    args = parser.parse_args()

    observed, warnings = check(args.max_age_sec)
    problems, count = confirmed_problems(observed, args.state, max(1, args.confirm_status_failures))
    if problems:
        print("BAD " + ", ".join(problems) + f"; confirmed={count}")
        return 2
    if observed:
        print("WARN transient status error; waiting for confirmation: " + ", ".join(observed))
        return 0
    if warnings:
        print("WARN noncritical runtime evidence gaps: " + ", ".join(warnings))
        return 0
    print("OK weather hunt loops and control board are fresh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
