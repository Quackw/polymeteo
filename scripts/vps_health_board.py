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
    "tooling_readiness": ANALYSIS_DIR / "polymeteo_2_0_tooling_readiness.json",
    "paper_trade_simulator": ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json",
    "city_entry_timing": ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json",
    "source_runtime_repair_worklist": ANALYSIS_DIR / "source_runtime_repair_worklist.json",
    "source_runtime_repair_progress": ANALYSIS_DIR / "source_runtime_repair_progress.json",
    "source_runtime_repair_clearance": ANALYSIS_DIR / "source_runtime_repair_clearance_review.json",
    "source_reliability": ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json",
    "strict_paper_signal": ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json",
    "telegram_blocker": ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json",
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
WATCH_FILE_AGE_THRESHOLDS = {
    # Tooling readiness is an environment/runtime inventory snapshot, not a
    # per-cycle operational board. It should not turn VPS health critical on
    # the same freshness window as live/paper/telegram artifacts.
    "tooling_readiness": {"warn": 12 * 3600, "critical": 48 * 3600},
}
WARN_DEPENDENCY_LAG_SEC = 300
CRITICAL_DEPENDENCY_LAG_SEC = 1800

ARTIFACT_DEPENDENCIES = {
    "source_reliability": (
        "source_runtime_repair_worklist",
        "source_runtime_repair_progress",
        "source_runtime_repair_clearance",
    ),
    "go_no_go": ("paper_trade_simulator", "source_reliability", "strict_paper_signal"),
}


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


def top_processes(*, limit: int = 8) -> list[dict[str, Any]]:
    rc, out, _err = run_cmd(
        ["ps", "-eo", "pid,ppid,etime,pcpu,pmem,args", "--sort=-pcpu"],
        timeout=5,
    )
    if rc != 0:
        return []
    rows_out: list[dict[str, Any]] = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 5)
        if len(parts) < 6:
            continue
        pid, ppid, etime, pcpu, pmem, command = parts
        rows_out.append(
            {
                "pid": int(safe_float(pid, 0) or 0),
                "ppid": int(safe_float(ppid, 0) or 0),
                "etime": etime,
                "pcpu": safe_float(pcpu, 0.0),
                "pmem": safe_float(pmem, 0.0),
                "command": command,
            }
        )
        if len(rows_out) >= limit:
            break
    return rows_out


def file_health(path: Path, *, now_ts: float, watch_name: str | None = None) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False, "age_sec": None, "size_mb": None, "status": "critical"}
    stat = path.stat()
    age = max(0, int(now_ts - stat.st_mtime))
    thresholds = WATCH_FILE_AGE_THRESHOLDS.get(str(watch_name or ""))
    warn_age = float((thresholds or {}).get("warn", WARN_FILE_AGE_SEC))
    critical_age = float((thresholds or {}).get("critical", CRITICAL_FILE_AGE_SEC))
    status = classify_threshold(float(age), warn=warn_age, critical=critical_age)
    return {
        "path": str(path),
        "exists": True,
        "age_sec": age,
        "size_mb": round(stat.st_size / (1024**2), 2),
        "status": status,
    }


def journal_summary() -> dict[str, Any]:
    rc, out, err = run_cmd(["journalctl", "-p", "warning..alert", "--since", "30 minutes ago", "--no-pager"], timeout=8)
    lines = [
        line
        for line in out.splitlines()
        if line.strip() and line.strip() != "-- No entries --"
    ]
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


def journal_actionable_warning_lines(journal: Mapping[str, Any]) -> int:
    by_class = journal.get("by_class") if isinstance(journal.get("by_class"), Mapping) else {}
    total = int(safe_float(journal.get("warning_lines_30m"), 0) or 0)
    ssh_noise = int(safe_float(by_class.get("ssh_noise"), 0) or 0)
    return max(0, total - ssh_noise)


def artifact_dependency_health(
    *,
    files: Mapping[str, Mapping[str, Any]],
    now_ts: float,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for target_name, upstream_names in ARTIFACT_DEPENDENCIES.items():
        target_path = WATCH_FILES[target_name]
        if not target_path.exists():
            rows.append(
                {
                    "target": target_name,
                    "status": "critical",
                    "lag_sec": None,
                    "newer_upstreams": [],
                    "missing_inputs": [target_name],
                }
            )
            continue
        target_age = files.get(target_name, {}).get("age_sec")
        target_mtime = now_ts - float(target_age) if target_age is not None else target_path.stat().st_mtime
        newer_upstreams: list[str] = []
        missing_inputs: list[str] = []
        lag_sec = 0
        for upstream_name in upstream_names:
            upstream_path = WATCH_FILES[upstream_name]
            if not upstream_path.exists():
                missing_inputs.append(upstream_name)
                continue
            upstream_age = files.get(upstream_name, {}).get("age_sec")
            upstream_mtime = (
                now_ts - float(upstream_age) if upstream_age is not None else upstream_path.stat().st_mtime
            )
            if upstream_mtime > target_mtime:
                newer_upstreams.append(upstream_name)
                lag_sec = max(lag_sec, int(round(upstream_mtime - target_mtime)))
        if missing_inputs:
            status = "critical"
        else:
            status = classify_threshold(
                float(lag_sec),
                warn=WARN_DEPENDENCY_LAG_SEC,
                critical=CRITICAL_DEPENDENCY_LAG_SEC,
            ) if newer_upstreams else "ok"
        rows.append(
            {
                "target": target_name,
                "status": status,
                "lag_sec": lag_sec if newer_upstreams else 0,
                "newer_upstreams": newer_upstreams,
                "missing_inputs": missing_inputs,
            }
        )
    overall = "critical" if any(row["status"] == "critical" for row in rows) else "warning" if any(
        row["status"] == "warning" for row in rows
    ) else "ok"
    return {"status": overall, "rows": rows}


def board_statuses() -> dict[str, Any]:
    live = read_json(WATCH_FILES["live_status"])
    evidence = read_json(WATCH_FILES["evidence_freshness"])
    tooling = read_json(WATCH_FILES["tooling_readiness"])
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
        "tooling_readiness": tooling.get("summary") or tooling,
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
    top_process_rows = top_processes()
    files = {name: file_health(path, now_ts=now_ts, watch_name=name) for name, path in WATCH_FILES.items()}
    logs = {name: file_health(path, now_ts=now_ts, watch_name=name) for name, path in WATCH_LOGS.items()}
    journal = journal_summary()
    journal_actionable_warnings = journal_actionable_warning_lines(journal)
    boards = board_statuses()
    artifact_dependencies = artifact_dependency_health(files=files, now_ts=now_ts)
    tooling_summary = boards.get("tooling_readiness") if isinstance(boards.get("tooling_readiness"), Mapping) else {}
    tooling_critical_missing = {
        str(item) for item in tooling_summary.get("critical_missing", [])
    } if isinstance(tooling_summary, Mapping) else set()
    herbie_runtime_blockers = {
        "conda Herbie runner",
        "conda herbie imports",
        "herbie runtime imports",
    }
    herbie_runtime_status = (
        "warning"
        if str(tooling_summary.get("verdict") or "") == "blocked"
        and bool(herbie_runtime_blockers & tooling_critical_missing)
        else "ok"
    )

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
        "journal": "warning" if journal_actionable_warnings else "ok",
        "artifact_dependencies": artifact_dependencies.get("status") or "unknown",
        "herbie_shadow_runtime": herbie_runtime_status,
    }
    if "critical" in checks.values():
        overall = "critical"
    elif "warning" in checks.values():
        overall = "warning"
    else:
        overall = "ok"
    warning_count = sum(1 for value in checks.values() if value == "warning")
    critical_count = sum(1 for value in checks.values() if value == "critical")
    service_status_map = {str(row.get("service") or ""): str(row.get("status") or "unknown") for row in service_rows}

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "generated_at": generated,
        "mode": "vps_health_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "overall_status": overall,
        "service_status": service_status_map,
        "warning_count": warning_count,
        "critical_count": critical_count,
        "summary": {
            "overall_status": overall,
            "checks": checks,
            "root_disk_used_pct": root_disk.get("used_pct"),
            "root_disk_free_gib": root_disk.get("free_gib"),
            "mem_available_mib": mem.get("mem_available_mib"),
            "swap_used_mib": mem.get("swap_used_mib"),
            "load1": round(load1, 2),
            "cpu_count": cpu_count,
            "top_cpu_processes": top_process_rows[:5],
            "services_active": [row["service"] for row in service_rows if row.get("active")],
            "services_down": [row["service"] for row in service_rows if not row.get("active")],
            "stale_or_missing_files": [name for name, row in files.items() if row.get("status") != "ok"],
            "herbie_shadow_runtime_status": herbie_runtime_status,
            "artifact_dependency_warnings": [
                row for row in artifact_dependencies.get("rows", []) if row.get("status") != "ok"
            ],
            "journal_warning_lines_30m": journal.get("warning_lines_30m"),
            "journal_actionable_warning_lines_30m": journal_actionable_warnings,
            "next_action": "investigate critical/warning checks" if overall != "ok" else "no VPS health action needed",
        },
        "system": {
            "memory": mem,
            "load": {"load1": round(load1, 2), "load5": round(load5, 2), "load15": round(load15, 2), "cpu_count": cpu_count},
            "top_processes": top_process_rows,
            "disk": {"root": root_disk, "app": app_disk},
        },
        "services": service_rows,
        "watched_files": files,
        "artifact_dependencies": artifact_dependencies,
        "watched_logs": logs,
        "journal": journal,
        "polymeteo_boards": boards,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    checks = summary.get("checks") if isinstance(summary.get("checks"), Mapping) else {}
    top_cpu = summary.get("top_cpu_processes")
    top_cpu_head = top_cpu[0] if isinstance(top_cpu, list) and top_cpu and isinstance(top_cpu[0], Mapping) else {}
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
        f"- Top CPU: `{top_cpu_head.get('pcpu')}`% `{top_cpu_head.get('command')}`",
        f"- Services down: `{summary.get('services_down')}`",
        f"- Stale/missing files: `{summary.get('stale_or_missing_files')}`",
        f"- Artifact dependency warnings: `{summary.get('artifact_dependency_warnings')}`",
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
    parser.add_argument(
        "--fail-on-critical",
        action="store_true",
        help="Return a non-zero exit code when the board status is critical.",
    )
    args = parser.parse_args(argv)
    payload = build_payload()
    write_outputs(payload, output_json=args.output_json, output_md=args.output_md)
    print("vps_health_board status={status} checks={checks}".format(status=payload["overall_status"], checks=payload["summary"]["checks"]))
    return 2 if args.fail_on_critical and payload["overall_status"] == "critical" else 0


if __name__ == "__main__":
    raise SystemExit(main())
