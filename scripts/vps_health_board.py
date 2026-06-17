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
CYCLE_GRACE_ARTIFACTS = {
    "evidence_freshness",
    "paper_trade_simulator",
    "city_entry_timing",
    "strict_paper_signal",
    "telegram_blocker",
}

WARN_DISK_USED_PCT = 80.0
CRITICAL_DISK_USED_PCT = 90.0
WARN_MEM_AVAILABLE_MIB = 350.0
CRITICAL_MEM_AVAILABLE_MIB = 150.0
WARN_SWAP_USED_MIB = 1024.0
CRITICAL_SWAP_USED_MIB = 1536.0
WARN_LOAD_PER_CPU = 2.0
CRITICAL_LOAD_PER_CPU = 3.0
ACTIVE_CYCLE_EXPECTED_LOAD_WARNING_PER_CPU = 2.5
WARN_FILE_AGE_SEC = 1800
CRITICAL_FILE_AGE_SEC = 3600
ACTIVE_CYCLE_LATE_ARTIFACT_GRACE_SEC = 30 * 60
WATCH_FILE_AGE_THRESHOLDS = {
    # Tooling readiness is an environment/runtime inventory snapshot, not a
    # per-cycle operational board. It normally refreshes on a much slower
    # operator/runtime cadence than live/paper/telegram artifacts, so keep the
    # VPS board quiet for roughly one day and only turn critical after several
    # missed refresh windows.
    "tooling_readiness": {"warn": 24 * 3600, "critical": 72 * 3600},
    # These boards refresh inside the long thermal-core micro-cycle rather than
    # on every minute tick. Let them age through one in-progress cycle without
    # raising false VPS warnings, but still turn warning/critical if they stop
    # moving for materially longer than a normal pass.
    # Evidence freshness itself is refreshed later in the long autobot cycle
    # than live_status and can legitimately lag through a service restart or
    # an in-progress pass. Give it one full hour before warning.
    "evidence_freshness": {"warn": 60 * 60, "critical": 120 * 60},
    # These boards are generated later than evidence_freshness inside the same
    # long micro-cycle, so they can legitimately trail by nearly an hour during
    # restarts or while a fresh pass is still in progress.
    "paper_trade_simulator": {"warn": 60 * 60, "critical": 120 * 60},
    "city_entry_timing": {"warn": 60 * 60, "critical": 120 * 60},
    "source_reliability": {"warn": 45 * 60, "critical": 90 * 60},
    "strict_paper_signal": {"warn": 60 * 60, "critical": 120 * 60},
    "telegram_blocker": {"warn": 60 * 60, "critical": 120 * 60},
    "go_no_go": {"warn": 45 * 60, "critical": 90 * 60},
}
WARN_DEPENDENCY_LAG_SEC = 300
CRITICAL_DEPENDENCY_LAG_SEC = 1800

ARTIFACT_DEPENDENCIES = {
    # `source_reliability` and the runtime-repair trilogy partially feed each
    # other across the same micro-cycle. Treating that relationship as a strict
    # freshness dependency creates false VPS warnings mid-cycle even when the
    # pipeline is healthy. Keep VPS dependency checks for true downstream joins.
    "go_no_go": ("paper_trade_simulator", "source_reliability", "strict_paper_signal"),
}

EXPECTED_ACTIVE_CYCLE_LOAD_MARKERS = (
    "polymeteo_unified.py",
    "thermal_core_live_micro_runner.sh",
    "/opt/polymeteo_executor/scripts/",
    " scripts/",
)
TOP_PROCESS_OBSERVER_MARKERS = (
    "ps -eo pid,ppid,etime,pcpu,pmem,args --sort=-pcpu",
    "scripts/vps_health_board.py",
    "sshd: [accepted]",
    "sshd: root@notty",
    "/usr/lib/systemd/systemd --user",
)


def _command_missing_error(rc: int, error: str) -> bool:
    normalized = str(error or "").lower()
    return int(rc) == 127 and ("no such file or directory" in normalized or "not found" in normalized)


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


def _is_expected_active_cycle_process(command: str) -> bool:
    normalized = str(command or "").strip()
    if not normalized:
        return False
    return any(marker in normalized for marker in EXPECTED_ACTIVE_CYCLE_LOAD_MARKERS)


def _is_observer_process(command: str) -> bool:
    normalized = str(command or "").strip()
    if not normalized:
        return False
    return any(marker in normalized for marker in TOP_PROCESS_OBSERVER_MARKERS)


def active_cycle_load_is_expected(
    *,
    load_per_cpu: float,
    cycle_state: Mapping[str, Any],
    top_process_rows: Sequence[Mapping[str, Any]],
) -> bool:
    if not bool(cycle_state.get("in_progress")):
        return False
    if load_per_cpu < WARN_LOAD_PER_CPU or load_per_cpu > ACTIVE_CYCLE_EXPECTED_LOAD_WARNING_PER_CPU:
        return False

    significant_rows = [
        row
        for row in top_process_rows
        if not _is_observer_process(str((row or {}).get("command") or ""))
        if safe_float((row or {}).get("pcpu"), 0.0) >= 5.0
    ]
    if not significant_rows:
        return False

    expected_rows = [row for row in significant_rows if _is_expected_active_cycle_process(str((row or {}).get("command") or ""))]
    if len(expected_rows) != len(significant_rows):
        return False

    return any("polymeteo_unified.py" in str((row or {}).get("command") or "") for row in expected_rows)


def service_status(service: str) -> dict[str, Any]:
    active_rc, active, active_err = run_cmd(["systemctl", "is-active", service])
    if _command_missing_error(active_rc, active_err):
        return {
            "service": service,
            "active": None,
            "status": "unsupported",
            "is_active_rc": active_rc,
            "error": active_err,
            "n_restarts": 0,
            "active_enter_timestamp": "",
            "memory_mib": 0.0,
            "cpu_usage_nsec": 0,
        }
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
        if _is_observer_process(command):
            continue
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


def _parse_cycle_log_dt(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_iso_dt(value: Any) -> datetime | None:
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


def active_runner_cycle_state(log_path: Path) -> dict[str, Any]:
    if not log_path.exists():
        return {"in_progress": False, "last_start_ts": None, "last_done_ts": None}
    try:
        lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]
    except OSError:
        return {"in_progress": False, "last_start_ts": None, "last_done_ts": None}

    last_start: datetime | None = None
    last_done: datetime | None = None
    for line in lines:
        if "thermal_core_live_micro_cycle_start" in line:
            stamp = _parse_cycle_log_dt(line.split(" ", 1)[0].strip())
            if stamp is not None:
                last_start = stamp
        elif "thermal_core_live_micro_cycle_done" in line:
            stamp = _parse_cycle_log_dt(line.split(" ", 1)[0].strip())
            if stamp is not None:
                last_done = stamp

    in_progress = bool(last_start and (last_done is None or last_start > last_done))
    return {"in_progress": in_progress, "last_start_ts": last_start, "last_done_ts": last_done}


def serialize_cycle_state(cycle_state: Mapping[str, Any]) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    for key, value in cycle_state.items():
        if isinstance(value, datetime):
            serialized[key] = value.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        else:
            serialized[key] = value
    return serialized


def merge_live_status_cycle_state(
    cycle_state: Mapping[str, Any],
    live_status: Mapping[str, Any],
) -> dict[str, Any]:
    merged = dict(cycle_state)
    if bool(merged.get("in_progress")):
        return merged
    cycle_status = str(live_status.get("cycle_status") or "").strip().lower()
    overall_status = str(live_status.get("overall_status") or live_status.get("status") or "").strip().lower()
    if cycle_status in {"running", "in_progress"} and overall_status in {"ok", "healthy", ""}:
        merged["in_progress"] = True
        merged["in_progress_source"] = "live_status"
        merged["cycle_status"] = live_status.get("cycle_status")
        merged["cycle_last_success_at"] = live_status.get("cycle_last_success_at")
        if not isinstance(merged.get("last_start_ts"), datetime):
            merged["last_start_ts"] = _parse_iso_dt(live_status.get("cycle_last_success_at"))
    return merged


def apply_active_cycle_artifact_grace(
    *,
    files: dict[str, dict[str, Any]],
    cycle_state: Mapping[str, Any],
    now_ts: float,
) -> None:
    if not bool(cycle_state.get("in_progress")):
        return
    last_start = cycle_state.get("last_start_ts")
    if not isinstance(last_start, datetime):
        return
    cycle_age_sec = max(0, int(now_ts - last_start.timestamp()))
    if cycle_age_sec > ACTIVE_CYCLE_LATE_ARTIFACT_GRACE_SEC:
        return

    for name in CYCLE_GRACE_ARTIFACTS:
        row = files.get(name)
        if not isinstance(row, dict):
            continue
        if row.get("status") != "warning":
            continue
        try:
            file_mtime = Path(str(row.get("path") or "")).stat().st_mtime
        except OSError:
            continue
        if file_mtime >= last_start.timestamp():
            continue
        row["status"] = "ok"
        row["active_cycle_grace_applied"] = True
        row["active_cycle_age_sec"] = cycle_age_sec


def apply_active_cycle_dependency_grace(
    *,
    dependency_health: dict[str, Any],
    files: Mapping[str, Mapping[str, Any]],
    cycle_state: Mapping[str, Any],
    now_ts: float,
) -> None:
    if not bool(cycle_state.get("in_progress")):
        return
    last_start = cycle_state.get("last_start_ts")
    if not isinstance(last_start, datetime):
        return
    cycle_age_sec = max(0, int(now_ts - last_start.timestamp()))
    if cycle_age_sec > ACTIVE_CYCLE_LATE_ARTIFACT_GRACE_SEC:
        return

    rows = dependency_health.get("rows")
    if not isinstance(rows, list):
        return

    def _effective_mtime(name: str) -> float | None:
        row = files.get(name)
        age_sec = safe_float((row or {}).get("age_sec"))
        if age_sec is not None:
            return float(now_ts - age_sec)
        path = WATCH_FILES.get(name)
        if path is None or not path.exists():
            return None
        try:
            return float(path.stat().st_mtime)
        except OSError:
            return None

    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("status") not in {"warning", "critical"}:
            continue
        if row.get("missing_inputs"):
            continue
        target_name = str(row.get("target") or "")
        if not target_name:
            continue
        newer_upstreams = [str(item) for item in row.get("newer_upstreams") or [] if item]
        if not newer_upstreams:
            continue

        target_mtime = _effective_mtime(target_name)
        if target_mtime is None or target_mtime >= last_start.timestamp():
            continue

        if any(
            upstream_mtime is None or upstream_mtime < last_start.timestamp()
            for upstream_mtime in (_effective_mtime(name) for name in newer_upstreams)
        ):
            continue

        row["status"] = "ok"
        row["active_cycle_grace_applied"] = True
        row["active_cycle_age_sec"] = cycle_age_sec
        row["grace_reason"] = "target_not_refreshed_yet_in_current_cycle"

    dependency_health["status"] = (
        "critical"
        if any(isinstance(row, dict) and row.get("status") == "critical" for row in rows)
        else "warning"
        if any(isinstance(row, dict) and row.get("status") == "warning" for row in rows)
        else "ok"
    )


def journal_summary() -> dict[str, Any]:
    rc, out, err = run_cmd(["journalctl", "-p", "warning..alert", "--since", "30 minutes ago", "--no-pager"], timeout=8)
    if _command_missing_error(rc, err):
        return {
            "status": "unsupported",
            "rc": rc,
            "error": err,
            "warning_lines_30m": 0,
            "by_class": {},
            "tail": [],
        }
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
            if "unifiedhttp" in lower or "taffetch" in lower or "aviationweather.gov" in lower:
                buckets["source_fetch_timeout"] += 1
            else:
                buckets["timeout"] += 1
        elif "watchdog warning: station data issues active" in lower:
            buckets["station_data_stale"] += 1
        elif (
            "maximum authentication attempts" in lower
            or "preauth" in lower
            or "kex_exchange_identification" in lower
            or "connection reset by peer" in lower
        ):
            buckets["ssh_noise"] += 1
        elif (
            "using degraded feature set udp instead of udp+edns0" in lower
            or "using degraded feature set tcp instead of udp" in lower
        ):
            buckets["dns_noise"] += 1
        elif (
            "[ltacprovider] [warning] event=ltac_read" in lower
            and "status=stale" in lower
            and "error_reason=forecast_date_mismatch:" in lower
        ):
            buckets["ltac_stale_day_noise"] += 1
        elif "systemd[" in lower and "failed with result 'exit-code'" in lower:
            buckets["service_exit_noise"] += 1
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
    dns_noise = int(safe_float(by_class.get("dns_noise"), 0) or 0)
    ltac_stale_day_noise = int(safe_float(by_class.get("ltac_stale_day_noise"), 0) or 0)
    service_exit_noise = int(safe_float(by_class.get("service_exit_noise"), 0) or 0)
    return max(0, total - ssh_noise - dns_noise - ltac_stale_day_noise - service_exit_noise)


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
    cycle_state = active_runner_cycle_state(WATCH_LOGS["thermal_core_live_micro_runner"])
    live_payload = read_json(WATCH_FILES["live_status"])
    cycle_state = merge_live_status_cycle_state(cycle_state, live_payload)
    apply_active_cycle_artifact_grace(files=files, cycle_state=cycle_state, now_ts=now_ts)
    serialized_cycle_state = serialize_cycle_state(cycle_state)
    journal = journal_summary()
    journal_actionable_warnings = journal_actionable_warning_lines(journal)
    boards = board_statuses()
    artifact_dependencies = artifact_dependency_health(files=files, now_ts=now_ts)
    apply_active_cycle_dependency_grace(
        dependency_health=artifact_dependencies,
        files=files,
        cycle_state=cycle_state,
        now_ts=now_ts,
    )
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
    load_per_cpu = load1 / max(1, cpu_count)
    load_status = classify_threshold(load_per_cpu, warn=WARN_LOAD_PER_CPU, critical=CRITICAL_LOAD_PER_CPU)
    load_warning_suppressed = False
    if load_status == "warning" and active_cycle_load_is_expected(
        load_per_cpu=load_per_cpu,
        cycle_state=cycle_state,
        top_process_rows=top_process_rows,
    ):
        load_status = "ok"
        load_warning_suppressed = True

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
        "load": load_status,
        "services": (
            "unsupported"
            if service_rows and all(str(row.get("status") or "") == "unsupported" for row in service_rows)
            else "critical"
            if any(row.get("active") is False for row in service_rows)
            else "ok"
        ),
        "watched_files": "critical"
        if any(row.get("status") == "critical" for row in files.values())
        else "warning"
        if any(row.get("status") == "warning" for row in files.values())
        else "ok",
        "journal": "unsupported" if str(journal.get("status") or "") == "unsupported" else "warning" if journal_actionable_warnings else "ok",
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
            "load_per_cpu": round(load_per_cpu, 2),
            "load_warning_suppressed_by_active_cycle": load_warning_suppressed,
            "cpu_count": cpu_count,
            "top_cpu_processes": top_process_rows[:5],
            "services_active": [row["service"] for row in service_rows if row.get("active") is True],
            "services_down": [row["service"] for row in service_rows if row.get("active") is False],
            "services_unsupported": [
                row["service"] for row in service_rows if str(row.get("status") or "") == "unsupported"
            ],
            "stale_or_missing_files": [name for name, row in files.items() if row.get("status") != "ok"],
            "herbie_shadow_runtime_status": herbie_runtime_status,
            "artifact_dependency_warnings": [
                row for row in artifact_dependencies.get("rows", []) if row.get("status") != "ok"
            ],
            "journal_warning_lines_30m": journal.get("warning_lines_30m"),
            "journal_warning_classes_30m": journal.get("by_class") if isinstance(journal.get("by_class"), Mapping) else {},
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
        "active_runner_cycle": serialized_cycle_state,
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
        f"- Journal warning classes 30m: `{summary.get('journal_warning_classes_30m')}`",
        f"- Journal actionable warning lines 30m: `{summary.get('journal_actionable_warning_lines_30m')}`",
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
