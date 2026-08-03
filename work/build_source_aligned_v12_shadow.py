#!/usr/bin/env python3
"""Build the source-aligned v12 comparison board without paper/live writes."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.source_aligned_v12_shadow import build_v12_event  # noqa: E402


DEFAULT_ATOMIC = ROOT / "outputs/atomic_probability_passport/latest.json"
DEFAULT_TIMING = ROOT / "outputs/peak_timing_shadow_v2/state.json"
DEFAULT_OUTPUT = ROOT / "outputs/source_aligned_v12_shadow/latest.json"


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


def build_payload(
    atomic: dict[str, Any], timing: dict[str, Any], *, stake_usd: float, fee_rate: float
) -> dict[str, Any]:
    timing_rows = timing.get("rows") if isinstance(timing.get("rows"), list) else []
    timing_index = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or "")): row
        for row in timing_rows if isinstance(row, dict)
    }
    events = [
        build_v12_event(
            event,
            peak_timing=timing_index.get((str(event.get("icao") or "").upper(), str(event.get("local_date") or ""))),
            stake_usd=stake_usd,
            fee_rate=fee_rate,
        )
        for event in atomic.get("events") or [] if isinstance(event, dict)
    ]
    return {
        "schema_version": "source_aligned_v12_shadow_board_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "capture_generation_id": atomic.get("capture_generation_id"),
        "atomic_probability_formula_version": atomic.get("probability_formula_version"),
        "events": events,
        "summary": {
            "events": len(events),
            "shadow_selections": sum(event.get("single_monetary_shadow_selection") is not None for event in events),
            "replay_ready": sum((event.get("promotion_gate") or {}).get("status") == "replay_ready" for event in events),
            "observations_retained": sum(len(event.get("alternatives") or {}) for event in events),
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic", type=Path, default=DEFAULT_ATOMIC)
    parser.add_argument("--timing", type=Path, default=DEFAULT_TIMING)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    atomic = json.loads(args.atomic.read_text(encoding="utf-8"))
    timing = json.loads(args.timing.read_text(encoding="utf-8"))
    payload = build_payload(atomic, timing, stake_usd=args.stake_usd, fee_rate=args.fee_rate)
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
