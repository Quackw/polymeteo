#!/usr/bin/env python3
"""Atomically pull the validated executor current state from server 174."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

try:
    from deploy.bin.publish_executor_state import FILES
except ModuleNotFoundError:  # pragma: no cover - direct server entrypoint
    from publish_executor_state import FILES


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = PROJECT_ROOT / "config" / "runtime_hosts.json"


def executor_target(registry_path: Path = DEFAULT_REGISTRY) -> dict[str, object]:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    route = (registry.get("report_routes") or {}).get("executor_health") or {}
    target_name = str(route.get("target") or "")
    target = (registry.get("targets") or {}).get(target_name)
    if not isinstance(target, dict):
        raise ValueError("executor route target missing")
    authority = str(route.get("authority") or "")
    if authority not in (target.get("authoritative_surfaces") or []):
        raise ValueError("executor route authority mismatch")
    if target_name != "server174":
        raise ValueError("executor state producer must be server174")
    return target


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=True,
        timeout=timeout,
    )


def safe_relative(value: str) -> str:
    path = PurePosixPath(value)
    allowed = set(FILES)
    if path.is_absolute() or ".." in path.parts or str(path) not in allowed:
        raise ValueError(f"unsafe executor state path: {value}")
    return str(path)


def main() -> int:
    source = executor_target()
    root = Path(str(source["runtime_path"]))
    output = Path("/opt/weather-hunt/new-chat/outputs/executor_state_sync_status.json")
    host = str(source["ssh_host"])
    user = "weather_compute"
    key = Path("/etc/weather-hunt/compute_worker_ed25519")
    known_hosts = Path("/etc/weather-hunt/compute_known_hosts")
    options = [
        "-i",
        str(key),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={known_hosts}",
    ]
    target = f"{user}@{host}"
    manifest_result = run(
        ["ssh", *options, target, "cat", "/srv/weather-compute/ready/executor_state.json"],
        timeout=30,
    )
    manifest = json.loads(manifest_result.stdout)
    if not isinstance(manifest, dict):
        raise ValueError("executor manifest is not an object")
    if (
        manifest.get("task") != "executor_state"
        or manifest.get("status") != "ready"
        or manifest.get("shadow_only") is not True
        or manifest.get("live_trading_allowed") is not False
    ):
        raise ValueError("executor manifest violates the safe state contract")
    generation = str(manifest.get("generation") or "")
    if not generation.startswith("executor-state-") or "/" in generation:
        raise ValueError("executor manifest generation is invalid")

    completed = datetime.fromisoformat(
        str(manifest.get("completed_at_utc") or "").replace("Z", "+00:00")
    )
    age_seconds = (
        datetime.now(timezone.utc) - completed.astimezone(timezone.utc)
    ).total_seconds()
    if age_seconds < -30 or age_seconds > 300:
        raise ValueError(f"executor manifest is stale: {age_seconds:.1f}s")

    rows = manifest.get("files")
    if not isinstance(rows, list):
        raise ValueError("executor manifest files are missing")
    paths = {
        safe_relative(str(row.get("path") or ""))
        for row in rows
        if isinstance(row, dict)
    }
    if paths != set(FILES):
        raise ValueError("executor manifest file set mismatch")

    with tempfile.TemporaryDirectory(
        prefix="executor-state-", dir="/opt/weather-hunt/new-chat/outputs"
    ) as temporary:
        stage = Path(temporary)
        staged: list[tuple[Path, Path]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid executor manifest row")
            relative = safe_relative(str(row["path"]))
            expected_remote = f"executor_state/generations/{generation}/{relative}"
            remote_path = str(row.get("remote_path") or "")
            if remote_path != expected_remote:
                raise ValueError(f"executor remote path mismatch: {relative}")
            local = stage / relative
            local.parent.mkdir(parents=True, exist_ok=True)
            run(
                [
                    "scp",
                    "-q",
                    *options,
                    f"{target}:/srv/weather-compute/app/{remote_path}",
                    str(local),
                ],
                timeout=60,
            )
            if (
                local.stat().st_size != int(row["bytes"])
                or sha256(local) != str(row["sha256"])
            ):
                raise ValueError(f"checksum mismatch: {relative}")
            staged.append((local, root / relative))

        for source, destination in staged:
            destination.parent.mkdir(parents=True, exist_ok=True)
            incoming = destination.with_name(destination.name + ".worker-incoming")
            shutil.copy2(source, incoming)
            os.replace(incoming, destination)

    payload = {
        "schema_version": 1,
        "status": "ok",
        "shadow_only": True,
        "live_trading_allowed": False,
        "generation": manifest.get("generation"),
        "synced_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "manifest_age_seconds": round(age_seconds, 1),
        "files": len(rows),
    }
    incoming = output.with_name(output.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, output)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
