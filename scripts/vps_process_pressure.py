#!/usr/bin/env python3
"""Read-only process pressure helpers for VPS diagnostics."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from scripts.board_io import safe_float


def process_role(command: str) -> str:
    text = str(command or "")
    if "polymeteo_unified.py" in text:
        return "core_runtime"
    if "weather_brain_lesson_engine.py" in text:
        return "lesson_engine"
    if "weather_market_inertia_daytime_runner.py" in text or "weather_market_inertia_daytime_trigger.sh" in text:
        return "market_inertia_observer"
    if "weather_brain_paper_outcome_watcher.py" in text:
        return "paper_outcome_watcher"
    if "strict_window_observer" in text:
        return "strict_window_observer"
    if "thermal_core_live_micro_runner" in text:
        return "thermal_core_runner"
    if "sshd:" in text:
        return "manual_ssh"
    if "/scripts/" in text or " scripts/" in text:
        return "script_runner"
    return "other"


def pressure_level(row: Mapping[str, Any]) -> str:
    cpu = safe_float(row.get("pcpu"), 0.0) or 0.0
    mem = safe_float(row.get("pmem"), 0.0) or 0.0
    if cpu >= 50.0 or mem >= 30.0:
        return "high"
    if cpu >= 20.0 or mem >= 15.0:
        return "medium"
    if cpu >= 5.0 or mem >= 5.0:
        return "low"
    return "idle"


def process_pressure_summary(top_process_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    annotated: list[dict[str, Any]] = []
    by_role: dict[str, dict[str, Any]] = {}
    for row in top_process_rows:
        role = process_role(str(row.get("command") or ""))
        cpu = safe_float(row.get("pcpu"), 0.0) or 0.0
        mem = safe_float(row.get("pmem"), 0.0) or 0.0
        level = pressure_level(row)
        out = {
            **dict(row),
            "process_role": role,
            "pressure_level": level,
        }
        annotated.append(out)
        bucket = by_role.setdefault(role, {"count": 0, "pcpu": 0.0, "pmem": 0.0, "high_pressure_rows": 0})
        bucket["count"] += 1
        bucket["pcpu"] = round(float(bucket["pcpu"]) + cpu, 2)
        bucket["pmem"] = round(float(bucket["pmem"]) + mem, 2)
        bucket["high_pressure_rows"] += int(level == "high")

    dominant_cpu_role = None
    dominant_mem_role = None
    if by_role:
        dominant_cpu_role = max(by_role.items(), key=lambda item: float(item[1].get("pcpu") or 0.0))[0]
        dominant_mem_role = max(by_role.items(), key=lambda item: float(item[1].get("pmem") or 0.0))[0]
    high_rows = [row for row in annotated if row.get("pressure_level") == "high"]
    likely_source = dominant_cpu_role or "unknown"
    if dominant_cpu_role == "core_runtime" and dominant_mem_role == "lesson_engine":
        likely_source = "core_runtime_cpu_and_lesson_engine_memory"
    elif dominant_cpu_role == "lesson_engine" and dominant_mem_role == "lesson_engine":
        likely_source = "lesson_engine"
    elif dominant_cpu_role == "market_inertia_observer":
        likely_source = "market_inertia_observer"
    return {
        "rows": annotated,
        "by_role": by_role,
        "high_pressure_rows": high_rows,
        "dominant_cpu_role": dominant_cpu_role,
        "dominant_memory_role": dominant_mem_role,
        "likely_pressure_source": likely_source,
    }
