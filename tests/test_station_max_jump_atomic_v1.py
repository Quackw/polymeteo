from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path

import work.capture_station_max_jump_atomic_v1 as module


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


def atomic_payload(*, missing_role: str | None = None) -> dict:
    generation = "jump-generation-1"
    roles = {
        role: {
            "present": role != missing_role,
            "capture_generation_id": generation,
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
            "weather": {"running_daily_max_c": 31.0},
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


def test_jump_request_builds_exact_four_role_atomic_artifact(tmp_path: Path) -> None:
    requests = tmp_path / "requests.jsonl"
    requests.write_text(json.dumps(request()) + "\n")

    result = module.run_cycle(
        requests=requests,
        state_path=tmp_path / "state.json",
        output_dir=tmp_path / "out",
        cache=tmp_path / "cache.json",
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
