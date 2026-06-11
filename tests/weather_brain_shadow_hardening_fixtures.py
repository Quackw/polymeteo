from __future__ import annotations

import json
from pathlib import Path


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "KAUS",
        "local_date": "2026-06-01",
        "detected_at_utc": "2026-06-01T18:00:00+00:00",
        "audit_verdict": "wrong_bucket",
        "primary_bucket": 85,
        "truth_bucket": 90,
        "bucket_error": -5,
        "confidence": 82,
        "heating_path": "accelerating",
        "brain_verdict": "brain_primary_bucket_focus",
    }
    row.update(overrides)
    return row
