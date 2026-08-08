#!/usr/bin/env python3
"""Build the source-aligned v12 comparison board without paper/live writes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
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
DEFAULT_JOURNAL_DIR = ROOT / "outputs/source_aligned_v12_shadow/journal"
DEFAULT_JOURNAL_STATE = ROOT / "outputs/source_aligned_v12_shadow/journal_state.json"
JOURNAL_SCHEMA_VERSION = "source_aligned_v12_decision_journal_v2"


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


def _canonical_json(payload: Any) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _event_receipt(event: dict[str, Any]) -> dict[str, Any]:
    selection = event.get("single_monetary_shadow_selection")
    gate = event.get("promotion_gate") or {}
    return {
        "icao": event.get("icao"),
        "city": event.get("city"),
        "local_date": event.get("local_date"),
        "event_slug": event.get("event_slug"),
        "capture_generation_id": event.get("capture_generation_id"),
        "source_status": event.get("source_status"),
        "selected": selection is not None,
        "selected_role": (selection or {}).get("role"),
        "selected_bucket_label": (selection or {}).get("bucket_label"),
        "promotion_status": gate.get("status"),
        "promotion_reasons": gate.get("reasons") or [],
    }


def append_decision_journal(
    payload: dict[str, Any],
    *,
    journal_dir: Path,
    state_path: Path,
) -> dict[str, Any]:
    """Append one immutable decision record unless that exact board was seen.

    The journal stores every positive shadow selection with its complete event
    passport (weather, timing and all four executable alternatives).  Events
    without a selection remain visible as compact receipts with their gate
    reasons.  ``record_id`` is content-addressed, so a repeated timer run is
    idempotent while a changed decision for the same capture is retained.
    """

    material = {
        "capture_generation_id": payload.get("capture_generation_id"),
        "atomic_probability_formula_version": payload.get(
            "atomic_probability_formula_version"
        ),
        "events": payload.get("events") or [],
    }
    record_id = hashlib.sha256(_canonical_json(material).encode("utf-8")).hexdigest()
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError(f"expected journal state object: {state_path}")
    else:
        state = {
            "schema_version": "source_aligned_v12_decision_journal_state_v1",
            "seen_record_ids": [],
        }
    seen = state.get("seen_record_ids")
    if not isinstance(seen, list):
        raise ValueError(f"invalid seen_record_ids: {state_path}")
    generated = str(payload.get("generated_at_utc") or "")
    day = (
        generated[:10]
        if len(generated) >= 10
        else datetime.now(timezone.utc).date().isoformat()
    )
    journal_path = journal_dir / f"decisions_{day}.jsonl"
    if record_id in seen:
        return {
            "status": "already_recorded",
            "record_id": record_id,
            "path": str(journal_path),
        }

    events = payload.get("events") or []
    record = {
        "schema_version": JOURNAL_SCHEMA_VERSION,
        "record_id": record_id,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "board_generated_at_utc": payload.get("generated_at_utc"),
        "capture_generation_id": payload.get("capture_generation_id"),
        "atomic_probability_formula_version": payload.get(
            "atomic_probability_formula_version"
        ),
        "summary": payload.get("summary"),
        "event_receipts": [
            _event_receipt(event) for event in events if isinstance(event, dict)
        ],
        "selection_events": [
            event
            for event in events
            if isinstance(event, dict)
            and event.get("single_monetary_shadow_selection") is not None
        ],
        # Full books for a frozen token remain observable even when a source
        # conflict suppresses the current monetary selection.  Forward score
        # readers intentionally ignore this separate evidence-only field.
        "position_observation_events": [
            event
            for event in events
            if isinstance(event, dict)
            and event.get("single_monetary_shadow_selection") is None
            and bool(event.get("retained_position_quotes"))
        ],
        "decision_influence": False,
        "safety": payload.get("safety"),
    }
    journal_dir.mkdir(parents=True, exist_ok=True)
    line = (_canonical_json(record) + "\n").encode("utf-8")
    descriptor = os.open(journal_path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    with os.fdopen(descriptor, "ab") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())

    seen.append(record_id)
    state.update(
        {
            "seen_record_ids": seen,
            "last_record_id": record_id,
            "last_journal_path": str(journal_path),
            "last_recorded_at_utc": record["recorded_at_utc"],
            "records": len(seen),
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "orders_sent": False,
                "telegram_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        }
    )
    atomic_json(state_path, state)
    return {"status": "appended", "record_id": record_id, "path": str(journal_path)}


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
    source_statuses = Counter(str(event.get("source_status") or "unknown") for event in events)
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
            "source_statuses": dict(sorted(source_statuses.items())),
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
    parser.add_argument("--journal-dir", type=Path, default=DEFAULT_JOURNAL_DIR)
    parser.add_argument("--journal-state", type=Path, default=DEFAULT_JOURNAL_STATE)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    atomic = json.loads(args.atomic.read_text(encoding="utf-8"))
    timing = json.loads(args.timing.read_text(encoding="utf-8"))
    payload = build_payload(atomic, timing, stake_usd=args.stake_usd, fee_rate=args.fee_rate)
    payload["journal"] = append_decision_journal(
        payload,
        journal_dir=args.journal_dir,
        state_path=args.journal_state,
    )
    atomic_json(args.output, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
