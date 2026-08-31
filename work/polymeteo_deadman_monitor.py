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
import hmac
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
NON_PAGEABLE_REASONS = {"disk_projection_warmup"}
SEVERITY_RANK = {"warning": 1, "critical": 2}
DELIVERY_GUARD_SCHEMA = "polymeteo_deadman_delivery_guard_v1"
STATE_INTEGRITY_SCHEMA = "polymeteo_deadman_state_integrity_sha256_v1"
MODERN_STATE_FIELDS = {
    "active_incidents",
    "delivery_guards",
    "delivery_semantics",
    "delivery_unknown",
    "non_pageable_checks",
    "notification_quarantine",
    "state_integrity",
}


class TelegramPreSendError(RuntimeError):
    """A failure known to have happened before an HTTP send was attempted."""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_utc(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def iso_now() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def stable_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_state(path: Path) -> tuple[dict[str, Any], str | None, bool]:
    """Load the durable monitor state without confusing absence with damage.

    A missing file is the normal first-install state.  Once a file exists,
    unreadable or malformed content means the delivery memory cannot be
    trusted and callers must quarantine notification delivery.
    """

    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, None, False
    except OSError as exc:
        return {}, f"{type(exc).__name__}:state_unreadable", True
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}, "state_invalid_json", True
    if not isinstance(value, dict):
        return {}, "state_root_not_object", True
    return value, None, True


def state_integrity_material(value: dict[str, Any]) -> dict[str, Any]:
    """Return the canonical state covered by the durable integrity digest."""

    return {key: item for key, item in value.items() if key != "state_integrity"}


def seal_state(value: dict[str, Any]) -> dict[str, Any]:
    """Bind all notification and dedupe state to one canonical SHA-256 digest."""

    sealed = dict(value)
    sealed["state_integrity"] = {
        "schema_version": STATE_INTEGRITY_SCHEMA,
        "algorithm": "sha256",
        "digest": stable_hash(state_integrity_material(sealed)),
    }
    return sealed


def is_nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def is_optional_string(value: Any) -> bool:
    return value is None or isinstance(value, str)


def validate_checks(value: Any) -> str | None:
    if not isinstance(value, list):
        return "checks_not_list"
    if any(not isinstance(row, dict) for row in value):
        return "check_not_object"
    return None


def validate_active_incidents(value: Any) -> str | None:
    if not isinstance(value, dict):
        return "active_incidents_not_object"
    for key, record in value.items():
        if not isinstance(key, str) or not key or not isinstance(record, dict):
            return "active_incident_invalid"
        if record.get("key") != key:
            return "active_incident_key_mismatch"
        if record.get("severity") not in SEVERITY_RANK:
            return "active_incident_severity_invalid"
        notified_severity = record.get("notified_severity")
        if notified_severity is not None and notified_severity not in SEVERITY_RANK:
            return "active_incident_notified_severity_invalid"
        for field in ("name", "scope", "reason_family"):
            if not isinstance(record.get(field), str) or not record.get(field):
                return f"active_incident_{field}_invalid"
        for field in ("consecutive_failures", "severity_consecutive_failures"):
            if not is_nonnegative_int(record.get(field)):
                return f"active_incident_{field}_invalid"
        if not is_optional_string(record.get("notified_at_utc")):
            return "active_incident_notified_at_invalid"
        delivery_status = record.get("delivery_status")
        if delivery_status is not None and delivery_status != "delivery_unknown":
            return "active_incident_delivery_status_invalid"
        attempted_severity = record.get("attempted_severity")
        if attempted_severity is not None and attempted_severity not in SEVERITY_RANK:
            return "active_incident_attempted_severity_invalid"
    return None


def validate_notification_quarantine(value: Any) -> str | None:
    if not isinstance(value, dict):
        return "notification_quarantine_not_object"
    if not isinstance(value.get("active"), bool):
        return "notification_quarantine_active_invalid"
    if not is_nonnegative_int(value.get("clean_cycles")):
        return "notification_quarantine_count_invalid"
    for field in (
        "reason",
        "integrity_detail",
        "detected_at_utc",
        "released_at_utc",
    ):
        if not is_optional_string(value.get(field)):
            return f"notification_quarantine_{field}_invalid"
    return None


def validate_legacy_state(value: dict[str, Any]) -> str | None:
    """Accept only the exact pre-integrity shape used by the v1 migration."""

    if value.get("schema_version") != SCHEMA:
        return "legacy_state_schema_mismatch"
    if MODERN_STATE_FIELDS.intersection(value):
        return "state_integrity_missing"
    if not isinstance(value.get("alert_open"), bool):
        return "legacy_alert_open_invalid"
    for field in ("consecutive_failures", "consecutive_successes"):
        if not is_nonnegative_int(value.get(field)):
            return f"legacy_{field}_invalid"
    checks_error = validate_checks(value.get("checks"))
    if checks_error:
        return f"legacy_{checks_error}"
    if "test_delivery_sent" in value and not isinstance(
        value.get("test_delivery_sent"), bool
    ):
        return "legacy_test_delivery_sent_invalid"
    if "failure_signature" in value and not is_optional_string(
        value.get("failure_signature")
    ):
        return "legacy_failure_signature_invalid"
    return None


def validate_signed_state(value: dict[str, Any]) -> str | None:
    if value.get("schema_version") != SCHEMA:
        return "state_schema_mismatch"
    if not isinstance(value.get("alert_open"), bool):
        return "alert_open_invalid"
    for field in ("consecutive_failures", "consecutive_successes"):
        if not is_nonnegative_int(value.get(field)):
            return f"{field}_invalid"
    for field in ("failure_threshold", "recovery_threshold"):
        threshold = value.get(field)
        if not is_nonnegative_int(threshold) or threshold < 1:
            return f"{field}_invalid"
    checks_error = validate_checks(value.get("checks"))
    if checks_error:
        return checks_error
    incidents_error = validate_active_incidents(value.get("active_incidents"))
    if incidents_error:
        return incidents_error
    quarantine_error = validate_notification_quarantine(
        value.get("notification_quarantine")
    )
    if quarantine_error:
        return quarantine_error
    if not isinstance(value.get("test_delivery_sent"), bool):
        return "test_delivery_sent_invalid"
    if not is_optional_string(value.get("failure_signature")):
        return "failure_signature_invalid"
    return None


def validate_state_integrity(
    value: dict[str, Any], *, state_exists: bool
) -> tuple[str | None, bool]:
    """Validate a signed state, or narrowly recognize the pre-digest legacy v1."""

    if not state_exists:
        return None, False
    envelope = value.get("state_integrity")
    if envelope is None:
        legacy_error = validate_legacy_state(value)
        return legacy_error, legacy_error is None
    if not isinstance(envelope, dict):
        return "state_integrity_not_object", False
    if envelope.get("schema_version") != STATE_INTEGRITY_SCHEMA:
        return "state_integrity_schema_mismatch", False
    if envelope.get("algorithm") != "sha256":
        return "state_integrity_algorithm_mismatch", False
    digest = envelope.get("digest")
    if not isinstance(digest, str) or len(digest) != 64:
        return "state_integrity_digest_invalid", False
    expected = stable_hash(state_integrity_material(value))
    if not hmac.compare_digest(digest, expected):
        return "state_integrity_mismatch", False
    return validate_signed_state(value), False


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    encoded = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        with incoming.open("w", encoding="utf-8") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(incoming, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        incoming.unlink(missing_ok=True)
        raise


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
    try:
        token, chat = credentials(env_path)
    except Exception as exc:  # no HTTP request exists yet
        raise TelegramPreSendError(
            f"{type(exc).__name__}:telegram_credentials_unavailable"
        ) from exc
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
    prior_anchor: dict[str, Any] | None = None,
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
        "pattern_templates": list(patterns),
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

    current_sample = {
        "sampled_at_utc": now.astimezone(timezone.utc).isoformat(),
        "utc_date": midnight.date().isoformat(),
        "matched_bytes": current_bytes,
    }
    anchor = prior_anchor if isinstance(prior_anchor, dict) else {}
    anchor_time = parse_utc(anchor.get("sampled_at_utc"))
    anchor_date = str(anchor.get("utc_date") or "")
    anchor_bytes = anchor.get("matched_bytes")
    try:
        anchor_bytes = int(anchor_bytes)
    except (TypeError, ValueError):
        anchor_bytes = None
    anchor_rate = anchor.get("recent_growth_bytes_per_hour")
    try:
        anchor_rate = float(anchor_rate)
    except (TypeError, ValueError):
        anchor_rate = None
    sample_elapsed = (
        (now - anchor_time).total_seconds()
        if anchor_time is not None and anchor_time <= now else -1.0
    )
    recent_window_proven = bool(
        anchor_date == midnight.date().isoformat()
        and anchor_bytes is not None
        and anchor_bytes >= 0
        and sample_elapsed >= 300.0
    )
    if recent_window_proven:
        observed_growth = max(0, current_bytes - anchor_bytes)
        bytes_per_second = observed_growth / sample_elapsed
        current_sample["recent_growth_bytes_per_hour"] = round(
            bytes_per_second * 3600
        )
        sample_anchor = current_sample
        rate_basis = "recent_sample_window"
    elif (
        anchor_date == midnight.date().isoformat()
        and anchor_bytes is not None
        and anchor_bytes >= 0
        and anchor_rate is not None
        and anchor_rate >= 0
        and 0.0 <= sample_elapsed < 300.0
    ):
        bytes_per_second = anchor_rate / 3600.0
        sample_anchor = anchor
        rate_basis = "recent_sample_window_carried"
    else:
        bytes_per_second = current_bytes / elapsed
        sample_anchor = (
            anchor
            if anchor_date == midnight.date().isoformat()
            and anchor_bytes is not None
            and anchor_bytes >= 0
            and 0.0 <= sample_elapsed < 300.0
            else current_sample
        )
        rate_basis = "utc_day_average_pending_recent_window"
    projected_growth = round(bytes_per_second * remaining)
    projected_used = min(usage.total, usage.used + projected_growth)
    projected_percent = (
        round(projected_used / usage.total * 100.0, 3) if usage.total else 100.0
    )
    row.update(
        {
            "observed_growth_bytes_per_hour": round(bytes_per_second * 3600),
            "rate_basis": rate_basis,
            "sample_window_seconds": (
                round(sample_elapsed, 3) if recent_window_proven else None
            ),
            "sample_anchor": sample_anchor,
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


def is_non_pageable_check(row: dict[str, Any]) -> bool:
    """Return true for an expected evidence gap that must not page an operator.

    The projection has no causal rate during the first hour of a new UTC day.
    The independent current-capacity probe still runs and remains pageable, so
    suppressing this one warm-up row does not hide an actually full disk.
    """

    return bool(
        row.get("status") == "NO_EVIDENCE"
        and str(row.get("reason") or "") in NON_PAGEABLE_REASONS
    )


def incident_severity(row: dict[str, Any]) -> str:
    reason = str(row.get("reason") or "")
    return "warning" if reason.endswith("_warning") else "critical"


def incident_reason_family(row: dict[str, Any]) -> str:
    """Collapse warning/critical levels without collapsing different faults."""

    reason = str(row.get("reason") or row.get("status") or "unknown")
    if str(row.get("name") or "") in {
        "disk_capacity",
        "disk_capacity_projection",
    }:
        for suffix in ("_warning", "_critical"):
            if reason.endswith(suffix):
                return reason[: -len(suffix)]
    return reason


def semantic_incident(row: dict[str, Any]) -> dict[str, Any]:
    """Build a stable incident identity without ages, bytes, or percentages."""

    name = str(row.get("name") or "unknown")
    scope = str(row.get("path") or row.get("peer") or "global")
    family = incident_reason_family(row)
    identity = {"name": name, "scope": scope, "reason_family": family}
    return {
        **identity,
        "key": stable_hash(identity),
        "severity": incident_severity(row),
    }


def semantic_incident_map(
    failures: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Keep one highest-severity row for each semantic incident."""

    incidents: dict[str, dict[str, Any]] = {}
    for row in failures:
        incident = semantic_incident(row)
        key = incident["key"]
        current = incidents.get(key)
        if current is None or SEVERITY_RANK[incident["severity"]] > SEVERITY_RANK[
            current["severity"]
        ]:
            incidents[key] = {**incident, "source_row": row}
    return incidents


def semantic_failure_signature(failures: list[dict[str, Any]]) -> str | None:
    incidents = semantic_incident_map(failures)
    if not incidents:
        return None
    material = [
        {
            key: value
            for key, value in incidents[incident_key].items()
            if key != "source_row"
        }
        for incident_key in sorted(incidents)
    ]
    return stable_hash(material)


def failures_from_checks(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [
        row
        for row in value
        if isinstance(row, dict)
        and row.get("status") != "PROVEN"
        and not is_non_pageable_check(row)
    ]


def failure_delivery_event(
    incident_key: str,
    severity: str,
    change: str,
) -> dict[str, str]:
    identity = {
        "kind": "failure",
        "incident_key": incident_key,
        "severity": severity,
    }
    return {
        **identity,
        "change": change,
        "event_key": stable_hash(identity),
    }


def delivery_card_key(kind: str, event_keys: list[str]) -> str:
    return stable_hash({"kind": kind, "event_keys": sorted(event_keys)})


def load_delivery_guards(
    previous: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    envelope = previous.get("delivery_guards")
    # States written before delivery guards existed are a supported migration
    # input.  A present but malformed envelope is different: silently dropping
    # it could replay an ambiguously delivered Telegram card.
    if envelope is None:
        return {}, None
    if not isinstance(envelope, dict):
        return {}, "delivery_guards_not_object"
    if envelope.get("schema_version") != DELIVERY_GUARD_SCHEMA:
        return {}, "delivery_guards_schema_mismatch"
    records = envelope.get("records")
    if not isinstance(records, dict):
        return {}, "delivery_guards_records_not_object"
    validated: dict[str, dict[str, Any]] = {}
    for key, value in records.items():
        if not isinstance(value, dict):
            return {}, "delivery_guard_record_not_object"
        kind = value.get("kind")
        status = value.get("status")
        events = value.get("events")
        if kind not in {"failure", "recovery", "test"}:
            return {}, "delivery_guard_kind_invalid"
        if status not in {"attempting", "delivery_unknown"}:
            return {}, "delivery_guard_status_invalid"
        if not isinstance(events, list) or not events:
            return {}, "delivery_guard_events_invalid"
        if any(
            not isinstance(event, dict)
            or not isinstance(event.get("event_key"), str)
            or not event.get("event_key")
            for event in events
        ):
            return {}, "delivery_guard_event_invalid"
        validated[str(key)] = dict(value)
    return validated, None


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
    checked_at_iso = checked_at.replace(microsecond=0).isoformat()
    previous, read_error, state_exists = read_state(args.state)
    state_integrity_error: str | None = None
    if read_error is None:
        state_integrity_error, _legacy_state = validate_state_integrity(
            previous,
            state_exists=state_exists,
        )
    delivery_guards, guard_integrity_error = (
        load_delivery_guards(previous)
        if read_error is None and state_integrity_error is None
        else ({}, None)
    )
    integrity_detail = read_error or state_integrity_error or guard_integrity_error
    if integrity_detail:
        # Nothing inside a damaged state is trusted.  Persist a fresh signed
        # quarantine below, but never coerce corrupt counters/incidents first.
        previous = {}
        delivery_guards = {}
    previous_quarantine_value = previous.get("notification_quarantine")
    previous_quarantine = (
        previous_quarantine_value
        if isinstance(previous_quarantine_value, dict)
        else {}
    )
    if previous_quarantine_value is not None and not isinstance(
        previous_quarantine_value, dict
    ):
        integrity_detail = integrity_detail or "notification_quarantine_not_object"
    quarantine_active_value = previous_quarantine.get("active")
    if quarantine_active_value is not None and not isinstance(
        quarantine_active_value, bool
    ):
        integrity_detail = integrity_detail or "notification_quarantine_active_invalid"
    quarantine_was_active = previous_quarantine.get("active") is True
    raw_quarantine_clean_cycles = previous_quarantine.get("clean_cycles", 0)
    if (
        not isinstance(raw_quarantine_clean_cycles, int)
        or isinstance(raw_quarantine_clean_cycles, bool)
        or raw_quarantine_clean_cycles < 0
    ):
        integrity_detail = integrity_detail or "notification_quarantine_count_invalid"
        raw_quarantine_clean_cycles = 0
    checks = [peer_probe(args.peer_host, args.peer_port, args.timeout)]
    checks.extend(freshness_probe(path, age, now=checked_at) for path, age in args.watch)
    checks.extend(
        disk_probe(path, warning, critical)
        for path, warning, critical in getattr(args, "disk", [])
    )
    previous_checks = previous.get("checks")
    previous_checks = previous_checks if isinstance(previous_checks, list) else []
    for path, warning, critical, patterns in getattr(args, "disk_projection", []):
        prior_anchor = None
        for previous_check in previous_checks:
            if not isinstance(previous_check, dict):
                continue
            if (
                previous_check.get("name") == "disk_capacity_projection"
                and str(previous_check.get("path") or "") == str(path)
                and (
                    previous_check.get("pattern_templates") is None
                    or previous_check.get("pattern_templates") == list(patterns)
                )
            ):
                prior_anchor = previous_check.get("sample_anchor")
                break
        checks.append(
            disk_projection_probe(
                path,
                warning,
                critical,
                patterns,
                now=checked_at,
                prior_anchor=(
                    prior_anchor if isinstance(prior_anchor, dict) else None
                ),
            )
        )
    local_only = getattr(args, "local_only", False) is True
    if not local_only:
        checks.append(telegram_route_probe(args.env_file))
    non_pageable_checks = [row for row in checks if is_non_pageable_check(row)]
    probe_failures = [
        row
        for row in checks
        if row.get("status") != "PROVEN" and not is_non_pageable_check(row)
    ]
    quarantine_cycle = bool(integrity_detail or quarantine_was_active)
    prior_quarantine_clean_cycles = raw_quarantine_clean_cycles
    quarantine_clean_cycles = (
        0
        if probe_failures
        else prior_quarantine_clean_cycles + 1
    )
    # A newly detected corruption is always persisted for at least this run.
    # A pre-existing quarantine is released only after the configured number
    # of clean probe cycles, and the release cycle itself never sends.
    quarantine_released = bool(
        quarantine_was_active
        and not integrity_detail
        and not probe_failures
        and quarantine_clean_cycles >= args.recovery_threshold
    )
    quarantine_active = quarantine_cycle and not quarantine_released
    quarantine_detail = str(
        integrity_detail
        or previous_quarantine.get("integrity_detail")
        or "delivery_guard_integrity"
    )
    if quarantine_active:
        checks.append(
            {
                "name": "delivery_guard_integrity",
                "status": "BROKEN",
                "reason": "delivery_guard_integrity",
                "integrity_detail": quarantine_detail,
            }
        )
    failures = [
        row
        for row in checks
        if row.get("status") != "PROVEN" and not is_non_pageable_check(row)
    ]
    current_incidents = semantic_incident_map(failures)
    peer_label = f"{args.peer_host}:{args.peer_port}"

    prior_failures = int(previous.get("consecutive_failures") or 0)
    prior_successes = int(previous.get("consecutive_successes") or 0)
    alert_open = previous.get("alert_open") is True
    if quarantine_released:
        # The old delivery lifecycle is intentionally abandoned after a clean
        # quarantine reset.  This prevents a false recovery while allowing a
        # genuinely future incident to arm a fresh card.
        alert_open = False
        delivery_guards.clear()
    consecutive_failures = prior_failures + 1 if failures else 0
    consecutive_successes = 0 if failures else prior_successes + 1
    notification: dict[str, Any] | None = None
    delivery_error: str | None = None
    previous_incidents_value = previous.get("active_incidents")
    previous_incidents = (
        previous_incidents_value
        if isinstance(previous_incidents_value, dict)
        else {}
    )
    # A v1 state written before per-incident tracking still contains the exact
    # previous checks.  Reconstruct only those prior incidents: adopting all
    # *current* failures would silently swallow a new fault or an escalation
    # that first appeared during rollout.
    legacy_incidents = semantic_incident_map(
        failures_from_checks(previous.get("checks"))
    ) if not isinstance(previous_incidents_value, dict) else {}
    legacy_count = max(1, int(previous.get("consecutive_failures") or 0))
    active_incidents: dict[str, dict[str, Any]] = {}
    raw_eligible_incidents: list[dict[str, Any]] = []
    for key, current in current_incidents.items():
        prior_value = previous_incidents.get(key)
        prior = prior_value if isinstance(prior_value, dict) else {}
        legacy_prior = legacy_incidents.get(key)
        if not prior and isinstance(legacy_prior, dict):
            legacy_severity = str(legacy_prior.get("severity") or "critical")
            prior = {
                "severity": legacy_severity,
                "consecutive_failures": legacy_count,
                "severity_consecutive_failures": legacy_count,
                "notified_severity": legacy_severity if alert_open else None,
                "notified_at_utc": previous.get("checked_at_utc"),
            }
        severity = str(current["severity"])
        prior_severity = str(prior.get("severity") or "")
        consecutive = int(prior.get("consecutive_failures") or 0) + 1
        severity_consecutive = (
            int(prior.get("severity_consecutive_failures") or 0) + 1
            if prior_severity == severity
            else 1
        )
        notified_severity = str(prior.get("notified_severity") or "")
        incident_state = {
            "key": key,
            "name": current["name"],
            "scope": current["scope"],
            "reason_family": current["reason_family"],
            "severity": severity,
            "consecutive_failures": consecutive,
            "severity_consecutive_failures": severity_consecutive,
            "notified_severity": notified_severity or None,
            "notified_at_utc": prior.get("notified_at_utc"),
        }
        active_incidents[key] = incident_state
        notified_rank = SEVERITY_RANK.get(notified_severity, 0)
        current_rank = SEVERITY_RANK[severity]
        if (
            severity_consecutive >= args.failure_threshold
            and current_rank > notified_rank
        ):
            raw_eligible_incidents.append({
                "key": key,
                "change": "escalation" if notified_rank else "new_incident",
                "previous_severity": notified_severity or None,
                "severity": severity,
                "source_row": current["source_row"],
            })

    current_failure_event_keys = {
        failure_delivery_event(key, str(value["severity"]), "current")["event_key"]
        for key, value in active_incidents.items()
    }
    transitioned_unknown = False
    for card_key, record in list(delivery_guards.items()):
        kind = str(record.get("kind") or "")
        status = str(record.get("status") or "")
        if status == "attempting":
            record["status"] = "delivery_unknown"
            record["last_error"] = "process_stopped_after_durable_attempt_record"
            transitioned_unknown = True
        if kind == "failure":
            events = record.get("events")
            if not isinstance(events, list):
                delivery_guards.pop(card_key, None)
                continue
            current_events = [
                dict(event)
                for event in events
                if isinstance(event, dict)
                and str(event.get("event_key") or "") in current_failure_event_keys
            ]
            if not current_events:
                delivery_guards.pop(card_key, None)
                continue
            record["events"] = current_events
        elif kind == "recovery":
            if failures or not alert_open:
                delivery_guards.pop(card_key, None)
        elif kind != "test":
            delivery_guards.pop(card_key, None)

    guarded_failure_event_keys = {
        str(event.get("event_key") or "")
        for record in delivery_guards.values()
        if record.get("kind") == "failure"
        and record.get("status") == "delivery_unknown"
        for event in record.get("events", [])
        if isinstance(event, dict)
    }
    eligible_incidents: list[dict[str, Any]] = []
    for row in raw_eligible_incidents:
        event = failure_delivery_event(row["key"], row["severity"], row["change"])
        if event["event_key"] in guarded_failure_event_keys:
            active_incidents[row["key"]]["delivery_status"] = "delivery_unknown"
            active_incidents[row["key"]]["attempted_severity"] = row["severity"]
            continue
        eligible_incidents.append({**row, "delivery_event": event})

    active_unknown_guards = [
        {"card_key": key, **record}
        for key, record in delivery_guards.items()
        if record.get("status") == "delivery_unknown"
        and (
            record.get("kind") == "failure"
            or (record.get("kind") == "recovery" and not failures and alert_open)
            or (record.get("kind") == "test" and args.test_delivery)
        )
    ]
    if transitioned_unknown or active_unknown_guards:
        delivery_error = "telegram_delivery_unknown_no_retry"
    if any(row.get("kind") == "failure" for row in active_unknown_guards):
        # The card may have reached the operator.  Keep the alert lifecycle open
        # so a later recovery is still emitted, while never retrying that card.
        alert_open = True

    def has_relevant_unknown_guard() -> bool:
        return any(
            record.get("status") == "delivery_unknown"
            and (
                record.get("kind") == "failure"
                or (record.get("kind") == "recovery" and not failures and alert_open)
                or (record.get("kind") == "test" and args.test_delivery)
            )
            for record in delivery_guards.values()
        )

    safety = {
        "notification_only": True,
        "paper_shadow_only": True,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
        "telegram_trade_actions": False,
    }

    def payload_value() -> dict[str, Any]:
        unknown = [
            {
                "card_key": key,
                "kind": record.get("kind"),
                "status": record.get("status"),
                "attempted_at_utc": record.get("attempted_at_utc"),
                "last_error": record.get("last_error"),
                "events": record.get("events", []),
            }
            for key, record in sorted(delivery_guards.items())
            if record.get("status") == "delivery_unknown"
        ]
        return seal_state({
            "schema_version": SCHEMA,
            "checked_at_utc": checked_at_iso,
            "role": args.role,
            "peer": peer_label,
            "status": "BROKEN" if failures else "PROVEN",
            "checks": checks,
            "non_pageable_checks": non_pageable_checks,
            "consecutive_failures": consecutive_failures,
            "consecutive_successes": consecutive_successes,
            "failure_threshold": args.failure_threshold,
            "recovery_threshold": args.recovery_threshold,
            "alert_open": alert_open,
            "active_incidents": active_incidents,
            "notification": notification,
            "delivery_error": delivery_error,
            "delivery_guards": {
                "schema_version": DELIVERY_GUARD_SCHEMA,
                "records": delivery_guards,
            },
            "delivery_unknown": unknown,
            "notification_quarantine": {
                "active": quarantine_active,
                "reason": (
                    "delivery_guard_integrity"
                    if quarantine_cycle
                    else None
                ),
                "integrity_detail": (
                    quarantine_detail
                    if quarantine_cycle
                    else None
                ),
                "detected_at_utc": (
                    checked_at_iso
                    if integrity_detail
                    else previous_quarantine.get("detected_at_utc")
                ),
                "clean_cycles": (
                    quarantine_clean_cycles
                    if quarantine_cycle
                    else 0
                ),
                "released_at_utc": (
                    checked_at_iso
                    if quarantine_released
                    else previous_quarantine.get("released_at_utc")
                ),
            },
            "delivery_semantics": {
                "mode": "durable_at_most_once_after_http_attempt",
                "telegram_acceptance_proven_when": "telegram_response_contains_success",
                "recipient_receipt_proven": False,
                "unknown_outcome_is_not_retried": True,
            },
            "failure_signature": semantic_failure_signature(failures),
            "test_delivery_sent": previous.get("test_delivery_sent") is True
            or (notification or {}).get("kind") == "test",
            "safety": safety,
        })

    def arm_delivery(kind: str, events: list[dict[str, Any]]) -> str:
        event_keys = [str(event["event_key"]) for event in events]
        card_key = delivery_card_key(kind, event_keys)
        delivery_guards[card_key] = {
            "kind": kind,
            "status": "attempting",
            "attempted_at_utc": checked_at_iso,
            "events": events,
        }
        # This durable write happens before the external side effect.  If the
        # process stops afterwards, the next run treats the outcome as unknown
        # and does not repeat the same card.
        atomic_json(args.state, payload_value())
        return card_key

    if quarantine_cycle:
        # No notification, recovery, or test card may cross the external
        # boundary while durable dedupe memory is untrustworthy.  The release
        # cycle is also quiet, so it cannot manufacture a false recovery.
        delivery_error = "delivery_guard_integrity" if quarantine_active else None
    elif args.test_delivery:
        test_event = {
            "event_key": stable_hash(
                {"kind": "test", "role": args.role, "peer": peer_label}
            )
        }
        guarded_test = any(
            record.get("kind") == "test"
            and record.get("status") == "delivery_unknown"
            and any(
                isinstance(event, dict)
                and event.get("event_key") == test_event["event_key"]
                for event in record.get("events", [])
            )
            for record in delivery_guards.values()
        )
        if guarded_test:
            delivery_error = "test_delivery_unknown_no_retry"
        elif previous.get("test_delivery_sent") is True:
            delivery_error = "test_delivery_already_sent"
        elif failures:
            delivery_error = "test_delivery_blocked_by_failed_checks"
        else:
            card_key = arm_delivery("test", [test_event])
            try:
                response = send_telegram(args.env_file, test_text(args.role, peer_label))
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {"kind": "test", "message_id": result.get("message_id")}
                delivery_guards.pop(card_key, None)
                delivery_error = (
                    "telegram_delivery_unknown_no_retry"
                    if has_relevant_unknown_guard()
                    else None
                )
            except TelegramPreSendError as exc:
                delivery_guards.pop(card_key, None)
                delivery_error = f"{type(exc).__name__}:test_pre_send_failed"
            except Exception as exc:  # external outcome may be ambiguous
                delivery_guards[card_key].update(
                    status="delivery_unknown",
                    last_error=f"{type(exc).__name__}:test_delivery_unknown",
                )
                delivery_error = "telegram_delivery_unknown_no_retry"
    elif eligible_incidents:
        eligible_rows = [row["source_row"] for row in eligible_incidents]
        notification_kind = "failure_update" if alert_open else "failure"
        if local_only:
            alert_open = True
            notification = {
                "kind": "local_failure_update" if notification_kind == "failure_update" else "local_failure",
                "message_id": None,
                "delivery_channel": "local_journal",
                "incident_keys": [row["key"] for row in eligible_incidents],
                "changes": [row["change"] for row in eligible_incidents],
            }
            for row in eligible_incidents:
                incident_state = active_incidents[row["key"]]
                incident_state["notified_severity"] = row["severity"]
                incident_state["notified_at_utc"] = checked_at_iso
        elif args.send and not any(row["name"] == "telegram_route" for row in failures):
            events = [row["delivery_event"] for row in eligible_incidents]
            alert_open_before_attempt = alert_open
            alert_open = True
            card_key = arm_delivery("failure", events)
            try:
                response = send_telegram(
                    args.env_file,
                    alert_text(args.role, peer_label, eligible_rows),
                )
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {
                    "kind": notification_kind,
                    "message_id": result.get("message_id"),
                    "incident_keys": [row["key"] for row in eligible_incidents],
                    "changes": [row["change"] for row in eligible_incidents],
                }
                delivery_guards.pop(card_key, None)
                delivery_error = (
                    "telegram_delivery_unknown_no_retry"
                    if has_relevant_unknown_guard()
                    else None
                )
                for row in eligible_incidents:
                    incident_state = active_incidents[row["key"]]
                    incident_state["notified_severity"] = row["severity"]
                    incident_state["notified_at_utc"] = checked_at_iso
            except TelegramPreSendError as exc:
                delivery_guards.pop(card_key, None)
                alert_open = alert_open_before_attempt
                delivery_error = f"{type(exc).__name__}:failure_pre_send_failed"
            except Exception as exc:  # acceptance is unknowable after an HTTP attempt
                delivery_guards[card_key].update(
                    status="delivery_unknown",
                    last_error=f"{type(exc).__name__}:failure_delivery_unknown",
                )
                delivery_error = "telegram_delivery_unknown_no_retry"
                for row in eligible_incidents:
                    incident_state = active_incidents[row["key"]]
                    incident_state["delivery_status"] = "delivery_unknown"
                    incident_state["attempted_severity"] = row["severity"]
        elif args.send:
            delivery_error = "telegram_route_unavailable"
        else:
            notification = {
                "kind": "failure_preview",
                "message_id": None,
                "incident_keys": [row["key"] for row in eligible_incidents],
                "changes": [row["change"] for row in eligible_incidents],
            }
    elif not failures and alert_open and consecutive_successes >= args.recovery_threshold:
        existing_recovery = next(
            (
                (key, record)
                for key, record in delivery_guards.items()
                if record.get("kind") == "recovery"
                and record.get("status") == "delivery_unknown"
            ),
            None,
        )
        if existing_recovery:
            delivery_error = "recovery_delivery_unknown_no_retry"
            alert_open = False
        elif local_only:
            notification = {
                "kind": "local_recovery",
                "message_id": None,
                "delivery_channel": "local_journal",
            }
            alert_open = False
        elif args.send:
            recovery_event = {
                "event_key": stable_hash(
                    {
                        "kind": "recovery",
                        "role": args.role,
                        "peer": peer_label,
                        "prior_failure_signature": previous.get("failure_signature"),
                    }
                )
            }
            card_key = arm_delivery("recovery", [recovery_event])
            try:
                response = send_telegram(args.env_file, recovery_text(args.role, peer_label))
                result = response.get("result") if isinstance(response.get("result"), dict) else {}
                notification = {"kind": "recovery", "message_id": result.get("message_id")}
                alert_open = False
                delivery_guards.pop(card_key, None)
                delivery_error = (
                    "telegram_delivery_unknown_no_retry"
                    if has_relevant_unknown_guard()
                    else None
                )
            except TelegramPreSendError as exc:
                delivery_guards.pop(card_key, None)
                delivery_error = f"{type(exc).__name__}:recovery_pre_send_failed"
            except Exception as exc:  # acceptance is unknowable after an HTTP attempt
                delivery_guards[card_key].update(
                    status="delivery_unknown",
                    last_error=f"{type(exc).__name__}:recovery_delivery_unknown",
                )
                alert_open = False
                delivery_error = "telegram_delivery_unknown_no_retry"
        else:
            notification = {"kind": "recovery_preview", "message_id": None}

    payload = payload_value()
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
            "delivery_unknown": payload["delivery_unknown"],
            "notification_quarantine": payload["notification_quarantine"],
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
    delivery = result.add_mutually_exclusive_group()
    delivery.add_argument("--send", action="store_true")
    delivery.add_argument("--test-delivery", action="store_true")
    delivery.add_argument("--local-only", action="store_true")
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
