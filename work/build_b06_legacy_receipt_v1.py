#!/usr/bin/env python3
"""Seal the existing B06 cohorts into one immutable retirement receipt."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
CONFIG = ROOT / "config" / "b06_legacy_retirement_v1.json"
SOURCE_PATTERNS = {
    "b06_source_lag": "b06_source_lag_recovery_????-??-??.json",
    "b06_wu_only_lag": "wu_only_lag_shadow_????-??-??.json",
}
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def atomic_create(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    if path.exists():
        if path.read_text(encoding="utf-8") != encoded:
            raise FileExistsError(f"immutable receipt already differs: {path}")
        return
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False,
        prefix=f".{path.name}.", suffix=".incoming",
    ) as handle:
        handle.write(encoded)
        incoming = Path(handle.name)
    try:
        os.link(incoming, path)
    finally:
        incoming.unlink(missing_ok=True)


def build(outputs: Path, config: dict[str, Any]) -> dict[str, Any]:
    generation_id = str(config.get("generation_id") or "")
    if not generation_id:
        raise ValueError("generation_id is required")
    sources: list[dict[str, Any]] = []
    for cohort, pattern in SOURCE_PATTERNS.items():
        for path in sorted(outputs.glob(pattern)):
            match = DATE_RE.search(path.name)
            if match is None:
                continue
            payload = read_json(path)
            rows = [dict(row) for row in payload.get("rows", []) if isinstance(row, dict)]
            sources.append({
                "cohort": cohort,
                "date": match.group(1),
                "source_file": path.name,
                "source_sha256": sha256(path),
                "rows_sha256": canonical_sha256(rows),
                "rows": rows,
            })
    body = {
        "schema_version": "b06_legacy_receipt_v1",
        "generation_id": generation_id,
        "source_count": len(sources),
        "row_count": sum(len(row["rows"]) for row in sources),
        "sources": sources,
        "safety": dict(config.get("safety") or {}),
    }
    return {
        **body,
        "receipt_payload_sha256": canonical_sha256(body),
        "sealed_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }


def validate(receipt: dict[str, Any], config: dict[str, Any]) -> None:
    if receipt.get("schema_version") != "b06_legacy_receipt_v1":
        raise ValueError("legacy receipt schema mismatch")
    if receipt.get("generation_id") != config.get("generation_id"):
        raise ValueError("legacy receipt generation mismatch")
    sources = receipt.get("sources")
    if not isinstance(sources, list):
        raise ValueError("legacy receipt sources missing")
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("rows"), list):
            raise ValueError("legacy receipt source malformed")
        if canonical_sha256(source["rows"]) != source.get("rows_sha256"):
            raise ValueError("legacy receipt rows hash mismatch")
    body = {
        key: value for key, value in receipt.items()
        if key not in {"receipt_payload_sha256", "sealed_at_utc"}
    }
    if canonical_sha256(body) != receipt.get("receipt_payload_sha256"):
        raise ValueError("legacy receipt payload hash mismatch")
    if receipt.get("safety") != config.get("safety"):
        raise ValueError("legacy receipt safety mismatch")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    config = read_json(args.config)
    relative = Path(str(config.get("receipt_relative_path") or ""))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("receipt_relative_path must be a safe relative path")
    destination = args.outputs / relative
    receipt = build(args.outputs, config)
    atomic_create(destination, receipt)
    stored = read_json(destination)
    validate(stored, config)
    print(json.dumps({
        "generation_id": stored["generation_id"],
        "receipt": str(destination),
        "source_count": stored["source_count"],
        "row_count": stored["row_count"],
        "receipt_payload_sha256": stored["receipt_payload_sha256"],
        "historical_pnl_rewritten": False,
        "trading_mutations": 0,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
