#!/usr/bin/env python3
"""Pull one restricted storm-context JSON document from the compute VPS."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any


EXPECTED_SCHEMA = "weather_storm_context_shadow_v1"


def validate(payload: dict[str, Any]) -> None:
    if payload.get("schema_version") != EXPECTED_SCHEMA:
        raise ValueError("unexpected storm-context schema")
    if not isinstance(payload.get("rows"), dict):
        raise ValueError("storm-context rows are missing")
    safety = payload.get("safety") or {}
    required = {
        "shadow_only": True,
        "paper_only": True,
        "orders_sent": False,
        "telegram_sent": False,
        "risk_limits_changed": False,
        "live_flags_changed": False,
    }
    if any(safety.get(key) is not value for key, value in required.items()):
        raise ValueError("storm-context safety contract rejected")


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def run(args: argparse.Namespace) -> dict[str, Any]:
    command = [
        "/usr/bin/ssh",
        "-i",
        str(args.identity),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        f"ConnectTimeout={args.timeout}",
        f"{args.user}@{args.host}",
    ]
    completed: subprocess.CompletedProcess[bytes] | None = None
    attempts = max(1, int(args.attempts))
    for attempt in range(1, attempts + 1):
        try:
            completed = subprocess.run(
                command,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=args.timeout + 5,
            )
            break
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt >= attempts:
                raise
            time.sleep(max(0.0, float(args.retry_delay_sec)))
    assert completed is not None
    payload = json.loads(completed.stdout.decode("utf-8"))
    validate(payload)
    atomic_write(args.output, payload)
    return {
        "status": "ok",
        "schema_version": payload["schema_version"],
        "generated_at_utc": payload.get("generated_at_utc"),
        "rows": len(payload["rows"]),
        "output": str(args.output),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", default="root")
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--retry-delay-sec", type=float, default=1.0)
    return parser.parse_args()


if __name__ == "__main__":
    print(
        json.dumps(
            run(parse_args()),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
