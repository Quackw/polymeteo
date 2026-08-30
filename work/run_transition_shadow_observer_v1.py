#!/usr/bin/env python3
"""Append-only observer for paired Transition V2 shadow probabilities."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_shadow_observer_v1 import canonical, observe_bundle, sha256_json
from core.transition_dataset_v2 import parse_time


REPORT_SCHEMA = "transition_shadow_observer_report_v1"
ATTEMPT_SCHEMA = "transition_shadow_source_attempt_v1"


def source_identity(bundle: Mapping[str, Any]) -> dict[str, Any]:
    request = bundle.get("request") or {}
    return {key: request.get(key) for key in (
        "request_id", "station", "local_date", "source_event_id",
        "transition_event_id", "transition_identity_schema_version",
        "observed_at_utc", "source_first_seen_at_utc", "native_unit",
        "previous_max_native", "new_max_native", "reached_temperature",
        "target_temperature", "reached_bucket", "target_bucket",
    )}


def bundle_signature(path: Path) -> dict[str, int]:
    stat = path.stat()
    return {"device": stat.st_dev, "inode": stat.st_ino,
            "mtime_ns": stat.st_mtime_ns, "size": stat.st_size}


def pinned_bundle(journal: Path, digest: str) -> Path:
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("SHADOW_ATTEMPT_DIGEST_INVALID")
    return journal.parent / "source_attempts" / (digest + ".json.gz")


def pin_bundle(journal: Path, bundle: dict[str, Any]) -> None:
    """Publish an immutable content-addressed copy before its journal receipt."""
    digest = sha256_json(bundle)
    target = pinned_bundle(journal, digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        fd, temporary = tempfile.mkstemp(prefix=".attempt-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(gzip.compress(canonical(bundle).encode(), mtime=0))
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, target)
            except FileExistsError:
                pass
        finally:
            os.unlink(temporary)
        directory = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    if sha256_json(read_bundle(target)) != digest:
        raise ValueError("SHADOW_ATTEMPT_SNAPSHOT_HASH_MISMATCH")


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def read_bundle(path: Path) -> dict[str, Any]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise ValueError(f"BUNDLE_JSON_OBJECT_REQUIRED:{path}")
    return value


def discover(
    roots: Iterable[Path], *, source_mtime_after_utc: str | None = None,
) -> list[Path]:
    cutoff = parse_time(source_mtime_after_utc)
    cutoff_timestamp = cutoff.timestamp() if cutoff is not None else None
    found: set[Path] = set()
    for root in roots:
        if root.is_file():
            if cutoff_timestamp is None or root.stat().st_mtime > cutoff_timestamp:
                found.add(root)
            continue
        candidates = list(root.glob("**/evidence_bundle.json.gz"))
        candidates.extend(root.glob("**/evidence_bundle.json"))
        found.update(
            path for path in candidates
            if cutoff_timestamp is None or path.stat().st_mtime > cutoff_timestamp
        )
    return sorted(found)


def read_journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    result = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("shadow_observation_id"):
                result.append(row)
    return result


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(
            value, ensure_ascii=False, sort_keys=True, indent=2
        ) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def run(
    *, bundle_roots: Iterable[Path], registry_path: Path,
    profiles_path: Path, journal_path: Path, report_path: Path,
    recorded_at_utc: str | None = None,
) -> dict[str, Any]:
    registry = read_json(registry_path)
    profiles = read_json(profiles_path)
    paths = discover(
        bundle_roots,
        source_mtime_after_utc=registry.get("shadow_activation_boundary_utc"),
    )
    previous = read_journal(journal_path)
    known = {str(row["shadow_observation_id"]) for row in previous}
    latest_by_request = {
        str(row["source_request_id"]): row for row in previous
        if row.get("source_request_id")
    }
    recorded = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    pending = []
    duplicate_count = 0
    preidentified_duplicate_count = 0
    diagnostics = []
    retry_receipt_count = 0
    for path in paths:
        # Atomic captures are stored under captures/<request_id>/.  Once that
        # causal request has a durable receipt, do not decompress and rescore
        # it on every timer/path wake-up.  The post-score observation-id check
        # remains below for legacy/non-standard paths.
        prior = latest_by_request.get(path.parent.name)
        attempt = (prior or {}).get("source_attempt") or {}
        retryable = bool(
            prior and attempt.get("schema_version") == ATTEMPT_SCHEMA
            and prior.get("reason_code") == "ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN"
            and prior.get("status") == "REJECTED"
        )
        signature = bundle_signature(path) if not prior or retryable else None
        if prior and (not retryable or signature == attempt.get("file_signature")):
            duplicate_count += 1
            preidentified_duplicate_count += 1
            continue
        bundle = read_bundle(path)
        if signature != bundle_signature(path):
            diagnostics.append({"source_request_id": path.parent.name,
                                "reason_code": "SOURCE_ATTEMPT_CHANGED_DURING_READ"})
            continue
        identity = source_identity(bundle)
        if prior and identity != attempt.get("source_identity"):
            diagnostics.append({"source_request_id": path.parent.name,
                                "reason_code": "SOURCE_RETRY_IDENTITY_MISMATCH"})
            continue
        receipt = observe_bundle(
            registry, profiles, bundle, recorded_at_utc=recorded,
        )
        if receipt["shadow_observation_id"] in known:
            duplicate_count += 1
            continue
        if prior and receipt.get("decision_at_utc"):
            decision = parse_time(receipt["decision_at_utc"])
            previous_recorded = parse_time(prior.get("observer_recorded_at_utc"))
            if decision is None or previous_recorded is None or decision < previous_recorded:
                diagnostics.append({"source_request_id": path.parent.name,
                                    "reason_code": "SOURCE_RETRY_CLOCK_NOT_FORWARD"})
                continue
        # Only receipts first written by this version opt in. Legacy requests
        # remain terminal: installing this repair never replays their history.
        pin_bundle(journal_path, bundle)
        receipt["source_attempt"] = {
            "schema_version": ATTEMPT_SCHEMA,
            "number": int(attempt.get("number", 0)) + 1,
            "source_identity": identity,
            "file_signature": signature,
            "previous_shadow_observation_id": (prior or {}).get("shadow_observation_id"),
            "first_observer_recorded_at_utc": attempt.get(
                "first_observer_recorded_at_utc", recorded),
        }
        known.add(receipt["shadow_observation_id"])
        pending.append(receipt)
        latest_by_request[str(receipt.get("source_request_id") or "")] = receipt
        retry_receipt_count += int(prior is not None)
    appended = append_jsonl(journal_path, pending)
    all_receipts = previous + pending
    statuses = Counter(row["status"] for row in all_receipts)
    reasons = Counter(row["reason_code"] for row in all_receipts)
    scored = [row for row in all_receipts if row["status"] == "SCORED"]
    new_scored = [row for row in pending if row["status"] == "SCORED"]
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": recorded,
        "source_bundle_count": len(paths),
        "new_receipt_count": appended,
        "new_retry_receipt_count": retry_receipt_count,
        "source_attempt_diagnostics": diagnostics[-50:],
        "duplicate_receipt_count": duplicate_count,
        "preidentified_duplicate_receipt_count": preidentified_duplicate_count,
        "journal_receipt_count": len(all_receipts),
        "status_counts": dict(sorted(statuses.items())),
        "reason_counts": dict(sorted(reasons.items())),
        "paired_scored_count": len(scored),
        "new_paired_scored_count": len(new_scored),
        "probability_output_count": sum(
            row["probability_output_count"] for row in scored
        ),
        "scored_station_days": sorted({
            f"{row['station']}:{row['market_date']}" for row in scored
        }),
        "latest_scored_receipts": scored[-20:],
        "journal_path": str(journal_path),
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "fail_open_for_paper_entry": True,
            "paper_entry_allowed": False,
            "owner_creation_allowed": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }
    atomic_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-root", action="append", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--recorded-at-utc")
    args = parser.parse_args()
    report = run(
        bundle_roots=args.bundle_root,
        registry_path=args.registry,
        profiles_path=args.profiles,
        journal_path=args.journal,
        report_path=args.report,
        recorded_at_utc=args.recorded_at_utc,
    )
    print(json.dumps({
        key: report[key] for key in (
            "source_bundle_count", "new_receipt_count",
            "duplicate_receipt_count", "status_counts",
            "reason_counts", "paired_scored_count", "probability_output_count",
        )
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
