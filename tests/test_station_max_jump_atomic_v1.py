from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path

import work.capture_station_max_jump_atomic_v1 as module
import work.capture_temperature_ladder_books as ladder_module


NOW = datetime(2026, 8, 9, 6, 10, tzinfo=timezone.utc)


def request(**changes) -> dict:
    identity = {
        "station": "RPLL",
        "local_date": "2026-08-09",
        "previous_max_native": 30.0,
        "new_max_native": 31.0,
        "observed_at_utc": "2026-08-09T06:08:00+00:00",
        "captured_at_utc": "2026-08-09T06:09:00+00:00",
    }
    request_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "schema_version": module.REQUEST_SCHEMA_VERSION,
        "request_id": request_id,
        **identity,
        "native_unit": "C",
        "market_unit": "C",
        "decision_influence": False,
        "paper_only": True,
        **changes,
    }


def request_at(minute: int) -> dict:
    value = request(
        observed_at_utc=f"2026-08-09T06:{minute:02d}:00+00:00",
        captured_at_utc=f"2026-08-09T06:{minute:02d}:30+00:00",
    )
    identity = {
        key: value[key]
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "observed_at_utc", "captured_at_utc",
        )
    }
    value["request_id"] = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return value


def atomic_payload(
    *, missing_role: str | None = None, running_max_c: float = 31.0,
) -> dict:
    generation = "jump-generation-1"
    specifications = {
        "current_yes": ("YES", 31.0),
        "current_no": ("NO", 31.0),
        "higher_step_1_yes": ("YES", 32.0),
        "higher_step_2_yes": ("YES", 33.0),
    }
    roles = {
        role: {
            "present": role != missing_role,
            "capture_generation_id": generation,
            "side": specifications[role][0],
            "bucket_market_unit": specifications[role][1],
        }
        for role in module.REQUIRED_ROLES
    }
    return {
        "capture_generation_id": generation,
        "events": [{
            "icao": "RPLL",
            "local_date": "2026-08-09",
            "capture_generation_id": generation,
            "captured_at_utc": "2026-08-09T06:09:30+00:00",
            "source_status": "complete",
            "weather": {"running_daily_max_c": running_max_c},
            "ladder_roles": roles,
        }],
    }


def fake_ladder(*args, **kwargs) -> dict:
    books_dir = args[1]
    books_dir.mkdir(parents=True, exist_ok=True)
    (books_dir / "latest.json").write_text(json.dumps({"rows": []}))
    return {
        "capture_generation_id": "jump-generation-1",
        "safety": {"paper_only": True, "orders_sent": False},
    }


def write_timing(path: Path, *, as_of: str = "2026-08-09T06:05:00+00:00") -> None:
    path.write_text(json.dumps({
        "schema_version": "peak_timing_shadow_state_v2",
        "rows": [{
            "station": "RPLL",
            "local_date": "2026-08-09",
            "as_of_utc": as_of,
            "source_cutoff_utc": "2026-08-09T06:04:00+00:00",
            "phase": "BEFORE_EXPECTED_WINDOW",
            "fifth_layer_verdict": "HEATING_CONTINUES",
            "minutes_to_peak": {"p10": 90, "p50": 140},
        }],
    }))


def test_jump_request_builds_exact_four_role_atomic_artifact(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(request()) + "\n")
    timing = tmp_path / "timing.json"
    write_timing(timing)

    result = module.run_cycle(
        requests=requests,
        state_path=tmp_path / "state.json",
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
        timing=timing,
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )

    row = result["last_results"][0]
    assert row["status"] == "PROVEN"
    assert row["station"] == "RPLL"
    assert row["required_roles"] == list(module.REQUIRED_ROLES)
    assert row["safety"]["decision_influence"] is False
    assert Path(row["artifact"]).exists()
    assert row["artifact_compression"] == "gzip"
    assert not (Path(row["artifact"]).parent / "books").exists()
    with gzip.open(row["artifact"], "rt", encoding="utf-8") as handle:
        bundle = json.load(handle)
    assert bundle["request"]["station"] == "RPLL"
    assert bundle["validation"]["status"] == "PROVEN"
    assert bundle["peak_timing_snapshot"]["status"] == "PROVEN"
    assert bundle["peak_timing_snapshot"]["phase"] == "BEFORE_EXPECTED_WINDOW"
    assert bundle["peak_timing_snapshot"]["decision_influence"] is False
    stages = bundle["causal_stage_timing"]
    assert stages["schema_version"] == "transition_exact_capture_stage_timing_v1"
    assert stages["request_created_at_utc"] is None
    assert stages["exact_event_resolved_at_utc"]
    assert stages["exact_token_resolved_at_utc"]
    assert stages["exact_book_fetch_completed_at_utc"]
    assert stages["book_snapshot_sha256"]
    assert stages["decision_influence"] is False
    trigger = json.loads((tmp_path / "out" / "observer_trigger.json").read_text())
    assert trigger["schema_version"] == "station_max_jump_atomic_observer_trigger_v1"
    assert trigger["completed_bundles"][0]["request_id"] == request()["request_id"]
    assert trigger["decision_influence"] is False


def test_priority_exact_token_must_match_validated_target_role(tmp_path: Path) -> None:
    def mismatched_priority_ladder(*args, **kwargs) -> dict:
        result = fake_ladder(*args, **kwargs)
        result["priority_exact_token_id"] = "priority-token"
        return result

    payload = atomic_payload()
    payload["events"][0]["ladder_roles"]["higher_step_1_yes"]["token_id"] = (
        "validated-target-token"
    )
    result = module.process_request(
        request(),
        cache=tmp_path / "cache.json",
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=mismatched_priority_ladder,
        atomic_builder=lambda source, reference: payload,
        source_sync_retry_attempts=1,
    )

    assert result["status"] == "NO_EVIDENCE"
    assert "priority_exact_token_identity_mismatch" in result["reasons"]


def test_empty_cycle_does_not_wake_transition_observer(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text("")
    output = tmp_path / "out"

    result = module.run_cycle(
        requests=requests,
        state_path=tmp_path / "state.json",
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("empty cycle must not capture")
        ),
    )

    assert result["last_results"] == []
    assert not (output / "observer_trigger.json").exists()


def test_active_worker_drains_request_appended_during_quiet_window(
    tmp_path: Path,
) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text("")
    appended = False

    def append_during_quiet(_: float) -> None:
        nonlocal appended
        if not appended:
            with requests.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(request()) + "\n")
            appended = True

    result = module.run_until_request_journal_quiet(
        requests=requests,
        state_path=tmp_path / "state.json",
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
        quiet_seconds=5,
        max_passes=3,
        sleep_fn=append_during_quiet,
    )

    assert result["status_counts"]["PROVEN"] == 1
    assert result["queue_health"]["journal_drain_passes"] == 2
    assert result["queue_health"]["journal_race_closed"] is True
    assert result["request_journal_offset"] == requests.stat().st_size


def test_exact_next_is_first_without_neighbor_fallback() -> None:
    targets = [
        {"icao": "UUWW", "local_date": "2026-08-09", "side": "NO", "bucket_c": 19, "token_id": "no19"},
        {"icao": "UUWW", "local_date": "2026-08-09", "side": "YES", "bucket_c": 18, "token_id": "yes18"},
        {"icao": "UUWW", "local_date": "2026-08-09", "side": "YES", "bucket_c": 19, "token_id": "yes19"},
        {"icao": "UUWW", "local_date": "2026-08-09", "side": "YES", "bucket_c": 20, "token_id": "yes20"},
    ]
    priority = {
        "station": "UUWW", "local_date": "2026-08-09",
        "target_temperature": 19, "side": "YES",
    }

    ordered = ladder_module.prioritize_exact_target(targets, priority)
    missing = ladder_module.prioritize_exact_target(
        targets, {**priority, "target_temperature": 21},
    )

    assert ordered[0]["token_id"] == "yes19"
    assert [row["token_id"] for row in missing] == [
        "no19", "yes18", "yes19", "yes20",
    ]
    fahrenheit = ladder_module.prioritize_exact_target(
        targets,
        {
            "station": "UUWW", "local_date": "2026-08-09",
            "target_temperature": 72, "token_id": "yes20", "side": "YES",
        },
    )
    assert fahrenheit[0]["token_id"] == "yes20"


def test_source_sync_lag_gets_bounded_fresh_atomic_retry(tmp_path: Path) -> None:
    captures: list[datetime] = []
    sleeps: list[float] = []

    def atomic_builder(source, reference):
        captures.append(reference)
        return atomic_payload(running_max_c=30.0 if len(captures) == 1 else 31.0)

    result = module.process_request(
        request(),
        cache=tmp_path / "cache.json",
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=fake_ladder,
        atomic_builder=atomic_builder,
        source_sync_retry_attempts=3,
        source_sync_retry_delay_seconds=8,
        sleep_fn=sleeps.append,
        clock=lambda: NOW + timedelta(seconds=8),
    )

    assert result["status"] == "PROVEN"
    assert result["capture_attempt_count"] == 2
    assert captures == [NOW, NOW + timedelta(seconds=8)]
    assert sleeps == [8.0]
    with gzip.open(result["artifact"], "rt", encoding="utf-8") as handle:
        bundle = json.load(handle)
    assert [row["status"] for row in bundle["capture_attempts"]] == [
        "NO_EVIDENCE", "PROVEN",
    ]
    assert bundle["capture_attempts"][0]["reasons"] == [
        "atomic_weather_does_not_include_trigger_max"
    ]
    assert bundle["validation"] == {"status": "PROVEN", "reasons": []}


def test_timing_after_jump_capture_is_retained_but_not_proven(tmp_path: Path) -> None:
    timing = tmp_path / "timing.json"
    write_timing(timing, as_of="2026-08-09T06:11:00+00:00")
    result = module.process_request(
        request(),
        cache=tmp_path / "cache.json",
        timing=timing,
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )
    with gzip.open(result["artifact"], "rt", encoding="utf-8") as handle:
        snapshot = json.load(handle)["peak_timing_snapshot"]
    assert snapshot["status"] == "NO_EVIDENCE"
    assert "timing_evidence_after_jump_capture" in snapshot["reasons"]


def test_stale_timing_is_not_authorized_for_phase_selection(tmp_path: Path) -> None:
    timing = tmp_path / "timing.json"
    write_timing(timing, as_of="2026-08-09T05:00:00+00:00")
    snapshot = module.causal_timing_snapshot(
        timing,
        station="RPLL",
        local_date="2026-08-09",
        captured_at=NOW,
    )
    assert snapshot["status"] == "NO_EVIDENCE"
    assert "timing_snapshot_stale" in snapshot["reasons"]


def test_missing_role_fails_closed_without_selection_authority(tmp_path: Path) -> None:
    result = module.process_request(
        request(),
        cache=tmp_path / "cache.json",
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(
            missing_role="higher_step_2_yes"
        ),
    )

    assert result["status"] == "NO_EVIDENCE"
    assert "required_role_missing:higher_step_2_yes" in result["reasons"]
    assert result["safety"]["orders_sent"] is False
    assert result["safety"]["telegram_sent"] is False


def test_explicit_terminal_market_topology_does_not_require_nonexistent_plus_two() -> None:
    value = atomic_payload(missing_role="higher_step_2_yes")
    event = value["events"][0]
    event["ladder_roles"]["higher_step_2_yes"] = {
        "status": "market_bucket_not_listed",
        "present": False,
    }
    event["market_unavailable_roles"] = ["higher_step_2_yes"]

    status, reasons, _ = module.validate_atomic(value, request())

    assert status == "PROVEN"
    assert reasons == []


def test_unlisted_role_without_explicit_topology_still_fails_closed() -> None:
    value = atomic_payload(missing_role="higher_step_2_yes")
    value["events"][0]["ladder_roles"]["higher_step_2_yes"] = {
        "status": "market_bucket_not_listed",
        "present": False,
    }

    status, reasons, _ = module.validate_atomic(value, request())

    assert status == "NO_EVIDENCE"
    assert "required_role_missing:higher_step_2_yes" in reasons


def test_known_karachi_source_contradiction_is_rejected_before_capture() -> None:
    value = request(
        station="OPKC",
        observed_at_utc="2026-08-09T06:08:00+00:00",
        captured_at_utc="2026-08-09T06:09:00+00:00",
    )
    identity = {
        key: value[key]
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "observed_at_utc", "captured_at_utc",
        )
    }
    value["request_id"] = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

    errors = module.request_errors(value, NOW)

    assert "source_identity_conflict" in errors


def _request_with_proven_authority(station: str, provider: str) -> dict:
    contract_hash = "a" * 64
    value = request(
        station=station,
        event_source_authority={
            "status": "PROVEN",
            "provider": provider,
            "station": station,
            "local_date": "2026-08-09",
            "market_unit": "C",
            "contract_hash": contract_hash,
        },
        event_source_contract_hash=contract_hash,
    )
    identity = {
        key: value[key]
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "observed_at_utc", "captured_at_utc",
        )
    }
    value["request_id"] = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return value


def test_proven_noaa_authority_bypasses_legacy_karachi_wu_conflict() -> None:
    errors = module.request_errors(
        _request_with_proven_authority("OPKC", "NOAA_WRH"), NOW,
    )

    assert "source_identity_conflict" not in errors
    assert errors == []


def test_proven_noaa_authority_bypasses_legacy_shenzhen_wu_identity() -> None:
    errors = module.request_errors(
        _request_with_proven_authority("ZGSZ", "NOAA_WRH"), NOW,
    )

    assert "source_identity_not_proven" not in errors
    assert errors == []


def test_proven_wu_authority_keeps_karachi_source_conflict_fail_closed() -> None:
    errors = module.request_errors(
        _request_with_proven_authority("OPKC", "WU"), NOW,
    )

    assert "source_identity_conflict" in errors


def test_role_side_contract_cannot_be_substituted(tmp_path: Path) -> None:
    shifted = atomic_payload()
    shifted["events"][0]["ladder_roles"]["higher_step_1_yes"]["side"] = "NO"
    result = module.process_request(
        request(),
        cache=tmp_path / "cache.json",
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: shifted,
        sleep_fn=lambda seconds: None,
    )

    assert result["status"] == "NO_EVIDENCE"
    assert result["capture_attempt_count"] == 1
    assert "required_role_side_mismatch:higher_step_1_yes" in result["reasons"]


def test_native_fahrenheit_rounding_does_not_create_false_source_lag() -> None:
    value = request(
        station="KORD",
        previous_max_native=78.0,
        new_max_native=79.0,
        native_unit="F",
        market_unit="F",
    )
    identity = {
        key: value[key]
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "observed_at_utc", "captured_at_utc",
        )
    }
    value["request_id"] = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    payload = atomic_payload(running_max_c=26.1111)
    payload["events"][0]["icao"] = "KORD"

    status, reasons, _ = module.validate_atomic(payload, value)

    assert status == "PROVEN"
    assert "atomic_weather_does_not_include_trigger_max" not in reasons


def test_fahrenheit_interval_atomic_binds_proven_noaa_high_water() -> None:
    source = {
        "capture_generation_id": "generation-1",
        "rows": [
            {
                "icao": "KATL",
                "local_date": "2026-08-28",
                "captured_at_utc": "2026-08-28T14:16:24+00:00",
                "weather_facts": {
                    "market_source_contract_v10": {
                        "market_reference_max_c": 27.2222,
                        "market_reference_source": "wu_fast_station_day_high_water",
                        "aviation_context": {
                            "station": "KATL",
                            "retained_station_day_high_water_c": 28.0,
                        },
                    }
                },
            },
            {
                "icao": "RKPK",
                "local_date": "2026-08-28",
                "weather_facts": {
                    "market_source_contract_v10": {
                        "market_reference_max_c": 34.0,
                    }
                },
            },
        ],
    }
    req = {
        "station": "KATL",
        "local_date": "2026-08-28",
        "transition_identity_schema_version": (
            module.MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        ),
        "event_source_authority": {"provider": "NOAA_WRH"},
        "source_new_max_c": 28.0,
        "new_max_native": 82.0,
        "observed_at_utc": "2026-08-28T13:52:00+00:00",
        "source_event_id": "source-event",
        "request_id": "request-id",
    }

    derived, receipt = module.bind_request_source_for_atomic(source, req)

    assert receipt["status"] == "PROVEN"
    assert receipt["matched_row_count"] == 1
    original = source["rows"][0]["weather_facts"]["market_source_contract_v10"]
    bound = derived["rows"][0]["weather_facts"]["market_source_contract_v10"]
    assert original["market_reference_max_c"] == 27.2222
    assert bound["market_reference_max_c"] == 28.0
    assert bound["market_reference_max_market_unit"] == 82.0
    assert bound["request_bound_source_evidence"]["source_event_id"] == "source-event"
    assert (
        derived["rows"][1]["weather_facts"]["market_source_contract_v10"]
        ["market_reference_max_c"]
        == 34.0
    )


def test_fahrenheit_interval_atomic_refuses_unproven_noaa_high_water() -> None:
    source = {
        "rows": [{
            "icao": "KATL",
            "local_date": "2026-08-28",
            "weather_facts": {"market_source_contract_v10": {
                "market_reference_max_c": 27.2222,
                "aviation_context": {
                    "station": "KATL",
                    "retained_station_day_high_water_c": 27.0,
                },
            }},
        }],
    }
    req = {
        "station": "KATL",
        "local_date": "2026-08-28",
        "transition_identity_schema_version": (
            module.MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        ),
        "event_source_authority": {"provider": "NOAA_WRH"},
        "source_new_max_c": 28.0,
        "new_max_native": 82.0,
    }

    derived, receipt = module.bind_request_source_for_atomic(source, req)

    assert receipt["status"] == "NO_EVIDENCE"
    assert derived is source
    assert (
        source["rows"][0]["weather_facts"]["market_source_contract_v10"]
        ["market_reference_max_c"]
        == 27.2222
    )


def test_fahrenheit_interval_atomic_uses_strict_causal_request_before_ladder_catches_up() -> None:
    source = {
        "rows": [{
            "icao": "KDAL",
            "local_date": "2026-08-28",
            "captured_at_utc": "2026-08-28T16:59:34+00:00",
            "weather_facts": {"market_source_contract_v10": {
                "market_reference_max_c": 34.0,
                "aviation_context": {
                    "station": "KDAL",
                    "retained_station_day_high_water_c": 34.0,
                },
            }},
        }],
    }
    source_id = "9" * 64
    contract_hash = "7" * 64
    req = {
        "station": "KDAL",
        "local_date": "2026-08-28",
        "transition_identity_schema_version": (
            module.MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        ),
        "event_source_authority": {
            "provider": "NOAA_WRH",
            "status": "PROVEN",
            "station": "KDAL",
            "local_date": "2026-08-28",
            "market_unit": "F",
            "contract_hash": contract_hash,
        },
        "event_source_contract_hash": contract_hash,
        "source_new_max_c": 35.0,
        "new_max_native": 95.0,
        "reached_bucket": {
            "bucket_interval_c": {"low": 34.722222, "high": 35.833333},
            "bucket_label": "94",
            "bucket_market_unit": 94.0,
            "side": "YES",
            "token_id": "token-94",
        },
        "native_unit": "F",
        "market_unit": "F",
        "observed_at_utc": "2026-08-28T16:53:00+00:00",
        "source_first_seen_at_utc": "2026-08-28T16:56:55+00:00",
        "captured_at_utc": "2026-08-28T16:59:02+00:00",
        "source_first_seen_status": "PROVEN",
        "causal_temperature_sequence_status": "PROVEN",
        "causal_temperature_sequence": [{
            "observed_at_utc": "2026-08-28T16:53:00+00:00",
            "temp_native": 95.0,
            "native_unit": "F",
        }],
        "source_event_id": source_id,
        "source_observation_id": source_id,
        "request_id": "request-id",
    }

    derived, receipt = module.bind_request_source_for_atomic(source, req)

    assert receipt["status"] == "PROVEN"
    assert receipt["request_proof_errors"] == []
    assert receipt["binding_basis_counts"]["causal_request_high_water"] == 1
    contract = derived["rows"][0]["weather_facts"]["market_source_contract_v10"]
    assert contract["market_reference_max_c"] == 35.0
    assert (
        contract["request_bound_source_evidence"]["binding_basis"]
        == "causal_request_high_water"
    )


def test_fahrenheit_interval_binding_uses_interval_not_exact_conversion() -> None:
    source_id = "5" * 64
    contract_hash = "4" * 64
    source = {
        "rows": [{
            "icao": "KAUS",
            "local_date": "2026-08-29",
            "captured_at_utc": "2026-08-29T16:41:00+00:00",
            "weather_facts": {"market_source_contract_v10": {
                "aviation_context": {
                    "station": "KAUS",
                    "retained_station_day_high_water_c": 31.0,
                },
            }},
        }],
    }
    req = {
        "station": "KAUS",
        "local_date": "2026-08-29",
        "transition_identity_schema_version": (
            module.MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        ),
        "event_source_authority": {
            "provider": "NOAA_WRH",
            "status": "PROVEN",
            "station": "KAUS",
            "local_date": "2026-08-29",
            "market_unit": "F",
            "contract_hash": contract_hash,
        },
        "event_source_contract_hash": contract_hash,
        "source_new_max_c": 32.0,
        "new_max_native": 90.0,
        "reached_bucket": {
            "bucket_interval_c": {"low": 31.944444, "high": 33.055556},
            "bucket_label": "90",
            "bucket_market_unit": 90.0,
            "side": "YES",
            "token_id": "token-90",
        },
        "native_unit": "F",
        "market_unit": "F",
        "observed_at_utc": "2026-08-29T16:20:00+00:00",
        "source_first_seen_at_utc": "2026-08-29T16:20:30+00:00",
        "captured_at_utc": "2026-08-29T16:40:49+00:00",
        "source_first_seen_status": "PROVEN",
        "causal_temperature_sequence_status": "PROVEN",
        "causal_temperature_sequence": [{
            "observed_at_utc": "2026-08-29T16:20:00+00:00",
            "temp_native": 90.0,
            "native_unit": "F",
        }],
        "source_event_id": source_id,
        "source_observation_id": source_id,
        "request_id": "request-id",
    }

    derived, receipt = module.bind_request_source_for_atomic(source, req)

    assert receipt["status"] == "PROVEN"
    assert receipt["request_proof_errors"] == []
    assert receipt["binding_basis_counts"]["causal_request_high_water"] == 1
    contract = derived["rows"][0]["weather_facts"]["market_source_contract_v10"]
    assert contract["market_reference_max_c"] == 32.0


def test_fahrenheit_atomic_weather_uses_authoritative_celsius_inside_interval() -> None:
    value = request(
        station="KORD",
        local_date="2026-08-29",
        transition_identity_schema_version=(
            module.MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        ),
        source_new_max_c=26.0,
        new_max_native=79.0,
        native_unit="F",
        market_unit="F",
    )
    reached = {
        "bucket_interval_c": {"low": 25.277778, "high": 26.388889},
        "bucket_label": "78",
        "bucket_market_unit": 78.0,
        "side": "YES",
        "token_id": "token-78",
    }
    target = {
        "bucket_interval_c": {"low": 26.388889, "high": 27.5},
        "bucket_label": "80",
        "bucket_market_unit": 80.0,
        "side": "YES",
        "token_id": "token-80",
    }
    value["reached_bucket"] = reached
    value["target_bucket"] = target
    payload = atomic_payload(running_max_c=26.0)
    event = payload["events"][0]
    event["icao"] = "KORD"
    event["local_date"] = "2026-08-29"
    event["ladder_roles"]["current_yes"].update(reached)
    event["ladder_roles"]["current_no"].update(reached)
    event["ladder_roles"]["current_no"]["side"] = "NO"
    event["ladder_roles"]["higher_step_1_yes"].update(target)

    status, reasons, _ = module.validate_atomic(payload, value)

    assert status == "PROVEN"
    assert "atomic_weather_does_not_include_trigger_max" not in reasons


def test_celsius_exact_atomic_uses_strict_causal_request_before_ladder_catches_up() -> None:
    source = {
        "rows": [{
            "icao": "EHAM",
            "local_date": "2026-08-29",
            "captured_at_utc": "2026-08-29T09:28:10+00:00",
            "weather_facts": {"market_source_contract_v10": {
                "market_reference_max_c": 19.0,
                "aviation_context": {
                    "station": "EHAM",
                    "retained_station_day_high_water_c": 19.0,
                },
            }},
        }],
    }
    source_id = "8" * 64
    contract_hash = "6" * 64
    req = {
        "station": "EHAM",
        "local_date": "2026-08-29",
        "transition_identity_schema_version": "transition_event_identity_v1",
        "event_source_authority": {
            "provider": "NOAA_WRH",
            "status": "PROVEN",
            "station": "EHAM",
            "local_date": "2026-08-29",
            "market_unit": "C",
            "contract_hash": contract_hash,
        },
        "event_source_contract_hash": contract_hash,
        "source_new_max_c": 20.0,
        "new_max_native": 20.0,
        "native_unit": "C",
        "market_unit": "C",
        "observed_at_utc": "2026-08-29T09:25:00+00:00",
        "source_first_seen_at_utc": "2026-08-29T09:27:30+00:00",
        "captured_at_utc": "2026-08-29T09:27:47+00:00",
        "source_first_seen_status": "PROVEN",
        "causal_temperature_sequence_status": "PROVEN",
        "causal_temperature_sequence": [{
            "observed_at_utc": "2026-08-29T09:25:00+00:00",
            "temp_native": 20.0,
            "native_unit": "C",
        }],
        "source_event_id": source_id,
        "source_observation_id": source_id,
        "request_id": "request-id",
    }

    derived, receipt = module.bind_request_source_for_atomic(source, req)

    assert receipt["status"] == "PROVEN"
    assert receipt["request_proof_errors"] == []
    assert receipt["binding_basis_counts"]["causal_request_high_water"] == 1
    contract = derived["rows"][0]["weather_facts"]["market_source_contract_v10"]
    assert contract["market_reference_max_c"] == 20.0
    assert contract["market_reference_max_market_unit"] == 20.0


def test_celsius_exact_transition_requires_reached_and_exact_next_roles() -> None:
    value = request(
        transition_identity_schema_version="transition_event_identity_v1",
        reached_temperature=31.0,
        target_temperature=32.0,
    )
    payload = atomic_payload()

    status, reasons, _ = module.validate_atomic(payload, value)
    assert status == "PROVEN"
    assert reasons == []

    payload["events"][0]["ladder_roles"]["higher_step_1_yes"][
        "bucket_market_unit"
    ] = 33.0
    status, reasons, _ = module.validate_atomic(payload, value)
    assert status == "NO_EVIDENCE"
    assert "atomic_target_exact_bucket_identity_mismatch" in reasons


def test_wrong_date_future_or_unit_request_is_broken_before_capture(tmp_path: Path) -> None:
    calls = []

    def should_not_capture(*args, **kwargs):
        calls.append(True)
        raise AssertionError("capture must not run")

    bad = request(
        local_date="2026-08-10",
        market_unit="F",
        captured_at_utc="2026-08-09T07:00:00+00:00",
    )
    result = module.process_request(
        bad,
        cache=tmp_path / "cache.json",
        output_dir=tmp_path / "out",
        reference=NOW,
        workers=1,
        timeout=1,
        ladder_capture=should_not_capture,
    )

    assert result["status"] == "BROKEN"
    assert "market_unit_mismatch" in result["reasons"]
    assert "trigger_capture_in_future" in result["reasons"]
    assert calls == []


def test_partial_request_line_is_retried_after_newline(tmp_path: Path) -> None:
    path = tmp_path / "requests.jsonl"
    encoded = json.dumps(request())
    path.write_text(encoded)

    rows, offset, failures = module.read_request_tail(path, 0, 4)
    assert rows == []
    assert failures == []
    assert offset == 0

    with path.open("a") as handle:
        handle.write("\n")
    rows, offset, failures = module.read_request_tail(path, offset, 4)
    assert len(rows) == 1
    assert failures == []
    assert offset == path.stat().st_size


def test_processed_request_is_idempotently_suppressed(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    payload = json.dumps(request()) + "\n"
    requests.write_text(payload)
    state = tmp_path / "state.json"
    output = tmp_path / "out"
    first = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )
    assert first["status_counts"]["PROVEN"] == 1

    # Rewind only the cursor to simulate a replayed journal boundary.  The
    # processed request id must still prevent a second capture.
    persisted = json.loads(state.read_text())
    persisted["request_journal_offset"] = 0
    state.write_text(json.dumps(persisted))
    second = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("duplicate capture")
        ),
        atomic_builder=lambda source, reference: atomic_payload(),
    )
    assert second["status_counts"]["DUPLICATE_SUPPRESSED"] == 1


def test_fresh_request_precedes_full_pending_retry_backlog(tmp_path: Path) -> None:
    fresh = request_at(9)
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(fresh) + "\n")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({
        "request_journal_offset": 0,
        "processed_request_ids": [],
        "pending_requests": [
            {
                "request": request_at(minute),
                "attempt_count": 1,
                "first_pending_at_utc": "2026-08-09T06:00:00+00:00",
                "last_attempt_at_utc": "2026-08-09T06:01:00+00:00",
            }
            for minute in range(1, 5)
        ],
    }))

    result = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
        limit=1,
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )

    assert result["last_results"][0]["request_id"] == fresh["request_id"]
    assert result["last_results"][0]["queue_class"] == "FRESH_UNATTEMPTED"
    assert result["last_results"][0]["capture_start_sla_met"] is True
    assert result["pending_request_count"] == 4
    assert result["queue_health"]["fresh_requests_processed"] == 1
    assert result["queue_health"]["pending_retries_processed"] == 0


def test_pending_retries_rotate_one_per_cache_generation_without_inner_waits(
    tmp_path: Path,
) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text("")
    state = tmp_path / "state.json"
    pending = [
        {
            "request": request_at(minute),
            "attempt_count": 1,
            "first_pending_at_utc": "2026-08-09T06:00:00+00:00",
            "last_attempt_at_utc": "2026-08-09T06:01:00+00:00",
        }
        for minute in (1, 2)
    ]
    state.write_text(json.dumps({
        "request_journal_offset": 0,
        "processed_request_ids": [],
        "pending_requests": pending,
    }))
    retry_attempts = []

    def incomplete_ladder(*args, **kwargs):
        retry_attempts.append(True)
        return fake_ladder(*args, **kwargs)

    result = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=incomplete_ladder,
        atomic_builder=lambda source, reference: atomic_payload(
            running_max_c=30.0,
        ),
        source_sync_retry_attempts=3,
        source_sync_retry_delay_seconds=8,
        sleep_fn=lambda seconds: (_ for _ in ()).throw(
            AssertionError(f"pending retry must not sleep: {seconds}")
        ),
    )

    assert len(retry_attempts) == 1
    assert result["queue_health"]["pending_retries_processed"] == 1
    assert result["queue_health"]["pending_retry_count"] == 2
    assert result["queue_health"]["pending_retry_limit_per_cache_generation"] == 1
    assert result["queue_health"]["pending_retry_inner_source_sync_attempts"] == 1
    assert result["pending_requests"][0]["request"]["request_id"] == (
        pending[1]["request"]["request_id"]
    )
    assert result["pending_requests"][1]["request"]["request_id"] == (
        pending[0]["request"]["request_id"]
    )


def test_burst_is_ingested_without_loss_and_newest_events_run_first(
    tmp_path: Path,
) -> None:
    burst = [request_at(minute) for minute in range(1, 7)]
    requests = tmp_path / "requests.jsonl"
    requests.write_text("".join(json.dumps(row) + "\n" for row in burst))
    state = tmp_path / "state.json"
    output = tmp_path / "out"

    first = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        limit=2,
        ingest_limit=32,
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )

    assert [
        row["request_id"] for row in first["last_results"]
    ] == [burst[5]["request_id"], burst[4]["request_id"]]
    assert first["request_journal_offset"] == requests.stat().st_size
    assert first["queued_request_count"] == 4
    assert first["queue_health"]["fresh_requests_ingested"] == 6

    second = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        limit=2,
        ingest_limit=32,
        reference=NOW + timedelta(minutes=1),
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )

    assert [
        row["request_id"] for row in second["last_results"]
    ] == [burst[3]["request_id"], burst[2]["request_id"]]
    assert second["queued_request_count"] == 2
    assert second["queue_health"]["fresh_requests_ingested"] == 0


def test_temporarily_missing_mpmg_market_retries_after_quote_cache_change(
    tmp_path: Path,
) -> None:
    value = request(station="MPMG")
    identity = {
        key: value[key]
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "observed_at_utc", "captured_at_utc",
        )
    }
    value["request_id"] = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(value) + "\n")
    state = tmp_path / "state.json"
    output = tmp_path / "out"

    missing = {"capture_generation_id": "missing-mpmg", "events": []}
    first = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: missing,
    )

    assert first["status_counts"]["NO_EVIDENCE"] == 1
    assert first["pending_request_count"] == 1
    assert value["request_id"] not in first["processed_request_ids"]
    assert first["last_results"][0]["retry_scheduled"] is True

    recovered = atomic_payload()
    recovered["events"][0]["icao"] = "MPMG"
    second = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW + timedelta(minutes=5),
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: recovered,
    )

    assert second["status_counts"]["PROVEN"] == 1
    assert second["pending_request_count"] == 0
    assert value["request_id"] in second["processed_request_ids"]
    assert second["last_results"][0]["request_attempt_count"] == 2
    assert second["last_results"][0]["request_attempt_lineage_complete"] is True
    assert second["last_results"][0]["first_valid_request_attempt"] is True
    history = second["last_results"][0]["request_attempt_history"]
    assert [value["status"] for value in history] == ["NO_EVIDENCE", "PROVEN"]
    with gzip.open(second["last_results"][0]["artifact"], "rt", encoding="utf-8") as handle:
        bundle = json.load(handle)
    assert bundle["request_attempt_count"] == 2
    assert bundle["request_attempt_lineage_complete"] is True
    assert bundle["first_valid_request_attempt"] is True


def test_missing_market_retry_expires_fail_closed(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(request()) + "\n")
    state = tmp_path / "state.json"
    output = tmp_path / "out"
    missing = {"capture_generation_id": "missing-market", "events": []}

    first = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: missing,
    )
    assert first["pending_request_count"] == 1

    expired = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW + timedelta(hours=6, minutes=1),
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: missing,
    )
    assert expired["status_counts"]["BROKEN"] == 1
    assert expired["pending_request_count"] == 0
    assert "transient_retry_budget_exhausted" in expired["last_results"][0]["reasons"]


def test_temporarily_incomplete_source_retries_then_recovers(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(request()) + "\n")
    state = tmp_path / "state.json"
    output = tmp_path / "out"
    incomplete = atomic_payload()
    incomplete["events"][0]["source_status"] = "incomplete"

    first = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW,
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: incomplete,
    )
    assert first["status_counts"]["NO_EVIDENCE"] == 1
    assert first["pending_request_count"] == 1
    assert first["last_results"][0]["retry_reason"] == (
        "atomic_market_or_source_temporarily_incomplete"
    )

    second = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW + timedelta(minutes=5),
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: atomic_payload(),
    )
    assert second["status_counts"]["PROVEN"] == 1
    assert second["pending_request_count"] == 0
