from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import work.bridge_station_max_jump_source_v1 as bridge
import work.capture_station_max_jump_atomic_v1 as atomic
from tests.test_event_source_authority_v1 import contract as source_contract


GENERATION = "weather-generation-uuww-1"
CAPTURED = "2026-08-21T09:40:50+00:00"


def weather_row(
    *,
    station: str = "UUWW",
    previous: float | None = 20.0,
    retained: float = 21.0,
    status: str = "PROVEN",
    local_date: str = "2026-08-21",
) -> dict:
    evidence = {
        "schema_version": bridge.EVIDENCE_SCHEMA_VERSION,
        "status": status,
        "reason": "same_station_day_high_water_monotonic",
        "station": station,
        "settlement_station": station,
        "market_station": station,
        "aviation_station": station,
        "local_date": local_date,
        "previous_station_day_high_water_c": previous,
        "retained_station_day_high_water_c": retained,
        "high_water_observation_utc": "2026-08-21T09:30:00+00:00",
        "high_water_first_seen_at_utc": "2026-08-21T09:31:05+00:00",
        "high_water_source_observation_id": "metar-observation-21c",
        "high_water_first_seen_status": "PROVEN",
        "capture_utc": CAPTURED,
        "recent_observations_c": [
            {"observed_at_utc": "2026-08-21T08:30:00+00:00", "temp_c": 19.0},
            {"observed_at_utc": "2026-08-21T09:00:00+00:00", "temp_c": 20.0},
            {"observed_at_utc": "2026-08-21T09:30:00+00:00", "temp_c": 21.0},
        ],
        "physical_pass_guard_influence": True,
        "positive_selection_influence": False,
        "decision_influence": False,
    }
    return {
        "icao": station,
        "city": "Moscow",
        "local_date": local_date,
        "captured_at_utc": CAPTURED,
        "capture_generation_id": GENERATION,
        "weather_facts": {
            "market_source_contract_v10": {"date_aligned": True},
            "same_station_aviation_high_water_evidence": evidence,
        },
        "decision_influence": False,
    }


def write_weather(path: Path, rows: list[dict]) -> None:
    path.write_text(json.dumps({
        "schema_version": bridge.WEATHER_SCHEMA_VERSION,
        "captured_at_utc": CAPTURED,
        "capture_generation_id": GENERATION,
        "rows": rows,
        "safety": {"paper_only": True, "decision_influence": False},
    }))


def write_trigger_claim(path: Path, **overrides) -> None:
    claim = {
        "station": "UUWW",
        "local_date": "2026-08-21",
        "source_observation_id": "metar-observation-21c",
        "source_first_seen_at_utc": "2026-08-21T09:31:05+00:00",
        "source_observed_at_utc": "2026-08-21T09:30:00+00:00",
        "source_high_water_c": 21.0,
        "canonical_ladder_high_water_c": 20.0,
        "claimed_at_utc": "2026-08-21T09:32:00+00:00",
        "decision_influence": False,
    }
    claim.update(overrides)
    identity = (
        f"{claim['station']}|{claim['local_date']}|"
        f"{claim['source_observation_id']}"
    )
    path.write_text(json.dumps({
        "schema_version": bridge.TRIGGER_CLAIM_SCHEMA_VERSION,
        "claims": {identity: claim},
    }))


def test_pre_ladder_trigger_claim_survives_canonical_high_water_update(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    claim_state = tmp_path / "claim.json"
    row = weather_row(previous=21.0, retained=21.0)
    write_weather(weather, [row])
    write_trigger_claim(claim_state)

    result = bridge.run_cycle(
        weather=weather,
        requests=requests,
        state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_state,
    )

    assert result["emitted"] == 1
    request = json.loads(requests.read_text().strip())
    assert request["previous_max_native"] == 20.0
    assert request["new_max_native"] == 21.0
    assert request["source_observation_id"] == "metar-observation-21c"
    assert request["pre_ladder_trigger_claim"]["decision_influence"] is False


def test_pre_ladder_trigger_claim_requires_exact_identity_and_clock(
    tmp_path: Path,
) -> None:
    mismatches = [
        {"source_high_water_c": 22.0},
        {"source_first_seen_at_utc": "2026-08-21T09:31:06+00:00"},
        {"source_observed_at_utc": "2026-08-21T09:29:59+00:00"},
        {"claimed_at_utc": "2026-08-21T09:50:00+00:00"},
    ]
    for index, overrides in enumerate(mismatches):
        weather = tmp_path / f"weather-{index}.json"
        requests = tmp_path / f"requests-{index}.jsonl"
        claim_state = tmp_path / f"claim-{index}.json"
        write_weather(weather, [weather_row(previous=21.0, retained=21.0)])
        write_trigger_claim(claim_state, **overrides)
        result = bridge.run_cycle(
            weather=weather,
            requests=requests,
            state_path=tmp_path / f"state-{index}.json",
            trigger_claim_state_path=claim_state,
        )
        assert result["emitted"] == 0
        assert not requests.exists()


def test_proven_uuww_jump_emits_one_atomic_request(tmp_path: Path) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    state = tmp_path / "state.json"
    write_weather(weather, [weather_row()])

    result = bridge.run_cycle(weather=weather, requests=requests, state_path=state)

    assert result["emitted"] == 1
    request = json.loads(requests.read_text().strip())
    assert request["station"] == "UUWW"
    assert request["station_timezone"] == "Europe/Moscow"
    assert request["native_unit"] == request["market_unit"] == "C"
    assert request["previous_max_native"] == 20.0
    assert request["new_max_native"] == 21.0
    assert request["trigger_source"] == "same_station_aviation_high_water"
    assert request["source_first_seen_at_utc"] == "2026-08-21T09:31:05+00:00"
    assert request["source_observation_id"] == "metar-observation-21c"
    assert request["source_first_seen_status"] == "PROVEN"
    assert request["bridge_emitted_at_utc"]
    assert [row["temp_native"] for row in request["causal_temperature_sequence"]] == [
        19.0, 20.0, 21.0,
    ]
    assert request["causal_temperature_sequence_status"] == "PROVEN"
    assert request["source_passport"]["settlement_source"].startswith("NOAA WRH")
    assert request["decision_influence"] is False
    assert request["orders_sent"] is False
    assert atomic.request_errors(
        request, datetime(2026, 8, 21, 9, 41, tzinfo=timezone.utc)
    ) == []


def test_noaa_multi_degree_jump_emits_every_exact_reached_step_immediately(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    write_weather(weather, [weather_row(previous=18.0, retained=21.0)])
    result = bridge.run_cycle(
        weather=weather, requests=requests, state_path=tmp_path / "state.json",
    )
    assert result["emitted"] == 3
    assert result["source_transition_candidates_observed"] == 3
    emitted = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [
        (row["previous_max_native"], row["new_max_native"])
        for row in emitted
    ] == [(18.0, 19.0), (19.0, 20.0), (20.0, 21.0)]
    assert [
        (row["reached_temperature"], row["target_temperature"])
        for row in emitted
    ] == [(19.0, 20.0), (20.0, 21.0), (21.0, 22.0)]
    assert len({row["transition_event_id"] for row in emitted}) == 3
    assert {row["source_event_id"] for row in emitted} == {
        "metar-observation-21c"
    }
    assert {row["source_observed_max_native"] for row in emitted} == {21.0}
    assert all(
        row["reason"] == "REACHED_STEP_FROM_MULTI_DEGREE_ADVANCE"
        for row in emitted
    )


def test_first_seen_max_is_observation_only_not_a_jump(tmp_path: Path) -> None:
    weather = tmp_path / "weather.json"
    write_weather(weather, [weather_row(previous=None)])
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
    )
    assert result["emitted"] == 0
    assert result["diagnostics"][0]["reason"] == "previous_high_water_missing"
    assert not (tmp_path / "requests.jsonl").exists()


def test_unproven_or_wrong_identity_never_emits(tmp_path: Path) -> None:
    unproven = weather_row(status="NO_EVIDENCE")
    wrong_identity = weather_row()
    wrong_identity["weather_facts"]["same_station_aviation_high_water_evidence"][
        "aviation_station"
    ] = "UUEE"
    weather = tmp_path / "weather.json"
    write_weather(weather, [unproven, wrong_identity])
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
    )
    assert result["emitted"] == 0
    assert {row["reason"] for row in result["diagnostics"]} == {
        "high_water_evidence_not_proven",
        "high_water_station_identity_mismatch",
    }


def test_invalid_first_seen_clock_never_emits(tmp_path: Path) -> None:
    row = weather_row()
    row["weather_facts"]["same_station_aviation_high_water_evidence"][
        "high_water_first_seen_at_utc"
    ] = "2026-08-21T09:50:00+00:00"
    weather = tmp_path / "weather.json"
    write_weather(weather, [row])
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
    )
    assert result["emitted"] == 0
    assert result["diagnostics"][0]["reason"] == (
        "source_first_seen_clock_invalid"
    )


def test_existing_wu_emitter_ownership_is_not_duplicated(tmp_path: Path) -> None:
    weather = tmp_path / "weather.json"
    write_weather(weather, [weather_row(station="RPLL")])
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
    )
    assert result["emitted"] == 0
    assert result["diagnostics"] == []


def test_dynamic_noaa_contract_emits_nzwn_request_and_records_authority(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    contract_path = tmp_path / "contract.json"
    write_weather(weather, [weather_row(station="NZWN", local_date="2026-08-21")])
    contract_path.write_text(json.dumps(source_contract(
        station="NZWN", local_date="2026-08-21",
    )))

    result = bridge.run_cycle(
        weather=weather,
        requests=requests,
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path,
    )

    assert result["emitted"] == 1
    assert result["source_transition_candidates_observed"] == 1
    assert result["intake_delivery_gaps"] == 0
    request = json.loads(requests.read_text())
    assert request["event_source_authority"]["provider"] == "NOAA_WRH"
    assert request["event_source_contract_hash"] == "a" * 64
    assert request["source_passport"]["settlement_source"].startswith("NOAA WRH")
    assert atomic.request_errors(
        request, datetime(2026, 8, 21, 9, 41, tzinfo=timezone.utc),
    ) == []


def test_declared_but_unproven_noaa_contract_is_visible_and_fail_closed(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    contract_path = tmp_path / "contract.json"
    write_weather(weather, [weather_row(station="NZWN", local_date="2026-08-21")])
    payload = source_contract(station="NZWN", local_date="2026-08-21")
    payload["rows"].append(dict(payload["rows"][0]))
    contract_path.write_text(json.dumps(payload))
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path,
    )
    assert result["emitted"] == 0
    assert result["diagnostics"][0]["reason"] == (
        "event_source_contract_duplicate"
    )
    assert not (tmp_path / "requests.jsonl").exists()


def test_fahrenheit_noaa_market_is_visible_and_never_coerced_to_celsius_request(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    contract_path = tmp_path / "contract.json"
    write_weather(weather, [weather_row(station="KATL", local_date="2026-08-21")])
    contract_path.write_text(json.dumps(source_contract(
        station="KATL", local_date="2026-08-21", unit="F",
    )))
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path,
    )
    assert result["emitted"] == 0
    assert result["authoritative_high_water_advances_observed"] == 1
    assert result["source_transition_candidates_observed"] == 0
    assert result["unsupported_transition_observations"] == 1
    assert result["intake_delivery_gaps"] == 0
    assert result["diagnostics"][0]["reason"] == (
        "market_unit_not_supported_by_celsius_transition_bridge"
    )
    assert not (tmp_path / "requests.jsonl").exists()


def test_dynamic_rkpk_two_reached_steps_are_distinct_and_replay_is_deduplicated(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    state = tmp_path / "state.json"
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(source_contract(
        station="RKPK", local_date="2026-08-21",
    )))

    first_row = weather_row(
        station="RKPK", local_date="2026-08-21", previous=32.0, retained=33.0,
    )
    first_row["weather_facts"]["same_station_aviation_high_water_evidence"][
        "high_water_source_observation_id"
    ] = "rkpk-source-33"
    write_weather(weather, [first_row])
    first = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path,
    )

    second_row = weather_row(
        station="RKPK", local_date="2026-08-21", previous=33.0, retained=34.0,
    )
    second_row["weather_facts"]["same_station_aviation_high_water_evidence"][
        "high_water_source_observation_id"
    ] = "rkpk-source-34"
    write_weather(weather, [second_row])
    second = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path,
    )
    replay = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path,
    )

    rows = [json.loads(line) for line in requests.read_text().splitlines()]
    assert first["emitted"] == 1
    assert second["emitted"] == 1
    assert replay["emitted"] == 0
    assert [(row["reached_temperature"], row["target_temperature"]) for row in rows] == [
        (33.0, 34.0), (34.0, 35.0),
    ]
    assert rows[0]["transition_event_id"] != rows[1]["transition_event_id"]
    assert replay["diagnostics"][0]["status"] == "DUPLICATE_SUPPRESSED"


def test_replay_is_idempotent_and_never_duplicates_request(tmp_path: Path) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    state = tmp_path / "state.json"
    write_weather(weather, [weather_row()])
    first = bridge.run_cycle(weather=weather, requests=requests, state_path=state)
    second = bridge.run_cycle(weather=weather, requests=requests, state_path=state)
    assert first["emitted"] == 1
    assert second["emitted"] == 0
    assert second["diagnostics"][0]["status"] == "DUPLICATE_SUPPRESSED"
    assert len(requests.read_text().splitlines()) == 1


def test_noaa_timezone_mismatch_is_rejected_by_atomic_worker(tmp_path: Path) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    write_weather(weather, [weather_row()])
    bridge.run_cycle(
        weather=weather,
        requests=requests,
        state_path=tmp_path / "state.json",
    )
    request = json.loads(requests.read_text().strip())
    request["station_timezone"] = "UTC"
    assert "station_timezone_mismatch" in atomic.request_errors(
        request, datetime(2026, 8, 21, 9, 41, tzinfo=timezone.utc)
    )


def test_systemd_bridge_is_post_generation_and_observation_only() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root / "deploy/systemd/weather-station-max-jump-source-bridge-v1.service"
    ).read_text()
    drop_in = (
        root
        / "deploy/systemd/weather-temperature-ladder-books.service.d"
        / "75-station-max-jump-source-bridge.conf"
    ).read_text()
    assert "OnSuccess=weather-station-max-jump-source-bridge-v1.service" in drop_in
    assert "bridge_station_max_jump_source_v1.py" in service
    assert "weather_latest.json" in service
    assert "requests.jsonl" in service
    assert "settlement_source_identity_runtime_v1/latest.json" in service
    assert "polymeteo_executor" not in service
    assert "Telegram" not in service
    assert "orders" not in service.lower()
