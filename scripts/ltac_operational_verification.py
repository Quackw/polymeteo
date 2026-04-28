#!/usr/bin/env python3
"""
Operational verification checklist for LTAC daily runtime flows.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zoneinfo import ZoneInfo

from scripts.ltac_runtime_paths import (
    ACTUALS_CLOSEOUT_PATH,
    FORECAST_LOG_PATH,
    INGEST_HEALTH_PATH,
    LATEST_FORECAST_PATH,
    LIVE_CANONICAL_RESULT_PATH,
    LIVE_INGEST_STATUS_PATH,
    OPERATIONAL_ACTUALS_PATH,
    OPERATIONAL_VERIFICATION_PATH,
    OPS_SYSTEMD_DIR,
    PUBLISH_HISTORY_PATH,
    SERVICE_HEALTH_PATH,
    VALIDATION_CLOSEOUT_PATH,
    VALIDATION_LOG_PATH,
    WEEKLY_ACCURACY_PATH,
    ensure_runtime_dirs,
)


LOCAL_TZ = ZoneInfo("Europe/Istanbul")


def csv_row_count(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        try:
            next(reader)
        except StopIteration:
            return 0
        return sum(1 for _ in reader)


def load_json(path: Path) -> Dict[str, object] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def detect_venv() -> str | None:
    for candidate in [ROOT / ".venv-ltac", ROOT / ".venv_ltac"]:
        if candidate.exists():
            return str(candidate)
    return None


def run_verification() -> Dict[str, object]:
    ensure_runtime_dirs()
    now_local = datetime.now(tz=LOCAL_TZ)
    warnings: List[str] = []
    errors: List[str] = []

    entrypoints = {
        "forecast_cycle": ROOT / "scripts" / "ltac_forecast_cycle.py",
        "live_ingest": ROOT / "scripts" / "ltac_live_ingest.py",
        "closeout": ROOT / "scripts" / "ltac_operational_closeout.py",
        "validation": ROOT / "scripts" / "ltac_operational_validation.py",
        "verification": ROOT / "scripts" / "ltac_operational_verification.py",
        "venv_runner": ROOT / "scripts" / "ltac_run_with_venv.sh",
    }
    missing_entrypoints = [name for name, path in entrypoints.items() if not path.exists()]
    if missing_entrypoints:
        errors.append(f"missing entrypoints: {missing_entrypoints}")

    canonical_payload = load_json(LIVE_CANONICAL_RESULT_PATH)
    canonical_required = [
        "station_id",
        "forecast_date",
        "status",
        "publish_status",
        "canonical_state",
        "temperature_output_contract",
    ]
    if canonical_payload is None:
        errors.append("canonical LTAC published result is missing or invalid")
        canonical_missing = canonical_required
    else:
        canonical_missing = [field for field in canonical_required if field not in canonical_payload]
        if canonical_missing:
            errors.append(f"canonical LTAC surface is missing required fields: {canonical_missing}")
        publish_status = canonical_payload.get("publish_status")
        if publish_status not in {"published", "blocked"}:
            errors.append(f"canonical publish status is invalid: {publish_status}")
        if publish_status == "blocked" and not (
            canonical_payload.get("publish_block_reason") or canonical_payload.get("error_reason")
        ):
            errors.append("blocked canonical LTAC surface is missing publish/error reason")

    venv_path = detect_venv()
    if venv_path is None:
        warnings.append("LTAC virtual environment directory was not found")

    artifacts = {
        "latest_forecast": LATEST_FORECAST_PATH,
        "publish_history": PUBLISH_HISTORY_PATH,
        "actuals": OPERATIONAL_ACTUALS_PATH,
        "validation_log": VALIDATION_LOG_PATH,
        "weekly_accuracy": WEEKLY_ACCURACY_PATH,
        "closeout_validation": VALIDATION_CLOSEOUT_PATH,
        "actuals_closeout": ACTUALS_CLOSEOUT_PATH,
        "ingest_health": INGEST_HEALTH_PATH,
        "service_health": SERVICE_HEALTH_PATH,
        "ingest_status": LIVE_INGEST_STATUS_PATH,
    }
    missing_artifacts = [name for name, path in artifacts.items() if not path.exists()]
    if missing_artifacts:
        warnings.append(f"missing operational artifacts: {missing_artifacts}")

    systemd_units = [
        OPS_SYSTEMD_DIR / "ltac-nowcast.service",
        OPS_SYSTEMD_DIR / "ltac-nowcast.timer",
        OPS_SYSTEMD_DIR / "ltac-closeout.service",
        OPS_SYSTEMD_DIR / "ltac-closeout.timer",
        OPS_SYSTEMD_DIR / "ltac-healthcheck.service",
        OPS_SYSTEMD_DIR / "ltac-healthcheck.timer",
    ]
    missing_units = [path.name for path in systemd_units if not path.exists()]
    if missing_units:
        warnings.append(f"missing systemd units: {missing_units}")

    publish_rows = csv_row_count(PUBLISH_HISTORY_PATH)
    validation_rows = csv_row_count(VALIDATION_LOG_PATH)
    actual_rows = csv_row_count(OPERATIONAL_ACTUALS_PATH)
    forecast_rows = csv_row_count(FORECAST_LOG_PATH)
    if forecast_rows == 0:
        warnings.append("daily forecast log has no rows yet")
    if publish_rows == 0:
        warnings.append("publish history has no rows yet")
    if actual_rows == 0:
        warnings.append("operational actuals table has no rows yet")

    status = "healthy"
    if errors:
        status = "alert"
    elif warnings:
        status = "degraded"

    lines = [
        "# LTAC Operational Verification",
        "",
        f"- As of local time: `{now_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Status: `{status}`",
        f"- LTAC venv: `{venv_path}`",
        "",
        "## Canonical Surface",
        f"- Path: `{LIVE_CANONICAL_RESULT_PATH}`",
        f"- Exists: `{LIVE_CANONICAL_RESULT_PATH.exists()}`",
        f"- Missing required fields: `{canonical_missing}`",
        f"- Canonical status: `{(canonical_payload or {}).get('status')}`",
        f"- Publish status: `{(canonical_payload or {}).get('publish_status')}`",
        f"- Canonical state: `{(canonical_payload or {}).get('canonical_state')}`",
        "",
        "## Operational Artifacts",
        f"- Forecast rows: `{forecast_rows}`",
        f"- Publish history rows: `{publish_rows}`",
        f"- Validation rows: `{validation_rows}`",
        f"- Actual rows: `{actual_rows}`",
        f"- Latest forecast report exists: `{LATEST_FORECAST_PATH.exists()}`",
        f"- Weekly accuracy exists: `{WEEKLY_ACCURACY_PATH.exists()}`",
        f"- Closeout validation report exists: `{VALIDATION_CLOSEOUT_PATH.exists()}`",
        "",
        "## Deployment Readiness",
        f"- systemd README exists: `{(OPS_SYSTEMD_DIR / 'README.md').exists()}`",
        f"- systemd units missing: `{missing_units}`",
        "",
        "## Warnings",
    ]
    lines.extend([f"- {item}" for item in warnings] or ["- None"])
    lines.extend(["", "## Errors"])
    lines.extend([f"- {item}" for item in errors] or ["- None"])
    OPERATIONAL_VERIFICATION_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "as_of_local": now_local.isoformat(),
        "status": status,
        "warnings": warnings,
        "errors": errors,
        "publish_rows": publish_rows,
        "validation_rows": validation_rows,
        "actual_rows": actual_rows,
        "venv_path": venv_path,
    }


def main() -> None:
    payload = run_verification()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
