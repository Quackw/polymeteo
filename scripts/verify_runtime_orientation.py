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


def resolve_surface(
    registry: dict[str, Any], surface: str,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    routes = registry.get("report_routes")
    if not isinstance(routes, dict):
        raise ValueError("runtime registry has no report_routes object")
    route = routes.get(surface)
    if not isinstance(route, dict):
        known = ", ".join(sorted(routes))
        raise ValueError(f"unknown surface {surface!r}; choose one of: {known}")
    target_name = str(route.get("target") or "")
    target = resolve_target(registry, target_name)
    authority = str(route.get("authority") or "")
    surfaces = target.get("authoritative_surfaces") or []
    if authority not in surfaces:
        raise ValueError(
            f"target {target_name!r} is not authoritative for {authority!r}"
        )
    if surface in (target.get("non_authoritative_surfaces") or []):
        raise ValueError(
            f"target {target_name!r} explicitly forbids surface {surface!r}"
        )
    return target_name, target, route


def build_remote_probe(target: dict[str, Any]) -> str:
    runtime_path = str(target["runtime_path"])
    checks = [f"test -d {shlex.quote(runtime_path)}"]
    for relative in target.get("required_directories") or []:
        child = f"{runtime_path}/{str(relative).strip('/')}"
        checks.append(f"test -d {shlex.quote(child)}")
    checks.extend(
        [
            "hostname",
            "date -u +%Y-%m-%dT%H:%M:%SZ",
            f"printf '%s\\n' {shlex.quote(runtime_path)}",
        ]
    )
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
    return {
        "ok": result.returncode == 0 and len(lines) >= 3,
        "target": target_name,
        "role": target.get("role"),
        "ssh_host": host,
        "runtime_path": target.get("runtime_path"),
        "remote_hostname": lines[-3] if len(lines) >= 3 else None,
        "checked_at_utc": lines[-2] if len(lines) >= 2 else None,
        "confirmed_runtime_path": lines[-1] if lines else None,
        "returncode": result.returncode,
        "error": result.stderr.strip() or None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify a canonical Polymeteo server and runtime path before diagnostics."
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--target", help="Canonical target name, e.g. server68.")
    selection.add_argument(
        "--surface",
        help="Authoritative report surface, e.g. daily_pnl or executor_health.",
    )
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
        route = None
        if args.surface:
            target_name, target, route = resolve_surface(registry, args.surface)
        else:
            target_name = str(args.target)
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
            "requested_surface": args.surface,
            "authority": route.get("authority") if route else None,
        }
    else:
        try:
            result = verify_target(
                target_name,
                target,
                timeout_seconds=max(1, int(args.timeout_seconds)),
            )
            result.update({
                "requested_surface": args.surface,
                "authority": route.get("authority") if route else None,
            })
        except (OSError, subprocess.TimeoutExpired) as exc:
            result = {
                "ok": False,
                "target": target_name,
                "ssh_host": target.get("ssh_host"),
                "runtime_path": target.get("runtime_path"),
                "requested_surface": args.surface,
                "error": str(exc),
            }

    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
