#!/usr/bin/env python3
"""Bound active append-only journals after proving their durable projection.

The operation is storage maintenance only.  It acquires each writer's lock,
renames a complete active JSONL to an immutable sealed name, and creates an
empty successor at the same path.  A target that cannot prove safe sealing is
reported and left byte-for-byte unchanged.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def nested(value: Mapping[str, Any], dotted: str) -> Any:
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def projection_offset(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT value FROM metadata WHERE key='active_ledger_offset'"
    ).fetchone()
    return int(json.loads(row[0])) if row else -1


def seal_target(target: Mapping[str, Any], *, now: datetime) -> dict[str, Any]:
    path = Path(str(target["path"]))
    minimum = int(target.get("min_bytes") or 0)
    row: dict[str, Any] = {"name": target.get("name"), "path": str(path)}
    if not path.exists():
        return {**row, "status": "missing_skip"}
    size = path.stat().st_size
    row["size_bytes"] = size
    if size < minimum:
        return {**row, "status": "below_threshold_skip"}
    lock_path = Path(str(target["lock_path"]))
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {**row, "status": "writer_busy_skip"}
        with path.open("rb") as stream:
            stream.seek(-1, os.SEEK_END)
            if stream.read(1) != b"\n":
                return {**row, "status": "incomplete_tail_skip"}
        proof_path = target.get("proof_json")
        if proof_path:
            proof = read_json(Path(str(proof_path)))
            if nested(proof, str(target["proof_field"])) != target.get("proof_equals"):
                return {**row, "status": "projection_unproven_skip"}
        projection_path = target.get("projection_sqlite")
        connection: sqlite3.Connection | None = None
        if projection_path:
            connection = sqlite3.connect(str(projection_path))
            if projection_offset(connection) != size:
                connection.close()
                return {**row, "status": "projection_offset_mismatch_skip"}
            # Reset first.  A crash before the rename causes one safe replay;
            # resetting after the rename could strand the successor behind an
            # impossible old byte offset.
            connection.execute(
                "UPDATE metadata SET value=? WHERE key='active_ledger_offset'",
                (json.dumps(0),),
            )
            connection.commit()
        stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        sealed = path.with_name(f"{path.stem}.sealed.{stamp}{path.suffix}")
        if sealed.exists():
            if connection is not None:
                connection.close()
            return {**row, "status": "sealed_name_conflict_skip"}
        os.replace(path, sealed)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o640)
        os.close(fd)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        if connection is not None:
            connection.execute(
                "INSERT INTO metadata(key,value) VALUES('last_sealed_ledger',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (json.dumps(str(sealed)),),
            )
            connection.commit()
            connection.close()
        return {**row, "status": "sealed", "sealed_path": str(sealed)}
    finally:
        os.close(descriptor)


def run(config: Mapping[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    timestamp = now or datetime.now(timezone.utc)
    rows = [seal_target(target, now=timestamp) for target in config.get("targets") or []]
    return {
        "schema_version": "large_runtime_journal_sealing_v1",
        "generated_at_utc": timestamp.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "rows": rows,
        "sealed_count": sum(row["status"] == "sealed" for row in rows),
        "trading_mutations": 0,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
        "telegram_sent": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    config = read_json(args.config)
    payload = run(config)
    report_path = Path(str(config["report_path"]))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    incoming = report_path.with_name(report_path.name + ".incoming")
    incoming.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.replace(incoming, report_path)
    print(f"large_runtime_journal_sealing sealed={payload['sealed_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
