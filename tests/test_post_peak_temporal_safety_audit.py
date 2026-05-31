from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from scripts.post_peak_temporal_safety_audit import build_payload


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_temporal_safety_filters_to_active_polymarket_cities(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_backfill = tmp_path / "source_backfill.json"
    write_jsonl(
        features,
        [
            {
                "icao": "KBKF",
                "target_local_date": "2026-05-30",
                "timestamp_utc": "2026-05-30T20:00:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
            },
            {
                "icao": "KDEN",
                "target_local_date": "2026-05-30",
                "timestamp_utc": "2026-05-30T20:00:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
            },
        ],
    )
    write_json(day_state, {})
    write_json(source_backfill, {"rows": [{"icao": "KBKF", "polymarket_city": "Denver"}]})

    payload = build_payload(
        feature_log_jsonl=features,
        day_state_json=day_state,
        source_backfill_json=source_backfill,
        current=datetime(2026, 5, 30, 20, 30, tzinfo=timezone.utc),
        max_feature_rows=0,
    )

    assert payload["summary"]["cities"] == 1
    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
