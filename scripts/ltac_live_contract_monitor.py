#!/usr/bin/env python3
"""
Daily LTAC live data contract monitoring.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from zoneinfo import ZoneInfo

from scripts.ltac_contract_layer import build_data_contracts


LOCAL_TZ = ZoneInfo("Europe/Istanbul")

LIVE_OBS_PATH = ROOT / "data" / "live" / "current_day_observations.csv"
LIVE_STATUS_PATH = ROOT / "data" / "live" / "ltac_ingest_status.json"
MONITOR_LOG_PATH = ROOT / "runtime" / "ltac_live_monitor_log.jsonl"
ALERT_LOG_PATH = ROOT / "runtime" / "ltac_operational_alerts.jsonl"
HEALTH_REPORT_PATH = ROOT / "reports" / "operational" / "ltac_live_data_health.md"
MONTHLY_COVERAGE_PATH = ROOT / "reports" / "coverage" / "ltac_live_monthly_coverage.md"
FALLBACK_LOG_PATH = ROOT / "runtime" / "ltac_fallback_log.jsonl"
VIOLATION_LOG_PATH = ROOT / "runtime" / "ltac_contract_violations.jsonl"


def ensure_dirs() -> None:
    MONITOR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    HEALTH_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    MONTHLY_COVERAGE_PATH.parent.mkdir(parents=True, exist_ok=True)


def write_jsonl(path: Path, row: Dict[str, object]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def run_monitor() -> Dict[str, object]:
    ensure_dirs()
    contract = build_data_contracts()["datasets"]["current_day_live_observations"]
    thresholds = contract["completeness_thresholds"]
    alert_floor = 0.85
    now_local = datetime.now(tz=LOCAL_TZ)

    if not LIVE_OBS_PATH.exists():
        payload = {
            "as_of_local": now_local.isoformat(),
            "status": "missing_live_file",
            "alerts": ["current_day_observations.csv is missing"],
        }
        write_jsonl(MONITOR_LOG_PATH, payload)
        write_jsonl(ALERT_LOG_PATH, payload)
        HEALTH_REPORT_PATH.write_text(
            "# LTAC Live Data Health\n\n- Live observation file is missing.\n",
            encoding="utf-8",
        )
        return payload

    obs = pd.read_csv(LIVE_OBS_PATH)
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], errors="coerce")
    if obs["timestamp_local"].dt.tz is None:
        obs["timestamp_local"] = obs["timestamp_local"].dt.tz_localize(LOCAL_TZ, nonexistent="NaT", ambiguous="NaT")
    else:
        obs["timestamp_local"] = obs["timestamp_local"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = pd.to_datetime(obs["date_local"], errors="coerce").dt.date
    today_obs = obs[obs["date_local"] == now_local.date()].copy()
    scope = today_obs if not today_obs.empty else obs.copy()
    scope_label = "today_local" if not today_obs.empty else "fallback_last_window"

    completeness = {
        field: round(float(scope[field].notna().mean()), 4) if field in scope.columns and len(scope) else 0.0
        for field in thresholds
    }
    observed_fields = [
        "dew_point_c",
        "pressure_reference_hpa",
        "wind_speed_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "gust_kt",
        "raw_metar",
    ]
    signal_completeness = {
        field: round(float(scope[field].notna().mean()), 4) if field in scope.columns and len(scope) else 0.0
        for field in observed_fields
    }
    latest_obs_local = scope["timestamp_local"].max() if not scope.empty else pd.NaT
    delay_minutes = round(float((now_local - latest_obs_local).total_seconds() / 60.0), 1) if pd.notna(latest_obs_local) else None
    gap_minutes = scope.sort_values("timestamp_local")["timestamp_local"].diff().dropna().dt.total_seconds().div(60.0) if len(scope) > 1 else pd.Series(dtype=float)
    max_gap_minutes = round(float(gap_minutes.max()), 1) if not gap_minutes.empty else None

    alerts: List[str] = []
    degraded: List[str] = []
    for field, value in completeness.items():
        contract_threshold = float(thresholds[field])
        if value < alert_floor:
            alerts.append(f"{field} completeness fell below 85% ({value:.1%})")
        elif value < contract_threshold:
            degraded.append(f"{field} completeness below contract target ({value:.1%} < {contract_threshold:.1%})")
    if delay_minutes is not None and delay_minutes > 90:
        alerts.append(f"latest observation is stale by {delay_minutes:.0f} minutes")
    if max_gap_minutes is not None and max_gap_minutes > 120:
        alerts.append(f"max live gap reached {max_gap_minutes:.0f} minutes")
    if signal_completeness.get("cloud_fraction", 0.0) < 0.30:
        degraded.append(
            f"cloud_fraction signal sparse in live feed ({signal_completeness['cloud_fraction']:.1%})"
        )
    if signal_completeness.get("ceiling_ft", 0.0) < 0.20:
        degraded.append(
            f"ceiling signal sparse in live feed ({signal_completeness['ceiling_ft']:.1%})"
        )
    if signal_completeness.get("gust_kt", 0.0) == 0.0:
        degraded.append("gust signal unavailable or quarantined in live feed")

    fallback_count = 0
    violation_count = 0
    ingest_source_rows = []
    dns_preflight_status = None
    fetch_failure_kind = None
    today_data_status = None
    if LIVE_STATUS_PATH.exists():
        try:
            ingest_payload = json.loads(LIVE_STATUS_PATH.read_text(encoding="utf-8"))
            ingest_source_rows = ingest_payload.get("source_status", [])
            dns_preflight_status = (ingest_payload.get("dns_preflight") or {}).get("status")
            fetch_failure_kind = ingest_payload.get("fetch_failure_kind")
            today_data_status = ingest_payload.get("today_data_status")
        except Exception:
            ingest_source_rows = []
    if FALLBACK_LOG_PATH.exists():
        fallback_rows = [json.loads(line) for line in FALLBACK_LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        fallback_count = len(fallback_rows)
    if VIOLATION_LOG_PATH.exists():
        violation_rows = [json.loads(line) for line in VIOLATION_LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        violation_count = len(violation_rows)

    source_errors = [row for row in ingest_source_rows if str(row.get("status")) == "error"]
    source_successes = [row for row in ingest_source_rows if str(row.get("status")) == "success"]
    if dns_preflight_status and dns_preflight_status != "ok":
        alerts.append(f"dns preflight is `{dns_preflight_status}`")
    if source_errors and source_successes:
        degraded.append(f"{len(source_errors)} upstream source(s) failed while another source still succeeded")
    elif source_errors and not source_successes:
        alerts.append("all configured live sources failed in the latest ingest run")
    if fetch_failure_kind and fetch_failure_kind != "live_fetch_success":
        degraded.append(f"latest ingest fetch failure kind is `{fetch_failure_kind}`")
    if today_data_status and today_data_status != "fresh_today_data":
        alerts.append(f"today data status is `{today_data_status}`")

    status = "alert" if alerts else ("degraded" if degraded else "healthy")
    payload = {
        "as_of_local": now_local.isoformat(),
        "scope": scope_label,
        "rows": int(len(scope)),
        "latest_obs_local": latest_obs_local.isoformat() if pd.notna(latest_obs_local) else None,
        "delay_minutes": delay_minutes,
        "max_gap_minutes": max_gap_minutes,
        "completeness": completeness,
        "signal_completeness": signal_completeness,
        "status": status,
        "degraded": degraded,
        "alerts": alerts,
        "fallback_log_rows": fallback_count,
        "contract_violation_rows": violation_count,
        "dns_preflight_status": dns_preflight_status,
        "fetch_failure_kind": fetch_failure_kind,
        "today_data_status": today_data_status,
        "source_errors": len(source_errors),
        "source_successes": len(source_successes),
    }
    write_jsonl(MONITOR_LOG_PATH, payload)
    if alerts:
        write_jsonl(ALERT_LOG_PATH, payload)

    lines = [
        "# LTAC Live Data Health",
        "",
        f"- As of local time: `{now_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Scope: `{scope_label}`",
        f"- Rows in scope: `{len(scope)}`",
        f"- Latest observation: `{payload['latest_obs_local']}`",
        f"- Delay: `{delay_minutes}` minutes",
        f"- Max gap: `{max_gap_minutes}` minutes",
        f"- Status: `{status}`",
        "",
        "## Completeness",
    ]
    for field, value in completeness.items():
        lines.append(f"- `{field}`: `{value:.1%}`")
    lines.extend(["", "## Optional Signal Coverage"])
    for field, value in signal_completeness.items():
        lines.append(f"- `{field}`: `{value:.1%}`")
    lines.extend(["", "## Degraded Signals"])
    lines.extend([f"- {item}" for item in degraded] or ["- None"])
    lines.extend(["", "## Alerts"])
    lines.extend([f"- {item}" for item in alerts] or ["- None"])
    lines.extend(
        [
            "",
            "## Contract / Fallback Context",
            f"- Logged fallback rows: `{fallback_count}`",
            f"- Logged contract violations: `{violation_count}`",
            f"- DNS preflight status: `{dns_preflight_status}`",
            f"- Latest ingest fetch failure kind: `{fetch_failure_kind}`",
            f"- Today data status: `{today_data_status}`",
            f"- Source successes: `{len(source_successes)}`",
            f"- Source errors: `{len(source_errors)}`",
        ]
    )
    HEALTH_REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    monthly_df = pd.DataFrame([payload]).copy()
    if MONITOR_LOG_PATH.exists():
        rows = [json.loads(line) for line in MONITOR_LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        monthly_df = pd.DataFrame(rows)
    monthly_df["month_key"] = pd.to_datetime(monthly_df["as_of_local"], errors="coerce").dt.strftime("%Y-%m")
    monthly_lines = [
        "# LTAC Live Monthly Coverage",
        "",
    ]
    for month_key, group in monthly_df.groupby("month_key", dropna=False, sort=True):
        monthly_lines.append(f"## {month_key}")
        monthly_lines.append(f"- Runs: `{len(group)}`")
        if "delay_minutes" in group:
            monthly_lines.append(f"- Mean delay: `{pd.to_numeric(group['delay_minutes'], errors='coerce').mean():.1f}` minutes")
        status_counts = group["status"].value_counts(dropna=False).to_dict() if "status" in group else {}
        monthly_lines.append(f"- Status counts: `{status_counts}`")
        monthly_lines.append("")
    MONTHLY_COVERAGE_PATH.write_text("\n".join(monthly_lines).rstrip() + "\n", encoding="utf-8")
    return payload


def main() -> None:
    payload = run_monitor()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
