from __future__ import annotations

from work.build_weather_source_authority_audit_v1 import (
    authority_receipt_replay,
    REPLAY_STATE_SCHEMA,
    build_audit,
    empty_replay_state,
    replay_summary,
    update_replay_state,
)


def test_oversized_legacy_hot_replay_is_compacted_without_losing_aggregates() -> None:
    result = payload(atomic_event())
    state = empty_replay_state(generated_at_utc="2026-08-12T00:00:00+00:00")
    state["generation_count"] = 500
    state["verdict_counts"] = {"GREEN": 500}
    state["recent_generations"] = [{"n": value} for value in range(400)]
    state["recent_authority_generations"] = [
        {"capture_generation_id": f"g-{value}", "rows": []}
        for value in range(200)
    ]
    compacted, added = update_replay_state(state, result)
    assert added is True
    assert compacted["generation_count"] == 501
    assert compacted["verdict_counts"]["GREEN"] == 501
    assert len(compacted["recent_generations"]) <= 24
    assert len(compacted["recent_authority_generations"]) <= 12


GEN = "11111111-1111-1111-1111-111111111111"


def book_row(
    station: str = "EPWA",
    *,
    unit: str = "C",
    settlement_station: str | None = None,
) -> dict:
    return {
        "icao": station,
        "city": "Warsaw",
        "local_date": "2026-08-12",
        "event_slug": "warsaw-august-12",
        "market_unit": unit,
        "capture_generation_id": GEN,
        "weather_facts": {
            "market_source_contract_v10": {
                "market_station": station,
                "settlement_station": settlement_station or station,
                "market_temperature_unit": unit,
            }
        },
    }


def atomic_event(
    station: str = "EPWA",
    *,
    unit: str = "C",
    operational: float = 22.0,
    settlement: float | None = 22.0,
    running: float | None = None,
    observation_ids: list[str] | None = None,
) -> dict:
    intraday = {
        "status": "PROVEN" if settlement is not None else "NO_EVIDENCE",
        "station": station,
        "local_date": "2026-08-12",
        "native_unit": unit,
        "station_day_max_native": settlement,
        "settlement_source_identity_status": "PROVEN" if settlement is not None else None,
        "observation_ids": observation_ids if observation_ids is not None else [station],
        "positive_yes_proof_candidate": settlement is not None,
    }
    return {
        "icao": station,
        "city": "Warsaw",
        "local_date": "2026-08-12",
        "event_slug": "warsaw-august-12",
        "market_unit": unit,
        "capture_generation_id": GEN,
        "weather": {
            "market_station": station,
            "settlement_station": station,
            "operational_running_daily_max_c": operational,
            "running_daily_max_c": operational if running is None else running,
            "source": "wu_fast_station_day_high_water",
            "source_status": "operational_fast_available_history_confirmed",
            "wu_intraday_settlement_station_observation": intraday,
            "aviation_context": {"retained_station_day_high_water_c": operational},
            "official_history_finalized": False,
        },
    }


def payload(event: dict, rows: list[dict] | None = None, registry: dict | None = None) -> dict:
    return build_audit(
        book_rows=rows if rows is not None else [book_row(event["icao"], unit=event["market_unit"])],
        atomic={"capture_generation_id": GEN, "events": [event]},
        registry=registry if registry is not None else {event["icao"]: {"units": "m"}},
        generated_at_utc="2026-08-12T15:00:00+00:00",
    )


def test_aligned_settlement_and_operational_sources_are_green() -> None:
    result = payload(atomic_event())
    row = result["rows"][0]
    assert result["overall_status"] == "PROVEN"
    assert row["verdict"] == "GREEN"
    assert row["new_positive_paper_entry_allowed"] is True
    assert row["blockers"] == []


def test_warsaw_operational_23_vs_settlement_22_fails_closed() -> None:
    result = payload(atomic_event(operational=23.0, settlement=22.0))
    row = result["rows"][0]
    assert result["overall_status"] == "BROKEN"
    assert row["verdict"] == "BROKEN"
    assert row["new_positive_paper_entry_allowed"] is False
    assert "operational_settlement_max_conflict" in row["warnings"]
    assert "operational_only_source_controls_probability_surface" in row["blockers"]


def test_market_missing_from_atomic_is_broken_like_panama_omission() -> None:
    result = build_audit(
        book_rows=[book_row("MPMG")],
        atomic={"capture_generation_id": GEN, "events": []},
        registry={"MPMG": {"units": "m"}},
        generated_at_utc="2026-08-12T15:00:00+00:00",
    )
    row = result["rows"][0]
    assert row["verdict"] == "BROKEN"
    assert row["blockers"] == ["book_market_missing_from_atomic_probability_passport"]


def test_station_substitution_and_wrong_registry_observation_fail_closed() -> None:
    event = atomic_event("MPMG", observation_ids=["MPTO"])
    rows = [book_row("MPMG", settlement_station="MPTO")]
    result = payload(
        event,
        rows=rows,
        registry={
            "MPMG": {
                "settlement_expected_observation_id": "MPMG",
                "nearby_reference_station": "MPTO",
                "nearby_reference_is_settlement_eligible": "false",
            }
        },
    )
    row = result["rows"][0]
    assert row["new_positive_paper_entry_allowed"] is False
    assert "book_settlement_station_mismatch" in row["blockers"]
    assert "intraday_observation_id_substitution" in row["blockers"]


def test_unit_mismatch_fails_closed() -> None:
    result = payload(atomic_event(unit="F"), rows=[book_row(unit="C")])
    row = result["rows"][0]
    assert "book_atomic_market_unit_mismatch" in row["blockers"]
    assert "contract_market_unit_mismatch" in row["blockers"]


def test_missing_settlement_proof_is_no_evidence_not_green() -> None:
    result = payload(atomic_event(settlement=None))
    row = result["rows"][0]
    assert row["verdict"] == "NO_EVIDENCE"
    assert row["new_positive_paper_entry_allowed"] is False
    assert "settlement_authorized_max_missing" in row["warnings"]


def test_stale_identity_bound_settlement_max_is_diagnostic_not_authority() -> None:
    event = atomic_event(operational=23.0, settlement=22.0)
    proof = event["weather"]["wu_intraday_settlement_station_observation"]
    proof["status"] = "NO_EVIDENCE"
    proof["rejection_reasons"] = ["intraday_receipt_not_fresh_at_book_capture"]
    result = payload(event)
    row = result["rows"][0]
    assert row["verdict"] == "NO_EVIDENCE"
    assert row["source_authority"]["diagnostic_settlement_max_c"] == 22.0
    assert row["source_authority"]["potential_stale_source_conflict"] is True
    assert "stale_settlement_max_disagrees_with_operational" in row["warnings"]
    assert row["blockers"] == []


def test_london_retained_high_water_survives_temporary_source_regression() -> None:
    event = atomic_event("EGLC", operational=24.0, settlement=25.0)
    proof = event["weather"]["wu_intraday_settlement_station_observation"]
    proof.update({
        "status": "NO_EVIDENCE",
        "reason": "source_max_regression_retained",
        "rejection_reasons": ["source_station_day_max_regressed"],
        "raw_station_day_max_native": 24.0,
        "station_day_high_water_evidence": {
            "schema_version": "wu_intraday_station_day_high_water_evidence_v1",
            "station": "EGLC",
            "local_date": "2026-08-12",
            "native_unit": "C",
            "query_role": "settlement",
            "settlement_source_identity_status": "PROVEN",
            "settlement_query_matches_registry": True,
            "station_day_max_native": 25.0,
            "provisional_not_final": True,
            "decision_influence": False,
        },
    })
    result = payload(
        event,
        rows=[book_row("EGLC")],
        registry={"EGLC": {"settlement_expected_observation_id": "EGLC"}},
    )
    row = result["rows"][0]
    assert row["verdict"] == "GREEN"
    assert row["new_positive_paper_entry_allowed"] is True
    assert row["source_authority"]["authorized_max_c"] == 25.0
    assert row["source_authority"]["basis"] == (
        "wu_intraday_retained_station_day_high_water"
    )
    assert row["source_authority"]["source_conflict"] is False
    assert "operational_source_lags_settlement_high_water" in row["warnings"]


def test_known_physical_settlement_divergence_is_broken_even_when_receipt_stale() -> None:
    event = atomic_event("ZGSZ", operational=34.0, settlement=36.0, observation_ids=["45035"])
    proof = event["weather"]["wu_intraday_settlement_station_observation"]
    proof["status"] = "NO_EVIDENCE"
    proof["rejection_reasons"] = ["intraday_receipt_not_fresh_at_book_capture"]
    result = payload(
        event,
        rows=[book_row("ZGSZ")],
        registry={
            "ZGSZ": {
                "settlement_expected_observation_id": "45035",
                "physical_settlement_role_divergence": "true",
            }
        },
    )
    row = result["rows"][0]
    assert row["verdict"] == "BROKEN"
    assert "known_physical_settlement_divergence_controls_probability_surface" in row["blockers"]


def test_hko_uses_dedicated_official_live_source_without_wu_registry() -> None:
    event = atomic_event("HKO", settlement=None, operational=34.5)
    event["weather"]["hko_running_daily_max_c"] = 34.5
    event["weather"]["source"] = "hko_regional_weather_running_max"
    result = payload(event, rows=[book_row("HKO")], registry={})
    row = result["rows"][0]
    assert row["verdict"] == "GREEN"
    assert row["source_authority"]["basis"] == "hko_official_live"


def test_ltfm_uses_noaa_metar_contract_without_wu_registry() -> None:
    event = atomic_event("LTFM", settlement=None, operational=28.0)
    event["weather"]["aviation_context"]["retained_station_day_high_water_c"] = 28.0
    event["weather"]["source"] = "accumulated_metar"
    event["weather"]["source_status"] = "metar_running_max_available"
    result = payload(event, rows=[book_row("LTFM")], registry={})
    row = result["rows"][0]
    assert row["verdict"] == "GREEN"
    assert row["source_authority"]["basis"] == "noaa_metar_settlement_station"
    assert "settlement_station_missing_from_registry" not in row["blockers"]


def test_future_event_is_pending_not_missing_evidence() -> None:
    event = atomic_event(settlement=None, operational=None)
    event["local_date"] = "2026-08-13"
    event["event_slug"] = "warsaw-august-13"
    event["capture_local_date"] = "2026-08-12"
    event["weather"]["wu_intraday_settlement_station_observation"]["local_date"] = "2026-08-13"
    rows = [book_row()]
    rows[0]["local_date"] = "2026-08-13"
    rows[0]["event_slug"] = "warsaw-august-13"
    result = payload(event, rows=rows)
    assert result["rows"][0]["verdict"] == "FUTURE_PENDING"
    assert result["summary"]["future_pending_count"] == 1


def test_fahrenheit_intraday_max_is_normalized_before_comparison() -> None:
    event = atomic_event("KLGA", unit="F", operational=30.0, settlement=86.0)
    result = payload(event, rows=[book_row("KLGA", unit="F")])
    row = result["rows"][0]
    assert row["verdict"] == "GREEN"
    assert round(row["source_authority"]["authorized_max_c"], 3) == 30.0


def test_safety_contract_never_changes_external_actions() -> None:
    result = payload(atomic_event())
    assert result["safety"] == {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "live_changed": False,
        "risk_changed": False,
        "orders_sent": False,
        "telegram_sent": False,
    }


def test_generation_replay_is_idempotent_and_exposes_recurring_city_blocker() -> None:
    broken = payload(atomic_event(operational=23.0, settlement=22.0))
    state, added = update_replay_state({}, broken)
    assert added is True
    assert state["schema_version"] == REPLAY_STATE_SCHEMA
    assert state["generation_count"] == 1

    duplicate, added = update_replay_state(state, broken)
    assert added is False
    assert duplicate["generation_count"] == 1
    assert len(duplicate["recent_authority_generations"]) == 1

    legacy_state = dict(state)
    legacy_state.pop("recent_authority_generations")
    migrated, added = update_replay_state(legacy_state, broken)
    assert added is False
    assert migrated["generation_count"] == 1
    assert migrated["recent_authority_generations"][0]["capture_generation_id"] == GEN

    second = payload(atomic_event(operational=23.0, settlement=22.0))
    second["capture_generation_id"] = "22222222-2222-2222-2222-222222222222"
    second["rows"][0]["capture_generation_id"] = second["capture_generation_id"]
    second["generated_at_utc"] = "2026-08-12T15:05:00+00:00"
    state, added = update_replay_state(duplicate, second)
    assert added is True
    summary = replay_summary(state)
    assert summary["generation_count"] == 2
    assert summary["stations_with_recurring_blockers"] == 1
    warsaw = summary["station_rows"][0]
    assert warsaw["station"] == "EPWA"
    assert warsaw["recurring_blocker_counts"] == {
        "operational_only_source_controls_probability_surface": 2
    }
    assert summary["decision_influence"] is False
    receipts = authority_receipt_replay(state)
    assert receipts["generation_count"] == 2
    assert receipts["generations"][0]["capture_generation_id"] == GEN
    assert receipts["generations"][0]["rows"][0]["capture_generation_id"] == GEN
    assert receipts["decision_influence"] is False


def test_generation_replay_rejects_corrupt_state_before_counting() -> None:
    result = payload(atomic_event())
    try:
        update_replay_state({"schema_version": "wrong"}, result)
    except ValueError as exc:
        assert "schema mismatch" in str(exc)
    else:
        raise AssertionError("corrupt replay state must fail closed")


def test_generation_replay_counts_one_station_once_when_two_market_dates_share_generation() -> None:
    result = payload(atomic_event(operational=23.0, settlement=22.0))
    tomorrow = dict(result["rows"][0])
    tomorrow["local_date"] = "2026-08-13"
    tomorrow["event_slug"] = "warsaw-august-13"
    tomorrow["verdict"] = "FUTURE_PENDING"
    tomorrow["blockers"] = []
    result["rows"].append(tomorrow)

    state, added = update_replay_state({}, result)
    assert added is True
    summary = replay_summary(state)
    warsaw = summary["station_rows"][0]
    assert state["generation_count"] == 1
    assert warsaw["generation_count"] == 1
    assert warsaw["last_verdict"] == "BROKEN"
    assert warsaw["blocker_counts"] == {
        "operational_only_source_controls_probability_surface": 1
    }
    assert warsaw["recurring_blocker_counts"] == {}
