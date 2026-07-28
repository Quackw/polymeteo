#!/usr/bin/env python3
"""Validate a remotely staged quote cache without replacing the working cache.

Transport is intentionally outside this script.  A copied cache is treated as
untrusted input, checked, and written only to a separate shadow destination.
The local working quote cache is read-only reference evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_MAX_AGE_SECONDS = 180
DEFAULT_MIN_KEYS = 1000
DEFAULT_MAX_KEY_LOSS_FRACTION = 0.05
FUTURE_TOLERANCE_SECONDS = 30


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def quote_key(row: dict[str, Any]) -> str | None:
    explicit = str(row.get("quote_key") or "").strip()
    if explicit:
        return explicit
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    side = str(row.get("side") or "").strip().upper()
    bucket = row.get("bucket_c")
    if not icao or not local_date or side not in {"YES", "NO"} or bucket is None:
        return None
    try:
        bucket_text = str(int(round(float(bucket))))
    except (TypeError, ValueError):
        return None
    return "|".join((icao, local_date, side, bucket_text))


def decode_cache(content: bytes) -> tuple[dict[str, Any] | None, list[str]]:
    issues: list[str] = []
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, ["invalid_json"]
    if not isinstance(payload, dict):
        return None, ["root_not_object"]
    rows = payload.get("rows")
    if not isinstance(rows, list):
        issues.append("rows_not_list")
    return payload, issues


def cache_details(
    content: bytes,
    *,
    now: datetime,
    max_age_seconds: int | None,
    min_keys: int,
) -> tuple[dict[str, Any], list[str], set[str]]:
    payload, issues = decode_cache(content)
    details: dict[str, Any] = {
        "sha256": sha256_bytes(content),
        "bytes": len(content),
        "generated_at_utc": None,
        "age_seconds": None,
        "rows": 0,
        "unique_keys": 0,
        "duplicate_keys": 0,
        "invalid_key_rows": 0,
    }
    if payload is None:
        return details, issues, set()

    generated = parse_time(payload.get("generated_at_utc"))
    details["generated_at_utc"] = payload.get("generated_at_utc")
    if generated is None:
        issues.append("generated_at_invalid")
    else:
        age = (now - generated).total_seconds()
        details["age_seconds"] = round(age, 3)
        if age < -FUTURE_TOLERANCE_SECONDS:
            issues.append("generated_at_in_future")
        if max_age_seconds is not None and age > max_age_seconds:
            issues.append("cache_stale")

    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    details["rows"] = len(rows)
    keys: list[str] = []
    for row in rows:
        key = quote_key(row) if isinstance(row, dict) else None
        if key is None:
            details["invalid_key_rows"] += 1
        else:
            keys.append(key)
    unique = set(keys)
    details["unique_keys"] = len(unique)
    details["duplicate_keys"] = len(keys) - len(unique)
    if details["invalid_key_rows"]:
        issues.append("invalid_quote_keys")
    if details["duplicate_keys"]:
        issues.append("duplicate_quote_keys")
    if len(unique) < max(0, min_keys):
        issues.append("below_minimum_keys")
    return details, issues, unique


def atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(f".{path.name}.{os.getpid()}.incoming")
    try:
        incoming.write_bytes(content)
        os.replace(incoming, path)
    finally:
        incoming.unlink(missing_ok=True)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    atomic_bytes(
        path,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
    )


def relay(
    *,
    incoming: Path,
    reference: Path,
    shadow_cache: Path,
    control: Path,
    direction: str,
    now: datetime,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    min_keys: int = DEFAULT_MIN_KEYS,
    max_key_loss_fraction: float = DEFAULT_MAX_KEY_LOSS_FRACTION,
) -> dict[str, Any]:
    resolved = {
        "incoming": incoming.resolve(),
        "reference": reference.resolve(),
        "shadow_cache": shadow_cache.resolve(),
        "control": control.resolve(),
    }
    collisions = []
    for name in ("incoming", "shadow_cache", "control"):
        if resolved[name] == resolved["reference"]:
            collisions.append(f"{name}_collides_with_working_cache")
    if resolved["shadow_cache"] == resolved["control"]:
        collisions.append("shadow_cache_collides_with_control")

    report: dict[str, Any] = {
        "schema_version": "shadow_quote_cache_relay_control_v1",
        "checked_at_utc": now.isoformat(),
        "direction": direction,
        "accepted": False,
        "working_cache_changed": False,
        "issues": collisions,
        "limits": {
            "max_age_seconds": max(0, max_age_seconds),
            "min_keys": max(0, min_keys),
            "max_key_loss_fraction": max(0.0, max_key_loss_fraction),
        },
        "paths": {name: str(path) for name, path in resolved.items()},
    }
    try:
        reference_content = reference.read_bytes()
    except OSError as exc:
        report["issues"].append(f"reference_unreadable:{type(exc).__name__}")
        reference_content = b""
    try:
        incoming_content = incoming.read_bytes()
    except OSError as exc:
        report["issues"].append(f"incoming_unreadable:{type(exc).__name__}")
        incoming_content = b""

    reference_details, reference_issues, reference_keys = cache_details(
        reference_content,
        now=now,
        max_age_seconds=None,
        min_keys=0,
    )
    candidate_details, candidate_issues, candidate_keys = cache_details(
        incoming_content,
        now=now,
        max_age_seconds=max(0, max_age_seconds),
        min_keys=max(0, min_keys),
    )
    report["reference"] = reference_details
    report["candidate"] = candidate_details
    report["issues"].extend(f"reference:{issue}" for issue in reference_issues)
    report["issues"].extend(f"candidate:{issue}" for issue in candidate_issues)

    if reference_keys:
        missing = reference_keys.difference(candidate_keys)
        new = candidate_keys.difference(reference_keys)
        allowed_missing = math.floor(
            len(reference_keys) * max(0.0, max_key_loss_fraction)
        )
        report["comparison"] = {
            "reference_keys": len(reference_keys),
            "candidate_keys": len(candidate_keys),
            "common_keys": len(reference_keys.intersection(candidate_keys)),
            "missing_reference_keys": len(missing),
            "new_candidate_keys": len(new),
            "allowed_missing_keys": allowed_missing,
            "missing_fraction": round(len(missing) / len(reference_keys), 8),
            "keyset_sha256": hashlib.sha256(
                "\n".join(sorted(candidate_keys)).encode()
            ).hexdigest(),
        }
        if len(missing) > allowed_missing:
            report["issues"].append("candidate:key_loss_exceeds_tolerance")
    else:
        report["issues"].append("reference:no_valid_keys")

    report["issues"] = list(dict.fromkeys(report["issues"]))
    if not report["issues"]:
        atomic_bytes(shadow_cache, incoming_content)
        report["accepted"] = True
        report["shadow_cache_sha256"] = sha256_bytes(incoming_content)

    # The control report is the only file updated on rejection. The working
    # cache is never a write target, and a last-good shadow copy is retained.
    if resolved["control"] != resolved["reference"]:
        atomic_json(control, report)
    return report


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--incoming", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--shadow-cache", type=Path, required=True)
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument(
        "--direction",
        choices=("68-to-174", "174-to-68"),
        required=True,
    )
    parser.add_argument("--max-age-seconds", type=int, default=DEFAULT_MAX_AGE_SECONDS)
    parser.add_argument("--min-keys", type=int, default=DEFAULT_MIN_KEYS)
    parser.add_argument(
        "--max-key-loss-fraction",
        type=float,
        default=DEFAULT_MAX_KEY_LOSS_FRACTION,
    )
    parser.add_argument("--now", help="deterministic UTC timestamp for tests")
    args = parser.parse_args()
    checked_at = parse_time(args.now) if args.now else utc_now()
    if checked_at is None:
        parser.error("--now must be a valid ISO timestamp")
    report = relay(
        incoming=args.incoming,
        reference=args.reference,
        shadow_cache=args.shadow_cache,
        control=args.control,
        direction=args.direction,
        now=checked_at,
        max_age_seconds=max(0, args.max_age_seconds),
        min_keys=max(0, args.min_keys),
        max_key_loss_fraction=max(0.0, args.max_key_loss_fraction),
    )
    print(json.dumps({
        "accepted": report["accepted"],
        "direction": report["direction"],
        "issues": report["issues"],
        "candidate": report.get("candidate"),
        "comparison": report.get("comparison"),
    }, ensure_ascii=False, sort_keys=True))
    return 0 if report["accepted"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
