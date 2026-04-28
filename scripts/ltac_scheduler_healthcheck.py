#!/usr/bin/env python3
"""
Healthcheck for the LTAC scheduled nowcast service.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zoneinfo import ZoneInfo

from scripts.ltac_runtime_paths import (
    LIVE_CANONICAL_RESULT_PATH,
    LATEST_FORECAST_PATH,
    LIVE_INGEST_STATUS_PATH,
    OPERATIONAL_ALERT_LOG_PATH,
    PUBLISH_HISTORY_PATH,
    SERVICE_HEALTH_PATH,
    SERVICE_STATUS_PATH,
    ensure_runtime_dirs,
)


LOCAL_TZ = ZoneInfo("Europe/Istanbul")


def run_healthcheck() -> dict:
    ensure_runtime_dirs()
    now_local = datetime.now(tz=LOCAL_TZ)
    warnings = []
    errors = []

    cycle_age_minutes = None
    if SERVICE_STATUS_PATH.exists():
        cycle_age_minutes = round((now_local - datetime.fromtimestamp(SERVICE_STATUS_PATH.stat().st_mtime, tz=LOCAL_TZ)).total_seconds() / 60.0, 1)
        if cycle_age_minutes > 220:
            errors.append(f"cycle status file is stale by {cycle_age_minutes:.0f} minutes")
        elif cycle_age_minutes > 140:
            warnings.append(f"cycle status file is getting stale ({cycle_age_minutes:.0f} minutes)")
    else:
        errors.append("cycle status report is missing")

    forecast_age_minutes = None
    if LATEST_FORECAST_PATH.exists():
        forecast_age_minutes = round((now_local - datetime.fromtimestamp(LATEST_FORECAST_PATH.stat().st_mtime, tz=LOCAL_TZ)).total_seconds() / 60.0, 1)
        if forecast_age_minutes > 220:
            errors.append(f"latest forecast file is stale by {forecast_age_minutes:.0f} minutes")
        elif forecast_age_minutes > 140:
            warnings.append(f"latest forecast file is getting stale ({forecast_age_minutes:.0f} minutes)")
    else:
        errors.append("latest forecast file is missing")

    ingest_delay = None
    source_status = []
    source_errors = []
    source_successes = 0
    if LIVE_INGEST_STATUS_PATH.exists():
        payload = json.loads(LIVE_INGEST_STATUS_PATH.read_text(encoding="utf-8"))
        ingest_delay = payload.get("delay_and_gaps", {}).get("delay_minutes")
        if ingest_delay is not None and float(ingest_delay) > 90:
            errors.append(f"live ingest delay exceeds 90 minutes ({ingest_delay})")
        elif ingest_delay is not None and float(ingest_delay) > 60:
            warnings.append(f"live ingest delay exceeds warning floor ({ingest_delay})")
        source_status = payload.get("source_status", [])
        source_errors = [row for row in source_status if str(row.get("status")) == "error"]
        source_successes = sum(1 for row in source_status if str(row.get("status")) == "success")
        if source_errors and source_successes:
            warnings.append(
                f"{len(source_errors)} live sources failed but another source still succeeded"
            )
        elif source_errors and not source_successes:
            errors.append("all live fetch sources failed for the latest ingest window")
    else:
        errors.append("live ingest status file is missing")

    canonical_status = None
    canonical_publish_status = None
    canonical_state = None
    canonical_reason = None
    if LIVE_CANONICAL_RESULT_PATH.exists():
        canonical = json.loads(LIVE_CANONICAL_RESULT_PATH.read_text(encoding="utf-8"))
        canonical_status = canonical.get("status")
        canonical_publish_status = canonical.get("publish_status")
        canonical_state = canonical.get("canonical_state")
        canonical_reason = canonical.get("error_reason") or canonical.get("publish_block_reason")
        if canonical_publish_status == "blocked":
            errors.append(
                f"canonical LTAC publish is blocked ({canonical_status}: {canonical_reason or 'no reason'})"
            )
        elif canonical_status not in {"success", None}:
            warnings.append(
                f"canonical LTAC status is {canonical_status} ({canonical_reason or 'no reason'})"
            )
    else:
        errors.append("canonical LTAC published surface is missing")

    publish_history_age_minutes = None
    if PUBLISH_HISTORY_PATH.exists():
        publish_history_age_minutes = round(
            (now_local - datetime.fromtimestamp(PUBLISH_HISTORY_PATH.stat().st_mtime, tz=LOCAL_TZ)).total_seconds() / 60.0,
            1,
        )

    status = "healthy"
    if errors:
        status = "alert"
    elif warnings:
        status = "degraded"
    lines = [
        "# LTAC Service Health",
        "",
        f"- As of local time: `{now_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Status: `{status}`",
        f"- Cycle status file age (min): `{cycle_age_minutes}`",
        f"- Latest forecast file age (min): `{forecast_age_minutes}`",
        f"- Live ingest delay (min): `{ingest_delay}`",
        f"- Publish history age (min): `{publish_history_age_minutes}`",
        f"- Canonical LTAC status: `{canonical_status}`",
        f"- Canonical publish status: `{canonical_publish_status}`",
        f"- Canonical state: `{canonical_state}`",
        "",
        "## Source Summary",
    ]
    if source_status:
        for row in source_status:
            lines.append(f"- `{row.get('name')}`: `{row.get('status')}` ({row.get('detail')})")
    else:
        lines.append("- No source summary available.")
    lines.extend(["", "## Warnings"])
    lines.extend([f"- {item}" for item in warnings] or ["- None"])
    lines.extend(["", "## Errors"])
    lines.extend([f"- {item}" for item in errors] or ["- None"])
    SERVICE_HEALTH_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if warnings or errors:
        with OPERATIONAL_ALERT_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "as_of_local": now_local.isoformat(),
                        "scope": "scheduler_healthcheck",
                        "status": status,
                        "warnings": warnings,
                        "errors": errors,
                        "canonical_status": canonical_status,
                        "canonical_publish_status": canonical_publish_status,
                        "canonical_state": canonical_state,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return {
        "as_of_local": now_local.isoformat(),
        "status": status,
        "warnings": warnings,
        "errors": errors,
        "canonical_status": canonical_status,
        "canonical_publish_status": canonical_publish_status,
        "canonical_state": canonical_state,
    }


def main() -> None:
    payload = run_healthcheck()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if payload["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
