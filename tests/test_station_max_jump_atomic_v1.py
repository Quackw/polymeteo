from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path

import work.capture_station_max_jump_atomic_v1 as module
from core.city_passport_v2 import REPORT_SCHEMA_VERSION, no_evidence_passport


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
    passport = tmp_path / "city_passport.json"
    passport.write_text(json.dumps({
        "schema_version": REPORT_SCHEMA_VERSION,
        "passports": [no_evidence_passport("RPLL", reason="test_fixture")],
    }))

    result = module.run_cycle(
        requests=requests,
        state_path=tmp_path / "state.json",
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
        timing=timing,
        city_passport=passport,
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
    assert bundle["city_passport_v2_context"]["status"] == "RECORDED"
    assert bundle["city_passport_v2_context"]["station_icao"] == "RPLL"
    assert bundle["city_passport_v2_context"]["safety"]["decision_influence"] is False
    assert row["city_passport_v2_context_status"] == "RECORDED"


def test_passport_context_does_not_change_atomic_validation(tmp_path: Path) -> None:
    base = atomic_payload()
    with_context = json.loads(json.dumps(base))
    with_context["city_passport_v2_context"] = {
        "schema_version": "city_passport_v2_causal_context_v1",
        "status": "RECORDED",
        "station_icao": "RPLL",
        "decision_influence": False,
    }

    assert module.validate_atomic(base, request())[:2] == module.validate_atomic(
        with_context, request(),
    )[:2]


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


def test_missing_market_retry_survives_half_hour_then_expires_fail_closed(tmp_path: Path) -> None:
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

    retained = module.run_cycle(
        requests=requests,
        state_path=state,
        output_dir=output,
        cache=tmp_path / "cache.json",
        reference=NOW + timedelta(minutes=31),
        ladder_capture=fake_ladder,
        atomic_builder=lambda source, reference: missing,
    )
    assert retained["status_counts"]["NO_EVIDENCE"] == 1
    assert retained["pending_request_count"] == 1
    assert retained["last_results"][0]["retry_scheduled"] is True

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
