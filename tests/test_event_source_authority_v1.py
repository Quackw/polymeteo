from core.event_source_authority_v1 import (
    declared_event_station_dates,
    exact_event_source_authority,
    proven_event_station_dates,
    runtime_source_passport,
)


def contract(*, station="NZWN", local_date="2026-08-27", unit="C", provider="NOAA_WRH"):
    return {
        "schema_version": 1,
        "publication_status": "PUBLISHED",
        "rows": [{
            "icao": station,
            "declared_station_code": station,
            "polymarket_station_hint": station,
            "local_date": local_date,
            "event_found": True,
            "event_active": True,
            "event_closed": False,
            "event_slug": f"highest-temperature-{station.lower()}-{local_date}",
            "event_url": "https://polymarket.com/event/example",
            "contract_hash": "a" * 64,
            "contract_fetched_at_utc": "2026-08-27T00:01:00+00:00",
            "polymarket_resolution_family": provider,
            "market_unit": unit,
            "settlement_identity_ready": True,
            "settlement_identity_status": "MATCH",
            "source_match_status": "match",
            "resolution_source_url": f"https://www.weather.gov/wrh/timeseries?site={station.lower()}",
            "resolution_table_or_field": "Temp",
            "source_precision": "reported source precision",
            "passport_bucket_rule": "reported_whole_degree",
        }],
    }


def test_exact_event_contract_overrides_legacy_station_provider() -> None:
    authority, reason = exact_event_source_authority(
        contract(), station="NZWN", local_date="2026-08-27",
    )
    assert reason == "event_source_authority_proven"
    assert authority["provider"] == "NOAA_WRH"
    assert authority["market_unit"] == "C"
    passport = runtime_source_passport(authority)
    assert passport["settlement_station"] == "NZWN"
    assert passport["settlement_source"].startswith("NOAA WRH")


def test_contract_is_fail_closed_for_duplicate_or_station_mismatch() -> None:
    payload = contract()
    payload["rows"].append(dict(payload["rows"][0]))
    authority, reason = exact_event_source_authority(
        payload, station="NZWN", local_date="2026-08-27",
    )
    assert authority is None
    assert reason == "event_source_contract_duplicate"

    payload = contract()
    payload["rows"][0]["declared_station_code"] = "NZAA"
    authority, reason = exact_event_source_authority(
        payload, station="NZWN", local_date="2026-08-27",
    )
    assert authority is None
    assert reason == "event_station_identity_mismatch"


def test_provider_enumeration_revalidates_each_exact_row() -> None:
    payload = contract()
    second = contract(station="KATL", unit="F")["rows"][0]
    payload["rows"].append(second)
    rows = proven_event_station_dates(payload, provider="NOAA_WRH")
    assert set(rows) == {("NZWN", "2026-08-27"), ("KATL", "2026-08-27")}

    payload["rows"][0]["settlement_identity_status"] = "UNPROVEN"
    assert declared_event_station_dates(payload, provider="NOAA_WRH") == {
        ("NZWN", "2026-08-27"), ("KATL", "2026-08-27"),
    }
    assert ("NZWN", "2026-08-27") not in proven_event_station_dates(
        payload, provider="NOAA_WRH",
    )
