from __future__ import annotations

import json
from pathlib import Path

from scripts.settlement_adapter_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_settlement_adapter_board_keeps_weather_bucket_detached(tmp_path: Path) -> None:
    brain = tmp_path / "brain.json"
    source = tmp_path / "source.json"
    settlement = tmp_path / "settlement.json"
    registry = tmp_path / "registry.json"
    write_json(brain, {"rows": [{"icao": "KBKF", "city": "Denver", "local_date": "2026-06-05", "primary_bucket": 84}]})
    write_json(source, {"rows": [{"icao": "KBKF", "settlement_reference_source": "wu_hourly", "settlement_station_hint": "KBKF"}]})
    write_json(
        settlement,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "local_date": "2026-06-05",
                    "source_match_status": "mismatch",
                    "polymarket_resolution_family": "WU",
                    "polymarket_station_hint": "KBKF",
                    "configured_station_hint": "KDEN",
                    "hard_override_required": True,
                }
            ]
        },
    )
    write_json(registry, {"default": {"rounding_rule": "nearest_integer", "official_day_window": "local_calendar_day"}})

    payload = build_payload(
        brain_json=brain,
        source_conflict_json=source,
        settlement_audit_json=settlement,
        registry_json=registry,
        generated_at_utc="2026-06-05T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["raw_weather_bucket"] == 84
    assert row["likely_settlement_bucket"] == 84
    assert row["settlement_detached"] is True
    assert row["settlement_risk"] == "high"
    assert row["settlement_match_status"] == "mismatch"

