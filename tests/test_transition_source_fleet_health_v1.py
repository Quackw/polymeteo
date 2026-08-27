from pathlib import Path

from work.build_transition_source_fleet_health_v1 import build_report


ROOT = Path(__file__).resolve().parents[1]


def row(station: str, provider: str, unit: str) -> dict:
    return {
        "icao": station,
        "declared_station_code": station,
        "polymarket_station_hint": station,
        "local_date": "2026-08-27",
        "event_slug": f"event-{station.lower()}",
        "event_url": f"https://example.test/{station}",
        "event_found": True,
        "event_active": True,
        "event_closed": False,
        "settlement_identity_ready": True,
        "settlement_identity_status": "MATCH",
        "source_match_status": "match",
        "polymarket_resolution_family": provider,
        "market_unit": unit,
        "contract_hash": f"hash-{station}",
    }


def contract(*rows: dict) -> dict:
    return {
        "schema_version": 1,
        "publication_status": "PUBLISHED",
        "target_dates": ["2026-08-27"],
        "summary": {"source_contract_coverage_status": "PROVEN"},
        "rows": list(rows),
    }


def proven_runtime() -> tuple[dict, dict, dict, dict]:
    bridge = {
        "source_contract_path": (
            "/opt/weather-hunt/state/server68/outputs/"
            "settlement_source_identity_runtime_v1/latest.json"
        ),
        "intake_delivery_gaps": 0,
    }
    return bridge, {"delivery_gaps": 0}, {"status": "PROVEN"}, {"status": "PROVEN"}


def test_all_celsius_noaa_markets_are_green() -> None:
    bridge, canary, topology, identity = proven_runtime()
    report = build_report(
        contract=contract(row("RKPK", "NOAA_WRH", "C"), row("NZWN", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
    )
    assert report["health"] == "GREEN"
    assert report["summary"]["market_events_checked"] == 2
    assert report["summary"]["transition_routes_supported"] == 2


def test_fahrenheit_and_separate_sources_are_visible_amber_not_silent() -> None:
    bridge, canary, topology, identity = proven_runtime()
    report = build_report(
        contract=contract(
            row("KATL", "NOAA_WRH", "F"),
            row("RCSS", "WU", "C"),
            row("HKO", "HKO", "C"),
        ),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
    )
    assert report["health"] == "AMBER"
    assert report["summary"]["transition_routes_explicit_unsupported"] == 1
    assert report["summary"]["transition_routes_observation_only"] == 2
    assert {item["station"] for item in report["market_rows"]} == {"KATL", "RCSS", "HKO"}


def test_delivery_gap_or_runtime_identity_failure_is_red() -> None:
    bridge, canary, topology, identity = proven_runtime()
    canary["delivery_gaps"] = 1
    report = build_report(
        contract=contract(row("RKPK", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
    )
    assert report["health"] == "RED"
    assert "transition_canary_delivery_gap" in report["checks"]["hard_failures"]


def test_systemd_runs_every_five_minutes_and_is_read_only() -> None:
    service = (ROOT / "deploy/systemd/weather-transition-source-fleet-health-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-transition-source-fleet-health-v1.timer").read_text()
    assert "build_transition_source_fleet_health_v1.py" in service
    assert "ProtectSystem=strict" in service
    assert "ReadWritePaths=-/opt/weather-hunt/state/server68/outputs/transition_source_fleet_health_v1" in service
    assert "OnUnitInactiveSec=5min" in timer
