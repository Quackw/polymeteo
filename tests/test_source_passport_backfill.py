from __future__ import annotations

import json
from pathlib import Path

from scripts import source_passport_backfill as backfill


NOW = "2026-08-22T12:00:00+00:00"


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
    # A live market/quote is operational availability, not proof of the
    # exact event settlement contract.
    assert row["operational_ready"] is True
    assert row["settlement_identity_ready"] is False
    assert row["decision_ready"] is False
    assert row["source_readiness"] == "not_ready"


def test_legacy_hong_is_not_silently_aliased(monkeypatch, tmp_path: Path) -> None:
    settlement = tmp_path / "settlement.json"
    hub = tmp_path / "hub.json"
    monkeypatch.setattr(
        backfill,
        "read_station_assignments",
        lambda: {"STATIONS": {"HKO": {"name": "Hong Kong", "polymarket_city": "hong-kong"}}},
    )
    write_json(settlement, {"rows": [{
        "icao": "HKO",
        "source_match_status": "match",
        "polymarket_resolution_family": "HKO",
        "polymarket_station_hint": "HONG",
        "configured_station_hint": "HKO",
    }]})
    write_json(hub, {"rows": [{"icao": "HKO", "accepting_orders": True}]})
    row = backfill.build_payload(
        settlement_json=settlement,
        hub_json=hub,
        generated_at_utc=NOW,
    )["rows"][0]
    assert row["settlement_station"] == "HONG"
    assert row["decision_ready"] is False
    assert row["identity_migration_status"] == "LEGACY_HONG_REQUIRES_EVENT_CONTRACT_MIGRATION"
    assert "legacy_hong_word_token_rejected" in row["notes"]
