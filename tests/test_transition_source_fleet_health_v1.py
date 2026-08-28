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


def profiles(*stations: str) -> dict:
    return {"daily_profiles": [
        {"station": station, "market_date": "2026-08-20"}
        for station in stations
    ]}


def test_all_celsius_noaa_markets_are_green() -> None:
    bridge, canary, topology, identity = proven_runtime()
    report = build_report(
        contract=contract(row("RKPK", "NOAA_WRH", "C"), row("NZWN", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("RKPK", "NZWN"),
    )
    assert report["health"] == "GREEN"
    assert report["summary"]["market_events_checked"] == 2
    assert report["summary"]["transition_routes_supported"] == 2
    assert report["summary"]["model_context_supported"] == 2
    assert report["summary"]["model_context_missing"] == 0


def test_supported_source_without_station_history_is_visible_amber() -> None:
    bridge, canary, topology, identity = proven_runtime()
    report = build_report(
        contract=contract(row("UUWW", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("RKPK"),
    )

    assert report["health"] == "AMBER"
    assert report["status"] == "NEEDS_COVERAGE"
    assert report["summary"]["model_context_missing"] == 1
    assert report["market_rows"][0]["model_context_reason"] == (
        "NO_PRIOR_CAUSAL_STATION_DAYS"
    )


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


def test_fahrenheit_route_is_supported_only_after_exact_runtime_proof() -> None:
    bridge, canary, topology, identity = proven_runtime()
    bridge.update({
        "fahrenheit_interval_route_boundary_id": (
            "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
        ),
        "fahrenheit_interval_route_status": "PROVEN",
        "fahrenheit_station_days_seen": 3,
    })
    report = build_report(
        contract=contract(row("KATL", "NOAA_WRH", "F")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("KATL"),
    )
    assert report["health"] == "GREEN"
    assert report["summary"]["transition_routes_supported"] == 1
    assert report["summary"]["transition_routes_explicit_unsupported"] == 0
    assert report["market_rows"][0]["transition_route"] == (
        "NOAA_WRH_F_MARKET_INTERVAL_TRANSITION_V2"
    )


def test_fahrenheit_route_does_not_promote_on_boundary_alone() -> None:
    bridge, canary, topology, identity = proven_runtime()
    bridge.update({
        "fahrenheit_interval_route_boundary_id": (
            "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
        ),
        "fahrenheit_interval_route_status": "AWAITING_EVIDENCE",
        "fahrenheit_station_days_seen": 0,
    })
    report = build_report(
        contract=contract(row("KATL", "NOAA_WRH", "F")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("KATL"),
    )
    assert report["health"] == "AMBER"
    assert report["summary"]["transition_routes_explicit_unsupported"] == 1


def test_deployed_provider_bridge_promotes_wu_and_hko_routes_to_supported() -> None:
    bridge, canary, topology, identity = proven_runtime()
    bridge["provider_routes_supported"] = ["NOAA_WRH", "WU", "HKO"]
    bridge["provider_route_boundary_id"] = "provider-route-boundary"
    report = build_report(
        contract=contract(
            row("RCSS", "WU", "C"), row("HKO", "HKO", "C"),
        ),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("RCSS", "HKO"),
    )
    assert report["health"] == "GREEN"
    assert report["summary"]["transition_routes_supported"] == 2
    assert report["summary"]["transition_routes_observation_only"] == 0
    assert report["summary"]["provider_route_boundary_id"] == (
        "provider-route-boundary"
    )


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


def test_causal_latency_over_five_minutes_is_red() -> None:
    bridge, canary, topology, identity = proven_runtime()
    canary.update({
        "causal_latency_status": "BROKEN",
        "causal_latency_over_300s": 1,
    })
    report = build_report(
        contract=contract(row("RKPK", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("RKPK"),
    )

    assert report["health"] == "RED"
    assert "transition_causal_latency_sla_breached" in report["checks"][
        "hard_failures"
    ]


def test_latency_health_uses_resource_boundary_without_hiding_history() -> None:
    bridge, canary, topology, identity = proven_runtime()
    canary.update({
        "causal_latency_status": "BROKEN",
        "causal_latency_over_300s": 7,
        "causal_latency_evaluation_boundary_id": "resource-priority-boundary",
        "post_latency_boundary_measured_cards": 1,
        "post_latency_boundary_over_300s": 0,
        "post_latency_boundary_status": "PROVEN",
    })
    report = build_report(
        contract=contract(row("RKPK", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        frozen_profiles=profiles("RKPK"),
    )

    assert report["health"] == "GREEN"
    assert report["summary"]["canary_causal_latency_over_300s"] == 0
    assert report["summary"]["canary_historical_latency_over_300s"] == 7
    assert report["summary"]["canary_post_boundary_measured_cards"] == 1


def test_default_preflight_checks_today_and_tomorrow(monkeypatch) -> None:
    bridge, canary, topology, identity = proven_runtime()
    current = row("RKPK", "NOAA_WRH", "C")
    current["local_date"] = "2099-08-27"
    tomorrow = row("NZWN", "NOAA_WRH", "C")
    tomorrow["local_date"] = "2099-08-28"
    payload = contract(current, tomorrow)
    payload["target_dates"] = ["2099-08-27", "2099-08-28"]

    report = build_report(
        contract=payload,
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
    )

    assert report["target_dates"] == ["2099-08-27", "2099-08-28"]
    assert report["summary"]["dates_checked"] == {
        "2099-08-27": 1,
        "2099-08-28": 1,
    }


def test_unpublished_future_event_is_visible_amber_not_false_red(monkeypatch) -> None:
    bridge, canary, topology, identity = proven_runtime()
    missing = row("ZSJN", "UNPROVEN", "")
    missing.update({
        "local_date": "2099-08-29",
        "event_found": False,
        "event_active": False,
        "settlement_identity_ready": False,
    })
    payload = contract(missing)
    payload["target_dates"] = ["2099-08-29"]

    report = build_report(
        contract=payload,
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2099-08-29",
    )

    assert report["health"] == "AMBER"
    assert report["summary"]["source_identity_unproven"] == 0
    assert report["summary"]["future_events_not_listed"] == 1
    assert report["market_rows"][0]["transition_route"] == (
        "EVENT_NOT_LISTED_YET"
    )
    assert report["market_rows"][0]["source_identity"] == "NOT_APPLICABLE"
    assert "exact_source_identity_unproven" not in report["checks"][
        "hard_failures"
    ]


def test_current_closeout_source_mismatch_is_red() -> None:
    bridge, canary, topology, identity = proven_runtime()
    report = build_report(
        contract=contract(row("NZWN", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        closeouts={"passports": {
            "NZWN|2026-08-27": {
                "source_kind": "wu_daily_history",
                "status": "NO_EVIDENCE",
            }
        }},
    )

    assert report["health"] == "RED"
    assert report["summary"]["closeout_source_mismatches"] == 1
    assert "closeout_event_source_contract_mismatch" in report["checks"]["hard_failures"]


def test_preboundary_finalized_mismatch_is_visible_but_not_red() -> None:
    bridge, canary, topology, identity = proven_runtime()
    mismatch = {
        "station": "NZWN",
        "market_date": "2026-08-27",
        "legacy_source_kind": "wu_daily_history",
        "exact_source_kind": "noaa_wrh_timeseries",
    }
    report = build_report(
        contract=contract(row("NZWN", "NOAA_WRH", "C")),
        bridge=bridge,
        canary=canary,
        topology=topology,
        identity=identity,
        target_date="2026-08-27",
        closeouts={
            "passports": {"NZWN|2026-08-27": {
                "source_kind": "wu_daily_history",
                "status": "PROVEN",
                "source_finalized": True,
            }},
            "summary": {"event_source_binding": {
                "legacy_finalized_source_mismatches": [mismatch],
            }},
        },
    )

    assert report["health"] == "GREEN"
    assert report["summary"]["legacy_preboundary_closeouts_preserved"] == 1
    assert report["market_rows"][0]["closeout_source_binding"] == (
        "LEGACY_PREBOUNDARY_FINAL_PRESERVED"
    )


def test_systemd_runs_every_five_minutes_and_is_read_only() -> None:
    service = (ROOT / "deploy/systemd/weather-transition-source-fleet-health-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-transition-source-fleet-health-v1.timer").read_text()
    assert "build_transition_source_fleet_health_v1.py" in service
    assert "ProtectSystem=strict" in service
    assert "--official-closeouts" in service
    assert "--observations" in service
    assert "--frozen-profiles" in service
    assert "ReadWritePaths=-/opt/weather-hunt/state/server68/outputs/transition_source_fleet_health_v1" in service
    assert "OnUnitInactiveSec=5min" in timer
