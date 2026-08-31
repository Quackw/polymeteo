#!/usr/bin/env python3
from __future__ import annotations

"""Read-only guard that verifies the intended Polymeteo runtime target."""

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = BASE_DIR / "config" / "runtime_hosts.json"


def load_registry(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload.get("targets"), dict):
        raise ValueError("runtime registry has no targets object")
    return payload


def resolve_target(registry: dict[str, Any], target_name: str) -> dict[str, Any]:
    target = registry["targets"].get(target_name)
    if not isinstance(target, dict):
        known = ", ".join(sorted(registry["targets"]))
        raise ValueError(f"unknown target {target_name!r}; choose one of: {known}")

    host = str(target.get("ssh_host") or "").strip()
    denied = registry.get("denied_hosts") or {}
    if host in denied:
        raise ValueError(f"target {target_name!r} uses denied host {host}: {denied[host]}")
    if not host:
        raise ValueError(f"target {target_name!r} has no ssh_host")
    if not str(target.get("runtime_path") or "").startswith("/opt/"):
        raise ValueError(f"target {target_name!r} has unsafe runtime_path")
    return target


def resolve_surface(registry: dict[str, Any], surface: str) -> tuple[str, str]:
    routes = registry.get("report_routes")
    route = routes.get(surface) if isinstance(routes, dict) else None
    if not isinstance(route, dict):
        known = ", ".join(sorted(routes)) if isinstance(routes, dict) else ""
        raise ValueError(f"unknown surface {surface!r}; choose one of: {known}")
    target_name = str(route.get("target") or "").strip()
    authority = str(route.get("authority") or "").strip()
    if not target_name or not authority:
        raise ValueError(f"surface {surface!r} has incomplete route identity")
    target = resolve_target(registry, target_name)
    if authority not in (target.get("authoritative_surfaces") or []):
        raise ValueError(f"surface {surface!r} target lacks declared authority")
    return target_name, authority


def build_remote_probe(target: dict[str, Any]) -> str:
    runtime_path = str(target["runtime_path"])
    checks = [f"test -d {shlex.quote(runtime_path)}"]
    for relative in target.get("required_directories") or []:
        child = f"{runtime_path}/{str(relative).strip('/')}"
        checks.append(f"test -d {shlex.quote(child)}")
    active_code_path = str(target.get("active_code_path") or "").strip()
    if active_code_path:
        checks.append(f"test -d {shlex.quote(active_code_path)}")
    shared_state_paths = [
        str(path).strip()
        for path in target.get("shared_state_paths") or []
        if str(path).strip()
    ]
    for path in shared_state_paths:
        checks.append(f"test -d {shlex.quote(path)}")
    checks.extend(
        [
            "hostname",
            "date -u +%Y-%m-%dT%H:%M:%SZ",
            f"printf '%s\\n' {shlex.quote(runtime_path)}",
        ]
    )
    if active_code_path:
        checks.append(f"readlink -f {shlex.quote(active_code_path)}")
    for path in shared_state_paths:
        checks.append(f"readlink -f {shlex.quote(path)}")
    return " && ".join(checks)


def verify_target(
    target_name: str,
    target: dict[str, Any],
    *,
    timeout_seconds: int = 12,
) -> dict[str, Any]:
    host = str(target["ssh_host"])
    user = str(target.get("ssh_user") or "root")
    command = [
        "ssh",
        "-o",
        f"ConnectTimeout={timeout_seconds}",
        "-o",
        "ConnectionAttempts=1",
        f"{user}@{host}",
        build_remote_probe(target),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout_seconds + 5,
        check=False,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    active_code_path = str(target.get("active_code_path") or "").strip()
    shared_state_paths = [
        str(path).strip()
        for path in target.get("shared_state_paths") or []
        if str(path).strip()
    ]
    expected_lines = 3 + int(bool(active_code_path)) + len(shared_state_paths)
    resolved_active_code_path = lines[3] if active_code_path and len(lines) >= 4 else None
    shared_offset = 4 if active_code_path else 3
    resolved_shared_state_paths = (
        lines[shared_offset : shared_offset + len(shared_state_paths)]
        if len(lines) >= expected_lines
        else []
    )
    active_parent = str(target.get("active_code_parent") or "").rstrip("/")
    active_code_ok = (
        not active_code_path
        or bool(resolved_active_code_path)
        and (
            not active_parent
            or resolved_active_code_path == active_parent
            or resolved_active_code_path.startswith(active_parent + "/")
        )
    )
    shared_state_ok = (
        len(resolved_shared_state_paths) == len(shared_state_paths)
        and all(
            resolved == expected
            for resolved, expected in zip(resolved_shared_state_paths, shared_state_paths)
        )
    )
    return {
        "ok": (
            result.returncode == 0
            and len(lines) >= expected_lines
            and active_code_ok
            and shared_state_ok
        ),
        "target": target_name,
        "role": target.get("role"),
        "ssh_host": host,
        "runtime_path": target.get("runtime_path"),
        "remote_hostname": lines[0] if len(lines) >= 1 else None,
        "checked_at_utc": lines[1] if len(lines) >= 2 else None,
        "confirmed_runtime_path": lines[2] if len(lines) >= 3 else None,
        "active_code_path": active_code_path or None,
        "resolved_active_code_path": resolved_active_code_path,
        "shared_state_paths": shared_state_paths,
        "resolved_shared_state_paths": resolved_shared_state_paths,
        "scheduler_surfaces": target.get("scheduler_surfaces") or [],
        "pnl_authority": target.get("pnl_authority"),
        "returncode": result.returncode,
        "error": result.stderr.strip() or None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify a canonical Polymeteo server and runtime path before diagnostics."
    )
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--target", help="Canonical target name, e.g. server68.")
    selector.add_argument("--surface", help="Canonical report surface, e.g. daily_pnl.")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--timeout-seconds", type=int, default=12)
    parser.add_argument(
        "--print-only",
        action="store_true",
        help="Resolve and print the canonical target without opening SSH.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        registry = load_registry(args.registry)
        if args.surface:
            target_name, authority = resolve_surface(registry, args.surface)
        else:
            target_name, authority = str(args.target), None
        target = resolve_target(registry, target_name)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2

    if args.print_only:
        result = {
            "ok": True,
            "target": target_name,
            "role": target.get("role"),
            "ssh_host": target.get("ssh_host"),
            "runtime_path": target.get("runtime_path"),
        }
    else:
        try:
            result = verify_target(
                target_name,
                target,
                timeout_seconds=max(1, int(args.timeout_seconds)),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            result = {
                "ok": False,
                "target": target_name,
                "ssh_host": target.get("ssh_host"),
                "runtime_path": target.get("runtime_path"),
                "error": str(exc),
            }

    if args.surface:
        result["surface"] = args.surface
        result["authority"] = authority

    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
