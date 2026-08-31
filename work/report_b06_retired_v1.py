#!/usr/bin/env python3
"""Publish the lightweight, fail-closed B06 retirement status."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_b06_legacy_receipt_v1 import read_json, validate


OUTPUTS = ROOT / "outputs"
CONFIG = ROOT / "config" / "b06_legacy_retirement_v1.json"


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False,
        prefix=f".{path.name}.", suffix=".incoming",
    ) as handle:
        handle.write(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        )
        incoming = Path(handle.name)
    os.replace(incoming, path)


def build(outputs: Path, config_path: Path) -> dict[str, Any]:
    config = read_json(config_path)
    relative = Path(str(config.get("receipt_relative_path") or ""))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("B06 retirement receipt path is unsafe")
    receipt_path = outputs / relative
    receipt = read_json(receipt_path)
    validate(receipt, config)
    if config.get("forward_b06_admissions_allowed") is not False:
        raise ValueError("B06 forward admission gate is not closed")
    return {
        "schema_version": "b06_retirement_status_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "RETIRED_EVIDENCE_SEALED",
        "generation_id": config["generation_id"],
        "receipt_relative_path": str(relative),
        "receipt_payload_sha256": receipt["receipt_payload_sha256"],
        "source_count": receipt["source_count"],
        "row_count": receipt["row_count"],
        "forward_b06_admissions_allowed": False,
        "historical_pnl_rewritten": False,
        "transition_v2_changed": False,
        "paper_state_changed": False,
        "trading_mutations": 0,
        "safety": dict(config.get("safety") or {}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    report = build(args.outputs, args.config)
    atomic_json(args.outputs / "b06_retirement_v1" / "latest.json", report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
