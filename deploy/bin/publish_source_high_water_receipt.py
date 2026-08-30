#!/usr/bin/env python3
"""Publish one immutable source high-water receipt for Server68 consumption."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = "source_high_water_receipt_v1"
INDEX_SCHEMA = "source_high_water_receipt_index_v1"
INDEX_LIMIT = 512


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def validate_receipt(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA:
        raise ValueError("source receipt schema mismatch")
    receipt_id = str(payload.get("receipt_id") or "")
    if len(receipt_id) != 64 or any(c not in "0123456789abcdef" for c in receipt_id):
        raise ValueError("source receipt id invalid")
    safety = payload.get("safety")
    if not isinstance(safety, dict) or not (
        safety.get("paper_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
        and safety.get("telegram_sent") is False
    ):
        raise ValueError("source receipt safety contract invalid")
    return payload


def update_index(
    index_path: Path, manifest: dict[str, object], *, limit: int = INDEX_LIMIT,
) -> None:
    try:
        current = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        current = {}
    entries = current.get("entries") if isinstance(current, dict) else []
    entries = entries if isinstance(entries, list) else []
    entries = [row for row in entries if isinstance(row, dict)]
    by_id = {str(row.get("receipt_id") or ""): row for row in entries}
    by_id[str(manifest["receipt_id"])] = dict(manifest)
    ordered = sorted(
        by_id.values(),
        key=lambda row: (
            str(row.get("completed_at_utc") or ""),
            str(row.get("receipt_id") or ""),
        ),
    )[-max(1, limit):]
    atomic_json(index_path, {
        "schema_version": INDEX_SCHEMA,
        "updated_at_utc": manifest["completed_at_utc"],
        "entries": ordered,
        "historical_backfill_complete": bool(
            current.get("historical_backfill_complete")
            if isinstance(current, dict) else False
        ),
        "shadow_only": True,
        "live_trading_allowed": False,
    })


def rebuild_index_from_immutable_receipts(
    publish_root: Path,
    index_path: Path,
    *,
    limit: int = INDEX_LIMIT,
) -> None:
    """Seed a new index without weakening immutable receipt validation."""

    try:
        current = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        current = {}
    if isinstance(current, dict) and current.get("historical_backfill_complete") is True:
        return

    entries: list[dict[str, object]] = []
    for path in sorted(publish_root.glob("*.json")):
        payload = validate_receipt(json.loads(path.read_text(encoding="utf-8")))
        receipt_id = str(payload["receipt_id"])
        if path.name != f"{receipt_id}.json":
            raise ValueError("immutable source receipt filename mismatch")
        completed = str(
            payload.get("source_persisted_at_utc")
            or payload.get("source_first_seen_at_utc")
            or ""
        )
        if not completed:
            raise ValueError("immutable source receipt completion clock missing")
        entries.append({
            "schema_version": 1,
            "task": "source_high_water_receipt",
            "status": "ready",
            "shadow_only": True,
            "live_trading_allowed": False,
            "completed_at_utc": completed,
            "receipt_id": receipt_id,
            "remote_path": f"source_high_water_receipts/{receipt_id}.json",
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        })
    entries = sorted(
        entries,
        key=lambda row: (
            str(row.get("completed_at_utc") or ""),
            str(row.get("receipt_id") or ""),
        ),
    )[-max(1, limit):]
    atomic_json(index_path, {
        "schema_version": INDEX_SCHEMA,
        "updated_at_utc": (
            entries[-1]["completed_at_utc"] if entries else None
        ),
        "entries": entries,
        "historical_backfill_complete": True,
        "shadow_only": True,
        "live_trading_allowed": False,
    })


def publish(
    source: Path,
    publish_root: Path,
    ready_path: Path,
    index_path: Path | None = None,
) -> dict[str, object]:
    payload = validate_receipt(json.loads(source.read_text(encoding="utf-8")))
    receipt_id = str(payload["receipt_id"])
    destination = publish_root / f"{receipt_id}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if sha256(destination) != sha256(source):
            raise ValueError("immutable source receipt identity collision")
    else:
        incoming = destination.with_name(destination.name + ".incoming")
        shutil.copy2(source, incoming)
        os.replace(incoming, destination)
    completed = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    manifest: dict[str, object] = {
        "schema_version": 1,
        "task": "source_high_water_receipt",
        "status": "ready",
        "shadow_only": True,
        "live_trading_allowed": False,
        "completed_at_utc": completed,
        "receipt_id": receipt_id,
        "remote_path": f"source_high_water_receipts/{receipt_id}.json",
        "bytes": destination.stat().st_size,
        "sha256": sha256(destination),
    }
    if index_path is not None:
        update_index(index_path, manifest)
        rebuild_index_from_immutable_receipts(publish_root, index_path)
    atomic_json(ready_path, manifest)
    return manifest


def main() -> int:
    source = Path(os.environ.get(
        "POLYMETEO_SOURCE_HIGH_WATER_RECEIPT",
        "/opt/polymeteo_releases/current/data/source_high_water_receipt_v1.latest.json",
    ))
    manifest = publish(
        source,
        Path("/srv/weather-compute/app/source_high_water_receipts"),
        Path("/srv/weather-compute/ready/source_high_water_receipt.json"),
        Path("/srv/weather-compute/ready/source_high_water_receipt_index.json"),
    )
    print(json.dumps(manifest, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
