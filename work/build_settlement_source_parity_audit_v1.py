#!/usr/bin/env python3
"""Build a reproducible read-only settlement-source parity report."""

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

from analysis.settlement_source_parity_v1 import build_parity_board


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Settlement source parity v1",
        "",
        f"Generated: `{payload['generated_at_utc']}`",
        "",
        "| Station-day | Operational max | Finalized max | Status | Finalized at |",
        "|---|---:|---:|---|---|",
    ]
    for row in payload["rows"]:
        lines.append(
            "| {station} / {date} | {operational} | {finalized} | {status} | {clock} |".format(
                station=row["station"],
                date=row["local_date"],
                operational=row["operational_max"],
                finalized=row["finalized_max"],
                status=row["status"],
                clock=row["finalized_at_utc"],
            )
        )
    lines.extend(
        [
            "",
            "This report is read-only. It cannot clear a gate, create an entry, or change trading state.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--operational", type=Path, required=True)
    parser.add_argument("--finalized", type=Path, required=True)
    parser.add_argument("--target-date")
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path)
    args = parser.parse_args()
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = build_parity_board(
        operational_state=read_json(args.operational),
        finalized_board=read_json(args.finalized),
        evaluated_at_utc=generated,
        target_date=args.target_date,
    )
    atomic_json(args.output_json, payload)
    if args.output_md:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
