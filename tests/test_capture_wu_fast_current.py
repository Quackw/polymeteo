from __future__ import annotations

import csv
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "capture_wu_fast_current.py"
SPEC = importlib.util.spec_from_file_location("capture_wu_fast_current", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _payload(
    epoch: int, temp_c: float, *, obs_id: str | None = None,
    obs_name: str | None = None,
) -> dict:
    return {
        "observation": {
            "obs_time": epoch,
            "obs_id": obs_id,
            "obs_name": obs_name,
            "metric": {
                "temp": temp_c,
                "temp_max_24hour": temp_c,
            },
            "imperial": {"temp": temp_c * 9 / 5 + 32},
        }
    }


def _write_pult(path: Path, rows: list[dict]) -> None:
    fields = sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _source_audit_row(
    *, station: str, local_date: str, event_url: str,
    provider: str = "WU", source_match_status: str = "match",
) -> dict:
    return {
        "icao": station,
        "local_date": local_date,
        "event_url": event_url,
        "event_found": True,
        "polymarket_resolution_family": provider,
        "source_match_status": source_match_status,
        "settlement_identity_status": "MATCH",
        "settlement_identity_ready": True,
        "declared_station_code": station,
        "contract_hash": f"hash-{station}-{local_date}",
        "contract_fetched_at_utc": f"{local_date}T00:00:00+00:00",
        "resolution_source_url": (
            f"https://www.wunderground.com/history/daily/test/{station}"
            if provider == "WU"
            else f"https://www.weather.gov/wrh/timeseries?site={station}"
        ),
    }


def _write_source_audit(path: Path, rows: list[dict]) -> None:
    path.write_text(json.dumps({
        "generated_at_utc": "2026-08-09T00:00:00+00:00",
        "publication_status": "PUBLISHED",
        "rows": rows,
    }))


def test_wrong_market_date_is_detached_but_weather_continues(monkeypatch, tmp_path):
    observed = datetime(2026, 8, 3, 10, 58, tzinfo=timezone.utc)
    captured = datetime(2026, 8, 3, 11, 0, tzinfo=timezone.utc)
    pult = tmp_path / "pult.csv"
    state = tmp_path / "state.json"
    _write_pult(pult, [{
        "station": "LIMC",
        "city": "Milan / Malpensa",
        "date": "2026-08-01",
        "market_timing_status": "after_market_end",
        "distance_to_next_bucket": "1",
        "remaining_gain_market": "0.2",
        "event_url": "https://polymarket.test/milan-august-1",
        "market_unit": "C",
    }])
    monkeypatch.setattr(MODULE, "OUT", tmp_path)
    monkeypatch.setattr(MODULE, "now_utc", lambda: captured)
    monkeypatch.setattr(
        MODULE,
        "fetch_current",
        lambda station, api_key, timeout=10: (_payload(int(observed.timestamp()), 34), "ok"),
    )
    monkeypatch.setattr(MODULE, "load_api_key", lambda: "test")

    report = MODULE.run("2026-08-03", pult, state, limit=1, timeout=1)
    row = report["last_cycle"][0]

    assert row["observed_local_date"] == "2026-08-03"
    assert row["market_alignment_status"] == "date_mismatch"
    assert row["market_date"] is None
    assert row["event_url"] is None
    assert row["mismatched_market_reference"]["market_date"] == "2026-08-01"
    assert len(row["collector_sha256"]) == 64
    assert len(report["collector_sha256"]) == 64
    assert report["station_days"]["LIMC|2026-08-03"]["local_day_max_native"] == 34

    # Even with no market row in the following cycle, an admitted same-day
    # station remains observed and its running maximum can advance.
    _write_pult(pult, [])
    later = datetime(2026, 8, 3, 14, 50, tzinfo=timezone.utc)
    monkeypatch.setattr(MODULE, "now_utc", lambda: later)
    monkeypatch.setattr(
        MODULE,
        "fetch_current",
        lambda station, api_key, timeout=10: (_payload(int(later.timestamp()), 36), "ok"),
    )
    report = MODULE.run("2026-08-03", pult, state, limit=1, timeout=1)
    row = report["last_cycle"][0]
    assert row["market_alignment_status"] == "source_missing"
    assert row["weather_collection_status"] == "continued_without_aligned_market"
    assert row["local_day_max_native"] == 36
    assert report["station_days"]["LIMC|2026-08-03"]["local_day_max_native"] == 36


def test_station_day_state_keeps_dates_separate():
    previous = {
        "observed_local_date": "2026-08-02",
        "local_day_max_native": 38,
    }
    observation = {
        "observed_local_date": "2026-08-03",
        "temp_native": 27,
        "captured_at_utc": "2026-08-03T06:00:00+00:00",
    }
    updated, is_new = MODULE.update_station_state(previous, observation)
    assert is_new is True
    assert updated["local_day_max_native"] == 27


def test_same_day_retention_does_not_pin_out_rotating_selection():
    selected = [
        {"station": "KATL", "score": 10.0},
        {"station": "KLGA", "score": 9.0},
    ]
    stations = {
        "EHAM": {"station": "EHAM", "observed_local_date": "2026-08-04"},
        "EGLC": {"station": "EGLC", "observed_local_date": "2026-08-04"},
    }

    result = MODULE.retain_same_day_stations(
        selected, stations, "2026-08-04", limit=2
    )

    assert [row["station"] for row in result] == ["KATL", "KLGA"]


def test_same_day_retention_fills_unused_request_slots():
    selected = [{"station": "KATL", "score": 10.0}]
    stations = {
        "EHAM": {"station": "EHAM", "observed_local_date": "2026-08-04"},
    }

    result = MODULE.retain_same_day_stations(
        selected, stations, "2026-08-04", limit=2
    )

    assert [row["station"] for row in result] == ["KATL", "EHAM"]


def test_active_source_inventory_expands_rotation_beyond_hot_pult(tmp_path):
    path = tmp_path / "active_source_targets.json"
    path.write_text(json.dumps({
        "targets": [
            {
                "station": station,
                "date": "2026-08-04",
                "market_timing_status": "source_coverage",
            }
            for station in ("KATL", "KLGA", "EHAM", "EGLC")
        ]
    }))

    rows = MODULE.active_source_rows(path)
    first = MODULE.select_hot_stations(rows, limit=2, cycle_slot=0)
    second = MODULE.select_hot_stations(rows, limit=2, cycle_slot=1)

    assert len(rows) == 4
    assert first[0]["station"] == second[0]["station"]
    assert first[1]["station"] != second[1]["station"]


def test_same_station_day_max_advance_emits_paper_only_atomic_request(monkeypatch, tmp_path):
    observed = datetime(2026, 8, 9, 6, 8, tzinfo=timezone.utc)
    captured = datetime(2026, 8, 9, 6, 9, tzinfo=timezone.utc)
    pult = tmp_path / "pult.csv"
    state = tmp_path / "state.json"
    requests = tmp_path / "requests.jsonl"
    source_audit = tmp_path / "source_audit.json"
    event_url = "https://polymarket.test/manila-august-9"
    _write_pult(pult, [{
        "station": "RPLL",
        "city": "Manila",
        "date": "2026-08-09",
        "market_timing_status": "open_window",
        "distance_to_next_bucket": "1",
        "remaining_gain_market": "0.2",
        "event_url": event_url,
        "market_unit": "C",
    }])
    state.write_text(json.dumps({
        "stations": {},
        "station_days": {
            "RPLL|2026-08-09": {
                "station": "RPLL",
                "observed_local_date": "2026-08-09",
                "local_day_max_native": 30.0,
                "effective_local_day_max_native": 30.0,
            }
        },
    }))
    monkeypatch.setattr(MODULE, "OUT", tmp_path)
    monkeypatch.setattr(MODULE, "now_utc", lambda: captured)
    monkeypatch.setattr(MODULE, "load_api_key", lambda: "test")
    _write_source_audit(source_audit, [
        _source_audit_row(
            station="RPLL", local_date="2026-08-09", event_url=event_url,
        )
    ])
    monkeypatch.setattr(
        MODULE,
        "fetch_current",
        lambda station, api_key, timeout=10: (
            _payload(int(observed.timestamp()), 31.0), "ok"
        ),
    )

    report = MODULE.run(
        "2026-08-09", pult, state, limit=1, timeout=1,
        max_jump_request_journal=requests,
        settlement_source_audit_path=source_audit,
    )
    request = json.loads(requests.read_text().strip())

    assert report["station_max_jump_request_count"] == 1
    assert request["station"] == "RPLL"
    assert request["local_date"] == "2026-08-09"
    assert request["previous_max_native"] == 30.0
    assert request["new_max_native"] == 31.0
    assert request["event_source_contract_status"] == "PROVEN"
    assert request["settlement_provider"] == "WU"
    assert request["decision_influence"] is False
    assert request["orders_sent"] is False
    assert request["telegram_sent"] is False


def test_first_seen_or_wrong_market_day_does_not_emit_jump_request() -> None:
    common = {
        "station": "RPLL",
        "observed_local_date": "2026-08-09",
        "local_day_max_native": 31.0,
        "observed_at_utc": "2026-08-09T06:08:00+00:00",
        "captured_at_utc": "2026-08-09T06:09:00+00:00",
        "native_unit": "C",
        "market_unit": "C",
    }

    assert MODULE.station_max_jump_request(
        {**common, "market_date": "2026-08-09"}, previous_max_native=None,
    ) is None
    assert MODULE.station_max_jump_request(
        {**common, "market_date": "2026-08-10"}, previous_max_native=30.0,
    ) is None


def test_multi_degree_jump_emits_one_direct_request_not_intermediate_requests() -> None:
    row = {
        "station": "RPLL", "city": "Manila",
        "observed_local_date": "2026-08-09", "market_date": "2026-08-09",
        "local_day_max_native": 33.0,
        "observed_at_utc": "2026-08-09T06:08:00+00:00",
        "captured_at_utc": "2026-08-09T06:09:00+00:00",
        "native_unit": "C", "market_unit": "C",
        "causal_reached_source_identity_required": True,
        "causal_reached_source_identity_status": "PROVEN",
        "event_source_contract_status": "PROVEN",
        "event_source_contract_hash": "exact-contract",
        "event_source_contract": {"settlement_provider": "WU"},
    }
    request = MODULE.station_max_jump_request(row, previous_max_native=30.0)
    assert request is not None
    assert request["previous_max_native"] == 30
    assert request["new_max_native"] == 33
    assert request["jump_native"] == 3
    assert request["reason"] == "REACHED_MULTI_DEGREE_ADVANCE"
    assert request["reached_advance"]["intermediate_levels"] == [31.0, 32.0]
    assert request["reached_advance"]["exact_next_target"] == 34
    assert MODULE.station_max_jump_request(row, previous_max_native=33.0) is None
    assert MODULE.station_max_jump_request(row, previous_max_native=34.0) is None


def test_rkpk_consecutive_steps_have_distinct_transition_requests() -> None:
    base = {
        "station": "RKPK", "city": "Busan",
        "observed_local_date": "2026-08-26", "market_date": "2026-08-26",
        "observed_at_utc": "2026-08-26T05:30:00+00:00",
        "captured_at_utc": "2026-08-26T05:31:00+00:00",
        "native_unit": "C", "market_unit": "C",
        "causal_reached_source_identity_required": True,
        "causal_reached_source_identity_status": "PROVEN",
        "event_source_contract_status": "PROVEN",
        "event_source_contract_hash": "rkpk-contract",
        "event_source_contract": {"settlement_provider": "WU"},
    }
    first = MODULE.station_max_jump_request(
        {**base, "local_day_max_native": 33.0, "obs_id": "rkpk-33"},
        previous_max_native=32.0,
    )
    second = MODULE.station_max_jump_request(
        {**base, "local_day_max_native": 34.0, "obs_id": "rkpk-34"},
        previous_max_native=33.0,
    )
    repeated = MODULE.station_max_jump_request(
        {**base, "local_day_max_native": 34.0, "obs_id": "rkpk-34"},
        previous_max_native=33.0,
    )
    assert first is not None and second is not None and repeated is not None
    assert (first["reached_temperature"], first["target_temperature"]) == (33.0, 34.0)
    assert (second["reached_temperature"], second["target_temperature"]) == (34.0, 35.0)
    assert first["transition_event_id"] != second["transition_event_id"]
    assert repeated["transition_event_id"] == second["transition_event_id"]
    assert repeated["request_id"] == second["request_id"]


def test_shenzhen_fast_reached_requires_exact_settlement_observation_id() -> None:
    captured = datetime(2026, 8, 22, 3, 0, tzinfo=timezone.utc)
    epoch = int(captured.timestamp())

    missing = MODULE.parse_current("ZGSZ", _payload(epoch, 32.0), captured)
    wrong = MODULE.parse_current(
        "ZGSZ", _payload(epoch, 32.0, obs_id="ZGSZ"), captured,
    )
    exact = MODULE.parse_current(
        "ZGSZ",
        _payload(epoch, 32.0, obs_id="45035", obs_name="Lau Fau Shan"),
        captured,
    )

    assert missing["causal_reached_source_identity_status"] == "SOURCE_IDENTITY_MISSING"
    assert wrong["causal_reached_source_identity_status"] == "SOURCE_IDENTITY_CONFLICT"
    assert exact["causal_reached_source_identity_status"] == "PROVEN"
    assert "/location/ZGSZ:9:CN/" in MODULE.current_url("ZGSZ", "secret")
    assert "/geocode/" not in MODULE.current_url("ZGSZ", "secret")

    base = {
        **missing,
        "market_date": missing["observed_local_date"],
        "local_day_max_native": 32.0,
        "market_unit": "C",
    }
    assert MODULE.station_max_jump_request(base, previous_max_native=31.0) is None
    admitted = MODULE.station_max_jump_request(
        {
            **base,
            "obs_id": "45035",
            "causal_reached_source_identity_status": "PROVEN",
            "causal_reached_source_identity_reason": "settlement_observation_id_exact",
            "event_source_contract_status": "PROVEN",
            "event_source_contract_hash": "exact-zgsz-contract",
            "event_source_contract": {"settlement_provider": "WU"},
        },
        previous_max_native=31.0,
    )
    assert admitted is not None
    assert admitted["observed_observation_id"] == "45035"


def test_karachi_conflict_retains_observation_but_suppresses_reached() -> None:
    captured = datetime(2026, 8, 22, 8, 0, tzinfo=timezone.utc)
    parsed = MODULE.parse_current(
        "OPKC",
        _payload(int(captured.timestamp()), 31.0, obs_id="OPKC"),
        captured,
    )
    assert parsed is not None
    assert parsed["temp_native"] == 31.0
    assert parsed["causal_reached_source_identity_status"] == "SOURCE_IDENTITY_CONFLICT"
    assert MODULE.station_max_jump_request(
        {
            **parsed,
            "market_date": parsed["observed_local_date"],
            "local_day_max_native": 31.0,
            "market_unit": "C",
        },
        previous_max_native=30.0,
    ) is None


def test_exact_event_wu_contract_proves_causal_reached_authority() -> None:
    url = "https://polymarket.com/event/test-manila-august-25"
    authority = MODULE.event_source_authority(
        {"rows": [_source_audit_row(
            station="RPLL", local_date="2026-08-25", event_url=url,
        )]},
        station="RPLL",
        local_date="2026-08-25",
        event_url=url,
    )
    row = MODULE.apply_event_source_authority(
        {
            "causal_reached_source_identity_status": "NOT_REQUIRED",
            "causal_reached_source_identity_reason": "legacy_station_location_identity",
        },
        authority,
    )

    assert authority["status"] == "PROVEN"
    assert authority["settlement_provider"] == "WU"
    assert row["causal_reached_source_identity_required"] is True
    assert row["causal_reached_source_identity_status"] == "PROVEN"
    assert row["event_source_contract_hash"] == "hash-RPLL-2026-08-25"


def test_jeddah_noaa_event_rejects_wu_reached_even_with_same_station() -> None:
    url = "https://polymarket.com/event/highest-temperature-in-jeddah-on-august-25-2026"
    noaa_row = _source_audit_row(
        station="OEJN", local_date="2026-08-25", event_url=url,
        provider="NOAA_WRH", source_match_status="mismatch",
    )
    # Provider mismatch is independently sufficient.  Even a secondary
    # parser warning must not downgrade the conflict to a generic missing row.
    noaa_row["settlement_identity_ready"] = False
    noaa_row["settlement_identity_status"] = "MISMATCH"
    authority = MODULE.event_source_authority(
        {"rows": [noaa_row]},
        station="OEJN",
        local_date="2026-08-25",
        event_url=url,
    )
    row = MODULE.apply_event_source_authority(
        {
            "station": "OEJN",
            "observed_local_date": "2026-08-25",
            "market_date": "2026-08-25",
            "local_day_max_native": 37.0,
            "observed_at_utc": "2026-08-25T08:17:02+00:00",
            "captured_at_utc": "2026-08-25T08:20:21+00:00",
            "native_unit": "C",
            "market_unit": "C",
            "causal_reached_source_identity_status": "NOT_REQUIRED",
            "causal_reached_source_identity_reason": "legacy_station_location_identity",
        },
        authority,
    )

    assert authority["status"] == "SOURCE_IDENTITY_CONFLICT"
    assert authority["reason"] == "operational_wu_vs_settlement_noaa_wrh"
    assert row["causal_reached_source_identity_status"] == "SOURCE_IDENTITY_CONFLICT"
    assert MODULE.station_max_jump_request(
        row, previous_max_native=36.0,
    ) is None


def test_missing_wrong_day_or_duplicate_event_contract_never_falls_back() -> None:
    url = "https://polymarket.com/event/test-rkpk-august-25"
    exact = _source_audit_row(
        station="RKPK", local_date="2026-08-25", event_url=url,
    )
    missing = MODULE.event_source_authority(
        {"rows": []}, station="RKPK", local_date="2026-08-25", event_url=url,
    )
    wrong_day = MODULE.event_source_authority(
        {"rows": [{**exact, "local_date": "2026-08-24"}]},
        station="RKPK", local_date="2026-08-25", event_url=url,
    )
    duplicate = MODULE.event_source_authority(
        {"rows": [exact, dict(exact)]},
        station="RKPK", local_date="2026-08-25", event_url=url,
    )

    assert missing["status"] == "SETTLEMENT_IDENTITY_MISSING"
    assert wrong_day["status"] == "SETTLEMENT_IDENTITY_MISSING"
    assert duplicate["status"] == "OFFICIAL_SOURCE_CONTRADICTION"


def test_run_retains_raw_wu_observation_but_suppresses_noaa_event_jump(
    monkeypatch, tmp_path,
) -> None:
    observed = datetime(2026, 8, 25, 8, 17, 2, tzinfo=timezone.utc)
    captured = datetime(2026, 8, 25, 8, 20, 21, tzinfo=timezone.utc)
    pult = tmp_path / "pult.csv"
    state = tmp_path / "state.json"
    requests = tmp_path / "requests.jsonl"
    source_audit = tmp_path / "source_audit.json"
    url = "https://polymarket.com/event/highest-temperature-in-jeddah-on-august-25-2026"
    _write_pult(pult, [{
        "station": "OEJN", "city": "Jeddah", "date": "2026-08-25",
        "market_timing_status": "open_window", "distance_to_next_bucket": "1",
        "remaining_gain_market": "1", "event_url": url, "market_unit": "C",
    }])
    state.write_text(json.dumps({
        "stations": {},
        "station_days": {
            "OEJN|2026-08-25": {
                "station": "OEJN", "observed_local_date": "2026-08-25",
                "local_day_max_native": 36.0,
            }
        },
    }))
    _write_source_audit(source_audit, [_source_audit_row(
        station="OEJN", local_date="2026-08-25", event_url=url,
        provider="NOAA_WRH", source_match_status="mismatch",
    )])
    monkeypatch.setattr(MODULE, "OUT", tmp_path)
    monkeypatch.setattr(MODULE, "now_utc", lambda: captured)
    monkeypatch.setattr(MODULE, "load_api_key", lambda: "test")
    monkeypatch.setattr(
        MODULE, "fetch_current",
        lambda station, api_key, timeout=10: (
            _payload(int(observed.timestamp()), 37.0), "ok"
        ),
    )

    report = MODULE.run(
        "2026-08-25", pult, state, limit=1, timeout=1,
        max_jump_request_journal=requests,
        settlement_source_audit_path=source_audit,
    )
    row = report["last_cycle"][0]

    assert row["local_day_max_native"] == 37.0
    assert row["event_source_contract_status"] == "SOURCE_IDENTITY_CONFLICT"
    assert row["causal_reached_source_identity_status"] == "SOURCE_IDENTITY_CONFLICT"
    assert report["station_max_jump_request_count"] == 0
    assert not requests.exists()
