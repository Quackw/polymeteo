#!/usr/bin/env python3
"""Build the legacy infrastructure-only server68 status snapshot."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any

ROOT = Path("/opt/weather-hunt/new-chat")
OUTPUT_PATH = ROOT / "outputs/cloudflare_status.json"
SYNC_PATH = ROOT / "outputs/executor_state_sync_status.json"


def read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(incoming, 0o640)
    os.replace(incoming, path)


def cpu_times() -> tuple[int, int]:
    fields = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()
    values = [int(value) for value in fields[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return idle, sum(values)


def cpu_percent(sample_seconds: float = 0.2) -> float | None:
    idle_before, total_before = cpu_times()
    time.sleep(sample_seconds)
    idle_after, total_after = cpu_times()
    total_delta = total_after - total_before
    if total_delta <= 0:
        return None
    return round(100 * (total_delta - (idle_after - idle_before)) / total_delta, 1)


def memory() -> dict[str, float | int | None]:
    values: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, raw = line.split(":", 1)
        values[key] = int(raw.strip().split()[0])
    total = values.get("MemTotal", 0); available = values.get("MemAvailable", 0)
    used = max(0, total - available)
    swap_total = values.get("SwapTotal", 0); swap_used = max(0, swap_total - values.get("SwapFree", 0))
    return {
        "total_mib": round(total / 1024), "available_mib": round(available / 1024),
        "used_mib": round(used / 1024), "used_percent": round(100 * used / total, 1) if total else None,
        "swap_total_mib": round(swap_total / 1024), "swap_used_mib": round(swap_used / 1024),
        "swap_used_percent": round(100 * swap_used / swap_total, 1) if swap_total else 0.0,
    }


def unit_active(name: str) -> bool:
    result = subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", name], check=False, timeout=3)
    return result.returncode == 0


def build_snapshot(*, now: datetime) -> dict[str, Any]:
    sync = read_object(SYNC_PATH); sync_age = None
    try:
        synced = datetime.fromisoformat(str(sync.get("synced_at_utc", "")).replace("Z", "+00:00"))
        sync_age = max(0, round((now - synced).total_seconds()))
    except ValueError:
        pass
    weather_hunt = unit_active("weather-hunt.service")
    dashboard = unit_active("polymeteo-dashboard.service")
    sync_timer = unit_active("weather-executor-state-pull.timer")
    deadman_timer = unit_active("polymeteo-deadman-68.timer")
    sync_healthy = sync.get("status") == "ok" and sync_age is not None and sync_age <= 300
    load_1m, load_5m, load_15m = os.getloadavg(); cpu_count = os.cpu_count() or 1
    disk = os.statvfs("/"); disk_total = disk.f_blocks * disk.f_frsize
    disk_available = disk.f_bavail * disk.f_frsize; disk_used = max(0, disk_total - disk_available)
    return {
        "schema_version": 1, "surface_role": "legacy_infrastructure_health_only",
        "product_api": False, "generated_at_utc": now.replace(microsecond=0).isoformat(),
        "project": "polymeteo", "server": {"id": "68", "label": "Weather Hunt · 68", "role": "research_and_observation"},
        "overall_status": "healthy" if weather_hunt and dashboard and sync_timer and sync_healthy else "degraded",
        "safety": {"mode": "shadow_only", "live_trading_allowed": False, "order_controls_exposed": False},
        "workload": {"weather_hunt_active": weather_hunt, "dashboard_active": dashboard, "executor_active": False, "deadman_timer_active": deadman_timer},
        "sync": {"status": sync.get("status", "unknown"), "source_server": "174", "synced_at_utc": sync.get("synced_at_utc"), "age_seconds": sync_age, "files": sync.get("files", 0), "generation": sync.get("generation"), "timer_active": sync_timer},
        "resources": {
            "cpu_percent": cpu_percent(), "cpu_count": cpu_count, "load_1m": round(load_1m, 2),
            "load_5m": round(load_5m, 2), "load_15m": round(load_15m, 2), "load_per_cpu_1m": round(load_1m / cpu_count, 2),
            "system_memory": memory(),
            "disk": {"total_gib": round(disk_total / 1024**3, 1), "used_gib": round(disk_used / 1024**3, 1), "available_gib": round(disk_available / 1024**3, 1), "used_percent": round(100 * disk_used / disk_total, 1) if disk_total else None},
        },
    }


def main() -> int:
    payload = build_snapshot(now=datetime.now(timezone.utc)); atomic_json(OUTPUT_PATH, payload)
    print(json.dumps({"status": "ok", "output": str(OUTPUT_PATH), "overall_status": payload["overall_status"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
