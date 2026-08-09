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
        assert "--send" in text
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
