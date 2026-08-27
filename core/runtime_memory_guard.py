"""Bound memory retained by the long-lived collector process.

The collector repeatedly builds large, short-lived report and snapshot objects.
CPython can release those objects while glibc keeps the freed arenas mapped in
the process.  This module performs explicit, observable maintenance without
changing weather state or trading decisions.
"""

from __future__ import annotations

import ctypes
import gc
import json
import os
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Optional


_LOCK = threading.Lock()
_LAST_RUN_MONOTONIC = 0.0


def _proc_status_memory_mib(path: Path = Path("/proc/self/status")) -> Dict[str, float]:
    values: Dict[str, float] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            key, separator, raw = line.partition(":")
            if not separator or key not in {"VmRSS", "VmSwap", "RssAnon"}:
                continue
            parts = raw.strip().split()
            if parts:
                values[key] = round(float(parts[0]) / 1024.0, 3)
    except (OSError, ValueError):
        pass
    return values


def _malloc_trim() -> bool:
    if os.name != "posix":
        return False
    try:
        libc = ctypes.CDLL(None)
        trim = libc.malloc_trim
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        return bool(trim(0))
    except (AttributeError, OSError):
        return False


def _write_latest(path: Path, payload: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def maintain_runtime_memory(
    *,
    enabled: bool,
    reason: str,
    latest_path: Optional[Path] = None,
    min_interval_sec: float = 45.0,
    recycle_rss_mib: float = 2200.0,
    process_started_monotonic: Optional[float] = None,
    recycle_min_uptime_sec: float = 300.0,
    status_reader: Callable[[], Dict[str, float]] = _proc_status_memory_mib,
    collector: Callable[[], int] = gc.collect,
    trimmer: Callable[[], bool] = _malloc_trim,
    monotonic: Callable[[], float] = time.monotonic,
) -> Dict[str, object]:
    """Collect unreachable objects, return free arenas, and report RSS.

    ``recycle_required`` is only a signal.  The caller in the main thread owns
    the graceful return so state persistence and the systemd restart boundary
    stay explicit.
    """

    global _LAST_RUN_MONOTONIC
    if not enabled:
        return {"status": "disabled", "recycle_required": False}

    now = monotonic()
    if not _LOCK.acquire(blocking=False):
        return {"status": "busy", "recycle_required": False}
    try:
        if min_interval_sec > 0 and now - _LAST_RUN_MONOTONIC < min_interval_sec:
            return {"status": "throttled", "recycle_required": False}
        _LAST_RUN_MONOTONIC = now

        before = status_reader()
        collected = int(collector() or 0)
        allocator_trimmed = bool(trimmer())
        after = status_reader()
        rss_after = float(after.get("VmRSS", 0.0) or 0.0)
        uptime_sec = (
            max(0.0, now - float(process_started_monotonic))
            if process_started_monotonic is not None
            else None
        )
        recycle_required = bool(
            recycle_rss_mib > 0
            and rss_after >= recycle_rss_mib
            and (uptime_sec is None or uptime_sec >= recycle_min_uptime_sec)
        )
        payload: Dict[str, object] = {
            "status": "recycle_required" if recycle_required else "ok",
            "reason": str(reason),
            "pid": os.getpid(),
            "rss_before_mib": before.get("VmRSS"),
            "rss_after_mib": after.get("VmRSS"),
            "rss_released_mib": round(
                float(before.get("VmRSS", 0.0) or 0.0) - rss_after,
                3,
            ),
            "rss_anon_after_mib": after.get("RssAnon"),
            "swap_after_mib": after.get("VmSwap"),
            "gc_collected": collected,
            "allocator_trimmed": allocator_trimmed,
            "recycle_threshold_mib": float(recycle_rss_mib),
            "uptime_sec": round(uptime_sec, 3) if uptime_sec is not None else None,
            "recycle_required": recycle_required,
        }
        if latest_path is not None:
            _write_latest(latest_path, payload)
        return payload
    finally:
        _LOCK.release()
