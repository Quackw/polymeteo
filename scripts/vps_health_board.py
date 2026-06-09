#!/usr/bin/env python3
"""Lightweight VPS observability board for Polymeteo.

Read-only: does not restart services, change live flags, risk limits, or place
orders. It writes a compact server health artifact for daily operations.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.board_io import read_json, safe_float, write_outputs as write_board_outputs  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "vps_health_board.json"
OUTPUT_MD = ANALYSIS_DIR / "vps_health_board.md"

DEFAULT_SERVICES = ("polymeteo-executor.service", "polymeteo-executor-autobot.service")
WATCH_FILES = {
    "live_status": BASE_DIR / "monitoring" / "live_status.json",
    "evidence_freshness": ANALYSIS_DIR / "weather_core_watch_evidence_freshness_board.json",
    "paper_trade_simulator": ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json",
    "city_entry_timing": ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json",
    "strict_paper_signal": ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json",
    "go_no_go": ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json",
}
WATCH_LOGS = {
    "thermal_core_live_micro_runner": BASE_DIR / "logs" / "thermal_core_live_micro_runner.log",
}

WARN_DISK_USED_PCT = 80.0
CRITICAL_DISK_USED_PCT = 90.0
WARN_MEM_AVAILABLE_MIB = 350.0
CRITICAL_MEM_AVAILABLE_MIB = 150.0
WARN_SWAP_USED_MIB = 1024.0
CRITICAL_SWAP_USED_MIB = 1536.0
WARN_LOAD_PER_CPU = 2.0
CRITICAL_LOAD_PER_CPU = 3.0
WARN_FILE_AGE_SEC = 1800
CRITICAL_FILE_AGE_SEC = 3600


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_cmd(args: Sequence[str], *, timeout: int = 5) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, check=False, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return 127, "", str(exc)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

def parse_meminfo(text: str) -> dict[str, float]:
    values: dict[str, float] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        parts = raw.strip().split()
        if not parts:
            continue
        value_kib = safe_float(parts[0])
        if value_kib is not None:
            values[key] = round(value_kib / 1024.0, 2)
    total = values.get("MemTotal", 0.0)
    available = values.get("MemAvailable", 0.0)
    swap_total = values.get("SwapTotal", 0.0)
    swap_free = values.get("SwapFree", 0.0)
    return {
        "mem_total_mib": total,
        "mem_available_mib": available,
        "mem_used_mib": round(max(0.0, total - available), 2),
        "swap_total_mib": swap_total,
        "swap_used_mib": round(max(0.0, swap_total - swap_free), 2),
    }


def system_memory() -> dict[str, float]:
    proc_meminfo = Path("/proc/meminfo")
    if proc_meminfo.exists():
        return parse_meminfo(proc_meminfo.read_text(encoding="utf-8"))
    try:
        page_size = float(os.sysconf("SC_PAGE_SIZE"))
        pages = float(os.sysconf("SC_PHYS_PAGES"))
        total_mib = round((page_size * pages) / (1024**2), 2)
    except (OSError, ValueError):
        total_mib = 0.0
    return {
        "mem_total_mib": total_mib,
        "mem_available_mib": total_mib,
        "mem_used_mib": 0.0,
        "swap_total_mib": 0.0,
        "swap_used_mib": 0.0,
    }


def disk_usage(path: Path) -> dict[str, Any]:
    usage = shutil.disk_usage(path)
    total = usage.total
    used = usage.used
    free = usage.free
    used_pct = round((used / total) * 100.0, 2) if total else None
    return {
        "path": str(path),
        "total_gib": round(total / (1024**3), 2),
        "used_gib": round(used / (1024**3), 2),
        "free_gib": round(free / (1024**3), 2),
        "used_pct": used_pct,
    }


def classify_threshold(value: float | None, *, warn: float, critical: float, higher_bad: bool = True) -> str:
    if value is None:
        return "unknown"
    if higher_bad:
        if value >= critical:
            return "critical"
        if value >= warn:
            return "warning"
    else:
        if value <= critical:
            return "critical"
        if value <= warn:
            return "warning"
    return "ok"


def service_status(service: str) -> dict[str, Any]:
    active_rc, active, active_err = run_cmd(["systemctl", "is-active", service])
    props_rc, props, props_err = run_cmd(
        [
            "systemctl",
            "show",
            service,
            "-p",
            "NRestarts",
            "-p",
            "ActiveEnterTimestamp",
            "-p",
            "MemoryCurrent",
            "-p",
            "CPUUsageNSec",
            "--no-pager",
        ]
    )
    parsed: dict[str, str] = {}
    if props_rc == 0:
        for line in props.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                parsed[key] = value
    memory_bytes = safe_float(parsed.get("MemoryCurrent"), 0.0)
    return {
        "service": service,
        "active": active == "active",
        "status": active or "unknown",
        "is_active_rc": active_rc,
        "error": active_err if active_rc != 0 else props_err if props_rc != 0 else "",
        "n_restarts": int(safe_float(parsed.get("NRestarts"), 0) or 0),
        "active_enter_timestamp": parsed.get("ActiveEnterTimestamp") or "",
        "memory_mib": round((memory_bytes or 0.0) / (1024**2), 2),
        "cpu_usage_nsec": int(safe_float(parsed.get("CPUUsageNSec"), 0) or 0),
    }


def file_health(path: Path, *, now_ts: float) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False, "age_sec": None, "size_mb": None, "status": "critical"}
    stat = path.stat()
    age = max(0, int(now_ts - stat.st_mtime))
    status = classify_threshold(float(age), warn=WARN_FILE_AGE_SEC, critical=CRITICAL_FILE_AGE_SEC)
    return {
        "path": str(path),
        "exists": True,
        "age_sec": age,
        "size_mb": round(stat.st_size / (1024**2), 2),
        "status": status,
    }


def journal_summary() -> dict[str, Any]:
    rc, out, err = run_cmd(["journalctl", "-p", "warning..alert", "--since", "30 minutes ago", "--no-pager"], timeout=8)
    lines = [line for line in out.splitlines() if line.strip()]
    buckets = Counter()
    for line in lines:
        lower = line.lower()
        if "traceback" in lower or "exception" in lower:
            buckets["exception"] += 1
        elif "timeout" in lower or "timed out" in lower:
            buckets["timeout"] += 1
        elif "maximum authentication attempts" in lower or "preauth" in lower:
            buckets["ssh_noise"] += 1
        elif "expecting value" in lower:
            buckets["json_parse"] += 1
        else:
            buckets["other_warning"] += 1
    return {
        "status": "ok" if rc == 0 else "warning",
        "rc": rc,
        "error": err,
        "warning_lines_30m": len(lines),
        "by_class": dict(buckets),
        "tail": lines[-10:],
    }


def board_statuses() -> dict[str, Any]:
    live = read_json(WATCH_FILES["live_status"])
    evidence = read_json(WATCH_FILES["evidence_freshness"])
    go_no_go = read_json(WATCH_FILES["go_no_go"])
    signal = read_json(WATCH_FILES["strict_paper_signal"])
    return {
        "live_status": {
            "overall_status": live.get("overall_status") or live.get("status"),
            "cycle_status": live.get("cycle_status"),
            "tracebacks_60m": live.get("tracebacks_60m"),
            "error_lines_15m": live.get("error_lines_15m"),
            "non_critical_source_issues": live.get("non_critical_source_issues"),
        },
        "evidence_freshness": evidence.get("summary") or evidence,
        "go_no_go": (go_no_go.get("summary") or {}),
        "strict_paper_signal": (signal.get("summary") or {}),
    }


def build_payload(*, services: Sequence[str] = DEFAULT_SERVICES) -> dict[str, Any]:
    generated = now_utc()
    now_ts = time.time()
    mem = system_memory()
    load1, load5, load15 = os.getloadavg()
    cpu_count = os.cpu_count() or 1
    root_disk = disk_usage(Path("/"))
    app_disk = disk_usage(BASE_DIR)
    service_rows = [service_status(service) for service in services]
    files = {name: file_health(path, now_ts=now_ts) for name, path in WATCH_FILES.items()}
    logs = {name: file_health(path, now_ts=now_ts) for name, path in WATCH_LOGS.items()}
    journal = journal_summary()
    boards = board_statuses()

    checks = {
        "root_disk": classify_threshold(root_disk.get("used_pct"), warn=WARN_DISK_USED_PCT, critical=CRITICAL_DISK_USED_PCT),
        "app_disk": classify_threshold(app_disk.get("used_pct"), warn=WARN_DISK_USED_PCT, critical=CRITICAL_DISK_USED_PCT),
        "memory": classify_threshold(
            mem.get("mem_available_mib"),
            warn=WARN_MEM_AVAILABLE_MIB,
            critical=CRITICAL_MEM_AVAILABLE_MIB,
            higher_bad=False,
        ),
        "swap": classify_threshold(mem.get("swap_used_mib"), warn=WARN_SWAP_USED_MIB, critical=CRITICAL_SWAP_USED_MIB),
        "load": classify_threshold(load1 / max(1, cpu_count), warn=WARN_LOAD_PER_CPU, critical=CRITICAL_LOAD_PER_CPU),
        "services": "critical" if any(not row.get("active") for row in service_rows) else "ok",
        "watched_files": "critical"
        if any(row.get("status") == "critical" for row in files.values())
        else "warning"
        if any(row.get("status") == "warning" for row in files.values())
        else "ok",
        "journal": "warning" if journal.get("warning_lines_30m", 0) else "ok",
    }
    if "critical" in checks.values():
        overall = "critical"
    elif "warning" in checks.values():
        overall = "warning"
    else:
        overall = "ok"

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "vps_health_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "overall_status": overall,
        "summary": {
            "overall_status": overall,
            "checks": checks,
            "root_disk_used_pct": root_disk.get("used_pct"),
            "root_disk_free_gib": root_disk.get("free_gib"),
            "mem_available_mib": mem.get("mem_available_mib"),
            "swap_used_mib": mem.get("swap_used_mib"),
            "load1": round(load1, 2),
            "cpu_count": cpu_count,
            "services_active": [row["service"] for row in service_rows if row.get("active")],
            "services_down": [row["service"] for row in service_rows if not row.get("active")],
            "stale_or_missing_files": [name for name, row in files.items() if row.get("status") != "ok"],
            "journal_warning_lines_30m": journal.get("warning_lines_30m"),
            "next_action": "investigate critical/warning checks" if overall != "ok" else "no VPS health action needed",
        },
        "system": {
            "memory": mem,
            "load": {"load1": round(load1, 2), "load5": round(load5, 2), "load15": round(load15, 2), "cpu_count": cpu_count},
            "disk": {"root": root_disk, "app": app_disk},
        },
        "services": service_rows,
        "watched_files": files,
        "watched_logs": logs,
        "journal": journal,
        "polymeteo_boards": boards,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    checks = summary.get("checks") if isinstance(summary.get("checks"), Mapping) else {}
    lines = [
        "# VPS Health Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Overall: **{summary.get('overall_status')}**",
        f"- Disk `/`: **{summary.get('root_disk_used_pct')}% used**, `{summary.get('root_disk_free_gib')} GiB` free",
        f"- Memory available: **{summary.get('mem_available_mib')} MiB**",
        f"- Swap used: **{summary.get('swap_used_mib')} MiB**",
        f"- Load: **{summary.get('load1')}** on `{summary.get('cpu_count')}` CPU",
        f"- Services down: `{summary.get('services_down')}`",
        f"- Stale/missing files: `{summary.get('stale_or_missing_files')}`",
        f"- Journal warning lines 30m: `{summary.get('journal_warning_lines_30m')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "## Checks",
        "",
        "| Check | Status |",
        "|---|---|",
    ]
    for key, value in checks.items():
        lines.append(f"| `{key}` | `{value}` |")
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path = OUTPUT_JSON, output_md: Path = OUTPUT_MD) -> None:
    write_board_outputs(payload, output_json=output_json, output_md=output_md, render_markdown=render_markdown)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a lightweight Polymeteo VPS health board.")
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    args = parser.parse_args(argv)
    payload = build_payload()
    write_outputs(payload, output_json=args.output_json, output_md=args.output_md)
    print("vps_health_board status={status} checks={checks}".format(status=payload["overall_status"], checks=payload["summary"]["checks"]))
    return 0 if payload["overall_status"] != "critical" else 2


if __name__ == "__main__":
    raise SystemExit(main())
