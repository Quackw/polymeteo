#!/usr/bin/env python3
"""Freshness watchdog for the weather-core watch evidence queue.

This report is deliberately read-only. Its job is to catch the pipeline failure
mode where weather_core_watch_evidence_queue stops refreshing or times out, so
early rows do not reach promotion, simulation, and money-lane boards.
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
RUNNER_LOG = BASE_DIR / "logs" / "thermal_core_live_micro_runner.log"

OUTPUT_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_freshness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_watch_evidence_freshness_board.md"

SCRIPT_NAME = "scripts/weather_core_watch_evidence_queue.py"
FRESH_MAX_AGE_SEC = 15 * 60
CRITICAL_MAX_AGE_SEC = 60 * 60

LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\s+"
    r"(?P<event>step_start|step_done|step_timeout_or_failed)\s+"
    r"(?P<script>\S+)"
)
INCOMPLETE_START_GRACE_SEC = 4 * 60


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_int(value: Any, default: int = 0) -> int:
    try:
        parsed = int(float(str(value)))
    except (TypeError, ValueError):
        return default
    return parsed


def age_seconds(generated_at: datetime | None, now_dt: datetime) -> int | None:
    if generated_at is None:
        return None
    seconds = (now_dt - generated_at).total_seconds()
    if not math.isfinite(seconds):
        return None
    return max(0, int(seconds))


def read_runner_events(log_path: Path, *, script_name: str = SCRIPT_NAME, max_bytes: int = 2_000_000) -> dict[str, Any]:
    if not log_path.exists():
        return {
            "log_exists": False,
            "last_start_at_utc": None,
            "last_done_at_utc": None,
            "last_timeout_at_utc": None,
            "timeout_after_last_done": False,
            "start_after_last_completion": False,
            "recent_cycle_interval_sec": None,
        }
    try:
        with log_path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return {
            "log_exists": False,
            "last_start_at_utc": None,
            "last_done_at_utc": None,
            "last_timeout_at_utc": None,
            "timeout_after_last_done": False,
            "start_after_last_completion": False,
            "recent_cycle_interval_sec": None,
        }

    last_start: datetime | None = None
    last_done: datetime | None = None
    last_timeout: datetime | None = None
    done_events: list[datetime] = []
    for line in text.splitlines():
        match = LOG_RE.match(line.strip())
        if not match or match.group("script") != script_name:
            continue
        ts = parse_dt(match.group("ts"))
        if ts is None:
            continue
        if match.group("event") == "step_start":
            last_start = ts
        elif match.group("event") == "step_done":
            last_done = ts
            done_events.append(ts)
        elif match.group("event") == "step_timeout_or_failed":
            last_timeout = ts

    completions = [ts for ts in (last_done, last_timeout) if ts is not None]
    last_completion = max(completions) if completions else None
    recent_cycle_interval_sec: int | None = None
    if len(done_events) >= 2:
        recent_done_events = done_events[-4:]
        intervals = [
            int((current - previous).total_seconds())
            for previous, current in zip(recent_done_events, recent_done_events[1:])
            if current > previous
        ]
        if intervals:
            recent_cycle_interval_sec = max(intervals)
    return {
        "log_exists": True,
        "last_start_at_utc": last_start.isoformat() if last_start else None,
        "last_done_at_utc": last_done.isoformat() if last_done else None,
        "last_timeout_at_utc": last_timeout.isoformat() if last_timeout else None,
        "timeout_after_last_done": bool(last_timeout and (last_done is None or last_timeout > last_done)),
        "start_after_last_completion": bool(last_start and (last_completion is None or last_start > last_completion)),
        "recent_cycle_interval_sec": recent_cycle_interval_sec,
    }


def build_payload(
    *,
    queue_json: Path = QUEUE_JSON,
    runner_log: Path = RUNNER_LOG,
    generated_at_utc: str | None = None,
    fresh_max_age_sec: int = FRESH_MAX_AGE_SEC,
    critical_max_age_sec: int = CRITICAL_MAX_AGE_SEC,
    incomplete_start_grace_sec: int = INCOMPLETE_START_GRACE_SEC,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    now_dt = parse_dt(generated) or datetime.now(timezone.utc)
    queue_payload = read_json(queue_json)
    queue_summary = summary(queue_payload)
    queue_generated_at = parse_dt(queue_payload.get("generated_at_utc"))
    age_sec = age_seconds(queue_generated_at, now_dt)
    runner = read_runner_events(runner_log)
    last_start_dt = parse_dt(runner.get("last_start_at_utc"))
    start_age_sec = age_seconds(last_start_dt, now_dt)
    recent_cycle_interval_sec = safe_int(runner.get("recent_cycle_interval_sec"), default=0) or None
    effective_fresh_max_age_sec = max(
        fresh_max_age_sec,
        (recent_cycle_interval_sec + incomplete_start_grace_sec) if recent_cycle_interval_sec is not None else fresh_max_age_sec,
    )

    queue_exists = queue_json.exists() and bool(queue_payload)
    timeout_after_last_done = bool(runner.get("timeout_after_last_done"))
    incomplete_start = bool(runner.get("start_after_last_completion")) and (
        start_age_sec is not None and start_age_sec > incomplete_start_grace_sec
    )

    if not queue_exists:
        status = "missing_report"
        severity = "P0"
        next_action = "rerun weather_core_watch_evidence_queue before trusting downstream money-lane boards"
    elif age_sec is None:
        status = "invalid_generated_at"
        severity = "P1"
        next_action = "fix generated_at_utc in weather_core_watch_evidence_queue output"
    elif age_sec > critical_max_age_sec:
        status = "critically_stale"
        severity = "P0"
        next_action = "restart or repair runner path for weather_core_watch_evidence_queue"
    elif timeout_after_last_done:
        status = "timeout_after_last_done"
        severity = "P1"
        next_action = "inspect runner timeout and rerun weather_core_watch_evidence_queue"
    elif incomplete_start:
        status = "incomplete_step_after_start"
        severity = "P1"
        next_action = "check whether weather_core_watch_evidence_queue is still running or was interrupted mid-step"
    elif age_sec > effective_fresh_max_age_sec:
        status = "stale"
        severity = "P1"
        next_action = "confirm runner is still cycling and queue report refreshes"
    else:
        status = "fresh"
        severity = "OK"
        next_action = "no queue freshness action needed"

    queue_rows = safe_int(queue_summary.get("queue_rows"))
    pending = safe_int(queue_summary.get("pending_or_developing"))
    helicopters = safe_int(queue_summary.get("helicopters"))
    new_rows = safe_int(queue_summary.get("new_rows_appended"))

    board_summary = {
        "status": status,
        "severity": severity,
        "active_p0_components": ["weather_core_watch_evidence_queue"] if severity == "P0" else [],
        "active_p1_components": ["weather_core_watch_evidence_queue"] if severity == "P1" else [],
        "queue_report_exists": queue_exists,
        "queue_generated_at_utc": queue_generated_at.isoformat() if queue_generated_at else None,
        "queue_age_sec": age_sec,
        "fresh_max_age_sec": fresh_max_age_sec,
        "effective_fresh_max_age_sec": effective_fresh_max_age_sec,
        "critical_max_age_sec": critical_max_age_sec,
        "recent_cycle_interval_sec": recent_cycle_interval_sec,
        "incomplete_start_grace_sec": incomplete_start_grace_sec,
        "queue_rows": queue_rows,
        "new_rows_appended": new_rows,
        "pending_or_developing": pending,
        "helicopters": helicopters,
        "runner_log_exists": bool(runner.get("log_exists")),
        "last_start_at_utc": runner.get("last_start_at_utc"),
        "last_done_at_utc": runner.get("last_done_at_utc"),
        "last_timeout_at_utc": runner.get("last_timeout_at_utc"),
        "timeout_after_last_done": timeout_after_last_done,
        "start_after_last_completion": bool(runner.get("start_after_last_completion")),
        "incomplete_start_age_sec": start_age_sec if bool(runner.get("start_after_last_completion")) else None,
        "next_action": next_action,
    }

    rows = [
        {
            "check": "queue_report_exists",
            "status": "fail" if not queue_exists else "pass",
            "current": queue_exists,
            "threshold": "report exists and is valid JSON",
        },
        {
            "check": "queue_freshness",
            "status": "fail" if severity in {"P0", "P1"} and status in {"stale", "critically_stale", "invalid_generated_at"} else "pass",
            "current": age_sec,
            "threshold": f"<= {effective_fresh_max_age_sec} sec for fresh",
        },
        {
            "check": "runner_timeout_recovered",
            "status": "fail" if timeout_after_last_done else "pass",
            "current": {
                "last_done_at_utc": runner.get("last_done_at_utc"),
                "last_timeout_at_utc": runner.get("last_timeout_at_utc"),
            },
            "threshold": "last timeout must be older than last done",
        },
        {
            "check": "runner_step_completed_after_start",
            "status": "fail" if incomplete_start else "pass",
            "current": {
                "last_start_at_utc": runner.get("last_start_at_utc"),
                "start_after_last_completion": bool(runner.get("start_after_last_completion")),
                "incomplete_start_age_sec": start_age_sec if bool(runner.get("start_after_last_completion")) else None,
            },
            "threshold": f"uncompleted start age <= {incomplete_start_grace_sec} sec",
        },
        {
            "check": "queue_backlog_visible",
            "status": "observe",
            "current": {
                "queue_rows": queue_rows,
                "new_rows_appended": new_rows,
                "pending_or_developing": pending,
                "helicopters": helicopters,
            },
            "threshold": "informational; not a blocker by itself",
        },
    ]

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "generated_at": generated,
        "mode": "weather_core_watch_evidence_freshness_board",
        "read_only": True,
        "real_orders_sent": False,
        "live_flags_changed": False,
        "status": status,
        "overall_status": status,
        "severity": severity,
        "queue_age_sec": age_sec,
        "queue_rows": queue_rows,
        "pending_or_developing": pending,
        "helicopters": helicopters,
        "active_p0_components": ["weather_core_watch_evidence_queue"] if severity == "P0" else [],
        "active_p1_components": ["weather_core_watch_evidence_queue"] if severity == "P1" else [],
        "next_action": next_action,
        "summary": board_summary,
        "rows": rows,
        "source_paths": {
            "queue_json": str(queue_json),
            "runner_log": str(runner_log),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Core Watch Evidence Freshness Board",
        "",
        f"- status: `{s.get('status')}`",
        f"- severity: `{s.get('severity')}`",
        f"- queue_age_sec: `{s.get('queue_age_sec')}`",
        f"- queue_rows: `{s.get('queue_rows')}`",
        f"- pending_or_developing: `{s.get('pending_or_developing')}`",
        f"- helicopters: `{s.get('helicopters')}`",
        f"- last_start_at_utc: `{s.get('last_start_at_utc')}`",
        f"- last_done_at_utc: `{s.get('last_done_at_utc')}`",
        f"- last_timeout_at_utc: `{s.get('last_timeout_at_utc')}`",
        f"- next_action: `{s.get('next_action')}`",
        "",
        "## Checks",
        "",
    ]
    for row in payload.get("rows", []):
        if not isinstance(row, Mapping):
            continue
        lines.append(f"- `{row.get('status')}` {row.get('check')}: {row.get('current')}")
    return "\n".join(lines) + "\n"


def run_weather_core_watch_evidence_freshness_board(
    *,
    queue_json: Path = QUEUE_JSON,
    runner_log: Path = RUNNER_LOG,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(queue_json=queue_json, runner_log=runner_log)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_weather_core_watch_evidence_freshness_board()
    s = payload["summary"]
    print(
        "weather_core_watch_evidence_freshness_board "
        f"status={s['status']} severity={s['severity']} "
        f"queue_age_sec={s['queue_age_sec']} timeout_after_last_done={s['timeout_after_last_done']} "
        f"start_after_last_completion={s['start_after_last_completion']}"
    )


if __name__ == "__main__":
    main()
