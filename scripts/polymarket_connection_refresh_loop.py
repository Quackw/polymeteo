#!/usr/bin/env python3
"""Keep the read-only Polymarket topology and hub cache fresh.

This loop only refreshes discovery/cache reports:
polymarket_weather_topology_watchdog -> polymarket_connection_hub.
It never places orders and never enables live trading flags.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymarket_connection_hub import run_polymarket_connection_hub  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_connection_refresh_loop.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_connection_refresh_loop.md"
LOG_PATH = BASE_DIR / "logs" / "polymarket_connection_refresh_loop.log"
LOCK_PATH = BASE_DIR / "runtime" / "polymarket_connection_refresh_loop.lock"

DEFAULT_INTERVAL_SEC = 120


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_log(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(message.rstrip() + "\n")


def render_markdown(payload: Mapping[str, Any]) -> str:
    health = payload.get("hub_health") if isinstance(payload.get("hub_health"), Mapping) else {}
    topology_summary = payload.get("topology_summary") if isinstance(payload.get("topology_summary"), Mapping) else {}
    lines = [
        "# Polymarket Connection Refresh Loop",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only topology -> hub refresh**. No orders, no live flags.",
        "",
        "## Latest Cycle",
        "",
        f"- Status: **{payload.get('status')}**",
        f"- Topology status: **{payload.get('topology_status')}**",
        f"- Hub status: **{health.get('status')}**",
        f"- Hub issues: `{health.get('issues')}`",
        f"- Quote rows: **{health.get('quote_rows')}**",
        f"- Open child markets: **{health.get('open_child_markets')}**",
        f"- Topology age sec: **{health.get('topology_age_sec')}**",
        f"- Last-good cache used: **{health.get('last_good_cache_used', False)}**",
        f"- Listing discovery failed: **{topology_summary.get('listing_discovery_failed')}**",
        f"- Visible page status: **{topology_summary.get('visible_page_status')}**",
    ]
    return "\n".join(lines).rstrip() + "\n"


def safe_summary(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, Mapping):
        return {}
    summary = payload.get("summary")
    return dict(summary) if isinstance(summary, Mapping) else {}


def run_cycle(
    *,
    topology_runner: Callable[[], Mapping[str, Any]] = run_polymarket_weather_topology_watchdog,
    hub_runner: Callable[[], Mapping[str, Any]] = run_polymarket_connection_hub,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    log_path: Path = LOG_PATH,
) -> Dict[str, Any]:
    generated = now_utc()
    topology_payload: Mapping[str, Any] = {}
    topology_error: Optional[str] = None
    hub_payload: Mapping[str, Any] = {}
    hub_error: Optional[str] = None

    try:
        topology_payload = topology_runner()
        topology_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        topology_status = "failed"
        topology_error = f"{type(exc).__name__}: {exc}"

    try:
        hub_payload = hub_runner()
        hub_health = hub_payload.get("health") if isinstance(hub_payload.get("health"), Mapping) else {}
        hub_status = str(hub_health.get("status") or "unknown")
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        hub_status = "failed"
        hub_error = f"{type(exc).__name__}: {exc}"
        hub_health = {}

    status = "ok" if topology_status == "ok" and hub_status == "ok" else "degraded"
    payload: Dict[str, Any] = {
        "generated_at_utc": generated,
        "mode": "polymarket_connection_refresh_loop",
        "read_only": True,
        "status": status,
        "topology_status": topology_status,
        "topology_error": topology_error,
        "topology_summary": safe_summary(topology_payload),
        "hub_status": hub_status,
        "hub_error": hub_error,
        "hub_health": dict(hub_health),
    }
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    append_log(
        log_path,
        (
            f"{generated} status={status} topology={topology_status} hub={hub_status} "
            f"quotes={hub_health.get('quote_rows')} open_child={hub_health.get('open_child_markets')} "
            f"age_sec={hub_health.get('topology_age_sec')}"
        ),
    )
    return payload


def configure_read_only_env() -> None:
    os.environ["POLYMETEO_AUTO_BOT_ENABLED"] = "false"
    os.environ["POLYMETEO_LIVE_TRADING_ENABLED"] = "false"
    os.environ["POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM"] = "false"
    os.environ["POLYMETEO_PRINTED_BUCKET_EARLY_ALERTS_ENABLED"] = "false"
    os.environ["POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED"] = "false"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-sec", type=int, default=int(os.environ.get("POLYMETEO_CONNECTION_REFRESH_INTERVAL_SEC", DEFAULT_INTERVAL_SEC)))
    parser.add_argument("--once", action="store_true", help="Run one topology -> hub cycle and exit.")
    parser.add_argument("--max-cycles", type=int, default=0, help="Stop after N cycles. 0 means run forever.")
    args = parser.parse_args()

    configure_read_only_env()
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_PATH.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("polymarket_connection_refresh_loop already_active")
        return 0

    cycle = 0
    while True:
        cycle += 1
        payload = run_cycle()
        health = payload.get("hub_health") if isinstance(payload.get("hub_health"), Mapping) else {}
        print(
            "polymarket_connection_refresh_loop "
            f"cycle={cycle} status={payload.get('status')} hub={health.get('status')} "
            f"quotes={health.get('quote_rows')} open_child={health.get('open_child_markets')} "
            f"age_sec={health.get('topology_age_sec')}"
        )
        if args.once or (args.max_cycles and cycle >= args.max_cycles):
            return 0
        time.sleep(max(30, int(args.interval_sec)))


if __name__ == "__main__":
    raise SystemExit(main())
