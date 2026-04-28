#!/usr/bin/env python3
"""
LTAC operational forecast cycle runner.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zoneinfo import ZoneInfo

from scripts.ltac_live_contract_monitor import run_monitor
from scripts.ltac_live_ingest import run_ingest
from scripts.ltac_operational_closeout import run_closeout
from scripts.ltac_operational_validation import run_validation
from scripts.ltac_publish_expected_outputs import main as publish_expected_outputs


LOCAL_TZ = ZoneInfo("Europe/Istanbul")
STATUS_REPORT_PATH = ROOT / "reports" / "operational" / "ltac_cycle_status.md"
LOCK_PATH = ROOT / "runtime" / "ltac_forecast_cycle.lock"
CANONICAL_SURFACE_PATH = ROOT / "data" / "live" / "ltac_published_result.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-network", action="store_true", help="Run ingest in fallback-only mode.")
    parser.add_argument("--skip-ingest", action="store_true", help="Do not refresh live observations before the forecast cycle.")
    parser.add_argument("--skip-monitor", action="store_true", help="Do not run live data health monitoring.")
    parser.add_argument("--skip-validation", action="store_true", help="Do not recompute weekly accuracy.")
    parser.add_argument("--skip-closeout", action="store_true", help="Do not refresh operational actuals/closeout.")
    parser.add_argument("--prefer-noaa-primary", action="store_true", help="Use NOAA as ingest primary when both sources are available.")
    return parser.parse_args()


def cycle_stage(now_local: datetime) -> str:
    hour = now_local.hour
    if hour < 6:
        return "pre-cycle"
    if hour < 9:
        return "06:00 cycle window"
    if hour < 12:
        return "09:00 cycle window"
    if hour < 14:
        return "12:00 cycle window"
    if hour < 16:
        return "14:00 cycle window"
    return "rolling update window"


def read_canonical_surface_summary() -> Dict[str, object]:
    if not CANONICAL_SURFACE_PATH.exists():
        return {"status": "missing"}
    try:
        payload = json.loads(CANONICAL_SURFACE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "invalid", "reason": str(exc)}
    return {
        "status": "available",
        "canonical_surface_path": str(CANONICAL_SURFACE_PATH),
        "canonical_state": payload.get("canonical_state"),
        "publish_status": payload.get("publish_status"),
        "surface_status": payload.get("status"),
        "forecast_date": payload.get("forecast_date"),
        "predicted_daily_temperature": payload.get("predicted_daily_temperature"),
    }


def run_cycle(
    skip_ingest: bool = False,
    no_network: bool = False,
    skip_monitor: bool = False,
    skip_closeout: bool = False,
    skip_validation: bool = False,
    prefer_noaa_primary: bool = False,
) -> Dict[str, object]:
    now_local = datetime.now(tz=LOCAL_TZ)
    summary: Dict[str, object] = {
        "as_of_local": now_local.isoformat(),
        "cycle_stage": cycle_stage(now_local),
    }

    lock_fd = None
    lock_acquired = False
    try:
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        lock_fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(lock_fd, now_local.isoformat().encode("utf-8"))
        lock_acquired = True

        if not skip_ingest:
            summary["ingest"] = run_ingest(
                local_day=now_local.date(),
                allow_network=not no_network,
                prefer_noaa_primary=prefer_noaa_primary,
            )
        else:
            summary["ingest"] = {"status": "skipped"}

        publish_expected_outputs()
        summary["forecast_publish"] = {"status": "done", **read_canonical_surface_summary()}

        if not skip_monitor:
            summary["monitor"] = run_monitor()
        else:
            summary["monitor"] = {"status": "skipped"}

        if not skip_closeout:
            summary["closeout"] = run_closeout()
        else:
            summary["closeout"] = {"status": "skipped"}

        if not skip_validation:
            summary["validation"] = run_validation()
        else:
            summary["validation"] = {"status": "skipped"}
    except FileExistsError:
        summary["status"] = "skipped_locked"
        summary["lock_path"] = str(LOCK_PATH)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        if lock_acquired and LOCK_PATH.exists():
            LOCK_PATH.unlink()

    lines = [
        "# LTAC Cycle Status",
        "",
        f"- As of local time: `{now_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Cycle stage: `{summary['cycle_stage']}`",
        f"- Cycle status: `{summary.get('status', 'completed')}`",
        "",
        "## Ingest",
        f"- Status: `{summary.get('ingest', {}).get('status', summary.get('ingest', {}).get('merge_mode', 'n/a'))}`",
        f"- Canonical rows: `{summary.get('ingest', {}).get('canonical_rows', 'n/a')}`",
        f"- Delay minutes: `{summary.get('ingest', {}).get('delay_and_gaps', {}).get('delay_minutes', 'n/a')}`",
        "",
        "## Forecast Publish",
        f"- Status: `{summary.get('forecast_publish', {}).get('status', 'n/a')}`",
        f"- Canonical surface status: `{summary.get('forecast_publish', {}).get('surface_status', 'n/a')}`",
        f"- Canonical publish status: `{summary.get('forecast_publish', {}).get('publish_status', 'n/a')}`",
        f"- Canonical state: `{summary.get('forecast_publish', {}).get('canonical_state', 'n/a')}`",
        f"- Canonical surface path: `{summary.get('forecast_publish', {}).get('canonical_surface_path', 'n/a')}`",
        "- Outputs refreshed: `latest_forecast.md`, `daily_forecast_log.csv`, live features, rolling logs.",
        "",
        "## Monitor",
        f"- Status: `{summary.get('monitor', {}).get('status', 'n/a')}`",
        f"- Alerts: `{len(summary.get('monitor', {}).get('alerts', [])) if isinstance(summary.get('monitor', {}), dict) else 'n/a'}`",
        "",
        "## Closeout",
        f"- Finalized rows: `{summary.get('closeout', {}).get('finalized_rows', 'n/a')}`",
        f"- Pending rows: `{summary.get('closeout', {}).get('pending_rows', 'n/a')}`",
        "",
        "## Validation",
        f"- Completed validated rows: `{summary.get('validation', {}).get('completed_rows', 'n/a')}`",
        f"- Weekly rows: `{summary.get('validation', {}).get('weekly_rows', 'n/a')}`",
        f"- Publish history rows: `{summary.get('validation', {}).get('publish_rows', 'n/a')}`",
        f"- Blocked publish rows: `{summary.get('validation', {}).get('blocked_publish_rows', 'n/a')}`",
    ]
    STATUS_REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    args = parse_args()
    payload = run_cycle(
        skip_ingest=args.skip_ingest,
        no_network=args.no_network,
        skip_monitor=args.skip_monitor,
        skip_closeout=args.skip_closeout,
        skip_validation=args.skip_validation,
        prefer_noaa_primary=args.prefer_noaa_primary,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
