#!/usr/bin/env python3
"""Track resource slopes for Polymeteo without changing runtime behavior."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


STATE_PATH = BASE_DIR / "runtime" / "resource_growth_radar_state.json"
REPORT_JSON = BASE_DIR / "reports" / "analysis" / "resource_growth_radar.json"
REPORT_MD = BASE_DIR / "reports" / "analysis" / "resource_growth_radar.md"

UNIT_NAMES = (
    "polymeteo-executor.service",
    "weather-hunt.service",
    "weather-temperature-ladder-radar.service",
    "weather-temperature-ladder-books.service",
    "weather-us-ladder-books.service",
    "weather-asia-fast-flip-radar.service",
)

FILE_POLICIES = {
    "reports/analysis/preview_gate_history.csv": 200 * 1024 * 1024,
    "data/parallel_consensus_forecast_history.jsonl": 250 * 1024 * 1024,
    "data/dry_run_feature_log.jsonl": 250 * 1024 * 1024,
    "reports/analysis/weather_market_inertia_fast_quote_radar.jsonl": 250 * 1024 * 1024,
    "data/weather_core_feature_log.jsonl": 250 * 1024 * 1024,
    "data/weather_brain_decision_journal.jsonl": 250 * 1024 * 1024,
    "runtime/polymeteo_minute_cycles.jsonl": 100 * 1024 * 1024,
    "runtime/polymeteo_minute_alerts.jsonl": 100 * 1024 * 1024,
    "logs/runtime.log": 100 * 1024 * 1024,
    "reports/analysis/weather_brain_truth_audit.json": 250 * 1024 * 1024,
    "reports/analysis/weather_brain_truth_audit.csv": 250 * 1024 * 1024,
}

# Only these compact projections are rewritten as complete files.  JSONL/CSV
# journals are append-only and an mtime change there must not be charged as a
# full-file rewrite; their actual byte delta is already measured by the growth
# slope below.
REWRITE_TARGETS = {
    "reports/analysis/weather_brain_truth_audit.json",
    "reports/analysis/weather_brain_truth_audit.csv",
}

STATUS_RANK = {"ok": 0, "watch": 1, "warning": 2, "critical": 3}
MIN_SLOPE_INTERVAL_SEC = 120.0


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def run_command(args: list[str]) -> tuple[int, str]:
    try:
        completed = subprocess.run(args, check=False, capture_output=True, text=True, timeout=10)
    except Exception:
        return 1, ""
    return completed.returncode, completed.stdout


def systemd_properties(unit: str) -> dict[str, str]:
    properties = (
        "ActiveState",
        "SubState",
        "MainPID",
        "NRestarts",
        "MemoryCurrent",
        "MemoryPeak",
        "CPUUsageNSec",
    )
    args = ["systemctl", "show", unit, "--no-pager"]
    for prop in properties:
        args.extend(["-p", prop])
    rc, output = run_command(args)
    if rc != 0:
        return {}
    parsed = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            parsed[key] = value
    return parsed


def proc_values(pid: int) -> dict[str, int]:
    if pid <= 0:
        return {"rss_bytes": 0, "rchar": 0, "wchar": 0}
    result = {"rss_bytes": 0, "rchar": 0, "wchar": 0}
    try:
        for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii", errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                result["rss_bytes"] = safe_int(line.split()[1]) * 1024
                break
    except Exception:
        pass
    try:
        for line in Path(f"/proc/{pid}/io").read_text(encoding="ascii", errors="replace").splitlines():
            key, _, value = line.partition(":")
            if key in {"rchar", "wchar"}:
                result[key] = safe_int(value)
    except Exception:
        pass
    return result


def cgroup_memory_values(unit: str) -> dict[str, int]:
    result = {"anon_bytes": 0, "file_cache_bytes": 0}
    path = Path("/sys/fs/cgroup/system.slice") / unit / "memory.stat"
    try:
        for line in path.read_text(encoding="ascii", errors="replace").splitlines():
            key, _, value = line.partition(" ")
            if key == "anon":
                result["anon_bytes"] = safe_int(value)
            elif key == "file":
                result["file_cache_bytes"] = safe_int(value)
    except Exception:
        pass
    return result


def rate_per_second(current: int, previous: int, elapsed_sec: float) -> float | None:
    if elapsed_sec <= 0 or current < previous:
        return None
    return (current - previous) / elapsed_sec


def classify_unit(row: Mapping[str, Any]) -> tuple[str, list[str]]:
    reasons = []
    memory = safe_int(row.get("anonymous_memory_bytes")) or safe_int(row.get("rss_bytes")) or safe_int(row.get("memory_current_bytes"))
    memory_slope_hour = row.get("memory_slope_bytes_per_hour")
    io_read_rate = row.get("rchar_bytes_per_sec")
    restart_delta = safe_int(row.get("restart_delta"))
    status = "ok"
    if memory >= 1500 * 1024 * 1024:
        status, reasons = "critical", ["memory_current_above_1500MiB"]
    elif memory >= 750 * 1024 * 1024:
        status, reasons = "warning", ["memory_current_above_750MiB"]
    if memory_slope_hour is not None and memory_slope_hour >= 250 * 1024 * 1024:
        status = "critical"
        reasons.append("memory_growth_above_250MiB_per_hour")
    elif memory_slope_hour is not None and memory_slope_hour >= 100 * 1024 * 1024:
        status = max((status, "warning"), key=STATUS_RANK.get)
        reasons.append("memory_growth_above_100MiB_per_hour")
    if io_read_rate is not None and io_read_rate >= 15 * 1024 * 1024:
        status = "critical"
        reasons.append("logical_read_rate_above_15MiB_per_sec")
    elif io_read_rate is not None and io_read_rate >= 5 * 1024 * 1024:
        status = max((status, "warning"), key=STATUS_RANK.get)
        reasons.append("logical_read_rate_above_5MiB_per_sec")
    if restart_delta > 0:
        status = max((status, "warning"), key=STATUS_RANK.get)
        reasons.append("service_restarted_since_previous_sample")
    return status, reasons


def classify_file(row: Mapping[str, Any]) -> tuple[str, list[str]]:
    size = safe_int(row.get("size_bytes"))
    limit = max(1, safe_int(row.get("limit_bytes"), 1))
    growth_day = row.get("projected_growth_bytes_per_day")
    rewrite_day = row.get("projected_rewrite_bytes_per_day")
    reasons = []
    status = "ok"
    if size >= limit * 2:
        status = "critical"
        reasons.append("size_above_2x_policy_limit")
    elif size >= limit:
        status = "warning"
        reasons.append("size_above_policy_limit")
    if growth_day is not None and growth_day >= 1024 * 1024 * 1024:
        status = "critical"
        reasons.append("projected_growth_above_1GiB_per_day")
    elif growth_day is not None and growth_day >= 250 * 1024 * 1024:
        status = max((status, "warning"), key=STATUS_RANK.get)
        reasons.append("projected_growth_above_250MiB_per_day")
    if rewrite_day is not None and rewrite_day >= 5 * 1024 * 1024 * 1024:
        status = "critical"
        reasons.append("projected_rewrite_above_5GiB_per_day")
    elif rewrite_day is not None and rewrite_day >= 1024 * 1024 * 1024:
        status = max((status, "warning"), key=STATUS_RANK.get)
        reasons.append("projected_rewrite_above_1GiB_per_day")
    return status, reasons


def collect_units(previous: Mapping[str, Any], elapsed_sec: float) -> list[dict[str, Any]]:
    previous_units = previous.get("units") if isinstance(previous.get("units"), Mapping) else {}
    rows = []
    for unit in UNIT_NAMES:
        props = systemd_properties(unit)
        pid = safe_int(props.get("MainPID"))
        proc = proc_values(pid)
        cgroup_memory = cgroup_memory_values(unit)
        old = previous_units.get(unit) if isinstance(previous_units.get(unit), Mapping) else {}
        same_pid = pid > 0 and pid == safe_int(old.get("pid"))
        slope_elapsed = elapsed_sec if elapsed_sec >= MIN_SLOPE_INTERVAL_SEC else 0.0
        memory_rate = rate_per_second(
            cgroup_memory["anon_bytes"],
            safe_int(old.get("anonymous_memory_bytes")),
            slope_elapsed,
        )
        rchar_rate = rate_per_second(proc["rchar"], safe_int(old.get("rchar")), slope_elapsed) if same_pid else None
        wchar_rate = rate_per_second(proc["wchar"], safe_int(old.get("wchar")), slope_elapsed) if same_pid else None
        row = {
            "unit": unit,
            "active_state": props.get("ActiveState") or "unknown",
            "sub_state": props.get("SubState") or "unknown",
            "pid": pid,
            "n_restarts": safe_int(props.get("NRestarts")),
            "restart_delta": max(0, safe_int(props.get("NRestarts")) - safe_int(old.get("n_restarts"))),
            "memory_current_bytes": safe_int(props.get("MemoryCurrent")),
            "memory_peak_bytes": safe_int(props.get("MemoryPeak")),
            "rss_bytes": proc["rss_bytes"],
            "anonymous_memory_bytes": cgroup_memory["anon_bytes"],
            "file_cache_bytes": cgroup_memory["file_cache_bytes"],
            "memory_slope_bytes_per_hour": None if memory_rate is None else round(memory_rate * 3600, 2),
            "rchar": proc["rchar"],
            "wchar": proc["wchar"],
            "rchar_bytes_per_sec": None if rchar_rate is None else round(rchar_rate, 2),
            "wchar_bytes_per_sec": None if wchar_rate is None else round(wchar_rate, 2),
        }
        row["status"], row["reasons"] = classify_unit(row)
        rows.append(row)
    return rows


def iter_file_targets() -> Iterable[tuple[str, Path, int]]:
    for relative, limit in FILE_POLICIES.items():
        yield relative, BASE_DIR / relative, limit
    for path in sorted((BASE_DIR / "data" / "backtest_snapshots").glob("*.jsonl")):
        yield str(path.relative_to(BASE_DIR)), path, 250 * 1024 * 1024


def collect_files(previous: Mapping[str, Any], elapsed_sec: float) -> list[dict[str, Any]]:
    previous_files = previous.get("files") if isinstance(previous.get("files"), Mapping) else {}
    rows = []
    for relative, path, limit in iter_file_targets():
        size = path.stat().st_size if path.exists() else 0
        mtime_ns = path.stat().st_mtime_ns if path.exists() else 0
        old = previous_files.get(relative) if isinstance(previous_files.get(relative), Mapping) else {}
        slope_elapsed = elapsed_sec if elapsed_sec >= MIN_SLOPE_INTERVAL_SEC else 0.0
        growth_rate = rate_per_second(size, safe_int(old.get("size_bytes")), slope_elapsed)
        rewritten = bool(
            relative in REWRITE_TARGETS
            and slope_elapsed
            and mtime_ns
            and safe_int(old.get("mtime_ns"))
            and mtime_ns != safe_int(old.get("mtime_ns"))
        )
        rewrite_rate = (size / slope_elapsed) if rewritten else None
        row = {
            "path": relative,
            "exists": path.exists(),
            "size_bytes": size,
            "limit_bytes": limit,
            "growth_bytes_per_sec": None if growth_rate is None else round(growth_rate, 2),
            "projected_growth_bytes_per_day": None if growth_rate is None else round(growth_rate * 86400, 2),
            "mtime_ns": mtime_ns,
            "rewrite_detected": rewritten,
            "projected_rewrite_bytes_per_day": None if rewrite_rate is None else round(rewrite_rate * 86400, 2),
        }
        row["status"], row["reasons"] = classify_file(row)
        rows.append(row)
    return rows


def mib(value: Any) -> float:
    return round(safe_int(value) / 1024 / 1024, 2)


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Resource Growth Radar",
        "",
        f"- Generated UTC: `{payload.get('generated_at_utc')}`",
        f"- Overall status: **{payload.get('status')}**",
        f"- Sample interval: `{round(float(payload.get('elapsed_sec') or 0), 1)}s`",
        "- Read-only: no service control, file deletion, or trading changes.",
        "",
        "## Units",
        "",
        "| unit | status | anon/cache MiB | anon slope MiB/h | read MiB/s | restarts delta |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in payload.get("units") or []:
        slope = row.get("memory_slope_bytes_per_hour")
        read_rate = row.get("rchar_bytes_per_sec")
        lines.append(
            f"| `{row.get('unit')}` | {row.get('status')} | "
            f"{mib(row.get('anonymous_memory_bytes'))} anon / {mib(row.get('file_cache_bytes'))} cache | "
            f"{'' if slope is None else round(float(slope) / 1024 / 1024, 2)} | "
            f"{'' if read_rate is None else round(float(read_rate) / 1024 / 1024, 2)} | "
            f"{row.get('restart_delta')} |"
        )
    lines.extend(
        [
            "",
            "## Files",
            "",
            "| path | status | size MiB | limit MiB | growth MiB/day | rewrite MiB/day |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in payload.get("files") or []:
        growth = row.get("projected_growth_bytes_per_day")
        rewrite = row.get("projected_rewrite_bytes_per_day")
        lines.append(
            f"| `{row.get('path')}` | {row.get('status')} | {mib(row.get('size_bytes'))} | "
            f"{mib(row.get('limit_bytes'))} | "
            f"{'' if growth is None else round(float(growth) / 1024 / 1024, 2)} | "
            f"{'' if rewrite is None else round(float(rewrite) / 1024 / 1024, 2)} |"
        )
    alerts = payload.get("alerts") or []
    lines.extend(["", "## Alerts", ""])
    if alerts:
        for alert in alerts:
            lines.append(f"- **{alert.get('status')}** `{alert.get('target')}`: {', '.join(alert.get('reasons') or [])}")
    else:
        lines.append("- No resource-growth alerts.")
    return "\n".join(lines).rstrip() + "\n"


def build_state(timestamp: float, units: Iterable[Mapping[str, Any]], files: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "sampled_at_ts": timestamp,
        "units": {
            str(row.get("unit")): {
                key: row.get(key)
                for key in ("pid", "n_restarts", "memory_current_bytes", "anonymous_memory_bytes", "rchar", "wchar")
            }
            for row in units
        },
        "files": {
            str(row.get("path")): {
                "size_bytes": row.get("size_bytes"),
                "mtime_ns": row.get("mtime_ns"),
            }
            for row in files
        },
    }


def run() -> dict[str, Any]:
    now_ts = time.time()
    previous = read_json(STATE_PATH)
    elapsed_sec = max(0.0, now_ts - float(previous.get("sampled_at_ts") or now_ts))
    units = collect_units(previous, elapsed_sec)
    files = collect_files(previous, elapsed_sec)
    alerts = []
    for row in [*units, *files]:
        if row.get("status") in {"warning", "critical"}:
            alerts.append(
                {
                    "status": row.get("status"),
                    "target": row.get("unit") or row.get("path"),
                    "reasons": row.get("reasons") or [],
                }
            )
    status = max((str(row.get("status") or "ok") for row in [*units, *files]), key=STATUS_RANK.get, default="ok")
    payload = {
        "generated_at_utc": utc_now_iso(),
        "host": os.uname().nodename,
        "mode": "read_only_resource_growth_radar",
        "status": status,
        "elapsed_sec": round(elapsed_sec, 3),
        "units": units,
        "files": files,
        "alerts": alerts,
    }
    write_json_atomic(REPORT_JSON, payload)
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_json_atomic(STATE_PATH, build_state(now_ts, units, files))
    return payload


def main() -> int:
    payload = run()
    print(
        "resource_growth_radar "
        f"status={payload['status']} alerts={len(payload['alerts'])} "
        f"report={REPORT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
