from __future__ import annotations

import json
from pathlib import Path

from scripts import source_passport_backfill as backfill


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_source_passport_backfill_uses_settlement_contract(monkeypatch, tmp_path: Path) -> None:
    settlement = tmp_path / "settlement.json"
    hub = tmp_path / "hub.json"
    monkeypatch.setattr(
        backfill,
        "read_station_assignments",
        lambda: {
            "STATIONS": {
                "KBKF": {
                    "name": "Denver",
                    "polymarket_city": "denver",
                    "source": "Weather Underground (KBKF)",
                },
                "OMDB": {
                    "name": "Dubai",
                    "polymarket_city": None,
                },
            }
        },
    )
    write_json(
        settlement,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_match_status": "match",
                    "polymarket_resolution_family": "WU",
                    "polymarket_station_hint": "KBKF",
                    "configured_station_hint": "KBKF",
                }
            ]
        },
    )
    write_json(hub, {"rows": [{"icao": "KBKF", "accepting_orders": True}, {"icao": "KBKF"}]})

    payload = backfill.build_payload(settlement_json=settlement, hub_json=hub, generated_at_utc="2026-05-30T00:00:00+00:00")

    assert payload["summary"]["cities"] == 1
    assert payload["summary"]["unknown_source_grade"] == 0
    row = payload["rows"][0]
    assert row["icao"] == "KBKF"
    assert row["source_grade"] == "B"
    assert row["source_status"] == "contract_ok"
    assert row["primary_fact_source"] == "weather_underground_settlement"
    assert row["settlement_station"] == "KBKF"
    assert row["hub_quote_rows"] == 2
