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
)
PAPER_EVIDENCE_HEALTH = "PAPER_EVIDENCE_HEALTH.json"
ACCEPTABLE_PAPER_EVIDENCE_STATUSES = {"proven", "needs_evidence"}
DAY_STATE_GUARD = "weather_day_state_guard.json"
UPSTREAM_DAY_STATE_STEPS = {
    "refresh_weather_cycle",
    "guard_day_state_full_snapshot",
}
NONCRITICAL_STATUSES = {
    "blocked_integrity",
    "running",
    "warning_observation_incomplete",
    "warning_integrity_incomplete",
}
INTENTIONAL_LIVE_HARDENING_STEP = "build_project_integrity_audit"


def latest_file(prefix: str, outputs: Path = OUTPUTS) -> Path | None:
    candidates = list(outputs.glob(f"{prefix}*.json"))
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None


def active_cycle_evidence(payload: dict) -> bool:
    steps = payload.get("last_steps")
    if not isinstance(steps, list) or not steps:
        return False
    last = steps[-1]
    return (
        isinstance(last, dict)
        and str(last.get("name") or "") == "cycle_started"
        and str(last.get("status") or "").lower() == "running"
    )


def intentional_live_hardening_block(payload: dict) -> bool:
    """Recognize the legacy live-readiness gate without hiding other errors.

    Live is intentionally disabled in this runtime. During the long preprint
    cycle its final project-integrity step can briefly publish ``error`` even
    though the only blocker is the expected hardening guard. The underlying
    evidence remains visible; unrelated failed steps and paper-health alarms
    are still critical.
    """
    failed = payload.get("failed_steps")
    failed_steps = {str(value) for value in failed} if isinstance(failed, list) else set()
    if failed_steps != {INTENTIONAL_LIVE_HARDENING_STEP}:
        return False
    for step in payload.get("last_steps") or []:
        if not isinstance(step, dict) or step.get("name") != INTENTIONAL_LIVE_HARDENING_STEP:
            continue
        if int(step.get("returncode") or 0) != 2:
            return False
        stdout_tail = str(step.get("stdout_tail") or "")
        try:
            result = json.loads(stdout_tail.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            return False
        blockers = result.get("blockers") if isinstance(result, dict) else None
        return (
            str(result.get("status") or "").lower() == "block"
            and isinstance(blockers, list)
            and {str(value) for value in blockers} == {"hardening guard is block"}
        )
    return False


def upstream_day_state_degradation(
    payload: dict,
    *,
    outputs: Path,
    now: float,
    max_age_sec: int,
) -> bool:
    failed = payload.get("failed_steps")
    failed_steps = {str(value) for value in failed} if isinstance(failed, list) else set()
    if (
        "guard_day_state_full_snapshot" not in failed_steps
        or not failed_steps.issubset(UPSTREAM_DAY_STATE_STEPS)
    ):
        return False
    guard_path = outputs / DAY_STATE_GUARD
    if not guard_path.is_file() or now - guard_path.stat().st_mtime > max_age_sec:
        return False
    try:
        guard = json.loads(guard_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    health = guard.get("merged_health") or guard.get("current_health") or {}
    return (
        str(guard.get("status") or "").lower() in {"degraded", "ok"}
        and isinstance(health, dict)
        and health.get("all_observations_retained") is True
        and health.get("blocking_signal_filter_added") is False
        and guard.get("stale_snapshot_promoted_as_healthy") is False
    )


def check(
    max_age_sec: int,
    outputs: Path = OUTPUTS,
    *,
    include_paper_evidence: bool = True,
    paper_evidence_warning_only: bool = False,
) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    warnings: list[str] = []
    now = time.time()
    for prefix in REQUIRED_PREFIXES:
        path = latest_file(prefix, outputs)
        if path is None:
            problems.append(f"{prefix}:missing")
            continue
        age = now - path.stat().st_mtime
        if age > max_age_sec:
            problems.append(f"{path.name}:stale:{age:.0f}s")
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{path.name}:invalid_json:{type(exc).__name__}")
            continue
        status = str(payload.get("status", "")).lower()
        if status == "ok":
            continue
        finding = f"{path.name}:status:{status or 'missing'}"
        if active_cycle_evidence(payload):
            warnings.append(f"{path.name}:status:running")
        elif intentional_live_hardening_block(payload):
            warnings.append(f"{path.name}:intentional_live_hardening_block")
        elif upstream_day_state_degradation(
            payload,
            outputs=outputs,
            now=now,
            max_age_sec=max_age_sec,
        ):
            warnings.append(f"{path.name}:upstream_day_state_degraded")
        elif status in NONCRITICAL_STATUSES:
            warnings.append(finding)
        else:
            problems.append(finding)

    if not include_paper_evidence:
        return problems, warnings

    evidence_findings = warnings if paper_evidence_warning_only else problems
    evidence_path = outputs / PAPER_EVIDENCE_HEALTH
    if not evidence_path.exists():
        evidence_findings.append(f"{PAPER_EVIDENCE_HEALTH}:missing")
        return problems, warnings
    evidence_age = now - evidence_path.stat().st_mtime
    if evidence_age > max_age_sec:
        evidence_findings.append(f"{PAPER_EVIDENCE_HEALTH}:stale:{evidence_age:.0f}s")
        return problems, warnings
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        evidence_findings.append(
            f"{PAPER_EVIDENCE_HEALTH}:invalid_json:{type(exc).__name__}"
        )
        return problems, warnings
    evidence_status = str(evidence.get("overall_status", "")).lower()
    if evidence_status not in ACCEPTABLE_PAPER_EVIDENCE_STATUSES:
        evidence_findings.append(
            f"{PAPER_EVIDENCE_HEALTH}:overall_status:{evidence_status or 'missing'}"
        )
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
    parser.add_argument(
        "--recovery-if-runtime-broken",
        action="store_true",
        help=(
            "Return success only when the two owned observer loops themselves "
            "need recovery. Paper-evidence alarms stay visible but must not "
            "restart an otherwise fresh collector."
        ),
    )
    parser.add_argument(
        "--paper-evidence-warning-only",
        action="store_true",
        help=(
            "Keep paper-evidence findings visible as warnings while using the "
            "service exit status only for observer-loop liveness. The owned "
            "paper-evidence health artifact and deadman retain alarm authority."
        ),
    )
    args = parser.parse_args()

    if args.recovery_if_runtime_broken and args.paper_evidence_warning_only:
        parser.error(
            "--recovery-if-runtime-broken and --paper-evidence-warning-only "
            "are mutually exclusive"
        )

    observed, warnings = check(
        args.max_age_sec,
        include_paper_evidence=not args.recovery_if_runtime_broken,
        paper_evidence_warning_only=args.paper_evidence_warning_only,
    )
    if args.recovery_if_runtime_broken:
        if observed:
            print("RECOVERY_REQUIRED " + ", ".join(observed))
            return 0
        print("RECOVERY_SKIPPED observer loops are fresh")
        return 1
    problems, count = confirmed_problems(observed, args.state, max(1, args.confirm_status_failures))
    if problems:
        print("BAD " + ", ".join(problems) + f"; confirmed={count}")
        return 2
    if observed:
        print("WARN transient status error; waiting for confirmation: " + ", ".join(observed))
        return 0
    if warnings:
        print("WARN observer runtime is fresh; evidence alarms: " + ", ".join(warnings))
        return 0
    print("OK weather hunt loops and paper evidence health are fresh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
