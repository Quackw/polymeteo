#!/usr/bin/env python3
"""Independent infrastructure dead-man monitor for Polymeteo.

The monitor has notification authority only.  It never imports the trading
runtime, changes risk, or submits an order.  Each VPS checks its own evidence
freshness, the peer's public SSH socket, and the configured Telegram route.
Repeated failures are deduplicated in a small local state file.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import socket
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


SCHEMA = "polymeteo_deadman_state_v1"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def stable_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        os.write(fd, encoded)
        os.fsync(fd)
    finally:
        os.close(fd)


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def credentials(env_path: Path) -> tuple[str, str]:
    values = load_env(env_path)
    token = (
        os.environ.get("TELEGRAM_BOT_TOKEN")
        or values.get("TELEGRAM_BOT_TOKEN")
        or values.get("POLYMETEO_TELEGRAM_BOT_TOKEN")
    )
    chat = (
        os.environ.get("TELEGRAM_CHAT_ID")
        or values.get("TELEGRAM_CHAT_ID")
        or values.get("POLYMETEO_TELEGRAM_CHAT_ID")
    )
    if not token or not chat:
        raise RuntimeError("configured project Telegram credentials are unavailable")
    return token, chat


def telegram_call(token: str, method: str, fields: dict[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=urllib.parse.urlencode(fields).encode(),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError(f"Telegram {method} rejected the request")
    return payload


def telegram_route_probe(env_path: Path) -> dict[str, Any]:
    try:
        token, chat = credentials(env_path)
        telegram_call(token, "getChat", {"chat_id": chat})
        return {"name": "telegram_route", "status": "PROVEN", "reason": None}
    except Exception as exc:  # noqa: BLE001 - boundary must become evidence
        return {
            "name": "telegram_route",
            "status": "BROKEN",
            "reason": f"{type(exc).__name__}:telegram_route_unavailable",
        }


def send_telegram(env_path: Path, text: str) -> dict[str, Any]:
    token, chat = credentials(env_path)
    return telegram_call(
        token,
        "sendMessage",
        {
            "chat_id": chat,
            "text": text,
            "disable_web_page_preview": "true",
        },
    )


def peer_probe(host: str, port: int, timeout: float) -> dict[str, Any]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
        return {
            "name": "peer_tcp",
            "status": "PROVEN",
            "peer": f"{host}:{port}",
            "reason": None,
        }
    except OSError as exc:
        return {
            "name": "peer_tcp",
            "status": "BROKEN",
            "peer": f"{host}:{port}",
            "reason": f"{type(exc).__name__}:peer_unreachable",
        }


def freshness_probe(path: Path, max_age_seconds: float, *, now: datetime) -> dict[str, Any]:
    row: dict[str, Any] = {
        "name": "file_freshness",
        "path": str(path),
        "max_age_seconds": max_age_seconds,
    }
    try:
        stat = path.stat()
    except OSError as exc:
        return {**row, "status": "BROKEN", "reason": f"{type(exc).__name__}:missing"}
    age = now.timestamp() - stat.st_mtime
    row["age_seconds"] = round(age, 3)
    if age < -300:
        return {**row, "status": "BROKEN", "reason": "file_timestamp_in_future"}
    if age > max_age_seconds:
        return {**row, "status": "BROKEN", "reason": "file_stale"}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {**row, "status": "BROKEN", "reason": f"{type(exc).__name__}:invalid_json"}
    if not isinstance(payload, dict):
        return {**row, "status": "BROKEN", "reason": "json_root_not_object"}
    return {**row, "status": "PROVEN", "reason": None}


def parse_watch(value: str) -> tuple[Path, float]:
    path_text, separator, age_text = value.rpartition(":")
    if not separator or not path_text:
        raise argparse.ArgumentTypeError("watch must be PATH:MAX_AGE_SECONDS")
    try:
        age = float(age_text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("watch max age must be numeric") from exc
    if age <= 0:
        raise argparse.ArgumentTypeError("watch max age must be positive")
    return Path(path_text), age


def parse_disk(value: str) -> tuple[Path, float, float]:
    parts = value.rsplit(":", 2)
    if len(parts) != 3 or not parts[0]:
        raise argparse.ArgumentTypeError(
            "disk must be PATH:WARNING_PERCENT:CRITICAL_PERCENT"
        )
    try:
        warning = float(parts[1])
        critical = float(parts[2])
    except ValueError as exc:
        raise argparse.ArgumentTypeError("disk thresholds must be numeric") from exc
    if not 0 < warning < critical <= 100:
        raise argparse.ArgumentTypeError(
            "disk thresholds must satisfy 0 < warning < critical <= 100"
        )
    return Path(parts[0]), warning, critical


def parse_disk_projection(value: str) -> tuple[Path, float, float, tuple[str, ...]]:
    parts = value.split(":", 3)
    if len(parts) != 4 or not parts[0] or not parts[3]:
        raise argparse.ArgumentTypeError(
            "disk projection must be "
            "PATH:WARNING_PERCENT:CRITICAL_PERCENT:GLOB[,GLOB...]"
        )
    try:
        warning = float(parts[1])
        critical = float(parts[2])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "disk projection thresholds must be numeric"
        ) from exc
    if not 0 < warning < critical <= 100:
        raise argparse.ArgumentTypeError(
            "disk projection thresholds must satisfy 0 < warning < critical <= 100"
        )
    patterns = tuple(item.strip() for item in parts[3].split(",") if item.strip())
    if not patterns:
        raise argparse.ArgumentTypeError("disk projection needs at least one glob")
    return Path(parts[0]), warning, critical, patterns


def disk_probe(path: Path, warning: float, critical: float) -> dict[str, Any]:
    row: dict[str, Any] = {
        "name": "disk_capacity",
        "path": str(path),
        "warning_percent": warning,
        "critical_percent": critical,
    }
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return {**row, "status": "BROKEN", "reason": f"{type(exc).__name__}:unavailable"}
    used_percent = round(usage.used / usage.total * 100.0, 3) if usage.total else 100.0
    row.update({
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": used_percent,
    })
    if used_percent >= critical:
        return {**row, "status": "BROKEN", "reason": "disk_capacity_critical"}
    if used_percent >= warning:
        return {**row, "status": "BROKEN", "reason": "disk_capacity_warning"}
    return {**row, "status": "PROVEN", "reason": None}


def disk_projection_probe(
    path: Path,
    warning: float,
    critical: float,
    patterns: tuple[str, ...],
    *,
    now: datetime,
) -> dict[str, Any]:
    """Project filesystem use at the next UTC day boundary.

    Only current-day append-only journals are included.  This intentionally
    underestimates total growth, so a warning is actionable but a green result
    is not used as trading or data-retention permission.
    """

    row: dict[str, Any] = {
        "name": "disk_capacity_projection",
        "path": str(path),
        "warning_percent": warning,
        "critical_percent": critical,
        "projection_boundary": "next_utc_midnight",
    }
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return {**row, "status": "BROKEN", "reason": f"{type(exc).__name__}:unavailable"}

    midnight = now.astimezone(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    elapsed = max(0.0, (now - midnight).total_seconds())
    remaining = max(0.0, ((midnight + timedelta(days=1)) - now).total_seconds())
    expanded_patterns = [
        pattern.replace("{date}", midnight.date().isoformat()) for pattern in patterns
    ]
    matched = sorted(
        {Path(item) for pattern in expanded_patterns for item in glob.glob(pattern)}
    )
    sizes: dict[str, int] = {}
    for item in matched:
        try:
            sizes[str(item)] = item.stat().st_size
        except OSError:
            continue
    current_bytes = sum(sizes.values())
    row.update(
        {
            "patterns": expanded_patterns,
            "matched_files": sizes,
            "matched_bytes": current_bytes,
            "elapsed_seconds": round(elapsed, 3),
            "remaining_seconds": round(remaining, 3),
            "current_used_bytes": usage.used,
            "current_used_percent": round(
                usage.used / usage.total * 100.0, 3
            ) if usage.total else 100.0,
        }
    )
    if not sizes:
        return {**row, "status": "BROKEN", "reason": "disk_projection_sources_missing"}
    if elapsed < 3600:
        return {**row, "status": "NO_EVIDENCE", "reason": "disk_projection_warmup"}

    bytes_per_second = current_bytes / elapsed
    projected_growth = round(bytes_per_second * remaining)
    projected_used = min(usage.total, usage.used + projected_growth)
    projected_percent = (
        round(projected_used / usage.total * 100.0, 3) if usage.total else 100.0
    )
    row.update(
        {
            "observed_growth_bytes_per_hour": round(bytes_per_second * 3600),
            "projected_additional_bytes": projected_growth,
            "projected_used_bytes": projected_used,
            "projected_free_bytes": max(0, usage.total - projected_used),
            "projected_used_percent": projected_percent,
            "projection_is_lower_bound": True,
        }
    )
    if projected_percent >= critical:
        return {
            **row,
            "status": "BROKEN",
            "reason": "disk_capacity_projected_critical",
        }
    if projected_percent >= warning:
        return {
            **row,
            "status": "BROKEN",
            "reason": "disk_capacity_projected_warning",
        }
    return {**row, "status": "PROVEN", "reason": None}


def alert_text(role: str, peer: str, failures: list[dict[str, Any]]) -> str:
    reasons = ", ".join(f"{row['name']}={row.get('reason') or row['status']}" for row in failures)
    return (
        "🚨 POLYMETEO DEAD-MAN: ИНФРАСТРУКТУРНЫЙ СБОЙ\n"
        f"Наблюдатель: сервер {role}; peer: {peer}.\n"
        f"Проверки: {reasons}.\n"
        "Это аварийное уведомление, не торговый сигнал. "
        "Live, orders и risk не включались."
    )


def recovery_text(role: str, peer: str) -> str:
    return (
        "✅ POLYMETEO DEAD-MAN: СВЯЗЬ ВОССТАНОВЛЕНА\n"
        f"Наблюдатель: сервер {role}; peer: {peer}.\n"
        "Локальная свежесть, peer TCP и Telegram route снова проходят. "
        "Live, orders и risk не изменялись."
    )


def test_text(role: str, peer: str) -> str:
    return (
        "🛡 POLYMETEO DEAD-MAN: ТЕСТ КАНАЛА\n"
        f"Независимый наблюдатель сервера {role} видит peer {peer}.\n"
        "Это единственный тест инфраструктурного канала, не торговый сигнал. "
        "Live, orders и risk выключены."
    )


def run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    checked_at = now_utc()
    previous = read_json(args.state)
    checks = [peer_probe(args.peer_host, args.peer_port, args.timeout)]
    checks.extend(freshness_probe(path, age, now=checked_at) for path, age in args.watch)
    checks.extend(
        disk_probe(path, warning, critical)
        for path, warning, critical in getattr(args, "disk", [])
    )
    checks.extend(
        disk_projection_probe(path, warning, critical, patterns, now=checked_at)
        for path, warning, critical, patterns in getattr(args, "disk_projection", [])
    )
    checks.append(telegram_route_probe(args.env_file))
    failures = [row for row in checks if row.get("status") != "PROVEN"]
    peer_label = f"{args.peer_host}:{args.peer_port}"

    prior_failures = int(previous.get("consecutive_failures") or 0)
    prior_successes = int(previous.get("consecutive_successes") or 0)
    alert_open = previous.get("alert_open") is True
    consecutive_failures = prior_failures + 1 if failures else 0
    consecutive_successes = 0 if failures else prior_successes + 1
    notification: dict[str, Any] | None = None
    delivery_error: str | None = None

    if args.test_delivery:
        if previous.get("test_delivery_sent") is True:
            delivery_error = "test_delivery_already_sent"
        elif failures:
            delivery_error = "test_delivery_blocked_by_failed_checks"
        else:
            try:
                response = send_telegram(args.env_file, test_text(args.role, peer_label))
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {"kind": "test", "message_id": result.get("message_id")}
            except Exception as exc:  # noqa: BLE001
                delivery_error = f"{type(exc).__name__}:test_delivery_failed"
    elif failures and not alert_open and consecutive_failures >= args.failure_threshold:
        if args.send and not any(row["name"] == "telegram_route" for row in failures):
            try:
                response = send_telegram(args.env_file, alert_text(args.role, peer_label, failures))
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {"kind": "failure", "message_id": result.get("message_id")}
                alert_open = True
            except Exception as exc:  # noqa: BLE001
                delivery_error = f"{type(exc).__name__}:failure_delivery_failed"
        elif args.send:
            delivery_error = "telegram_route_unavailable"
        else:
            notification = {"kind": "failure_preview", "message_id": None}
    elif not failures and alert_open and consecutive_successes >= args.recovery_threshold:
        if args.send:
            try:
                response = send_telegram(args.env_file, recovery_text(args.role, peer_label))
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {"kind": "recovery", "message_id": result.get("message_id")}
                alert_open = False
            except Exception as exc:  # noqa: BLE001
                delivery_error = f"{type(exc).__name__}:recovery_delivery_failed"
        else:
            notification = {"kind": "recovery_preview", "message_id": None}

    payload = {
        "schema_version": SCHEMA,
        "checked_at_utc": checked_at.replace(microsecond=0).isoformat(),
        "role": args.role,
        "peer": peer_label,
        "status": "BROKEN" if failures else "PROVEN",
        "checks": checks,
        "consecutive_failures": consecutive_failures,
        "consecutive_successes": consecutive_successes,
        "failure_threshold": args.failure_threshold,
        "recovery_threshold": args.recovery_threshold,
        "alert_open": alert_open,
        "notification": notification,
        "delivery_error": delivery_error,
        "failure_signature": stable_hash(failures) if failures else None,
        "test_delivery_sent": previous.get("test_delivery_sent") is True
        or (notification or {}).get("kind") == "test",
        "safety": {
            "notification_only": True,
            "paper_shadow_only": True,
            "live_changed": False,
            "orders_sent": False,
            "risk_changed": False,
            "telegram_trade_actions": False,
        },
    }
    atomic_json(args.state, payload)
    append_jsonl(
        args.journal,
        {
            "checked_at_utc": payload["checked_at_utc"],
            "role": args.role,
            "peer": peer_label,
            "status": payload["status"],
            "failure_signature": payload["failure_signature"],
            "notification": notification,
            "delivery_error": delivery_error,
            "safety": payload["safety"],
        },
    )
    if delivery_error:
        return payload, 3
    if failures and consecutive_failures >= args.failure_threshold:
        return payload, 2
    return payload, 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--role", required=True, choices=("68", "174"))
    result.add_argument("--peer-host", required=True)
    result.add_argument("--peer-port", type=int, default=22)
    result.add_argument("--timeout", type=float, default=5.0)
    result.add_argument("--watch", action="append", type=parse_watch, default=[])
    result.add_argument("--disk", action="append", type=parse_disk, default=[])
    result.add_argument(
        "--disk-projection",
        action="append",
        type=parse_disk_projection,
        default=[],
    )
    result.add_argument("--state", type=Path, required=True)
    result.add_argument("--journal", type=Path, required=True)
    result.add_argument("--env-file", type=Path, default=Path("/opt/polymeteo_executor/.env"))
    result.add_argument("--failure-threshold", type=int, default=3)
    result.add_argument("--recovery-threshold", type=int, default=2)
    result.add_argument("--send", action="store_true")
    result.add_argument("--test-delivery", action="store_true")
    return result


def main() -> int:
    args = parser().parse_args()
    if args.failure_threshold < 1 or args.recovery_threshold < 1:
        raise SystemExit("thresholds must be positive")
    payload, return_code = run(args)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return return_code


if __name__ == "__main__":
    sys.exit(main())
