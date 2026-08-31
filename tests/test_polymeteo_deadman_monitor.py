from __future__ import annotations

import argparse
import json
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

import work.polymeteo_deadman_monitor as monitor


def args(tmp_path: Path, watched: Path) -> argparse.Namespace:
    return argparse.Namespace(
        role="68",
        peer_host="peer.test",
        peer_port=22,
        timeout=1.0,
        watch=[(watched, 600.0)],
        disk=[],
        disk_projection=[],
        state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl",
        env_file=tmp_path / ".env",
        failure_threshold=3,
        recovery_threshold=2,
        send=False,
        test_delivery=False,
        local_only=False,
    )


def proven_checks(monkeypatch) -> None:
    monkeypatch.setattr(
        monitor,
        "peer_probe",
        lambda *a, **k: {"name": "peer_tcp", "status": "PROVEN", "reason": None},
    )
    monkeypatch.setattr(
        monitor,
        "telegram_route_probe",
        lambda *a, **k: {"name": "telegram_route", "status": "PROVEN", "reason": None},
    )


def test_healthy_cycle_is_proven_and_safety_is_notification_only(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    payload, code = monitor.run(args(tmp_path, watched))
    assert code == 0
    assert payload["status"] == "PROVEN"
    assert payload["safety"] == {
        "notification_only": True,
        "paper_shadow_only": True,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
        "telegram_trade_actions": False,
    }


def test_failure_requires_three_cycles_and_is_deduplicated(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    run_args = args(tmp_path, watched)
    first, first_code = monitor.run(run_args)
    second, second_code = monitor.run(run_args)
    third, third_code = monitor.run(run_args)
    fourth, fourth_code = monitor.run(run_args)
    assert (first_code, second_code, third_code, fourth_code) == (0, 0, 2, 2)
    assert first["notification"] is None
    assert second["notification"] is None
    assert third["notification"]["kind"] == "failure_preview"
    # Preview does not pretend that a real alert was delivered.
    assert third["alert_open"] is False
    assert fourth["notification"]["kind"] == "failure_preview"


def test_real_alert_opens_once_and_recovery_requires_two_cycles(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "health.json"
    proven_checks(monkeypatch)
    sent: list[str] = []

    def fake_send(_env: Path, text: str):
        sent.append(text)
        return {"ok": True, "result": {"message_id": len(sent)}}

    monkeypatch.setattr(monitor, "send_telegram", fake_send)
    run_args = args(tmp_path, watched)
    run_args.send = True
    for _ in range(3):
        payload, _ = monitor.run(run_args)
    assert payload["alert_open"] is True
    assert len(sent) == 1
    monitor.run(run_args)
    assert len(sent) == 1
    watched.write_text("{}\n")
    first_recovery, _ = monitor.run(run_args)
    second_recovery, _ = monitor.run(run_args)
    assert first_recovery["alert_open"] is True
    assert second_recovery["alert_open"] is False
    assert len(sent) == 2


def test_local_only_records_one_failure_and_recovery_without_telegram(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "health.json"
    monkeypatch.setattr(
        monitor,
        "peer_probe",
        lambda *a, **k: {"name": "peer_tcp", "status": "PROVEN", "reason": None},
    )
    monkeypatch.setattr(
        monitor,
        "telegram_route_probe",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Telegram route must not be touched")),
    )
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Telegram send must not be touched")),
    )
    run_args = args(tmp_path, watched)
    run_args.local_only = True

    cycles = [monitor.run(run_args)[0] for _ in range(4)]
    assert [row["notification"] and row["notification"]["kind"] for row in cycles] == [
        None,
        None,
        "local_failure",
        None,
    ]
    assert cycles[-1]["alert_open"] is True

    watched.write_text("{}\n")
    first_recovery, _ = monitor.run(run_args)
    second_recovery, _ = monitor.run(run_args)
    quiet, _ = monitor.run(run_args)
    assert first_recovery["notification"] is None
    assert second_recovery["notification"]["kind"] == "local_recovery"
    assert second_recovery["alert_open"] is False
    assert quiet["notification"] is None


def test_future_or_invalid_health_file_is_broken(tmp_path) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("not-json")
    result = monitor.freshness_probe(watched, 600, now=datetime.now(timezone.utc))
    assert result["status"] == "BROKEN"
    assert "invalid_json" in result["reason"]


def test_disk_capacity_warns_before_writes_fail_and_recovers(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=1000, used=890, free=110),
    )
    warning = monitor.disk_probe(tmp_path, 88.0, 92.0)
    assert warning["status"] == "BROKEN"
    assert warning["reason"] == "disk_capacity_warning"
    assert warning["used_percent"] == 89.0

    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=1000, used=850, free=150),
    )
    recovered = monitor.disk_probe(tmp_path, 88.0, 92.0)
    assert recovered["status"] == "PROVEN"
    assert recovered["reason"] is None


def test_disk_projection_warns_before_current_capacity_threshold(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=1000, used=800, free=200),
    )
    journal = tmp_path / "books_2026-08-09.jsonl"
    journal.write_bytes(b"x" * 100)
    result = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, tzinfo=timezone.utc),
    )
    assert result["current_used_percent"] == 80.0
    assert result["projected_used_percent"] == 90.0
    assert result["status"] == "BROKEN"
    assert result["reason"] == "disk_capacity_projected_warning"
    assert result["projection_is_lower_bound"] is True


def test_disk_projection_fails_closed_when_sources_are_missing(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=1000, used=500, free=500),
    )
    result = monitor.disk_projection_probe(
        tmp_path,
        80.0,
        90.0,
        (str(tmp_path / "missing_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, tzinfo=timezone.utc),
    )
    assert result["status"] == "BROKEN"
    assert result["reason"] == "disk_projection_sources_missing"


def test_disk_projection_uses_recent_window_after_journal_repair(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=100_000, used=81_000, free=19_000),
    )
    journal = tmp_path / "books_2026-08-09.jsonl"
    journal.write_bytes(b"x" * 10_010)
    result = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, 10, tzinfo=timezone.utc),
        prior_anchor={
            "sampled_at_utc": "2026-08-09T12:00:00+00:00",
            "utc_date": "2026-08-09",
            "matched_bytes": 10_000,
        },
    )
    assert result["rate_basis"] == "recent_sample_window"
    assert result["sample_window_seconds"] == 600.0
    assert result["observed_growth_bytes_per_hour"] == 60
    assert result["sample_anchor"]["recent_growth_bytes_per_hour"] == 60
    assert result["status"] == "PROVEN"


def test_disk_projection_carries_last_proven_recent_rate_between_windows(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=100_000, used=81_000, free=19_000),
    )
    journal = tmp_path / "books_2026-08-09.jsonl"
    journal.write_bytes(b"x" * 10_010)
    proven = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, 10, tzinfo=timezone.utc),
        prior_anchor={
            "sampled_at_utc": "2026-08-09T12:00:00+00:00",
            "utc_date": "2026-08-09",
            "matched_bytes": 10_000,
        },
    )
    journal.write_bytes(b"x" * 10_012)
    carried = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, 12, tzinfo=timezone.utc),
        prior_anchor=proven["sample_anchor"],
    )

    assert carried["rate_basis"] == "recent_sample_window_carried"
    assert carried["observed_growth_bytes_per_hour"] == 60
    assert carried["sample_anchor"] == proven["sample_anchor"]
    assert carried["status"] == "PROVEN"


def test_disk_projection_carries_anchor_until_recent_window_is_long_enough(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=100_000, used=81_000, free=19_000),
    )
    journal = tmp_path / "books_2026-08-09.jsonl"
    journal.write_bytes(b"x" * 10_100)
    anchor = {
        "sampled_at_utc": "2026-08-09T12:00:00+00:00",
        "utc_date": "2026-08-09",
        "matched_bytes": 10_000,
    }
    result = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, 2, tzinfo=timezone.utc),
        prior_anchor=anchor,
    )
    assert result["rate_basis"] == "utc_day_average_pending_recent_window"
    assert result["sample_anchor"] == anchor


def test_disk_projection_recent_window_still_catches_dangerous_growth(
    tmp_path, monkeypatch
) -> None:
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(
        monitor.shutil,
        "disk_usage",
        lambda _path: Usage(total=100_000, used=81_000, free=19_000),
    )
    journal = tmp_path / "books_2026-08-09.jsonl"
    journal.write_bytes(b"x" * 20_000)
    result = monitor.disk_projection_probe(
        tmp_path,
        88.0,
        92.0,
        (str(tmp_path / "books_{date}.jsonl"),),
        now=datetime(2026, 8, 9, 12, 10, tzinfo=timezone.utc),
        prior_anchor={
            "sampled_at_utc": "2026-08-09T12:00:00+00:00",
            "utc_date": "2026-08-09",
            "matched_bytes": 10_000,
        },
    )
    assert result["rate_basis"] == "recent_sample_window"
    assert result["status"] == "BROKEN"
    assert result["reason"] == "disk_capacity_projected_critical"


def test_semantic_failure_signature_ignores_volatile_disk_values() -> None:
    first = {
        "name": "disk_capacity_projection",
        "path": "/",
        "status": "BROKEN",
        "reason": "disk_capacity_projected_warning",
        "projected_used_percent": 89.1,
        "matched_bytes": 1_000,
        "elapsed_seconds": 40_000,
    }
    later = {
        **first,
        "projected_used_percent": 91.7,
        "matched_bytes": 9_000,
        "elapsed_seconds": 50_000,
    }
    critical = {
        **later,
        "reason": "disk_capacity_projected_critical",
    }

    assert monitor.semantic_failure_signature([first]) == (
        monitor.semantic_failure_signature([later])
    )
    assert monitor.semantic_failure_signature([critical]) != (
        monitor.semantic_failure_signature([later])
    )
    assert monitor.semantic_incident(first)["key"] == (
        monitor.semantic_incident(critical)["key"]
    )


def test_warning_escalates_once_and_new_independent_incident_notifies_once(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    current_disk = {
        "name": "disk_capacity",
        "path": "/",
        "status": "BROKEN",
        "reason": "disk_capacity_warning",
        "used_percent": 88.1,
    }
    monkeypatch.setattr(
        monitor,
        "disk_probe",
        lambda *_args, **_kwargs: dict(current_disk),
    )
    run_args = args(tmp_path, watched)
    run_args.disk = [(Path("/"), 88.0, 92.0)]
    run_args.send = True

    for percent in (88.1, 89.0, 91.9, 91.7):
        current_disk["used_percent"] = percent
        warning, _ = monitor.run(run_args)
    assert len(sent) == 1
    assert warning["notification"] is None

    current_disk.update(
        reason="disk_capacity_critical",
        used_percent=92.1,
    )
    first_critical, _ = monitor.run(run_args)
    second_critical, _ = monitor.run(run_args)
    escalated, _ = monitor.run(run_args)
    monitor.run(run_args)
    assert first_critical["notification"] is None
    assert second_critical["notification"] is None
    assert escalated["notification"]["kind"] == "failure_update"
    assert escalated["notification"]["changes"] == ["escalation"]
    assert len(sent) == 2

    watched.unlink()
    first_missing, _ = monitor.run(run_args)
    second_missing, _ = monitor.run(run_args)
    new_incident, _ = monitor.run(run_args)
    monitor.run(run_args)
    assert first_missing["notification"] is None
    assert second_missing["notification"] is None
    assert new_incident["notification"]["kind"] == "failure_update"
    assert new_incident["notification"]["changes"] == ["new_incident"]
    assert len(sent) == 3


def test_legacy_open_alert_migrates_previous_checks_without_hiding_new_incident(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "newly-missing.json"
    proven_checks(monkeypatch)
    current_disk = {
        "name": "disk_capacity",
        "path": "/",
        "status": "BROKEN",
        "reason": "disk_capacity_warning",
        "used_percent": 89.5,
    }
    monkeypatch.setattr(
        monitor,
        "disk_probe",
        lambda *_args, **_kwargs: dict(current_disk),
    )
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.disk = [(Path("/"), 88.0, 92.0)]
    run_args.send = True
    run_args.state.write_text(
        json.dumps(
            {
                "schema_version": monitor.SCHEMA,
                "checked_at_utc": "2026-08-09T12:00:00+00:00",
                "alert_open": True,
                "consecutive_failures": 9,
                "consecutive_successes": 0,
                "checks": [
                    {
                        "name": "disk_capacity",
                        "path": "/",
                        "status": "BROKEN",
                        "reason": "disk_capacity_warning",
                        "used_percent": 89.0,
                    }
                ],
            }
        )
    )

    first, _ = monitor.run(run_args)
    second, _ = monitor.run(run_args)
    third, _ = monitor.run(run_args)
    monitor.run(run_args)

    assert first["notification"] is None
    assert second["notification"] is None
    assert third["notification"]["kind"] == "failure_update"
    assert third["notification"]["changes"] == ["new_incident"]
    assert len(sent) == 1


def test_legacy_warning_escalates_if_first_new_state_is_critical(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "healthy.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    monkeypatch.setattr(
        monitor,
        "disk_probe",
        lambda *_args, **_kwargs: {
            "name": "disk_capacity",
            "path": "/",
            "status": "BROKEN",
            "reason": "disk_capacity_critical",
            "used_percent": 92.5,
        },
    )
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.disk = [(Path("/"), 88.0, 92.0)]
    run_args.send = True
    run_args.state.write_text(
        json.dumps(
            {
                "schema_version": monitor.SCHEMA,
                "checked_at_utc": "2026-08-09T12:00:00+00:00",
                "alert_open": True,
                "consecutive_failures": 9,
                "consecutive_successes": 0,
                "checks": [
                    {
                        "name": "disk_capacity",
                        "path": "/",
                        "status": "BROKEN",
                        "reason": "disk_capacity_warning",
                        "used_percent": 89.0,
                    }
                ],
            }
        )
    )

    first, _ = monitor.run(run_args)
    second, _ = monitor.run(run_args)
    third, _ = monitor.run(run_args)
    monitor.run(run_args)

    assert first["notification"] is None
    assert second["notification"] is None
    assert third["notification"]["kind"] == "failure_update"
    assert third["notification"]["changes"] == ["escalation"]
    assert len(sent) == 1


def test_ambiguous_telegram_outcome_is_recorded_and_same_card_is_not_retried(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    remote_accepts: list[str] = []

    def ambiguous_send(_env: Path, text: str):
        remote_accepts.append(text)
        raise TimeoutError("synthetic timeout after remote acceptance")

    monkeypatch.setattr(monitor, "send_telegram", ambiguous_send)
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)
    monitor.run(run_args)
    ambiguous, ambiguous_code = monitor.run(run_args)
    repeated, repeated_code = monitor.run(run_args)

    assert ambiguous_code == 3
    assert repeated_code == 3
    assert len(remote_accepts) == 1
    assert ambiguous["delivery_error"] == "telegram_delivery_unknown_no_retry"
    assert repeated["notification"] is None
    assert repeated["delivery_unknown"][0]["status"] == "delivery_unknown"
    assert repeated["delivery_semantics"]["unknown_outcome_is_not_retried"] is True


def test_send_success_then_state_write_failure_does_not_repeat_same_card(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)
    monitor.run(run_args)

    original_atomic = monitor.atomic_json
    writes = 0

    def fail_final_state_write(path: Path, value: dict) -> None:
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("synthetic final state write failure")
        original_atomic(path, value)

    monkeypatch.setattr(monitor, "atomic_json", fail_final_state_write)
    try:
        monitor.run(run_args)
    except OSError as exc:
        assert "synthetic final state write failure" in str(exc)
    else:  # pragma: no cover - failure injection must be observed
        raise AssertionError("final state write failure was not raised")
    monkeypatch.setattr(monitor, "atomic_json", original_atomic)

    repeated, repeated_code = monitor.run(run_args)
    assert repeated_code == 3
    assert len(sent) == 1
    assert repeated["notification"] is None
    assert repeated["delivery_unknown"][0]["status"] == "delivery_unknown"


def test_definite_pre_send_failure_remains_retryable(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    attempts = 0
    delivered: list[str] = []

    def pre_send_then_success(_env: Path, text: str):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise monitor.TelegramPreSendError("synthetic credentials failure")
        delivered.append(text)
        return {"ok": True, "result": {"message_id": 17}}

    monkeypatch.setattr(monitor, "send_telegram", pre_send_then_success)
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)
    monitor.run(run_args)
    failed, failed_code = monitor.run(run_args)
    retried, retry_code = monitor.run(run_args)

    assert failed_code == 3
    assert failed["delivery_error"] == "TelegramPreSendError:failure_pre_send_failed"
    assert retry_code == 2
    assert retried["notification"]["kind"] == "failure"
    assert attempts == 2
    assert len(delivered) == 1


def test_corrupt_state_after_successful_alert_enters_quarantine_without_replay(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    for _ in range(3):
        delivered, _ = monitor.run(run_args)
    assert delivered["alert_open"] is True
    assert len(sent) == 1

    run_args.state.write_text("{corrupt\n")
    quarantined, code = monitor.run(run_args)
    repeated, repeated_code = monitor.run(run_args)

    assert code == repeated_code == 3
    assert len(sent) == 1
    assert quarantined["status"] == "BROKEN"
    assert quarantined["delivery_error"] == "delivery_guard_integrity"
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["integrity_detail"] == (
        "state_invalid_json"
    )
    assert any(
        row.get("reason") == "delivery_guard_integrity"
        for row in quarantined["checks"]
    )
    assert repeated["notification"] is None
    journal_row = json.loads(run_args.journal.read_text().splitlines()[-1])
    assert journal_row["status"] == "BROKEN"
    assert journal_row["delivery_error"] == "delivery_guard_integrity"
    assert journal_row["notification_quarantine"]["active"] is True


def test_corrupt_unknown_delivery_guard_quarantines_without_replay(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    accepted: list[str] = []

    def accepted_then_timeout(_env: Path, text: str):
        accepted.append(text)
        raise TimeoutError("synthetic timeout after remote acceptance")

    monkeypatch.setattr(monitor, "send_telegram", accepted_then_timeout)
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)
    monitor.run(run_args)
    ambiguous, _ = monitor.run(run_args)
    assert len(accepted) == 1
    assert ambiguous["delivery_unknown"]

    state = json.loads(run_args.state.read_text())
    state["delivery_guards"]["schema_version"] = "corrupt-schema"
    run_args.state.write_text(json.dumps(state))
    replayed: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: replayed.append(text)
        or {"ok": True, "result": {"message_id": 99}},
    )
    quarantined, code = monitor.run(run_args)

    assert code == 3
    assert replayed == []
    assert quarantined["notification"] is None
    assert quarantined["delivery_error"] == "delivery_guard_integrity"
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["integrity_detail"] == (
        "state_integrity_mismatch"
    )


def test_valid_json_event_key_bitflip_is_quarantined_without_replay(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    accepted: list[str] = []

    def accepted_then_timeout(_env: Path, text: str):
        accepted.append(text)
        raise TimeoutError("synthetic timeout after remote acceptance")

    monkeypatch.setattr(monitor, "send_telegram", accepted_then_timeout)
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)
    monitor.run(run_args)
    monitor.run(run_args)
    assert len(accepted) == 1

    state = json.loads(run_args.state.read_text())
    guard = next(iter(state["delivery_guards"]["records"].values()))
    guard["events"][0]["event_key"] = "bitflip-that-remains-valid-json"
    run_args.state.write_text(json.dumps(state))
    replayed: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: replayed.append(text)
        or {"ok": True, "result": {"message_id": 99}},
    )

    quarantined, code = monitor.run(run_args)

    assert code == 3
    assert replayed == []
    assert quarantined["notification"] is None
    assert quarantined["delivery_error"] == "delivery_guard_integrity"
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["integrity_detail"] == (
        "state_integrity_mismatch"
    )
    persisted = json.loads(run_args.state.read_text())
    assert monitor.validate_state_integrity(persisted, state_exists=True) == (
        None,
        False,
    )


def test_active_incident_notified_severity_bitflip_is_quarantined_without_replay(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    for _ in range(3):
        monitor.run(run_args)
    assert len(sent) == 1

    state = json.loads(run_args.state.read_text())
    incident = next(iter(state["active_incidents"].values()))
    assert incident["notified_severity"] == "critical"
    incident["notified_severity"] = "warning"
    run_args.state.write_text(json.dumps(state))

    quarantined, code = monitor.run(run_args)

    assert code == 3
    assert len(sent) == 1
    assert quarantined["notification"] is None
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["integrity_detail"] == (
        "state_integrity_mismatch"
    )


def test_signed_bad_counter_type_enters_quarantine_instead_of_crashing(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    monitor.run(run_args)

    state = json.loads(run_args.state.read_text())
    state["consecutive_failures"] = "not-an-integer"
    state = monitor.seal_state(monitor.state_integrity_material(state))
    run_args.state.write_text(json.dumps(state))

    quarantined, code = monitor.run(run_args)

    assert code == 3
    assert sent == []
    assert quarantined["status"] == "BROKEN"
    assert quarantined["notification"] is None
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["integrity_detail"] == (
        "consecutive_failures_invalid"
    )
    persisted = json.loads(run_args.state.read_text())
    assert monitor.validate_state_integrity(persisted, state_exists=True) == (
        None,
        False,
    )


def test_every_atomic_state_write_is_integrity_sealed(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, _text: {"ok": True, "result": {"message_id": 1}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    original_atomic = monitor.atomic_json
    captured: list[dict] = []

    def capture_atomic(path: Path, value: dict) -> None:
        captured.append(json.loads(json.dumps(value)))
        original_atomic(path, value)

    monkeypatch.setattr(monitor, "atomic_json", capture_atomic)
    monitor.run(run_args)
    monitor.run(run_args)
    monitor.run(run_args)

    # One write per cycle plus the durable pre-send arm on the alerting cycle.
    assert len(captured) == 4
    for state in captured:
        assert state["state_integrity"]["algorithm"] == "sha256"
        assert monitor.validate_state_integrity(state, state_exists=True) == (
            None,
            False,
        )


def test_corrupt_state_during_healthy_bootstrap_blocks_test_delivery(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": 1}},
    )
    run_args = args(tmp_path, watched)
    run_args.test_delivery = True
    run_args.state.write_text("[]\n")

    quarantined, code = monitor.run(run_args)

    assert code == 3
    assert sent == []
    assert quarantined["status"] == "BROKEN"
    assert quarantined["notification"] is None
    assert quarantined["test_delivery_sent"] is False
    assert quarantined["notification_quarantine"]["active"] is True
    assert quarantined["notification_quarantine"]["clean_cycles"] == 1


def test_quarantine_releases_quietly_then_future_incident_can_page(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "missing.json"
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    run_args = args(tmp_path, watched)
    run_args.send = True
    for _ in range(3):
        monitor.run(run_args)
    assert len(sent) == 1

    run_args.state.write_text("{corrupt\n")
    quarantined, _ = monitor.run(run_args)
    still_failed, _ = monitor.run(run_args)
    assert quarantined["notification_quarantine"]["active"] is True
    assert still_failed["notification_quarantine"]["clean_cycles"] == 0
    assert len(sent) == 1

    watched.write_text("{}\n")
    first_clean, first_code = monitor.run(run_args)
    released, released_code = monitor.run(run_args)
    assert first_code == 3
    assert first_clean["notification_quarantine"]["active"] is True
    assert first_clean["notification_quarantine"]["clean_cycles"] == 1
    assert released_code == 0
    assert released["status"] == "PROVEN"
    assert released["notification"] is None
    assert released["alert_open"] is False
    assert released["notification_quarantine"]["active"] is False
    assert released["notification_quarantine"]["clean_cycles"] == 2
    assert released["notification_quarantine"]["released_at_utc"]
    assert len(sent) == 1  # no false recovery

    watched.unlink()
    first_new, _ = monitor.run(run_args)
    second_new, _ = monitor.run(run_args)
    third_new, third_code = monitor.run(run_args)
    assert first_new["notification"] is None
    assert second_new["notification"] is None
    assert third_code == 2
    assert third_new["notification"]["kind"] == "failure"
    assert len(sent) == 2


def test_projection_warmup_is_non_pageable_but_actual_disk_still_pages(
    tmp_path, monkeypatch
) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text)
        or {"ok": True, "result": {"message_id": len(sent)}},
    )
    actual_disk = {
        "name": "disk_capacity",
        "path": "/",
        "status": "PROVEN",
        "reason": None,
        "used_percent": 83.0,
    }
    monkeypatch.setattr(
        monitor,
        "disk_probe",
        lambda *_args, **_kwargs: dict(actual_disk),
    )
    monkeypatch.setattr(
        monitor,
        "disk_projection_probe",
        lambda *_args, **_kwargs: {
            "name": "disk_capacity_projection",
            "path": "/",
            "status": "NO_EVIDENCE",
            "reason": "disk_projection_warmup",
        },
    )
    run_args = args(tmp_path, watched)
    run_args.disk = [(Path("/"), 88.0, 92.0)]
    run_args.disk_projection = [
        (Path("/"), 88.0, 92.0, (str(tmp_path / "books_{date}.jsonl"),))
    ]
    run_args.send = True

    for _ in range(4):
        warmup, code = monitor.run(run_args)
    assert code == 0
    assert warmup["status"] == "PROVEN"
    assert warmup["consecutive_failures"] == 0
    assert len(warmup["non_pageable_checks"]) == 1
    assert sent == []

    actual_disk.update(
        status="BROKEN",
        reason="disk_capacity_warning",
        used_percent=89.0,
    )
    monitor.run(run_args)
    monitor.run(run_args)
    actual_warning, code = monitor.run(run_args)
    assert code == 2
    assert actual_warning["notification"]["kind"] == "failure"
    assert len(sent) == 1


def test_test_delivery_is_exactly_once(tmp_path, monkeypatch) -> None:
    watched = tmp_path / "health.json"
    watched.write_text("{}\n")
    proven_checks(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        monitor,
        "send_telegram",
        lambda _env, text: sent.append(text) or {"ok": True, "result": {"message_id": 7}},
    )
    run_args = args(tmp_path, watched)
    run_args.test_delivery = True
    first, first_code = monitor.run(run_args)
    second, second_code = monitor.run(run_args)
    assert first_code == 0
    assert first["test_delivery_sent"] is True
    assert second_code == 3
    assert second["delivery_error"] == "test_delivery_already_sent"
    assert len(sent) == 1


def test_systemd_units_are_low_load_and_not_trading() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("polymeteo-deadman-68.service", "polymeteo-deadman-174.service"):
        text = (root / "deploy/systemd" / name).read_text()
        assert "--send" not in text
        assert "--local-only" in text
        assert "POLYMETEO_DEADMAN_NOTIFICATION_MODE=local_only" in text
        assert "/opt/polymeteo_executor/.env" not in text
        assert "CPUQuota=3%" in text
        assert "MemoryMax=64M" in text
        assert "NoNewPrivileges=true" in text
        assert "InaccessiblePaths=/root/.ssh /root/.config" in text
        assert "--disk /:" in text
        assert "live" not in text.lower()
        assert "order" not in text.lower()
        assert "risk" not in text.lower()
    server68 = (root / "deploy/systemd/polymeteo-deadman-68.service").read_text()
    assert "--disk-projection /:88:92:" in server68
    assert "books_{date}.jsonl" in server68
    for role in ("68", "174"):
        timer = (root / "deploy/systemd" / f"polymeteo-deadman-{role}.timer").read_text()
        assert "OnUnitActiveSec=2min" in timer
        assert f"Unit=polymeteo-deadman-{role}.service" in timer
