#!/usr/bin/env python3
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", "/opt/weather-hunt/new-chat"))
PYTHON = os.environ.get("WEATHER_HUNT_PYTHON", sys.executable)
LOG_DIR = ROOT / "logs" / "server"

SAFE_ENV = {
    "POLYMETEO_AUTO_BOT_ENABLED": "false",
    "POLYMETEO_LIVE_TRADING_ENABLED": "false",
    "POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM": "false",
    "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED": "false",
    "POLYMETEO_TELEGRAM_LISTENER_ENABLED": "false",
    "POLYMETEO_SERVER_SAFE_MODE": "collector",
    "PYTHONDONTWRITEBYTECODE": "1",
}


@dataclass
class Worker:
    name: str
    command: list[str]
    restart_delay_sec: int
    process: subprocess.Popen | None = None
    started_at: float = 0.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_layout() -> None:
    missing = [
        str(path)
        for path in (
            ROOT / "work" / "run_live_preprint_pult_loop.py",
            ROOT / "work" / "run_hot_city_watch_loop.py",
        )
        if not path.exists()
    ]
    if missing:
        raise SystemExit("Missing required runtime files:\n" + "\n".join(missing))
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def start(worker: Worker) -> None:
    log_path = LOG_DIR / f"{worker.name}.log"
    handle = log_path.open("a", encoding="utf-8")
    handle.write(f"\n[{now_utc()}] starting {' '.join(worker.command)}\n")
    handle.flush()
    worker.process = subprocess.Popen(
        worker.command,
        cwd=str(ROOT),
        env={**os.environ, **SAFE_ENV},
        stdout=handle,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    worker.started_at = time.monotonic()


def stop(worker: Worker) -> None:
    if worker.process is None or worker.process.poll() is not None:
        return
    try:
        os.killpg(worker.process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return


def main() -> int:
    ensure_layout()
    workers = [
        Worker(
            name="live_preprint",
            command=[
                PYTHON,
                "-B",
                str(ROOT / "work" / "run_live_preprint_pult_loop.py"),
                "--interval-sec",
                os.environ.get("WEATHER_HUNT_LIVE_INTERVAL_SEC", "60"),
                "--weather-refresh-sec",
                os.environ.get("WEATHER_HUNT_WEATHER_REFRESH_SEC", "180"),
            ],
            restart_delay_sec=10,
        ),
        Worker(
            name="hot_city_watch",
            command=[
                PYTHON,
                "-B",
                str(ROOT / "work" / "run_hot_city_watch_loop.py"),
                "--interval-sec",
                os.environ.get("WEATHER_HUNT_HOT_INTERVAL_SEC", "20"),
                "--idle-interval-sec",
                os.environ.get("WEATHER_HUNT_HOT_IDLE_INTERVAL_SEC", "60"),
                "--initial-delay-sec",
                os.environ.get("WEATHER_HUNT_HOT_START_DELAY_SEC", "0"),
                "--max-load",
                os.environ.get("WEATHER_HUNT_HOT_MAX_LOAD", "2.0"),
            ],
            restart_delay_sec=10,
        ),
    ]

    shutting_down = False

    def handle_signal(_signum: int, _frame: object) -> None:
        nonlocal shutting_down
        shutting_down = True
        for worker in workers:
            stop(worker)

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    for worker in workers:
        start(worker)

    while not shutting_down:
        for worker in workers:
            if worker.process is None:
                start(worker)
                continue
            code = worker.process.poll()
            if code is None:
                continue
            with (LOG_DIR / "supervisor.log").open("a", encoding="utf-8") as handle:
                handle.write(
                    f"[{now_utc()}] {worker.name} exited with {code}; restarting\n"
                )
            time.sleep(worker.restart_delay_sec)
            start(worker)
        time.sleep(5)

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if all(
            worker.process is None or worker.process.poll() is not None
            for worker in workers
        ):
            return 0
        time.sleep(1)
    for worker in workers:
        if worker.process and worker.process.poll() is None:
            try:
                os.killpg(worker.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
