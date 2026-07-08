#!/usr/bin/env python3
"""Read-only readiness board for market-inertia pre-open capture profiles."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
LOG_DIR = BASE_DIR / "logs"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_preopen_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_preopen_readiness_board.md"
DEFAULT_WAIT_LOG = LOG_DIR / "weather_market_inertia_asian_preopen_wait.log"

KYIV_TZ = ZoneInfo("Europe/Kyiv")
INTERVAL_SECONDS = 300
MAX_LOAD_1M = 1.75
DRY_RUN_READY_SECONDS = 60 * 60
REAL_RUN_READY_SECONDS = 15 * 60
PROFILE_CONFIGS: dict[str, dict[str, Any]] = {
    "asian_preopen": {
        "timezone_groups": ["ASIAN_MORNING"],
        "window_start_hour": 2,
        "window_end_hour": 8,
        "preopen_start_hour": 1,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_asian_preopen_wait.log",
    },
    "sync_preopen": {
        "timezone_groups": ["SYNC_ZONE", "SOUTHERN_AFRICA"],
        "window_start_hour": 8,
        "window_end_hour": 15,
        "preopen_start_hour": 7,
        "preopen_start_minute": 45,
        "max_runs": 84,
        "wait_log": LOG_DIR / "weather_market_inertia_sync_preopen_wait.log",
    },
    "euro_preopen": {
        "timezone_groups": ["EURO_LAG"],
        "window_start_hour": 10,
        "window_end_hour": 16,
        "preopen_start_hour": 9,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_euro_preopen_wait.log",
    },
    "latam_preopen": {
        "timezone_groups": ["LATAM_EAST"],
        "window_start_hour": 14,
        "window_end_hour": 20,
        "preopen_start_hour": 13,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_latam_preopen_wait.log",
    },
    "us_east_preopen": {
        "timezone_groups": ["US_EAST"],
        "window_start_hour": 15,
        "window_end_hour": 21,
        "preopen_start_hour": 14,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_us_east_preopen_wait.log",
    },
    "us_central_preopen": {
        "timezone_groups": ["US_CENTRAL"],
        "window_start_hour": 16,
        "window_end_hour": 22,
        "preopen_start_hour": 15,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_us_central_preopen_wait.log",
    },
    "us_mountain_preopen": {
        "timezone_groups": ["US_MOUNTAIN", "LATAM_CENTRAL"],
        "window_start_hour": 17,
        "window_end_hour": 23,
        "preopen_start_hour": 16,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_us_mountain_preopen_wait.log",
    },
    "us_pacific_preopen": {
        "timezone_groups": ["US_PACIFIC"],
        "window_start_hour": 18,
        "window_end_hour": 0,
        "preopen_start_hour": 17,
        "preopen_start_minute": 45,
        "max_runs": 72,
        "wait_log": LOG_DIR / "weather_market_inertia_us_pacific_preopen_wait.log",
    },
}


def profile_name() -> str:
    return os.getenv("POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE", "asian_preopen")


def profile_config(profile: str | None = None) -> dict[str, Any]:
    name = profile or profile_name()
    return PROFILE_CONFIGS.get(name, PROFILE_CONFIGS["asian_preopen"])


def now_kyiv() -> datetime:
    return datetime.now(KYIV_TZ).replace(microsecond=0)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def next_preopen_window(reference_kyiv: datetime, config: Mapping[str, Any]) -> dict[str, Any]:
    candidate_date = reference_kyiv.date()
    start = datetime.combine(candidate_date, datetime.min.time(), tzinfo=KYIV_TZ).replace(
        hour=int(config["preopen_start_hour"]),
        minute=int(config["preopen_start_minute"]),
    )
    window_start = datetime.combine(candidate_date, datetime.min.time(), tzinfo=KYIV_TZ).replace(
        hour=int(config["window_start_hour"])
    )
    window_end = datetime.combine(candidate_date, datetime.min.time(), tzinfo=KYIV_TZ).replace(
        hour=int(config["window_end_hour"])
    )
    if window_end <= window_start:
        window_end += timedelta(days=1)
    window_already_passed = reference_kyiv >= window_end
    if window_already_passed:
        start += timedelta(days=1)
        window_start += timedelta(days=1)
        window_end += timedelta(days=1)
    run_end = start + timedelta(seconds=INTERVAL_SECONDS * int(config["max_runs"]))
    return {
        "recommended_start_at_kyiv": iso(start),
        "target_window_start_at_kyiv": iso(window_start),
        "target_window_end_at_kyiv": iso(window_end),
        "planned_run_end_at_kyiv": iso(run_end),
        "seconds_until_recommended_start": max(0, int((start - reference_kyiv).total_seconds())),
        "window_already_passed_for_today": window_already_passed,
    }


def launch_guard(reference_kyiv: datetime, window: Mapping[str, Any]) -> dict[str, Any]:
    start = datetime.fromisoformat(str(window["recommended_start_at_kyiv"]))
    window_start = datetime.fromisoformat(str(window["target_window_start_at_kyiv"]))
    window_end = datetime.fromisoformat(str(window["target_window_end_at_kyiv"]))
    seconds_until_start = int((start - reference_kyiv).total_seconds())
    minutes_until_start = round(seconds_until_start / 60, 2)

    if reference_kyiv >= window_start and reference_kyiv < window_end:
        status = "target_window_in_progress_late_capture"
        allowed_now = False
        next_action = "do not treat a late start as pre-open proof; wait for the next recommended start"
    elif reference_kyiv >= start:
        status = "recommended_start_missed_before_window"
        allowed_now = True
        next_action = "real read-only run is allowed now, but mark any first snapshot timing honestly"
    elif seconds_until_start <= REAL_RUN_READY_SECONDS:
        status = "ready_for_real_read_only_run"
        allowed_now = True
        next_action = "run dry-run once, then start the real bounded read-only profile if VPS load is acceptable"
    elif seconds_until_start <= DRY_RUN_READY_SECONDS:
        status = "ready_for_dry_run_only"
        allowed_now = False
        next_action = "run dry-run only; wait until the final 15 minutes for the real read-only run"
    else:
        status = "too_early_wait"
        allowed_now = False
        next_action = "too early for the real loop; dry-run is safe, then wait for the readiness window"

    return {
        "launch_guard_status": status,
        "minutes_until_recommended_start": minutes_until_start,
        "real_run_allowed_now": allowed_now,
        "dry_run_allowed_now": True,
        "next_action": next_action,
    }


def focus_plan(early_watch_payload: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    summary = early_watch_payload.get("summary") if isinstance(early_watch_payload.get("summary"), Mapping) else {}
    plan_rows = summary.get("pre_cancelled_reprice_focus_window_plan")
    if not isinstance(plan_rows, list):
        return {"rows": 0, "top_icaos": [], "min_live_no_price": None}
    groups = {str(item) for item in config.get("timezone_groups", [])}
    matched: list[Mapping[str, Any]] = []
    for row in plan_rows:
        if isinstance(row, Mapping) and str(row.get("timezone_group")) in groups:
            matched.append(row)
    if not matched:
        return {"rows": 0, "top_icaos": [], "min_live_no_price": None}
    top_icaos: list[str] = []
    min_prices: list[float] = []
    rows_count = 0
    windows: list[Any] = []
    for row in matched:
        rows_count += int(row.get("rows") or 0)
        for icao in row.get("top_icaos") or []:
            if str(icao) not in top_icaos:
                top_icaos.append(str(icao))
        if row.get("min_live_no_price") is not None:
            try:
                min_prices.append(float(row["min_live_no_price"]))
            except (TypeError, ValueError):
                pass
        if row.get("recommended_kyiv_watch_window"):
            windows.append(row.get("recommended_kyiv_watch_window"))
    return {
        "rows": rows_count,
        "top_icaos": top_icaos[:10],
        "min_live_no_price": min(min_prices) if min_prices else None,
        "recommended_kyiv_watch_window": windows,
    }


def command(*, profile: str, dry_run: bool, wait_until_ready: bool = False) -> str:
    dry = "1" if dry_run else "0"
    wait = "1" if wait_until_ready else "0"
    return (
        f"POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE={profile} "
        f"POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN={dry} "
        f"POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY={wait} "
        "bash scripts/weather_market_inertia_early_capture_loop.sh"
    )


def wait_observer_status(wait_log: Path) -> dict[str, Any]:
    if not wait_log.exists():
        return {
            "wait_log_exists": False,
            "wait_log_path": str(wait_log),
            "wait_log_size_bytes": 0,
            "wait_log_latest_line": None,
            "wait_log_blocked_rows": 0,
            "wait_log_sleep_rows": 0,
            "wait_log_launch_ok_rows": 0,
            "wait_log_trigger_done_rows": 0,
            "wait_log_skipped_high_load_rows": 0,
        }
    try:
        lines = wait_log.read_text(encoding="utf-8", errors="replace").splitlines()
        size = wait_log.stat().st_size
    except OSError:
        lines = []
        size = 0
    latest_line = next((line for line in reversed(lines) if line.strip()), None)
    return {
        "wait_log_exists": True,
        "wait_log_path": str(wait_log),
        "wait_log_size_bytes": size,
        "wait_log_latest_line": latest_line,
        "wait_log_blocked_rows": sum("launch_guard_blocked" in line for line in lines),
        "wait_log_sleep_rows": sum("wait_until_ready=1 sleep=" in line for line in lines),
        "wait_log_launch_ok_rows": sum("launch_guard_ok" in line for line in lines),
        "wait_log_trigger_done_rows": sum("trigger_done" in line for line in lines),
        "wait_log_skipped_high_load_rows": sum("skipped_high_load" in line for line in lines),
    }


def build_payload(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    wait_log: Path | None = None,
    generated_at_kyiv: datetime | None = None,
) -> dict[str, Any]:
    generated = generated_at_kyiv or now_kyiv()
    profile = profile_name()
    config = profile_config(profile)
    resolved_wait_log = wait_log or config.get("wait_log") or DEFAULT_WAIT_LOG
    window = next_preopen_window(generated, config)
    guard = launch_guard(generated, window)
    focus = focus_plan(read_json(early_watch_json), config)
    wait_status = wait_observer_status(Path(resolved_wait_log))
    return {
        "schema_version": 1,
        "generated_at_kyiv": iso(generated),
        "mode": "weather_market_inertia_preopen_readiness_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "profile": profile,
            "timezone_group": ",".join(str(item) for item in config.get("timezone_groups", [])),
            "timezone_groups": list(config.get("timezone_groups", [])),
            "recommended_start_at_kyiv": window["recommended_start_at_kyiv"],
            "target_window_start_at_kyiv": window["target_window_start_at_kyiv"],
            "target_window_end_at_kyiv": window["target_window_end_at_kyiv"],
            "planned_run_end_at_kyiv": window["planned_run_end_at_kyiv"],
            "seconds_until_recommended_start": window["seconds_until_recommended_start"],
            "minutes_until_recommended_start": guard["minutes_until_recommended_start"],
            "window_already_passed_for_today": window["window_already_passed_for_today"],
            "launch_guard_status": guard["launch_guard_status"],
            "real_run_allowed_now": guard["real_run_allowed_now"],
            "dry_run_allowed_now": guard["dry_run_allowed_now"],
            "interval_seconds": INTERVAL_SECONDS,
            "max_runs": int(config["max_runs"]),
            "max_load_1m": MAX_LOAD_1M,
            "runner_mode": "fast_quote",
            "dry_run_command": command(profile=profile, dry_run=True),
            "run_command": command(profile=profile, dry_run=False),
            "wait_run_command": command(profile=profile, dry_run=False, wait_until_ready=True),
            "focus_rows": focus.get("rows", 0),
            "focus_top_icaos": focus.get("top_icaos", []),
            "focus_min_live_no_price": focus.get("min_live_no_price"),
            **wait_status,
            "next_action": guard["next_action"],
        },
        "policy": {
            "diagnostic_only": True,
            "starts_loop": False,
            "installs_schedule": False,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "orders_allowed_by_this_board": False,
        },
        "source_paths": {"early_watch_json": str(early_watch_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return "\n".join(
        [
            "# Weather Market Inertia Preopen Readiness Board",
            "",
            f"Generated Kyiv: `{payload.get('generated_at_kyiv')}`",
            "",
            "Mode: **read-only readiness**. No loop start, no schedule install, no Telegram/live/risk/order changes.",
            "",
            f"- Profile: **{s.get('profile')}**",
            f"- Group: **{s.get('timezone_group')}**",
            f"- Recommended start Kyiv: **{s.get('recommended_start_at_kyiv')}**",
            f"- Target window Kyiv: **{s.get('target_window_start_at_kyiv')} / {s.get('target_window_end_at_kyiv')}**",
            f"- Planned run end Kyiv: **{s.get('planned_run_end_at_kyiv')}**",
            f"- Seconds until start: **{s.get('seconds_until_recommended_start')}**",
            f"- Launch guard: **{s.get('launch_guard_status')}**",
            f"- Real run allowed now: **{s.get('real_run_allowed_now')}**",
            f"- Dry-run allowed now: **{s.get('dry_run_allowed_now')}**",
            f"- Loop interval/max runs/max load: **{s.get('interval_seconds')}s/{s.get('max_runs')}/{s.get('max_load_1m')}**",
            f"- Focus rows/top ICAOs/min live NO: **{s.get('focus_rows')} / {s.get('focus_top_icaos')} / {s.get('focus_min_live_no_price')}**",
            f"- Dry-run command: `{s.get('dry_run_command')}`",
            f"- Run command: `{s.get('run_command')}`",
            f"- Wait-run command: `{s.get('wait_run_command')}`",
            f"- Wait log exists/latest: **{s.get('wait_log_exists')} / {s.get('wait_log_latest_line')}**",
            f"- Wait log blocked/sleep/ok/trigger_done/skipped_load: **{s.get('wait_log_blocked_rows')} / {s.get('wait_log_sleep_rows')} / {s.get('wait_log_launch_ok_rows')} / {s.get('wait_log_trigger_done_rows')} / {s.get('wait_log_skipped_high_load_rows')}**",
            f"- Next action: **{s.get('next_action')}**",
            "",
        ]
    )


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_preopen_readiness_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weather_market_inertia_preopen_readiness_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_preopen_readiness_board "
        f"profile={s.get('profile')} "
        f"start={s.get('recommended_start_at_kyiv')} "
        f"focus_rows={s.get('focus_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
