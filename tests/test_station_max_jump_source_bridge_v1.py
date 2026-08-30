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


def source_receipt(*, authority: dict) -> dict:
    observation = {"icao": "UUWW", "temp_c": 21.0, "raw": "UUWW receipt"}
    identity = {
        "station": "UUWW",
        "local_date": "2026-08-21",
        "previous_max_c": 20.0,
        "new_max_c": 21.0,
        "source_observation_id": "metar-observation-21c",
        "source_first_seen_at_utc": "2026-08-21T09:31:05+00:00",
        "source_persisted_at_utc": "2026-08-21T09:31:06+00:00",
    }
    return {
        "schema_version": "source_high_water_receipt_v1",
        "receipt_id": bridge._sha256(identity),
        **identity,
        "provider": "metar_noaa",
        "source_first_seen_status": "PROVEN",
        "source_observation": observation,
        "source_observation_sha256": bridge._sha256(observation),
        "safety": {
            "paper_only": True, "decision_influence": False,
            "orders_sent": False, "live_changed": False,
            "risk_changed": False, "telegram_sent": False,
        },
    }


def write_exact_receipt_claim(path: Path, authority: dict) -> None:
    claim = {
        "station": "UUWW",
        "local_date": "2026-08-21",
        "source_observation_id": "metar-observation-21c",
        "source_first_seen_at_utc": "2026-08-21T09:31:05+00:00",
        "source_observed_at_utc": "2026-08-21T09:30:00+00:00",
        "source_high_water_c": 21.0,
        "canonical_ladder_high_water_c": 20.0,
        "claimed_at_utc": "2026-08-21T09:31:07+00:00",
        "event_source_authority": authority,
        "decision_influence": False,
    }
    path.write_text(json.dumps({
        "schema_version": bridge.TRIGGER_CLAIM_SCHEMA_VERSION,
        "claims": {"UUWW|2026-08-21|metar-observation-21c": claim},
    }))


def write_wu_state(path: Path, *, station: str, maximum: float, observed: str) -> None:
    payload_hash = "b" * 64
    local_date = "2026-08-21"
    row = {
        "status": "PROVEN",
        "station": station,
        "local_date": local_date,
        "native_unit": "C",
        "query_role": "settlement",
        "expected_observation_id": station,
        "observation_ids": [station],
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "station_day_max_native": maximum,
        "station_day_max_observed_at_utc": observed,
        "station_day_max_first_seen_at_utc": "2026-08-21T09:31:00+00:00",
        "station_day_max_source_payload_sha256": payload_hash,
        "normalized_observations": [{
            "observed_at_utc": observed,
            "observed_at_local": "2026-08-21T17:30:00+08:00",
            "temp_native": maximum,
        }],
    }
    row["station_day_high_water_evidence"] = {
        key: row[key] for key in (
            "station", "local_date", "native_unit", "query_role",
            "expected_observation_id", "observation_ids",
            "settlement_source_identity_status",
            "settlement_query_matches_registry", "station_day_max_native",
            "station_day_max_observed_at_utc",
            "station_day_max_first_seen_at_utc",
            "station_day_max_source_payload_sha256",
        )
    }
    path.write_text(json.dumps({
        "schema_version": "wu_intraday_station_observations_state_v1",
        "station_days": {f"{station}|{local_date}": row},
        "safety": dict(bridge.SAFETY),
    }))


def write_hko_snapshot(path: Path, *, maximum: float, observed: str) -> None:
    path.write_text(json.dumps({
        "schema_version": "hko_official_temperature_v5",
        "collector_sha256": "c" * 64,
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-21",
        "observed_at_utc": observed,
        "generated_at_utc": "2026-08-21T09:31:00+00:00",
        "hko_current_temp_c": maximum,
        "hko_running_daily_max_c": maximum,
        "settlement_source_status": "verified_live_provisional",
        "live_source_status": "live_provisional_available",
        "live_source": "Hong Kong Observatory Regional Weather",
        "live_source_url": "https://www.weather.gov.hk/example",
        "safety": {
            "paper_only": True, "live_enabled": False, "orders_sent": False,
            "telegram_sent": False, "risk_changed": False,
        },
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


def test_pre_ladder_fast_path_emits_before_ladder_high_water_update(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    claim_state = tmp_path / "claim.json"
    write_weather(weather, [weather_row(previous=20.0, retained=20.0)])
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
    assert request["pre_ladder_trigger_claim"]["fast_path"] is True
    assert request["captured_at_utc"] >= request["pre_ladder_trigger_claim"]["claimed_at_utc"]


def test_receipt_direct_candidate_matches_ladder_semantics_with_stale_cached_row(
    tmp_path: Path,
) -> None:
    contract = source_contract(station="UUWW", local_date="2026-08-21")
    authority, reason = bridge.exact_event_source_authority(
        contract, station="UUWW", local_date="2026-08-21",
    )
    assert reason == "event_source_authority_proven"
    assert authority is not None
    stale = weather_row(previous=19.0, retained=20.0)
    stale["weather_facts"]["same_station_aviation_high_water_evidence"][
        "recent_observations_c"
    ] = [
        {"observed_at_utc": "2026-08-21T08:30:00+00:00", "temp_c": 19.0},
        {"observed_at_utc": "2026-08-21T09:00:00+00:00", "temp_c": 20.0},
    ]
    payload = {
        "schema_version": bridge.WEATHER_SCHEMA_VERSION,
        "captured_at_utc": CAPTURED,
        "capture_generation_id": GENERATION,
        "rows": [stale],
    }
    claim_path = tmp_path / "claims.json"
    write_exact_receipt_claim(claim_path, authority)
    direct, direct_reason = bridge.build_requests_from_source_receipt(
        receipt=source_receipt(authority=authority),
        trigger_claim_state=json.loads(claim_path.read_text()),
        weather_payload=payload,
        source_contract=contract,
        captured_at_utc="2026-08-21T09:31:08+00:00",
    )
    assert direct_reason == "fast_path_request_created"
    assert len(direct) == 1

    canonical_row = weather_row(previous=20.0, retained=21.0)
    canonical, canonical_reason = bridge.build_request(
        canonical_row,
        weather_generation_id=GENERATION,
        weather_captured_at_utc=CAPTURED,
        event_source_authority=authority,
        require_event_source_authority=True,
    )
    assert canonical_reason == "request_created"
    assert canonical is not None
    assert bridge._semantic_request_projection(direct[0]) == (
        bridge._semantic_request_projection(canonical)
    )


def test_receipt_shadow_mode_never_appends_request(tmp_path: Path) -> None:
    contract = source_contract(station="UUWW", local_date="2026-08-21")
    authority, _ = bridge.exact_event_source_authority(
        contract, station="UUWW", local_date="2026-08-21",
    )
    assert authority is not None
    weather = tmp_path / "weather.json"
    row = weather_row(previous=19.0, retained=20.0)
    row["weather_facts"]["same_station_aviation_high_water_evidence"][
        "recent_observations_c"
    ] = [
        {"observed_at_utc": "2026-08-21T08:30:00+00:00", "temp_c": 19.0},
        {"observed_at_utc": "2026-08-21T09:00:00+00:00", "temp_c": 20.0},
    ]
    write_weather(weather, [row])
    claim_path = tmp_path / "claims.json"
    write_exact_receipt_claim(claim_path, authority)
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps(source_receipt(authority=authority)))
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(contract))
    requests = tmp_path / "requests.jsonl"

    result = bridge.run_cycle(
        weather=weather,
        requests=requests,
        state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_path,
        source_contract_path=contract_path,
        source_receipt_path=receipt_path,
        fast_path_state_path=tmp_path / "fast.json",
        fast_path_mode="shadow",
    )

    assert result["fast_path_direct_candidates"] == 1
    # The old stale ladder row itself has no 20->21 advance; shadow must not
    # make the direct candidate economically visible.
    assert result["emitted"] == 1  # stale row's historical 19->20 only
    emitted = [json.loads(line) for line in requests.read_text().splitlines()]
    assert all(row["new_max_native"] != 21.0 for row in emitted)
    fast = json.loads((tmp_path / "fast.json").read_text())
    assert fast["candidate_count"] == 1
    assert fast["comparison_count"] == 0


def test_receipt_active_mode_emits_once_from_same_canonical_writer(tmp_path: Path) -> None:
    contract = source_contract(station="UUWW", local_date="2026-08-21")
    authority, _ = bridge.exact_event_source_authority(
        contract, station="UUWW", local_date="2026-08-21",
    )
    assert authority is not None
    weather = tmp_path / "weather.json"
    stale = weather_row(previous=20.0, retained=20.0)
    stale["weather_facts"]["same_station_aviation_high_water_evidence"][
        "recent_observations_c"
    ] = [
        {"observed_at_utc": "2026-08-21T08:30:00+00:00", "temp_c": 19.0},
        {"observed_at_utc": "2026-08-21T09:00:00+00:00", "temp_c": 20.0},
    ]
    write_weather(weather, [stale])
    claim_path = tmp_path / "claims.json"
    write_exact_receipt_claim(claim_path, authority)
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps(source_receipt(authority=authority)))
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(contract))
    requests = tmp_path / "requests.jsonl"

    first = bridge.run_cycle(
        weather=weather, requests=requests, state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_path, source_contract_path=contract_path,
        source_receipt_path=receipt_path,
        fast_path_state_path=tmp_path / "fast.json", fast_path_mode="active",
    )
    second = bridge.run_cycle(
        weather=weather, requests=requests, state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_path, source_contract_path=contract_path,
        source_receipt_path=receipt_path,
        fast_path_state_path=tmp_path / "fast.json", fast_path_mode="active",
    )
    emitted = [json.loads(line) for line in requests.read_text().splitlines()]
    assert first["emitted"] == 1
    assert second["emitted"] == 0
    assert len(emitted) == 1
    assert emitted[0]["source_receipt_fast_path"]["schema_version"] == (
        bridge.FAST_PATH_SCHEMA_VERSION
    )


def test_active_bridge_drains_every_immutable_receipt_in_claim_queue(
    tmp_path: Path,
) -> None:
    contract = source_contract(station="UUWW", local_date="2026-08-21")
    authority, _ = bridge.exact_event_source_authority(
        contract, station="UUWW", local_date="2026-08-21",
    )
    assert authority is not None
    weather = tmp_path / "weather.json"
    write_weather(weather, [weather_row(previous=20.0, retained=20.0)])
    receipt_dir = tmp_path / "receipts"
    receipt_dir.mkdir()
    claims: dict[str, dict] = {}
    for reached, observed_minute in ((21.0, 30), (22.0, 31)):
        previous = reached - 1.0
        observation_id = f"metar-observation-{int(reached)}c"
        first_seen = f"2026-08-21T09:{observed_minute + 1:02d}:05+00:00"
        persisted = f"2026-08-21T09:{observed_minute + 1:02d}:06+00:00"
        observed = f"2026-08-21T09:{observed_minute:02d}:00+00:00"
        observation = {
            "icao": "UUWW", "temp_c": reached,
            "raw": f"UUWW receipt {int(reached)}C",
        }
        identity = {
            "station": "UUWW",
            "local_date": "2026-08-21",
            "previous_max_c": previous,
            "new_max_c": reached,
            "source_observation_id": observation_id,
            "source_first_seen_at_utc": first_seen,
            "source_persisted_at_utc": persisted,
        }
        receipt_id = bridge._sha256(identity)
        receipt = {
            "schema_version": "source_high_water_receipt_v1",
            "receipt_id": receipt_id,
            **identity,
            "provider": "metar_noaa",
            "source_first_seen_status": "PROVEN",
            "source_observation": observation,
            "source_observation_sha256": bridge._sha256(observation),
            "safety": {
                "paper_only": True, "decision_influence": False,
                "orders_sent": False, "live_changed": False,
                "risk_changed": False, "telegram_sent": False,
            },
        }
        (receipt_dir / f"{receipt_id}.json").write_text(json.dumps(receipt))
        claims[f"UUWW|2026-08-21|{observation_id}"] = {
            "station": "UUWW",
            "local_date": "2026-08-21",
            "source_observation_id": observation_id,
            "source_first_seen_at_utc": first_seen,
            "source_observed_at_utc": observed,
            "source_high_water_c": reached,
            "canonical_ladder_high_water_c": previous,
            "claimed_at_utc": f"2026-08-21T09:{observed_minute + 1:02d}:07+00:00",
            "source_receipt_id": receipt_id,
            "event_source_authority": authority,
            "decision_influence": False,
        }
    claim_path = tmp_path / "claims.json"
    claim_path.write_text(json.dumps({
        "schema_version": bridge.TRIGGER_CLAIM_SCHEMA_VERSION,
        "claims": claims,
    }))
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(contract))
    requests = tmp_path / "requests.jsonl"

    first = bridge.run_cycle(
        weather=weather, requests=requests, state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_path, source_contract_path=contract_path,
        source_receipt_path=None, source_receipt_dir_path=receipt_dir,
        fast_path_state_path=tmp_path / "fast.json", fast_path_mode="active",
    )
    second = bridge.run_cycle(
        weather=weather, requests=requests, state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_path, source_contract_path=contract_path,
        source_receipt_path=None, source_receipt_dir_path=receipt_dir,
        fast_path_state_path=tmp_path / "fast.json", fast_path_mode="active",
    )

    rows = [json.loads(line) for line in requests.read_text().splitlines()]
    assert first["fast_path_receipts_loaded"] == 2
    assert first["fast_path_direct_candidates"] == 2
    assert first["emitted"] == 2
    assert second["emitted"] == 0
    assert len({row["request_id"] for row in rows}) == 2
    assert [(row["reached_temperature"], row["target_temperature"]) for row in rows] == [
        (21.0, 22.0), (22.0, 23.0),
    ]


def test_canonical_bridge_drains_claim_arriving_while_worker_is_active(
    tmp_path: Path, monkeypatch,
) -> None:
    claim_state = tmp_path / "claim.json"
    claim_state.write_text(json.dumps({"claims": {"first": {"value": 1}}}))
    seen: list[str] = []

    def fake_cycle(**kwargs):
        seen.append(bridge._claim_generation(claim_state))
        return {"emitted": 1 if len(seen) == 2 else 0, "safety": dict(bridge.SAFETY)}

    sleeps = 0

    def fake_sleep(_seconds: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps == 1:
            claim_state.write_text(json.dumps({
                "claims": {"first": {"value": 1}, "second": {"value": 2}},
            }))

    monkeypatch.setattr(bridge, "run_cycle", fake_cycle)
    monkeypatch.setattr(bridge.time, "sleep", fake_sleep)
    result = bridge.run_until_claim_queue_quiet(
        weather=tmp_path / "weather.json",
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        trigger_claim_state_path=claim_state,
        quiet_checks=1,
        max_cycles=4,
    )

    assert result["claim_queue_quiet"] is True
    assert result["drain_cycles"] == 2
    assert result["emitted_total"] == 1
    assert seen[0] != seen[1]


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


def test_wu_route_sets_forward_baseline_then_emits_exact_new_step(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    state = tmp_path / "state.json"
    contract_path = tmp_path / "contract.json"
    wu_path = tmp_path / "wu.json"
    write_weather(weather, [weather_row(
        station="ZSJN", local_date="2026-08-21",
    )])
    contract_path.write_text(json.dumps(source_contract(
        station="ZSJN", local_date="2026-08-21", provider="WU",
    )))
    write_wu_state(
        wu_path, station="ZSJN", maximum=20.0,
        observed="2026-08-21T09:30:00+00:00",
    )
    first = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path, wu_state_path=wu_path,
    )
    assert first["emitted"] == 0
    assert first["diagnostics"][0]["status"] == "BASELINE_INITIALIZED"
    assert json.loads(state.read_text())["provider_route_boundary_id"] == (
        bridge.PROVIDER_ROUTE_BOUNDARY_ID
    )

    write_wu_state(
        wu_path, station="ZSJN", maximum=21.0,
        observed="2026-08-21T09:30:00+00:00",
    )
    second = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path, wu_state_path=wu_path,
    )
    request = json.loads(requests.read_text().strip())
    assert second["emitted"] == 1
    assert request["event_source_authority"]["provider"] == "WU"
    assert request["trigger_source"] == "wu_intraday_settlement_station_high_water"
    assert request["reached_temperature"] == 21.0
    assert request["target_temperature"] == 22.0
    assert request["observed_observation_id"] == "ZSJN"
    assert atomic.request_errors(
        request, datetime(2026, 8, 21, 9, 41, tzinfo=timezone.utc),
    ) == []


def test_hko_route_floors_tenths_and_emits_only_after_bucket_advance(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    requests = tmp_path / "requests.jsonl"
    state = tmp_path / "state.json"
    contract_path = tmp_path / "contract.json"
    hko_path = tmp_path / "hko.json"
    write_weather(weather, [weather_row(
        station="HKO", local_date="2026-08-21",
    )])
    contract_payload = source_contract(
        station="HKO", local_date="2026-08-21", provider="HKO",
    )
    contract_payload["rows"][0]["passport_bucket_rule"] = "one_decimal_floor"
    contract_path.write_text(json.dumps(contract_payload))
    write_hko_snapshot(
        hko_path, maximum=32.2, observed="2026-08-21T09:30:00+00:00",
    )
    first = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path, hko_snapshot_path=hko_path,
    )
    assert first["emitted"] == 0

    write_hko_snapshot(
        hko_path, maximum=32.9, observed="2026-08-21T09:30:00+00:00",
    )
    same_bucket = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path, hko_snapshot_path=hko_path,
    )
    assert same_bucket["emitted"] == 0

    write_hko_snapshot(
        hko_path, maximum=33.1, observed="2026-08-21T09:30:00+00:00",
    )
    advanced = bridge.run_cycle(
        weather=weather, requests=requests, state_path=state,
        source_contract_path=contract_path, hko_snapshot_path=hko_path,
    )
    request = json.loads(requests.read_text().strip())
    assert advanced["emitted"] == 1
    assert request["event_source_authority"]["provider"] == "HKO"
    assert request["reached_temperature"] == 33.0
    assert request["target_temperature"] == 34.0
    assert request["trigger_source"] == "hko_official_running_daily_max"
    assert atomic.request_errors(
        request, datetime(2026, 8, 21, 9, 41, tzinfo=timezone.utc),
    ) == []


def test_separate_source_route_fails_closed_on_wrong_station_identity(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    contract_path = tmp_path / "contract.json"
    wu_path = tmp_path / "wu.json"
    write_weather(weather, [weather_row(
        station="RCSS", local_date="2026-08-21",
    )])
    contract_path.write_text(json.dumps(source_contract(
        station="RCSS", local_date="2026-08-21", provider="WU",
    )))
    write_wu_state(
        wu_path, station="RCSS", maximum=35.0,
        observed="2026-08-21T09:30:00+00:00",
    )
    payload = json.loads(wu_path.read_text())
    payload["station_days"]["RCSS|2026-08-21"][
        "station_day_high_water_evidence"
    ]["station"] = "RCTP"
    wu_path.write_text(json.dumps(payload))
    result = bridge.run_cycle(
        weather=weather, requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path, wu_state_path=wu_path,
    )
    assert result["emitted"] == 0
    assert result["diagnostics"][0]["reason"] == "wu_station_mismatch"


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


def test_fahrenheit_noaa_market_emits_exact_adjacent_interval_request(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    contract_path = tmp_path / "contract.json"
    row = weather_row(station="KATL", local_date="2026-08-28")
    evidence = row["weather_facts"]["same_station_aviation_high_water_evidence"]
    evidence["local_date"] = "2026-08-28"
    evidence["high_water_observation_utc"] = "2026-08-28T14:20:00+00:00"
    evidence["high_water_first_seen_at_utc"] = "2026-08-28T14:21:05+00:00"
    evidence["capture_utc"] = "2026-08-28T14:22:00+00:00"
    evidence["recent_observations_c"] = [
        {"observed_at_utc": "2026-08-28T13:20:00+00:00", "temp_c": 19.0},
        {"observed_at_utc": "2026-08-28T13:50:00+00:00", "temp_c": 20.0},
        {"observed_at_utc": "2026-08-28T14:20:00+00:00", "temp_c": 21.0},
    ]
    row["captured_at_utc"] = "2026-08-28T14:22:00+00:00"
    row["market_interval_roster"] = [
        {
            "side": "YES", "bucket_label": "≤69", "bucket_market_unit": 69,
            "bucket_interval_c": {"low": None, "high": 20.833333},
            "token_id": "yes-69", "condition_id": "c69", "market_slug": "m69",
        },
        {
            "side": "YES", "bucket_label": "70", "bucket_market_unit": 70,
            "bucket_interval_c": {"low": 20.833333, "high": 21.944444},
            "token_id": "yes-70-71", "condition_id": "c70", "market_slug": "m70",
        },
        {
            "side": "YES", "bucket_label": "72", "bucket_market_unit": 72,
            "bucket_interval_c": {"low": 21.944444, "high": 23.055556},
            "token_id": "yes-72-73", "condition_id": "c72", "market_slug": "m72",
        },
    ]
    write_weather(weather, [row])
    payload = json.loads(weather.read_text())
    payload["captured_at_utc"] = "2026-08-28T14:22:00+00:00"
    weather.write_text(json.dumps(payload))
    contract_path.write_text(json.dumps(source_contract(
        station="KATL", local_date="2026-08-28", unit="F",
    )))
    result = bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path,
    )
    assert result["emitted"] == 1
    assert result["authoritative_high_water_advances_observed"] == 1
    assert result["source_transition_candidates_observed"] == 1
    assert result["unsupported_transition_observations"] == 0
    assert result["intake_delivery_gaps"] == 0
    request = json.loads((tmp_path / "requests.jsonl").read_text())
    assert request["native_unit"] == "F"
    assert request["new_max_native"] == 70.0
    assert request["reached_temperature"] == 70.0
    assert request["target_temperature"] == 72.0
    assert request["reached_bucket"]["token_id"] == "yes-70-71"
    assert request["target_bucket"]["token_id"] == "yes-72-73"
    assert atomic.request_errors(
        request, datetime(2026, 8, 28, 14, 23, tzinfo=timezone.utc),
    ) == []
    first_state = json.loads((tmp_path / "state.json").read_text())
    assert first_state["fahrenheit_interval_route_status"] == "PROVEN"
    assert first_state["fahrenheit_forward_station_day_ids"] == [
        "KATL|2026-08-28"
    ]

    # A later generation without a new high-water must retain proof from the
    # immutable request journal rather than regress the fleet route.
    evidence["previous_station_day_high_water_c"] = 21.0
    evidence["retained_station_day_high_water_c"] = 21.0
    write_weather(weather, [row])
    payload = json.loads(weather.read_text())
    payload["captured_at_utc"] = "2026-08-28T14:27:00+00:00"
    weather.write_text(json.dumps(payload))
    bridge.run_cycle(
        weather=weather,
        requests=tmp_path / "requests.jsonl",
        state_path=tmp_path / "state.json",
        source_contract_path=contract_path,
    )
    second_state = json.loads((tmp_path / "state.json").read_text())
    assert second_state["fahrenheit_interval_route_status"] == "PROVEN"
    assert second_state["fahrenheit_forward_station_day_ids"] == [
        "KATL|2026-08-28"
    ]


def test_fahrenheit_preboundary_source_event_is_diagnostic_not_request_or_gap(
    tmp_path: Path,
) -> None:
    weather = tmp_path / "weather.json"
    contract_path = tmp_path / "contract.json"
    row = weather_row(station="KATL", local_date="2026-08-21")
    row["market_interval_roster"] = [
        {
            "side": "YES", "bucket_label": "≤69", "bucket_market_unit": 69,
            "bucket_interval_c": {"low": None, "high": 20.833333},
            "token_id": "yes-69", "condition_id": "c69", "market_slug": "m69",
        },
        {
            "side": "YES", "bucket_label": "70", "bucket_market_unit": 70,
            "bucket_interval_c": {"low": 20.833333, "high": 21.944444},
            "token_id": "yes-70-71", "condition_id": "c70", "market_slug": "m70",
        },
        {
            "side": "YES", "bucket_label": "72", "bucket_market_unit": 72,
            "bucket_interval_c": {"low": 21.944444, "high": 23.055556},
            "token_id": "yes-72-73", "condition_id": "c72", "market_slug": "m72",
        },
    ]
    write_weather(weather, [row])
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
    assert result["intake_delivery_gaps"] == 0
    assert not (tmp_path / "requests.jsonl").exists()
    diagnostic = next(
        row for row in result["diagnostics"]
        if row.get("reason") == "FAHRENHEIT_ROUTE_PREBOUNDARY_SOURCE_EVENT"
    )
    assert diagnostic["status"] == "PREBOUNDARY_DIAGNOSTIC"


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
    assert "wu_intraday_station_observations/state.json" in service
    assert "hko_official_temperature_latest.json" in service
    assert "noaa_direct_intake_v1/latest.json" in service
    assert "--source-receipt-dir" in service
    assert "noaa_direct_intake_v1/receipts" in service
    assert "source_high_water_receipt_v1/latest.json" not in service
    assert "--fast-path-mode active" in service
    assert "fast_path_state.json" in service
    assert "polymeteo_executor" not in service
    assert "Telegram" not in service
    assert "orders" not in service.lower()
