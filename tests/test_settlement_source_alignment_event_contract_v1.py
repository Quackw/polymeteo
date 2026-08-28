from __future__ import annotations

import pytest

from work.build_settlement_source_alignment_audit import (
    classify,
    officials_from_event_contract,
)


def contract(provider: str = "NOAA_WRH", status: str = "MATCH") -> dict:
    return {
        "publication_status": "PUBLISHED",
        "rows": [{
            "icao": "ZGGG",
            "city": "Guangzhou",
            "local_date": "2026-08-28",
            "event_slug": "highest-temperature-in-guangzhou-on-august-28-2026",
            "event_url": "https://example.test/event",
            "contract_hash": "contract-hash",
            "polymarket_resolution_family": provider,
            "declared_station_code": "ZGGG",
            "configured_station_hint": "ZGGG",
            "resolution_source_url": "https://www.weather.gov/wrh/timeseries?site=zggg",
            "resolution_table_or_field": "Temp",
            "finalization_rule": "finalized daily history",
            "contract_fetched_at_utc": "2026-08-28T08:33:34+00:00",
            "settlement_identity_ready": status == "MATCH",
            "settlement_identity_status": status,
        }],
    }


def test_exact_event_contract_replaces_stale_b11_provider() -> None:
    rows = officials_from_event_contract(contract(), "2026-08-28")
    assert len(rows) == 1
    assert rows[0]["official_provider"] == "NOAA"
    assert rows[0]["official_resolution_station"] == "ZGGG"
    assert rows[0]["event_contract_identity_status"] == "MATCH"
    assert "Wunderground" not in rows[0]["official_resolution_source"]


def test_unpublished_contract_fails_closed() -> None:
    with pytest.raises(ValueError, match="not published"):
        officials_from_event_contract(
            {"publication_status": "STALE", "rows": []}, "2026-08-28"
        )


def test_unproven_identity_is_critical_even_when_station_matches() -> None:
    official = officials_from_event_contract(
        contract(status="UNPROVEN"), "2026-08-28"
    )[0]
    row = classify(
        official,
        {"station": "ZGGG", "date": "2026-08-28"},
        {"last_good_metar": {"raw": "ZGGG 280900Z", "source": "NOAA METAR"}},
        {},
    )
    assert row["alignment_status"] == "critical_event_source_contract_unproven"
    assert row["severity"] == "critical"


def test_wrong_date_is_not_used_as_fallback() -> None:
    assert officials_from_event_contract(contract(), "2026-08-29") == []
