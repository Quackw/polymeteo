#!/usr/bin/env python3
"""Pull validated shadow-model generations from the isolated compute VPS."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

try:
    from deploy.bin.publish_compute_worker_manifest import TASK_FILES
except ModuleNotFoundError:  # pragma: no cover - direct server entrypoint
    from publish_compute_worker_manifest import TASK_FILES


MANIFEST_MAX_AGE_HOURS = {"hrrr": 2.5, "nbm": 6.0, "ifs": 9.0, "aifs": 9.0, "gefs": 9.0, "free_forecast": 9.0, "free_forecast_aligned": 9.0}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, capture_output=True, timeout=timeout, check=True)


def safe_relative(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or str(path) not in {item for values in TASK_FILES.values() for item in values}:
        raise ValueError(f"worker manifest contains an unsafe path: {value}")
    return str(path)


def manifest_age_hours(manifest: dict[str, Any]) -> float:
    completed = datetime.fromisoformat(str(manifest.get("completed_at_utc") or "").replace("Z", "+00:00"))
    if completed.tzinfo is None:
        completed = completed.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - completed.astimezone(timezone.utc)).total_seconds() / 3600.0


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def pull_task(
    root: Path,
    task: str,
    host: str,
    user: str,
    key: Path,
    known_hosts: Path,
    remote_root: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    common_options = [
        "-i", str(key),
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=15",
        "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={known_hosts}",
    ]
    ssh_base = ["ssh", *common_options]
    target = f"{user}@{host}"
    manifest_result = run(ssh_base + [target, "cat", f"{remote_root}/ready/{task}.json"], timeout=30)
    manifest = json.loads(manifest_result.stdout)
    if not isinstance(manifest, dict):
        raise ValueError("worker manifest is not an object")
    if manifest.get("task") != task or manifest.get("status") != "ready":
        raise ValueError(f"worker manifest is not ready for {task}")
    if manifest.get("shadow_only") is not True or manifest.get("live_trading_allowed") is not False:
        raise ValueError(f"worker manifest violates shadow-only contract for {task}")
    age_hours = manifest_age_hours(manifest)
    if age_hours < -0.1 or age_hours > MANIFEST_MAX_AGE_HOURS[task]:
        raise ValueError(f"worker manifest is stale for {task}: {age_hours:.2f}h")
    expected = set(TASK_FILES[task])
    rows = manifest.get("files") or []
    paths = {safe_relative(str(row.get("path") or "")) for row in rows if isinstance(row, dict)}
    if paths != expected:
        raise ValueError(f"worker manifest file set mismatch for {task}")
    generation = str(manifest.get("generation") or "")
    if generation and state.get(task, {}).get("generation") == generation:
        return {"task": task, "status": "unchanged", "generation": generation, "manifest_age_hours": round(age_hours, 3)}

    with tempfile.TemporaryDirectory(prefix=f"weather-compute-{task}-", dir=str(root / "outputs")) as temporary:
        stage = Path(temporary)
        staged: list[tuple[Path, Path]] = []
        for row in rows:
            relative = safe_relative(str(row["path"]))
            # Different products can both be named latest.json. Keep their
            # relative paths so a later download cannot overwrite an earlier
            # file after its checksum was verified.
            local = stage / relative
            local.parent.mkdir(parents=True, exist_ok=True)
            remote = f"{target}:{remote_root}/app/{relative}"
            scp = ["scp", "-q", *common_options, remote, str(local)]
            run(scp, timeout=180)
            if local.stat().st_size != int(row["bytes"]) or sha256(local) != str(row["sha256"]):
                raise ValueError(f"checksum mismatch while pulling {relative}")
            staged.append((local, root / relative))

        for source, destination in staged:
            destination.parent.mkdir(parents=True, exist_ok=True)
            incoming = destination.with_name(destination.name + ".worker-incoming")
            shutil.copy2(source, incoming)
            os.replace(incoming, destination)

    return {
        "task": task,
        "status": "published",
        "generation": generation,
        "completed_at_utc": manifest.get("completed_at_utc"),
        "files": len(rows),
        "manifest_age_hours": round(age_hours, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", action="append", choices=sorted(TASK_FILES))
    parser.add_argument("--root", type=Path, default=Path("/opt/weather-hunt/new-chat"))
    parser.add_argument("--host", default=os.environ.get("WEATHER_COMPUTE_HOST", "174.138.0.113"))
    parser.add_argument("--user", default=os.environ.get("WEATHER_COMPUTE_USER", "weather_compute"))
    parser.add_argument("--key", type=Path, default=Path("/etc/weather-hunt/compute_worker_ed25519"))
    parser.add_argument("--known-hosts", type=Path, default=Path("/etc/weather-hunt/compute_known_hosts"))
    parser.add_argument("--remote-root", default="/srv/weather-compute")
    args = parser.parse_args()
    root = args.root.resolve()
    status_path = root / "outputs" / "weather_compute_sync_status.json"
    try:
        previous = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    except json.JSONDecodeError:
        previous = {}
    state = previous.get("state") if isinstance(previous.get("state"), dict) else {}
    results = []
    errors = []
    for task in args.task or sorted(TASK_FILES):
        try:
            result = pull_task(
                root,
                task,
                args.host,
                args.user,
                args.key,
                args.known_hosts,
                args.remote_root,
                state,
            )
            results.append(result)
            if result.get("generation"):
                state[task] = {"generation": result["generation"], "synced_at_utc": now_utc()}
        except Exception as exc:
            errors.append({"task": task, "error": f"{type(exc).__name__}: {exc}"})
    if any(row.get("task") == "gefs" and row.get("status") == "published" for row in results):
        try:
            fusion = run(
                [
                    "/opt/polymeteo_executor/.venv/bin/python",
                    "-B",
                    str(root / "work" / "build_herbie_live_fusion.py"),
                ],
                timeout=300,
            )
            results.append({"task": "gefs_fusion", "status": "rebuilt", "stdout": fusion.stdout.strip()[-1000:]})
        except Exception as exc:
            errors.append({"task": "gefs_fusion", "error": f"{type(exc).__name__}: {exc}"})
    payload = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "status": "ok" if not errors else "partial",
        "shadow_only": True,
        "live_trading_allowed": False,
        "host": args.host,
        "results": results,
        "errors": errors,
        "state": state,
    }
    atomic_json(status_path, payload)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
