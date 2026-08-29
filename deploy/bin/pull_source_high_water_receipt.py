#!/usr/bin/env python3
"""Pull and validate the latest tiny immutable high-water receipt on Server68."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, text=True, capture_output=True, check=True, timeout=timeout,
    )


def validate_manifest(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not (
        value.get("task") == "source_high_water_receipt"
        and value.get("status") == "ready"
        and value.get("shadow_only") is True
        and value.get("live_trading_allowed") is False
    ):
        raise ValueError("source receipt manifest contract invalid")
    receipt_id = str(value.get("receipt_id") or "")
    if len(receipt_id) != 64 or any(c not in "0123456789abcdef" for c in receipt_id):
        raise ValueError("source receipt manifest id invalid")
    if value.get("remote_path") != f"source_high_water_receipts/{receipt_id}.json":
        raise ValueError("source receipt remote path mismatch")
    return value


def install_receipt(
    manifest: dict[str, object], downloaded: Path, output_root: Path,
) -> dict[str, object]:
    if downloaded.stat().st_size != int(manifest["bytes"]):
        raise ValueError("source receipt size mismatch")
    digest = sha256(downloaded)
    if digest != str(manifest["sha256"]):
        raise ValueError("source receipt checksum mismatch")
    payload = json.loads(downloaded.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != "source_high_water_receipt_v1":
        raise ValueError("source receipt schema mismatch")
    receipt_id = str(manifest["receipt_id"])
    if payload.get("receipt_id") != receipt_id:
        raise ValueError("source receipt identity mismatch")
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
    receipts = output_root / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    immutable = receipts / f"{receipt_id}.json"
    if immutable.exists():
        if sha256(immutable) != digest:
            raise ValueError("local immutable source receipt collision")
        new_receipt = False
    else:
        incoming = immutable.with_name(immutable.name + ".incoming")
        shutil.copy2(downloaded, incoming)
        os.replace(incoming, immutable)
        new_receipt = True
    latest = output_root / "latest.json"
    incoming = latest.with_name(latest.name + ".incoming")
    shutil.copy2(immutable, incoming)
    os.replace(incoming, latest)
    return {
        "schema_version": 1,
        "status": "ok",
        "receipt_id": receipt_id,
        "new_receipt": new_receipt,
        "sha256": digest,
        "synced_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "shadow_only": True,
        "trading_mutations": 0,
    }


def main() -> int:
    host = "174.138.0.113"
    user = "weather_compute"
    key = Path("/etc/weather-hunt/compute_worker_ed25519")
    known_hosts = Path("/etc/weather-hunt/compute_known_hosts")
    options = [
        "-i", str(key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known_hosts}",
    ]
    target = f"{user}@{host}"
    try:
        manifest_result = run([
            "ssh", *options, target, "cat",
            "/srv/weather-compute/ready/source_high_water_receipt.json",
        ])
    except subprocess.CalledProcessError:
        print(json.dumps({
            "schema_version": 1,
            "status": "no_receipt_published_yet",
            "shadow_only": True,
            "trading_mutations": 0,
        }, sort_keys=True))
        return 0
    manifest = validate_manifest(json.loads(manifest_result.stdout))
    output_root = Path(
        "/opt/weather-hunt/new-chat/outputs/source_high_water_receipt_v1"
    )
    output_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="source-receipt-", dir=output_root) as tmp:
        downloaded = Path(tmp) / "receipt.json"
        run([
            "scp", "-q", *options,
            f"{target}:/srv/weather-compute/app/{manifest['remote_path']}",
            str(downloaded),
        ])
        result = install_receipt(manifest, downloaded, output_root)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
