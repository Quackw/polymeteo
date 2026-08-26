#!/usr/bin/env python3
"""Read-only consistency audit for the live Polymeteo runtime.

The audit checks contracts between the running bot, policy artifacts, city
promotion review, closeout state, live readiness, Telegram delivery, and local
data coverage. It never changes live flags, never places orders, and never
prints secret values.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "analysis"
OUT_JSON = REPORT_DIR / "polymeteo_system_consistency_audit.json"
OUT_MD = REPORT_DIR / "polymeteo_system_consistency_audit.md"
OUT_CSV = REPORT_DIR / "polymeteo_system_consistency_audit.csv"

KEY_POLICY_FILES = (
    "preview_gate_log.csv",
    "city_promotion_review.csv",
    "current_positioning_matrix.csv",
    "city_status_matrix.csv",
    "source_city_reliability.csv",
    "confidence_activation_readiness.csv",
)
LIVE_ENV_KEYS = (
    "POLYMETEO_LIVE_TRADING_ENABLED",
    "POLYMETEO_LIVE_TRADING_CONFIRM",
    "POLYMETEO_POLYMARKET_PRIVATE_KEY",
    "POLYMETEO_POLYMARKET_API_KEY",
    "POLYMETEO_POLYMARKET_API_SECRET",
    "POLYMETEO_POLYMARKET_API_PASSPHRASE",
    "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
)
US_ICAOS = {"KLGA", "KLAX", "KSEA", "KAUS", "KDAL", "KATL", "KHOU", "KORD", "KMIA"}
ICAO_ALIASES = {
    "LFPG": "LFPB",
}
ARTIFACT_ALIASES = {
    "LFPB": ("LFPG",),
}


@dataclass(frozen=True)
class Finding:
    severity: str
    area: str
    status: str
    detail: str
    next_action: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def parse_healthcheck(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    data: dict[str, str] = {}
    if lines:
        data["heartbeat_utc"] = lines[0].strip()
    for line in lines[1:]:
        if "=" in line:
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    return data


def parse_float(value: Any) -> float | None:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return ICAO_ALIASES.get(code, code)


def parse_env_presence(path: Path) -> dict[str, bool]:
    found: dict[str, bool] = {}
    if not path.exists():
        return found
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in LIVE_ENV_KEYS:
            found[key] = bool(value.strip().strip("\"'"))
    return found


def add(findings: list[Finding], severity: str, area: str, status: str, detail: str, next_action: str) -> None:
    findings.append(Finding(severity, area, status, detail, next_action))


def audit_health(findings: list[Finding]) -> list[str]:
    health = parse_healthcheck(ROOT / "runtime" / "polymeteo_healthcheck.txt")
    stations = [item for item in (health.get("stations") or "").split(",") if item]
    if not health:
        add(findings, "critical", "runtime", "missing", "runtime/polymeteo_healthcheck.txt is missing", "restart bot and rerun check_health.sh")
        return stations

    status = health.get("status")
    cycle_status = health.get("cycle_status")
    cycle_age = parse_float(health.get("cycle_age_seconds"))
    last_success = parse_datetime(health.get("last_successful_cycle_at"))
    last_success_age = (utc_now() - last_success).total_seconds() if last_success is not None else None
    if status == "ok" and cycle_status == "success" and cycle_age is not None and cycle_age <= 180:
        add(findings, "info", "runtime", "ok", f"status={status}, cycle={cycle_status}, age={cycle_age:.0f}s, stations={len(stations)}", "keep monitoring")
    elif (
        status == "ok"
        and cycle_status == "running"
        and last_success_age is not None
        and last_success_age <= 900
    ):
        age_detail = f"age={cycle_age:.0f}s" if cycle_age is not None else "age=unknown"
        add(
            findings,
            "info",
            "runtime",
            "active_cycle",
            f"status={status}, cycle={cycle_status}, {age_detail}, last_success_age={last_success_age:.0f}s, stations={len(stations)}",
            "keep monitoring active cycle",
        )
    else:
        add(findings, "critical", "runtime", "degraded", f"status={status}, cycle={cycle_status}, age={cycle_age}", "run ./check_health.sh and inspect logs/bot_manual.log")

    for key, label in (
        ("failed_cities", "failed city"),
        ("partial_cities", "partial city"),
        ("stale_cities", "stale city"),
        ("failed_sources", "failed source"),
        ("stale_sources", "stale source"),
        ("degraded_endpoints", "degraded endpoint"),
    ):
        value = health.get(key) or ""
        if value:
            add(findings, "warning", "runtime", key, f"{label}: {value}", "inspect runtime source/city logs before live decisions")
    return stations


def audit_policy(findings: list[Finding], stations: Iterable[str]) -> None:
    station_set = {normalize_icao(s) for s in stations if s.strip()}
    rows_by_file: dict[str, list[dict[str, str]]] = {
        name: read_csv(REPORT_DIR / name) for name in KEY_POLICY_FILES
    }
    for name, rows in rows_by_file.items():
        if not rows:
            add(findings, "critical", "policy_artifacts", "missing", f"{name} missing or empty", "rerun nightly/promotion/readiness builders")
        else:
            add(findings, "info", "policy_artifacts", "present", f"{name}: rows={len(rows)}", "ok")

    preview_rows = rows_by_file["preview_gate_log.csv"]
    preview_icaos = {normalize_icao(row.get("icao")) for row in preview_rows}
    if station_set and preview_icaos != station_set:
        missing = sorted(station_set - preview_icaos)
        extra = sorted(preview_icaos - station_set)
        add(findings, "critical", "preview_gate", "coverage_mismatch", f"missing={missing}, extra={extra}", "fix station registry/policy artifact coverage")
    elif station_set:
        add(findings, "info", "preview_gate", "coverage_ok", f"preview rows cover all {len(station_set)} runtime stations", "ok")

    verdicts = Counter(row.get("preview_verdict") or "" for row in preview_rows)
    gates = Counter(row.get("blocking_gates") or "" for row in preview_rows)
    add(findings, "info", "preview_gate", "verdicts", json.dumps(dict(verdicts), sort_keys=True), "use this as current trading surface")
    maturity_rows = {
        normalize_icao(row.get("icao")): row
        for row in rows_by_file["city_promotion_review.csv"]
        if normalize_icao(row.get("icao"))
    }
    missing_policy_icaos = sorted(
        normalize_icao(row.get("icao"))
        for row in preview_rows
        if row.get("blocking_gates") == "policy_missing" and normalize_icao(row.get("icao")) not in maturity_rows
    )
    stale_policy_icaos = sorted(
        normalize_icao(row.get("icao"))
        for row in preview_rows
        if row.get("blocking_gates") == "policy_missing" and normalize_icao(row.get("icao")) in maturity_rows
    )
    if missing_policy_icaos:
        add(findings, "critical", "preview_gate", "policy_missing", f"{missing_policy_icaos} still lack policy/maturity coverage", "build missing city policy rows before live")
    if stale_policy_icaos:
        add(findings, "warning", "preview_gate", "stale_policy_missing", f"{stale_policy_icaos} now have policy rows but preview has not refreshed yet", "wait for next runtime preview cycle or rerun preview builder")
    needs_review = [row.get("icao") for row in preview_rows if row.get("preview_verdict") == "needs_review"]
    if needs_review:
        add(findings, "warning", "preview_gate", "needs_review", f"{needs_review}", "manual promotion review before enabling live-micro")


def audit_city_data(findings: list[Finding], stations: Iterable[str]) -> None:
    for icao in sorted({normalize_icao(s) for s in stations if s.strip()}):
        missing = []
        for suffix in ("daily_max_series.csv", "hourly_archive.csv", "forecast_error_memory.csv"):
            path = REPORT_DIR / f"{icao}_{suffix}"
            alias_paths = [REPORT_DIR / f"{alias}_{suffix}" for alias in ARTIFACT_ALIASES.get(icao, ())]
            if not path.exists() and not any(alias_path.exists() for alias_path in alias_paths):
                missing.append(suffix)
        if missing:
            severity = "warning" if icao in US_ICAOS or missing == ["forecast_error_memory.csv"] else "critical"
            add(findings, severity, "city_data", "missing_artifact", f"{icao}: missing {missing}", "refresh city history/backfill artifacts")


def audit_closeout(findings: list[Finding]) -> None:
    payload = read_json(REPORT_DIR / "micro_live_closeout_resolver.json") or {}
    summary = payload.get("summary") if isinstance(payload, Mapping) else {}
    missing_summary = False
    if not isinstance(summary, Mapping):
        missing_summary = True
        add(findings, "warning", "closeout", "missing_summary", "micro_live_closeout_resolver summary is missing", "rerun closeout resolver before promotion decisions")
        summary = {}
    unresolved = int(summary.get("unresolved") or summary.get("still_unresolved") or 0)
    resolved = int(summary.get("resolved") or summary.get("resolved_from_local_daily_fact") or 0)
    open_missing = int(summary.get("open_or_missing") or 0)
    if unresolved:
        add(findings, "warning", "closeout", "unresolved", f"open_or_missing={open_missing}, resolved={resolved}, unresolved={unresolved}", "resolve missing daily facts / wait still-open days before promotion")
    elif not missing_summary:
        add(findings, "info", "closeout", "ok", f"open_or_missing={open_missing}, resolved={resolved}", "ok")


def audit_live_readiness(findings: list[Finding]) -> None:
    payload = read_json(REPORT_DIR / "polymeteo_live_readiness.json") or {}
    status = payload.get("status") if isinstance(payload, Mapping) else None
    blockers = payload.get("blockers") if isinstance(payload, Mapping) else []
    env_presence = parse_env_presence(ROOT / ".env")
    missing_env = [key for key in LIVE_ENV_KEYS if not env_presence.get(key)]
    kill_switch = (ROOT / "data" / "auto_bot_kill_switch").exists()

    if status == "ready" and not missing_env and not kill_switch:
        add(findings, "info", "live_readiness", "ready", "live readiness report ready and local kill switch absent", "only trade with explicit operator intent")
    else:
        detail = f"readiness_status={status}, blockers={blockers}, missing_env={missing_env}, kill_switch={kill_switch}"
        add(findings, "warning", "live_readiness", "blocked", detail, "keep live disabled until keys/flags/kill-switch are intentionally reconciled")

    live_requested_ready = status == "ready" and not missing_env and not kill_switch
    try:
        import py_clob_client_v2  # noqa: F401
    except Exception as exc:
        severity = "critical" if live_requested_ready else "warning"
        action = (
            "install requirements/live-trading.txt in the executor Python before enabling live"
            if live_requested_ready
            else "required before live enable; not a shadow/runtime blocker while live readiness is blocked"
        )
        add(findings, severity, "live_sdk", "missing", type(exc).__name__, action)
    else:
        add(findings, "info", "live_sdk", "ok", "py_clob_client_v2 import succeeds", "ok")


def audit_telegram(findings: list[Finding]) -> None:
    log_path = ROOT / "logs" / "bot_manual.log"
    if not log_path.exists():
        add(findings, "warning", "telegram", "unknown", "logs/bot_manual.log missing", "check bot logger")
        return
    text = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-300:])
    if "sendMessage HTTP 403" in text:
        add(findings, "critical", "telegram", "blocked", "Telegram API returned HTTP 403 in recent bot log", "unblock the bot or update the target chat id")
    elif re.search(r"sendMessage HTTP [45]\d\d", text):
        add(findings, "warning", "telegram", "send_error", "recent Telegram 4xx/5xx send error found", "inspect bot_manual.log")
    else:
        add(findings, "info", "telegram", "ok", "no recent sendMessage 4xx/5xx in last 300 log lines", "ok")
    if "duplicate day max alert suppressed" in text:
        add(findings, "info", "telegram_cards", "dedupe_active", "recent duplicate day-max suppression observed", "ok")


def audit_autonomous(findings: list[Finding]) -> None:
    payload = read_json(REPORT_DIR / "polymeteo_autonomous_status.json") or {}
    status = payload.get("status") if isinstance(payload, Mapping) else None
    blockers = payload.get("blockers") if isinstance(payload, Mapping) else []
    if status == "ready" and not blockers:
        add(findings, "info", "autonomous", "ready", "autonomous_status ready, blockers=0", "ok")
    else:
        add(findings, "warning", "autonomous", "not_ready", f"status={status}, blockers={blockers}", "inspect polymeteo_autonomous_status.md")


def severity_counts(findings: Iterable[Finding]) -> dict[str, int]:
    return dict(Counter(f.severity for f in findings))


def overall_status(findings: list[Finding]) -> str:
    counts = severity_counts(findings)
    if counts.get("critical"):
        return "attention_required"
    if counts.get("warning"):
        return "guarded_ok"
    return "ok"


def write_reports(findings: list[Finding]) -> dict[str, Any]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    generated = utc_now().isoformat()
    counts = severity_counts(findings)
    status = overall_status(findings)
    critical = [finding for finding in findings if finding.severity == "critical"]
    warnings = [finding for finding in findings if finding.severity == "warning"]
    next_action = (
        critical[0].next_action
        if critical
        else warnings[0].next_action
        if warnings
        else "no system consistency action needed"
    )
    summary = {
        "overall_status": status,
        "severity_counts": counts,
        "critical_findings": len(critical),
        "warning_findings": len(warnings),
        "info_findings": int(counts.get("info") or 0),
        "critical_areas": sorted({finding.area for finding in critical}),
        "warning_areas": sorted({finding.area for finding in warnings}),
        "next_action": next_action,
    }
    payload = {
        "generated_at_utc": generated,
        "status": status,
        "severity_counts": counts,
        "summary": summary,
        "findings": [finding.__dict__ for finding in findings],
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    with OUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["severity", "area", "status", "detail", "next_action"])
        writer.writeheader()
        for finding in findings:
            writer.writerow(finding.__dict__)

    lines = [
        "# Polymeteo System Consistency Audit",
        "",
        f"- Generated UTC: `{generated}`",
        f"- Status: **{payload['status']}**",
        f"- Severity counts: `{json.dumps(payload['severity_counts'], sort_keys=True)}`",
        "",
        "## Findings",
        "",
        "| Severity | Area | Status | Detail | Next action |",
        "|---|---|---|---|---|",
    ]
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    for finding in sorted(findings, key=lambda item: (severity_order.get(item.severity, 9), item.area)):
        detail = finding.detail.replace("|", "\\|")
        action = finding.next_action.replace("|", "\\|")
        lines.append(f"| `{finding.severity}` | `{finding.area}` | `{finding.status}` | {detail} | {action} |")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    findings: list[Finding] = []
    stations = audit_health(findings)
    audit_policy(findings, stations)
    audit_city_data(findings, stations)
    audit_closeout(findings)
    audit_live_readiness(findings)
    audit_telegram(findings)
    audit_autonomous(findings)
    payload = write_reports(findings)
    print(
        "system_consistency_audit "
        f"status={payload['status']} "
        f"counts={json.dumps(payload['severity_counts'], sort_keys=True)} "
        f"report={OUT_MD}"
    )
    return 0 if payload["status"] in {"ok", "guarded_ok", "attention_required"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
